"""On-device decoder (software reference).

One host submission starts a token loop that runs until EOS, the token budget,
cancellation or an error. Every step applies the action grammar to the logits,
selects greedily, commits, and only then publishes. Complete actions are handed
to a bounded output queue; when the queue is full the loop pauses at a commit
boundary (back-pressure) instead of dropping or overwriting.

``ReferencePolicyModel`` is a table-driven stand-in for the decoder model. Any
object with ``next_logits(prefix, snapshot)`` can replace it.
"""
from __future__ import annotations

import hashlib
from collections import deque
from typing import Deque, Dict, List, Optional, Sequence

from .protocol import (ACTION_TARGET, BOS, EOS, SEP, TOKEN_ID, VOCAB, ActionCandidate,
                       DecodeRequest, Grammar, Snapshot)

MAX_GRIP_RETRIES = 2


def _tok(*names: str) -> List[int]:
    return [TOKEN_ID[n] for n in names]


def _action(name: str) -> List[int]:
    return _tok("ACT_" + name, "DEV_ARM0", "TGT_" + ACTION_TARGET[name], "SEP")


def _end(reason: str) -> List[int]:
    return _tok("ACT_END_TASK", "RSN_" + reason, "SEP", "EOS")


def reference_plan(s: Snapshot) -> List[int]:
    """Token sequence the reference policy wants for a snapshot."""
    if s.workpiece == "place":
        out: List[int] = []
        if s.gripper_closed:
            out += _action("OPEN_GRIPPER")
        return out + _end("DONE")
    if s.workpiece == "missing":
        return _end("WORKPIECE_MISSING")
    if s.workpiece == "gripper":
        if not s.place_free:
            return _end("PLACE_OCCUPIED")
        out = []
        if s.arm == "pick":
            out += _action("LIFT")
        if s.arm != "place":
            out += _action("MOVE_TO_PLACE")
        return out + _action("OPEN_GRIPPER") + _end("DONE")
    # workpiece on the AMR
    if not s.amr_present:
        return _end("AMR_ABSENT")
    if s.grip_failures > MAX_GRIP_RETRIES:
        return _end("GRIP_RETRY_EXHAUSTED")
    if not s.place_free:
        return _end("PLACE_OCCUPIED")
    out = []
    if s.gripper_closed:
        out += _action("OPEN_GRIPPER")
    if s.arm != "pick":
        out += _action("MOVE_TO_PICK")
    out += _action("CLOSE_GRIPPER") + _action("LIFT") + _action("MOVE_TO_PLACE") + _action("OPEN_GRIPPER")
    return out + _end("DONE")


def _noise(prefix: Sequence[int], token: int) -> float:
    """Small deterministic perturbation so that selection is a real argmax over logits."""
    h = hashlib.sha256(bytes(list(prefix[-8:]) + [token])).digest()
    return (h[0] / 255.0 - 0.5) * 0.5


class ReferencePolicyModel:
    """Deterministic logits that prefer the reference plan. Not a trained model."""

    def next_logits(self, prefix: Sequence[int], snapshot: Snapshot) -> List[float]:
        plan = reference_plan(snapshot)
        position = len(prefix) - 1                      # prefix starts with BOS
        want = plan[position] if position < len(plan) else EOS
        return [(8.0 if t == want else -4.0) + _noise(prefix, t) for t in range(len(VOCAB))]


class FreeRunningModel:
    """Never prefers EOS. Used for the continuous 128-token low-level test."""

    _cycle = _action("WAIT")

    def next_logits(self, prefix: Sequence[int], snapshot: Snapshot) -> List[float]:
        want = self._cycle[(len(prefix) - 1) % len(self._cycle)]
        return [(8.0 if t == want else (-50.0 if t == EOS else -4.0)) + _noise(prefix, t) for t in range(len(VOCAB))]


