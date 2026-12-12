"""Run the Phase 1 normal and exception cases repeatedly and print an acceptance report.

    python -m decode_loop.run_cases --cycles 200

Latencies are wall-clock times of this software reference on the host that runs
it. They say nothing about a target device or a physical workstation.
"""
from __future__ import annotations

import argparse
import json
import statistics
from typing import Callable, Dict, List

from . import coordinator
from .coordinator import TaskResult

DECODER_FACTORY = None      # set to a callable returning a decoder to run the cases on another decoder


def build():
    return coordinator.build(decoder=DECODER_FACTORY() if DECODER_FACTORY else None)


def case_normal(i):
    sim, ctl, dec, co = build()
    return co.run_task(f"normal-{i}"), ctl, co


def case_grip_failure(i):
    sim, ctl, dec, co = build()
    sim.grip_failures_to_inject = 1
    return co.run_task(f"grip-{i}"), ctl, co


def case_workpiece_missing(i):
    sim, ctl, dec, co = build()
    sim.set(workpiece="missing")
    return co.run_task(f"missing-{i}"), ctl, co


def case_amr_leaves(i):
    sim, ctl, dec, co = build()
    state = {"left": False}

    def before_gate(action):
        if action.action == "CLOSE_GRIPPER" and not state["left"]:
            state["left"] = True
            sim.set(amr_present=False)

    def wait_for_amr():
        sim.set(amr_present=True)
        return True

    co.before_gate, co.wait_for_amr = before_gate, wait_for_amr
    return co.run_task(f"amr-{i}"), ctl, co


def case_timeout_executed(i):
    sim, ctl, dec, co = build()
    ctl.timeout_on = "LIFT"
    return co.run_task(f"timeout-{i}"), ctl, co


def case_command_lost(i):
    sim, ctl, dec, co = build()
    ctl.drop_on = "MOVE_TO_PLACE"
    return co.run_task(f"lost-{i}"), ctl, co


def case_controller_restart(i):
    sim, ctl, dec, co = build()
    ctl.restart_on = "LIFT"
    return co.run_task(f"restart-{i}"), ctl, co


CASES: Dict[str, Callable] = {
    "normal": case_normal,
    "grip_failure": case_grip_failure,
    "workpiece_missing": case_workpiece_missing,
    "amr_leaves_and_returns": case_amr_leaves,
    "timeout_action_executed": case_timeout_executed,
    "command_lost": case_command_lost,
    "controller_restart": case_controller_restart,
}
EXPECTED = {name: "completed" for name in CASES}
EXPECTED["workpiece_missing"] = "ended"


def p99(values: List[float]) -> float:
    values = sorted(values)
    return values[min(len(values) - 1, int(round(0.99 * (len(values) - 1))))]


def run(cycles: int) -> Dict[str, object]:
    report: Dict[str, object] = {"cycles_per_case": cycles, "cases": {}}
    first, replans, stale_exec, stale_block = [], [], 0, 0
    for name, fn in CASES.items():
        ok = 0
        epochs = set()
        for i in range(cycles):
            res, ctl, co = fn(i)
            ok += res.outcome == EXPECTED[name]
            epochs.add(res.plan_epochs)
            if res.first_action_latency_s is not None:
                first.append(res.first_action_latency_s)
            replans += res.replan_latencies_s
            stale_exec += ctl.stale_executed
            stale_block += ctl.stale_intercepted
        report["cases"][name] = {"expected": EXPECTED[name], "matched": ok, "runs": cycles,
                                 "plan_epochs_seen": sorted(epochs)}
    report["first_action_latency_ms"] = {"p50": statistics.median(first) * 1e3, "p99": p99(first) * 1e3,
                                         "samples": len(first)}
    if replans:
        report["replan_latency_ms"] = {"p50": statistics.median(replans) * 1e3, "p99": p99(replans) * 1e3,
                                       "samples": len(replans)}
    report["stale_actions_executed"] = stale_exec
    report["stale_actions_intercepted"] = stale_block
    report["note"] = "software reference on this host; reference policy, simulated workstation"
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cycles", type=int, default=200)
    print(json.dumps(run(ap.parse_args().cycles), indent=2))
