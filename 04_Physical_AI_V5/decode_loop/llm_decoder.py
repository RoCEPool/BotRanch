"""Decoder backed by a real language model served locally.

Same interface as ``OnDeviceDecoder``. ``submit`` makes the single request of a
plan; the model then streams its whole plan and the server constrains decoding
to the action schema. Each action is published as soon as it is complete in the
stream, checked against the same action grammar, and queued with back-pressure.

The model is untrusted: everything it emits still passes the execution gate and
the controller's preconditions before anything moves.
"""
from __future__ import annotations

import json
import re
import time
from collections import deque
from dataclasses import asdict
from typing import Deque, Dict, List, Optional

from .protocol import (ACTION_TARGET, ACTIONS, REASONS, TOKEN_ID, ActionCandidate, DecodeRequest, Grammar)

PLAN_ACTIONS = [a for a in ACTIONS if a != "END_TASK"]

SCHEMA = {
    "type": "object",
    "properties": {
        "plan": {"type": "array", "items": {"type": "string", "enum": PLAN_ACTIONS}, "maxItems": 12},
        "end_reason": {"type": "string", "enum": list(REASONS)},
    },
    "required": ["plan", "end_reason"],
}

SYSTEM = """You control one robot arm (ARM0) at a fixed workstation. An AMR brings one workpiece.
The task: pick the workpiece from the AMR and place it at the place position.

You are given the current facts as JSON. Reply with the remaining plan from the CURRENT state:
"plan" is the ordered list of actions still to execute, "end_reason" is how the task ends.

Actions and what each requires:
- MOVE_TO_PICK: AMR present, workpiece on the AMR, gripper open. Moves the arm to the pick position.
- CLOSE_GRIPPER: arm at pick, AMR present, workpiece on the AMR, gripper open. Grips the workpiece.
- LIFT: workpiece in the gripper, arm at pick. Arm becomes lifted.
- MOVE_TO_PLACE: workpiece in the gripper, arm lifted, place position free.
- OPEN_GRIPPER: gripper closed. Releases the workpiece if it is held (only allowed at place),
  or just reopens an empty closed gripper.
- WAIT: does nothing.

Facts: "workpiece" is one of amr, gripper, place, missing. "arm" is one of home, pick, lifted, place.

End reasons:
- DONE: after the plan, the workpiece is at place and the gripper is open.
- WORKPIECE_MISSING: workpiece is missing. Plan must be empty.
- AMR_ABSENT: workpiece is on the AMR but the AMR is not present. Plan must be empty.
- PLACE_OCCUPIED: the place position is not free and the workpiece is not already there. Plan must be empty.
- GRIP_RETRY_EXHAUSTED: grip_failures is greater than 2. Plan must be empty.

Skip actions whose effect already holds. If the gripper is closed but empty, open it first.
Never include an action whose requirements are not met at that point of the plan."""

_ACTION_RE = re.compile(r'"(' + "|".join(PLAN_ACTIONS) + r')"')
_REASON_RE = re.compile(r'"end_reason"\s*:\s*"(' + "|".join(REASONS) + r')"')


def build_messages(request: DecodeRequest) -> List[Dict[str, str]]:
    facts = asdict(request.snapshot)
    facts.pop("version")
    user = "Current facts: " + json.dumps(facts)
    if request.revocation_reason:
        user += f"\nThe previous plan was revoked: {request.revocation_reason}. Plan again from these facts."
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


