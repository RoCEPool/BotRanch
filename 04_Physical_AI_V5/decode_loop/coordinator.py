"""Task coordinator: event -> snapshot -> one decoder submission -> gated dispatch -> feedback -> replan."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from .decoder import OnDeviceDecoder
from .protocol import ActionCandidate, DecodeRequest, ExecutionFeedback, PlanRevocation, preconditions_ok
from .workstation import ActionController, WorkstationSim


@dataclass
class TaskResult:
    task_id: str
    outcome: str                          # 'completed' | 'ended' | 'cancelled' | 'replan_limit'
    reason: str = ""
    plan_epochs: int = 0
    first_action_latency_s: Optional[float] = None
    replan_latencies_s: List[float] = field(default_factory=list)
    revocations: List[PlanRevocation] = field(default_factory=list)
    log: List[Dict[str, object]] = field(default_factory=list)


class TaskCoordinator:
    def __init__(self, sim: WorkstationSim, controller: ActionController, decoder: OnDeviceDecoder,
                 max_replans: int = 8) -> None:
        self.sim, self.controller, self.decoder = sim, controller, decoder
        self.max_replans = max_replans
        self.cancel_requested = False
        # Test hooks: called before the gate looks at an action / when the plan asks to wait for the AMR.
        self.before_gate: Optional[Callable[[ActionCandidate], None]] = None
        self.wait_for_amr: Callable[[], bool] = lambda: False
        self._seen_feedback: set = set()
        self.duplicate_feedback_ignored = 0
        self.not_dispatched: List[Dict[str, object]] = []

    def cancel(self) -> None:
        self.cancel_requested = True

    # ------------------------------------------------------------------ feedback
    def accept_feedback(self, fb: ExecutionFeedback, current_epoch: int) -> str:
        """Returns 'advance', 'duplicate' or 'stale'. A duplicate never advances the state twice."""
        if fb.action_id in self._seen_feedback:
            self.duplicate_feedback_ignored += 1
            return "duplicate"
        self._seen_feedback.add(fb.action_id)
        if fb.plan_epoch != current_epoch:
            return "stale"          # still informs fact verification, never continues dispatch
        return "advance"

    # ------------------------------------------------------------------ main loop
    def run_task(self, task_id: str) -> TaskResult:
        res = TaskResult(task_id, "replan_limit")
        log = res.log
        epoch = 0
        grip_failures = 0
        t_trigger = time.perf_counter()
        t_replan_from: Optional[float] = None
        log.append({"event": "trigger", "task_id": task_id})

        def revoke(reason: str) -> None:
            nonlocal t_replan_from
            self.decoder.cancel()
            rev = PlanRevocation(task_id, epoch, reason, self.sim.facts.version)
            res.revocations.append(rev)
            log.append({"event": "revoke", "task_id": task_id, "plan_epoch": epoch, "reason": reason})
            t_replan_from = time.perf_counter()

        while epoch <= self.max_replans:
            if self.cancel_requested:
                res.outcome, res.reason = "cancelled", "CANCELLED"
                break
            epoch += 1
            snapshot = self.sim.snapshot(grip_failures)
            self.controller.set_epoch(task_id, epoch)
            previous = res.revocations[-1].reason if res.revocations else ""
            self.decoder.submit(DecodeRequest(task_id, epoch, snapshot, revocation_reason=previous))
            log.append({"event": "submit", "task_id": task_id, "plan_epoch": epoch,
                        "snapshot_version": snapshot.version})
            first_of_plan = True
            replan = False
            while not replan:
                if self.cancel_requested:
                    self.decoder.cancel()
                    res.outcome, res.reason = "cancelled", "CANCELLED"
                    log.append({"event": "cancelled", "task_id": task_id, "plan_epoch": epoch,
                                "pending_dropped": True})
                    res.plan_epochs = epoch
                    return res
                self.decoder.run()                       # device keeps decoding until it stops on its own
                action = self.decoder.pop_action()
                if action is None:
                    revoke("PLAN_EXHAUSTED")
                    replan = True
                    break
                if action.action == "END_TASK":
                    done = self._handle_end(action, res, log, epoch)
                    if done is True:
                        res.plan_epochs = epoch
                        return res
                    revoke(done)
                    replan = True
                    break
                # ---- execution gate: recheck the facts this action depends on, right before dispatch
                if self.before_gate:
                    self.before_gate(action)
                ok, code = preconditions_ok(action.action, self.sim.facts)
                if not ok:
                    self.not_dispatched.append({"action_id": action.action_id, "code": code})
                    log.append({"event": "gate_block", "task_id": task_id, "plan_epoch": epoch,
                                "action_id": action.action_id, "code": code})
                    revoke("PRECONDITION_" + code)
                    replan = True
                    break
                now = time.perf_counter()
                if first_of_plan:
                    if res.first_action_latency_s is None:
                        res.first_action_latency_s = now - t_trigger
                    elif t_replan_from is not None:
                        res.replan_latencies_s.append(now - t_replan_from)
                    first_of_plan = False
                log.append({"event": "dispatch", "task_id": task_id, "plan_epoch": epoch,
                            "action_id": action.action_id, "action": action.action})
                fb = self.controller.execute(action)
                if fb.status == "timeout":
                    # Result unknown: check what actually happened before deciding anything.
                    actual = self.controller.query(action.action_id)
                    log.append({"event": "timeout_verify", "action_id": action.action_id,
                                "actual": actual.status if actual else "not_executed"})
                    if actual is None:
                        revoke("TIMEOUT_NOT_EXECUTED")
                        replan = True
                        break
                    fb = actual
                if fb.status == "restarted":
                    log.append({"event": "controller_restart", "action_id": action.action_id})
                    revoke("CONTROLLER_RESTART")
                    replan = True
                    break
                verdict = self.accept_feedback(fb, epoch)
                log.append({"event": "feedback", "task_id": task_id, "plan_epoch": epoch,
                            "action_id": fb.action_id, "status": fb.status, "code": fb.code, "verdict": verdict})
                if fb.status == "completed" and verdict == "advance":
                    continue
                if fb.code == "GRIP_EMPTY":
                    grip_failures += 1
                revoke("EXECUTION_" + (fb.code or fb.status).upper())
                replan = True
        res.plan_epochs = epoch
        if res.outcome == "replan_limit":
            res.reason = "REPLAN_LIMIT"
        return res

    def _handle_end(self, action: ActionCandidate, res: TaskResult, log, epoch: int):
        """True when the task is closed; otherwise the revocation reason for a replan."""
        f = self.sim.facts
        if action.reason == "DONE":
            # Close only on controller-confirmed facts, never on the model saying so.
            if f.workpiece == "place" and not f.gripper_closed:
                res.outcome, res.reason = "completed", "DONE"
                log.append({"event": "task_closed", "task_id": action.task_id, "plan_epoch": epoch})
                return True
            return "DONE_NOT_CONFIRMED"
        if action.reason == "AMR_ABSENT":
            log.append({"event": "wait_amr", "task_id": action.task_id, "plan_epoch": epoch})
            if self.wait_for_amr():
                return "AMR_ARRIVED"
        res.outcome, res.reason = "ended", action.reason
        log.append({"event": "task_ended", "task_id": action.task_id, "plan_epoch": epoch,
                    "reason": action.reason})
        return True


def build(queue_capacity: int = 4, model=None, decoder=None):
    """A fresh workstation, controller, decoder and coordinator wired together.

    Pass ``decoder`` to use another decoder with the same interface, such as ``LLMDecoder``.
    """
    sim = WorkstationSim()
    controller = ActionController(sim)
    decoder = decoder or OnDeviceDecoder(model=model, queue_capacity=queue_capacity)
    return sim, controller, decoder, TaskCoordinator(sim, controller, decoder)
