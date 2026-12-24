"""Simulated fixed workstation and its action execution controller.

The simulation owns the physical facts. Text or plans produced by the decoder
never change them; only an executed action does, and the controller reports
what actually happened.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Callable, Dict, List, Optional

from .protocol import ACTIONS, ActionCandidate, ExecutionFeedback, Snapshot, preconditions_ok


class WorkstationSim:
    """One AMR, one arm, one workpiece type, one pick and one place position."""

    def __init__(self) -> None:
        self.facts = Snapshot(version=0, amr_present=True, workpiece="amr", gripper_closed=False,
                              arm="home", place_free=True)
        self.grip_failures_to_inject = 0
        self.executed: List[str] = []           # action names that physically happened, in order

    def snapshot(self, grip_failures: int = 0) -> Snapshot:
        return replace(self.facts, grip_failures=grip_failures)

    def set(self, **changes) -> None:
        """An external change to the scene (AMR leaves, workpiece removed...). Bumps the fact version."""
        self.facts = replace(self.facts, version=self.facts.version + 1, **changes)

    def apply(self, action: str) -> Dict[str, object]:
        """Physically perform an action. Returns {'ok': bool, 'code': str}."""
        f = self.facts
        code = ""
        ok = True
        if action == "MOVE_TO_PICK":
            self.set(arm="pick")
        elif action == "CLOSE_GRIPPER":
            if self.grip_failures_to_inject > 0:
                self.grip_failures_to_inject -= 1
                self.set(gripper_closed=True)            # closed on nothing
                ok, code = False, "GRIP_EMPTY"
            else:
                self.set(gripper_closed=True, workpiece="gripper")
        elif action == "LIFT":
            self.set(arm="lifted")
        elif action == "MOVE_TO_PLACE":
            self.set(arm="place")
        elif action == "OPEN_GRIPPER":
            if f.workpiece == "gripper":
                self.set(gripper_closed=False, workpiece="place", place_free=False)
            else:
                self.set(gripper_closed=False)
        self.executed.append(action)
        return {"ok": ok, "code": code}


class ActionController:
    """Validates and executes one action at a time and answers status queries by action id."""

    def __init__(self, sim: WorkstationSim) -> None:
        self.sim = sim
        self.current_epoch: Dict[str, int] = {}
        self.results: Dict[str, ExecutionFeedback] = {}     # deduplication by action id
        self.dispatch_log: List[Dict[str, object]] = []
        self.stale_intercepted = 0
        self.stale_executed = 0                              # must stay 0
        self.timeout_on: Optional[str] = None                # report 'timeout' for this action (it still executes)
        self.restart_on: Optional[str] = None                # restart instead of executing this action
        self.drop_on: Optional[str] = None                   # command lost: 'timeout' and nothing executes
        self.before_execute: Optional[Callable[[ActionCandidate], None]] = None

    def set_epoch(self, task_id: str, plan_epoch: int) -> None:
        """Plan revocation reaches the controller as a new current epoch."""
        self.current_epoch[task_id] = plan_epoch

    def restart(self) -> None:
        """Receiver restart: volatile dispatch state is lost, physical facts are not."""
        self.results.clear()
        self.current_epoch.clear()

    def query(self, action_id: str) -> Optional[ExecutionFeedback]:
        return self.results.get(action_id)

    def execute(self, a: ActionCandidate) -> ExecutionFeedback:
        if a.action_id in self.results:                      # duplicate dispatch: do not execute twice
            self.dispatch_log.append({"action_id": a.action_id, "result": "duplicate"})
            return self.results[a.action_id]
        if self.restart_on == a.action:
            self.restart_on = None
            self.restart()
            self.dispatch_log.append({"action_id": a.action_id, "result": "restarted"})
            return ExecutionFeedback(a.action_id, a.task_id, a.plan_epoch, "restarted", "CONTROLLER_RESTART")
        if self.current_epoch.get(a.task_id) != a.plan_epoch:
            self.stale_intercepted += 1
            self.dispatch_log.append({"action_id": a.action_id, "result": "rejected", "code": "STALE_EPOCH"})
            return ExecutionFeedback(a.action_id, a.task_id, a.plan_epoch, "rejected", "STALE_EPOCH")
        if a.action not in ACTIONS or a.action == "END_TASK":
            return ExecutionFeedback(a.action_id, a.task_id, a.plan_epoch, "rejected", "UNKNOWN_ACTION")
        if self.drop_on == a.action:
            self.drop_on = None
            self.dispatch_log.append({"action_id": a.action_id, "result": "lost"})
            return ExecutionFeedback(a.action_id, a.task_id, a.plan_epoch, "timeout", "NO_REPLY")
        if self.before_execute:
            self.before_execute(a)
        ok, code = preconditions_ok(a.action, self.sim.facts)
        if not ok:
            fb = ExecutionFeedback(a.action_id, a.task_id, a.plan_epoch, "rejected", code)
            self.results[a.action_id] = fb
            self.dispatch_log.append({"action_id": a.action_id, "result": "rejected", "code": code})
            return fb
        if self.current_epoch.get(a.task_id) != a.plan_epoch:
            self.stale_executed += 1                         # unreachable by construction; counted as evidence
        outcome = self.sim.apply(a.action)
        status = "completed" if outcome["ok"] else "failed"
        f = self.sim.facts
        fb = ExecutionFeedback(a.action_id, a.task_id, a.plan_epoch, status, outcome["code"],
                               {"workpiece": f.workpiece, "gripper_closed": f.gripper_closed, "arm": f.arm})
        self.results[a.action_id] = fb
        self.dispatch_log.append({"action_id": a.action_id, "result": status, "code": outcome["code"]})
        if self.timeout_on == a.action:
            self.timeout_on = None
            return ExecutionFeedback(a.action_id, a.task_id, a.plan_epoch, "timeout", "NO_REPLY")
        return fb