class OnDeviceDecoder:
    def __init__(self, model=None, queue_capacity: int = 4) -> None:
        self.model = model or ReferencePolicyModel()
        self.queue_capacity = queue_capacity
        self.host_submissions = 0
        self.trace: List[Dict[str, object]] = []
        self._reset()

    def _reset(self) -> None:
        self.request: Optional[DecodeRequest] = None
        self.tokens: List[int] = [BOS]
        self.kv_committed = 0            # positions whose KV is readable by the next step
        self.status = "idle"             # idle | running | paused_backpressure | done | budget | cancelled
        self.queue: Deque[ActionCandidate] = deque()
        self.grammar = Grammar()
        self._pending: List[int] = []
        self._action_index = 0
        self.backpressure_pauses = 0

    # ------------------------------------------------------------- host side
    def submit(self, request: DecodeRequest) -> None:
        """The single host start of a plan. Everything after this happens in ``step``."""
        self._reset()
        self.request = request
        self.status = "running"
        self.host_submissions += 1
        self.trace.append({"event": "submit", "task_id": request.task_id, "plan_epoch": request.plan_epoch})

    def cancel(self) -> None:
        """Stop publishing. Uncommitted tokens and queued candidates are discarded."""
        if self.status in ("running", "paused_backpressure"):
            self.status = "cancelled"
        self.queue.clear()
        self._pending.clear()
        if self.request:
            self.trace.append({"event": "cancel", "task_id": self.request.task_id,
                               "plan_epoch": self.request.plan_epoch, "at_position": self.kv_committed})

    def pop_action(self) -> Optional[ActionCandidate]:
        if not self.queue:
            return None
        action = self.queue.popleft()
        if self.status == "paused_backpressure":
            self.status = "running"
        return action

    @property
    def finished(self) -> bool:
        return self.status in ("done", "budget", "cancelled", "idle")

    @property
    def new_tokens(self) -> int:
        return len(self.tokens) - 1

    # ----------------------------------------------------------- device side
    def step(self) -> str:
        """Decode one token. Returns the decoder status after the step."""
        if self.status != "running":
            return self.status
        if len(self.queue) >= self.queue_capacity:
            # Pause at the commit boundary: nothing is half-written.
            self.status = "paused_backpressure"
            self.backpressure_pauses += 1
            self.trace.append({"event": "pause", "reason": "output_queue_full", "at_position": self.kv_committed})
            return self.status
        req = self.request
        logits = self.model.next_logits(self.tokens, req.snapshot)
        allowed = self.grammar.allowed()
        token = max(allowed, key=lambda t: (logits[t], -t))       # constrained greedy, fixed tie-break
        self.grammar.advance(token)
        # Commit: this step's KV becomes readable, then the position advances and the token is published.
        self.tokens.append(token)
        self.kv_committed += 1
        self.trace.append({"event": "token", "position": self.kv_committed, "token": VOCAB[token]})
        self._pending.append(token)
        if token == SEP:
            self._assemble()
        if token == EOS:
            self.status = "done"
        elif self.new_tokens >= req.max_new_tokens:
            self.status = "budget"
        return self.status

    def run(self, max_steps: int = 100000) -> str:
        """Run until the loop stops on its own (EOS, budget, back-pressure or cancellation)."""
        for _ in range(max_steps):
            if self.step() != "running":
                break
        return self.status

    def _assemble(self) -> None:
        names = [VOCAB[t] for t in self._pending]
        self._pending = []
        req = self.request
        action = names[0][4:]
        action_id = f"{req.task_id}-e{req.plan_epoch}-a{self._action_index}"
        self._action_index += 1
        if action == "END_TASK":
            candidate = ActionCandidate(action_id, req.task_id, req.plan_epoch, action, reason=names[1][4:])
        else:
            candidate = ActionCandidate(action_id, req.task_id, req.plan_epoch, action,
                                        device=names[1][4:], target=names[2][4:])
        self.queue.append(candidate)
