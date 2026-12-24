"""Phase 1 continuous decoding closed loop: low-level decoding tests and workstation cases."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from decode_loop import run_cases
from decode_loop.coordinator import build
from decode_loop.decoder import FreeRunningModel, OnDeviceDecoder
from decode_loop.protocol import (EOS, TOKEN_ID, VOCAB, ActionCandidate, DecodeRequest, ExecutionFeedback,
                                  Grammar, Snapshot)

READY = Snapshot(version=0, amr_present=True, workpiece="amr", gripper_closed=False, arm="home", place_free=True)
NORMAL = ["MOVE_TO_PICK", "CLOSE_GRIPPER", "LIFT", "MOVE_TO_PLACE", "OPEN_GRIPPER"]


def dispatched(res):
    return [e["action"] for e in res.log if e["event"] == "dispatch"]


# ------------------------------------------------------------ low-level decoding
def test_grammar_rejects_invalid_token():
    g = Grammar()
    g.advance(TOKEN_ID["ACT_LIFT"])
    assert g.allowed() == [TOKEN_ID["DEV_ARM0"]]
    try:
        g.advance(EOS)
    except ValueError:
        return
    assert False


def test_128_tokens_continuous_after_one_submission():
    dec = OnDeviceDecoder(model=FreeRunningModel(), queue_capacity=1000)
    dec.submit(DecodeRequest("t128", 1, READY, max_new_tokens=128))
    assert dec.run() == "budget"
    assert dec.new_tokens == 128 and dec.kv_committed == 128
    assert EOS not in dec.tokens
    assert dec.host_submissions == 1                       # no per-token or per-layer host start
    assert [e["event"] for e in dec.trace].count("submit") == 1
    assert [e["position"] for e in dec.trace if e["event"] == "token"] == list(range(1, 129))
    assert len(dec.queue) == 32                            # 32 complete WAIT actions


def test_early_eos():
    dec = OnDeviceDecoder()
    dec.submit(DecodeRequest("eos", 1, Snapshot(0, True, "missing", False, "home", True), max_new_tokens=128))
    assert dec.run() == "done"
    assert dec.new_tokens == 4 and dec.tokens[-1] == EOS
    a = dec.pop_action()
    assert a.action == "END_TASK" and a.reason == "WORKPIECE_MISSING"


def test_backpressure_pauses_at_commit_boundary_and_keeps_order():
    dec = OnDeviceDecoder(queue_capacity=1)
    dec.submit(DecodeRequest("bp", 1, READY))
    got = []
    for _ in range(200):
        status = dec.run()
        if status == "paused_backpressure":
            assert len(dec.queue) == 1 and dec.kv_committed == dec.new_tokens
        a = dec.pop_action()
        if a:
            got.append(a.action)
        if dec.finished and not dec.queue:
            break
    assert got == NORMAL + ["END_TASK"]
    assert dec.backpressure_pauses >= 1 and dec.host_submissions == 1


def test_cancel_stops_publishing():
    dec = OnDeviceDecoder(queue_capacity=2)
    dec.submit(DecodeRequest("c", 1, READY))
    dec.run()
    dec.cancel()
    assert dec.status == "cancelled" and dec.pop_action() is None
    n = dec.new_tokens
    dec.run()
    assert dec.new_tokens == n


def test_decoding_is_deterministic():
    runs = []
    for _ in range(2):
        dec = OnDeviceDecoder(queue_capacity=100)
        dec.submit(DecodeRequest("d", 1, READY))
        dec.run()
        runs.append(list(dec.tokens))
    assert runs[0] == runs[1]


# ------------------------------------------------------------ workstation cases
def test_normal_pick_and_place():
    sim, ctl, dec, co = build()
    res = co.run_task("n1")
    assert res.outcome == "completed" and res.plan_epochs == 1
    assert dispatched(res) == NORMAL and sim.executed == NORMAL
    assert sim.facts.workpiece == "place" and not sim.facts.gripper_closed
    assert dec.host_submissions == 1 and res.first_action_latency_s is not None
    assert ctl.stale_executed == 0


def test_grip_failure_invalidates_plan_and_retries():
    sim, ctl, dec, co = build()
    sim.grip_failures_to_inject = 1
    res = co.run_task("g1")
    assert res.outcome == "completed" and res.plan_epochs == 2
    assert res.revocations[0].reason == "EXECUTION_GRIP_EMPTY" and res.revocations[0].invalidated_epoch == 1
    # Lift, transfer and placement of the first plan never reached the controller.
    first_plan = [e["action"] for e in res.log if e["event"] == "dispatch" and e["plan_epoch"] == 1]
    assert first_plan == ["MOVE_TO_PICK", "CLOSE_GRIPPER"]
    assert sim.executed == ["MOVE_TO_PICK", "CLOSE_GRIPPER", "OPEN_GRIPPER", "CLOSE_GRIPPER", "LIFT",
                            "MOVE_TO_PLACE", "OPEN_GRIPPER"]
    assert len(res.replan_latencies_s) == 1 and ctl.stale_executed == 0


def test_grip_retries_are_bounded():
    sim, ctl, dec, co = build()
    sim.grip_failures_to_inject = 99
    res = co.run_task("g2")
    assert res.outcome == "ended" and res.reason == "GRIP_RETRY_EXHAUSTED"
    assert "LIFT" not in sim.executed


def test_workpiece_missing_never_reaches_controller():
    sim, ctl, dec, co = build()
    sim.set(workpiece="missing")
    res = co.run_task("m1")
    assert res.outcome == "ended" and res.reason == "WORKPIECE_MISSING"
    assert sim.executed == [] and ctl.dispatch_log == []


def test_amr_leaves_then_returns():
    res, ctl, co = run_cases.case_amr_leaves(0)
    assert res.outcome == "completed"
    assert co.not_dispatched and co.not_dispatched[0]["code"] == "AMR_ABSENT"
    assert any(e["event"] == "wait_amr" for e in res.log)
    assert [r.reason for r in res.revocations][:2] == ["PRECONDITION_AMR_ABSENT", "AMR_ARRIVED"]
    assert co.sim.executed.count("CLOSE_GRIPPER") == 1


def test_amr_absent_and_not_returning_ends_task():
    sim, ctl, dec, co = build()
    sim.set(amr_present=False)
    res = co.run_task("a2")
    assert res.outcome == "ended" and res.reason == "AMR_ABSENT" and sim.executed == []


def test_duplicate_feedback_does_not_advance_twice():
    sim, ctl, dec, co = build()
    fb = ExecutionFeedback("x-e1-a0", "x", 1, "completed")
    assert co.accept_feedback(fb, 1) == "advance"
    assert co.accept_feedback(fb, 1) == "duplicate"
    assert co.duplicate_feedback_ignored == 1


def test_duplicate_dispatch_is_not_executed_twice():
    sim, ctl, dec, co = build()
    ctl.set_epoch("x", 1)
    a = ActionCandidate("x-e1-a0", "x", 1, "MOVE_TO_PICK", target="PICK")
    assert ctl.execute(a).status == "completed"
    assert ctl.execute(a).status == "completed"
    assert sim.executed == ["MOVE_TO_PICK"]
    assert ctl.dispatch_log[-1]["result"] == "duplicate"


def test_late_feedback_from_revoked_plan_is_stale():
    sim, ctl, dec, co = build()
    assert co.accept_feedback(ExecutionFeedback("x-e1-a3", "x", 1, "completed"), 2) == "stale"


def test_stale_action_is_intercepted_by_controller():
    sim, ctl, dec, co = build()
    ctl.set_epoch("x", 2)                                   # epoch 1 was revoked
    fb = ctl.execute(ActionCandidate("x-e1-a1", "x", 1, "MOVE_TO_PICK", target="PICK"))
    assert fb.status == "rejected" and fb.code == "STALE_EPOCH"
    assert sim.executed == [] and ctl.stale_intercepted == 1 and ctl.stale_executed == 0


def test_timeout_checks_actual_state_before_continuing():
    res, ctl, co = run_cases.case_timeout_executed(0)
    assert res.outcome == "completed" and res.plan_epochs == 1
    assert co.sim.executed.count("LIFT") == 1               # verified, not blindly retried
    assert any(e["event"] == "timeout_verify" and e["actual"] == "completed" for e in res.log)


def test_lost_command_replans_from_actual_state():
    res, ctl, co = run_cases.case_command_lost(0)
    assert res.outcome == "completed" and res.plan_epochs == 2
    assert res.revocations[0].reason == "TIMEOUT_NOT_EXECUTED"
    assert co.sim.executed.count("MOVE_TO_PLACE") == 1


def test_controller_restart_resynchronises():
    res, ctl, co = run_cases.case_controller_restart(0)
    assert res.outcome == "completed" and res.plan_epochs == 2
    assert res.revocations[0].reason == "CONTROLLER_RESTART"
    assert co.sim.executed == NORMAL


def test_cancel_stops_dispatch():
    sim, ctl, dec, co = build()

    def before_gate(action):
        if action.action == "LIFT":
            co.cancel()

    co.before_gate = before_gate
    res = co.run_task("c1")
    # The action already at the gate is the last one out; nothing after it is dispatched.
    assert res.outcome == "cancelled"
    assert sim.executed == ["MOVE_TO_PICK", "CLOSE_GRIPPER", "LIFT"]
    assert dec.status == "cancelled" and len(set(e["action_id"] for e in res.log if e["event"] == "dispatch")) == 3


def test_log_correlates_by_task_epoch_action():
    res, ctl, co = run_cases.case_grip_failure(0)
    for e in res.log:
        if e["event"] in ("dispatch", "feedback"):
            assert e["task_id"] == "grip-0" and e["plan_epoch"] in (1, 2)
            assert e["action_id"].startswith(f"grip-0-e{e['plan_epoch']}-a")


def test_cases_are_repeatable_and_no_stale_action_executes():
    report = run_cases.run(cycles=25)
    for name, c in report["cases"].items():
        assert c["matched"] == c["runs"], name
        assert len(c["plan_epochs_seen"]) == 1, name
    assert report["stale_actions_executed"] == 0