class LLMDecoder:
    def __init__(self, client, model: str, queue_capacity: int = 4, think: Optional[bool] = None,
                 options: Optional[Dict[str, object]] = None) -> None:
        self.client, self.model, self.queue_capacity = client, model, queue_capacity
        self.think, self.options = think, options
        self.host_submissions = 0
        self.trace: List[Dict[str, object]] = []
        self.plans: List[Dict[str, object]] = []         # one record per submission: text, stats, timings
        self.status = "idle"
        self.queue: Deque[ActionCandidate] = deque()
        self.backpressure_pauses = 0
        self._stream = None

    # ------------------------------------------------------------- host side
    def submit(self, request: DecodeRequest) -> None:
        self._close()
        self.request = request
        self.queue = deque()
        self.grammar = Grammar()
        self._text, self._emitted, self._action_index = "", 0, 0
        self._t0 = time.perf_counter()
        self._record = {"task_id": request.task_id, "plan_epoch": request.plan_epoch, "model": self.model,
                        "text": "", "first_action_s": None, "total_s": None, "stats": {}, "error": ""}
        self.plans.append(self._record)
        self.host_submissions += 1
        self.trace.append({"event": "submit", "task_id": request.task_id, "plan_epoch": request.plan_epoch})
        try:
            self._stream = self.client.chat_stream(self.model, build_messages(request), SCHEMA,
                                                   self.options, self.think)
            self.status = "running"
        except Exception as e:
            self._fail(f"{type(e).__name__}: {e}")

    def cancel(self) -> None:
        if self.status in ("running", "paused_backpressure"):
            self.status = "cancelled"
        self.queue.clear()
        self._close()
        self.trace.append({"event": "cancel"})

    def pop_action(self) -> Optional[ActionCandidate]:
        if not self.queue:
            return None
        action = self.queue.popleft()
        if self.status == "paused_backpressure":
            self.status = "running"
        return action

    @property
    def finished(self) -> bool:
        return self.status in ("done", "error", "cancelled", "idle")

    @property
    def new_tokens(self) -> int:
        return self._stream.chunks if self._stream else 0

    # ----------------------------------------------------------- device side
    def run(self) -> str:
        """Read the model stream until an action is available, the queue is full or the stream ends."""
        while self.status == "running":
            if len(self.queue) >= self.queue_capacity:
                self.status = "paused_backpressure"       # stop reading; the server is not asked again
                self.backpressure_pauses += 1
                break
            if self.queue:
                break                                      # hand over what is ready; keep the stream open
            try:
                piece = next(self._stream)
            except StopIteration:
                self._finish()
                break
            except Exception as e:
                self._fail(f"{type(e).__name__}: {e}")
                break
            self._text += piece
            self._publish_complete_actions()
        return self.status

    def _publish_complete_actions(self) -> None:
        head = self._text.split('"end_reason"')[0]
        found = _ACTION_RE.findall(head)
        for name in found[self._emitted:]:
            self._emitted += 1
            try:
                for tok in ("ACT_" + name, "DEV_ARM0", "TGT_" + ACTION_TARGET[name], "SEP"):
                    self.grammar.advance(TOKEN_ID[tok])
            except ValueError as e:
                self._fail(f"grammar violation: {e}")
                return
            if self._record["first_action_s"] is None:
                self._record["first_action_s"] = time.perf_counter() - self._t0
            self.queue.append(self._candidate(name, target=ACTION_TARGET[name]))
            self.trace.append({"event": "action", "action": name})

    def _finish(self) -> None:
        self._record.update(text=self._text, total_s=time.perf_counter() - self._t0,
                            stats=dict(self._stream.stats))
        self._publish_complete_actions()
        if self.status != "running":
            return
        m = _REASON_RE.search(self._text)
        if not m:
            self._fail("reply ended without an end_reason")
            return
        if self._record["first_action_s"] is None:
            self._record["first_action_s"] = time.perf_counter() - self._t0
        for tok in ("ACT_END_TASK", "RSN_" + m.group(1), "SEP", "EOS"):
            self.grammar.advance(TOKEN_ID[tok])
        self.queue.append(self._candidate("END_TASK", reason=m.group(1)))
        self.status = "done"

    def _candidate(self, action: str, target: str = "NONE", reason: str = "") -> ActionCandidate:
        r = self.request
        action_id = f"{r.task_id}-e{r.plan_epoch}-a{self._action_index}"
        self._action_index += 1
        return ActionCandidate(action_id, r.task_id, r.plan_epoch, action, target=target, reason=reason)

    def _fail(self, message: str) -> None:
        self.status = "error"
        self._record["error"] = message
        self._record["text"] = getattr(self, "_text", "")
        self.trace.append({"event": "error", "message": message})
        self._close()

    def _close(self) -> None:
        if self._stream is not None:
            self._stream.close()
