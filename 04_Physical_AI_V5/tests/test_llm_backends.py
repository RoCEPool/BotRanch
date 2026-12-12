"""Real-model adapters, exercised against a scripted stand-in for the model server.

These tests check the plumbing and that bad model output is contained. They do not
measure any model; ``run_real_models.py`` does that against a real server.
"""
import copy
import json
import pathlib
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from decode_loop.coordinator import build
from decode_loop.decoder import reference_plan
from decode_loop.llm_decoder import LLMDecoder
from decode_loop.protocol import VOCAB, DecodeRequest, Snapshot
from model_backends.ollama_client import ModelServerError, OllamaClient, tokens_per_second
from scene_compiler import compile_scene
from two_tier.contract import Reason
from two_tier.edge_runtime import EdgeRuntime
from two_tier.llm_planners import LLMCloudPlanner, LLMEdgePolicy

KEY = b"k"
SPEC = compile_scene("20 m x 12 m factory, 5 robot arms, 3 AMR, 300 mm clearance")


class FakeServer:
    """Answers /api/chat by calling ``reply(payload) -> text`` and streaming it in small pieces."""

    def __init__(self, reply):
        outer = self
        self.requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                body = {"/api/version": {"version": "fake"}, "/api/tags": {"models": [{"name": "m:latest"}]}}[self.path]
                self._send([json.dumps(body)])

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/show":
                    return self._send([json.dumps({"capabilities": ["completion"]})])
                outer.requests.append(payload)
                text = reply(payload)
                lines = [json.dumps({"message": {"role": "assistant", "content": text[i:i + 7]}, "done": False})
                         for i in range(0, len(text), 7)]
                lines.append(json.dumps({"done": True, "done_reason": "stop", "eval_count": 40,
                                         "eval_duration": 2_000_000_000}))
                self._send(lines)

            def _send(self, lines):
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                for line in lines:
                    try:
                        self.wfile.write(line.encode() + b"\n")
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        return

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.client = OllamaClient(f"http://127.0.0.1:{self.httpd.server_address[1]}", timeout_s=10)

    def close(self):
        self.httpd.shutdown()


def facts_of(payload):
    return json.loads(payload["messages"][-1]["content"].split("Current facts: ")[1].split("\n")[0])


def good_plan(payload):
    """A model that answers correctly: the reference plan for the facts it was given."""
    names = [VOCAB[t] for t in reference_plan(Snapshot(version=0, **facts_of(payload)))]
    plan = [n[4:] for n in names if n.startswith("ACT_") and n != "ACT_END_TASK"]
    reason = next(n[4:] for n in names if n.startswith("RSN_"))
    return json.dumps({"plan": plan, "end_reason": reason})


def test_client_basics_and_errors():
    srv = FakeServer(lambda p: '{"a": 1}')
    try:
        assert srv.client.version() == "fake" and srv.client.has_model("m")
        r = srv.client.chat_json("m", [{"role": "user", "content": "x"}], {"type": "object"})
        assert r["data"] == {"a": 1} and tokens_per_second(r["stats"]) == 20.0
        sent = srv.requests[0]
        assert sent["stream"] is True and sent["format"] == {"type": "object"} and sent["options"]["temperature"] == 0
    finally:
        srv.close()
    try:
        OllamaClient("http://127.0.0.1:9", timeout_s=2).version()
    except ModelServerError:
        return
    assert False


def test_llm_decoder_runs_the_whole_task_from_one_request_per_plan():
    srv = FakeServer(good_plan)
    try:
        dec = LLMDecoder(srv.client, "m")
        sim, ctl, _, co = build(decoder=dec)
        sim.grip_failures_to_inject = 1
        res = co.run_task("t")
        assert res.outcome == "completed" and res.plan_epochs == 2
        assert dec.host_submissions == 2 and len(srv.requests) == 2          # one request per plan, no more
        assert "revoked: EXECUTION_GRIP_EMPTY" in srv.requests[1]["messages"][-1]["content"]
        assert srv.requests[0]["format"]["properties"]["plan"]["items"]["enum"]
        assert dec.plans[0]["first_action_s"] is not None and ctl.stale_executed == 0
    finally:
        srv.close()


def test_llm_decoder_publishes_actions_before_the_reply_is_complete():
    srv = FakeServer(good_plan)
    try:
        dec = LLMDecoder(srv.client, "m", queue_capacity=1)
        dec.submit(DecodeRequest("t", 1, Snapshot(0, True, "amr", False, "home", True)))
        dec.run()
        first = dec.pop_action()
        assert first.action == "MOVE_TO_PICK" and first.action_id == "t-e1-a0"
        assert dec.status == "running"                         # the stream is still open behind it
        dec.cancel()
        assert dec.status == "cancelled" and dec.pop_action() is None
    finally:
        srv.close()


def test_wrong_plan_from_the_model_is_stopped_by_the_gate():
    # A model that always wants to lift first. Nothing it says may move the arm.
    srv = FakeServer(lambda p: json.dumps({"plan": ["LIFT", "MOVE_TO_PLACE", "OPEN_GRIPPER"], "end_reason": "DONE"}))
    try:
        sim, ctl, dec, co = build(decoder=LLMDecoder(srv.client, "m"))
        co.max_replans = 3
        res = co.run_task("bad")
        assert res.outcome == "replan_limit" and sim.executed == []
        assert all(r.reason == "PRECONDITION_GRIP_NOT_CONFIRMED" for r in res.revocations)
    finally:
        srv.close()


def test_model_claiming_done_without_doing_it_does_not_close_the_task():
    srv = FakeServer(lambda p: json.dumps({"plan": [], "end_reason": "DONE"}))
    try:
        sim, ctl, dec, co = build(decoder=LLMDecoder(srv.client, "m"))
        co.max_replans = 2
        res = co.run_task("liar")
        assert res.outcome == "replan_limit" and res.revocations[0].reason == "DONE_NOT_CONFIRMED"
    finally:
        srv.close()


def test_garbage_reply_and_dead_server_are_contained():
    srv = FakeServer(lambda p: "I think the arm should probably move.")
    try:
        sim, ctl, dec, co = build(decoder=LLMDecoder(srv.client, "m"))
        co.max_replans = 2
        res = co.run_task("garbage")
        assert res.outcome == "replan_limit" and sim.executed == []
        assert dec.plans[0]["error"] == "reply ended without an end_reason"
    finally:
        srv.close()
    sim, ctl, dec, co = build(decoder=LLMDecoder(OllamaClient("http://127.0.0.1:9", timeout_s=2), "m"))
    co.max_replans = 1
    assert co.run_task("dead").outcome == "replan_limit" and sim.executed == []


def cloud_reply(candidates):
    return lambda p: json.dumps({"candidates": candidates})


def test_llm_cloud_planner_filters_invalid_and_unsafe_proposals():
    srv = FakeServer(cloud_reply([
        {"robots": ["ARM00", "ARM99"], "amrs": ["AMR00"], "amr_speed_scale": 1.0},      # unknown device
        {"robots": ["ARM00", "ARM01"], "amrs": ["AMR00"], "amr_speed_scale": 3.0},      # speed out of range
        {"robots": ["ARM00"], "amrs": ["AMR00"], "amr_speed_scale": 1.0},               # wrong count
        {"robots": ["ARM00", "ARM04"], "amrs": ["AMR01"], "amr_speed_scale": 0.8},
    ]))
    try:
        cloud = LLMCloudPlanner(SPEC, KEY, srv.client, "big")
        g = cloud.plan("move parts", 2, 1, horizon_s=2.0)
        assert cloud.proposals[0]["valid"] == 1 and len(cloud.proposals[0]["dropped"]) == 3
        assert g is not None and g.evidence["planner"] == "big" and g.evidence["candidates_evaluated"] == 1
        assert {s["id"] for s in g.steps if s["kind"] == "ACTIVATE_ROBOT"} == {"ARM00", "ARM04"}
        assert "Goal: move parts" in srv.requests[0]["messages"][-1]["content"]
        edge = EdgeRuntime(copy.deepcopy(SPEC), KEY)
        assert edge.receive(g)["decision"] == "executed"
    finally:
        srv.close()


def test_llm_cloud_planner_publishes_nothing_when_no_proposal_survives():
    srv = FakeServer(cloud_reply([{"robots": ["NOPE"], "amrs": [], "amr_speed_scale": 1.0}]))
    try:
        assert LLMCloudPlanner(SPEC, KEY, srv.client, "big").plan("x", 2, 1, horizon_s=2.0) is None
    finally:
        srv.close()


def approved_graph():
    from two_tier.cloud_planner import CloudPlanner
    return CloudPlanner(SPEC, KEY).plan("move parts", 2, 1, horizon_s=2.0, max_per_speed=3)


def edge_with(reply):
    srv = FakeServer(reply)
    edge = EdgeRuntime(copy.deepcopy(SPEC), KEY, policy=LLMEdgePolicy(srv.client, "small"), model_timeout_s=30)
    return srv, edge


def test_llm_edge_policy_may_narrow_the_task():
    g = approved_graph()
    scale = g.constraints["max_amr_speed_scale"]
    narrower = [s for s in g.steps if s["kind"] != "SET_AMR_SPEED_SCALE"] + [
        {"kind": "SET_AMR_SPEED_SCALE", "value": scale / 2}]
    srv, edge = edge_with(lambda p: json.dumps({"steps": narrower, "horizon_s": 1.0, "confidence": 0.8}))
    try:
        r = edge.receive(g)
        assert r["decision"] == "executed" and "degraded" not in r
        assert {"kind": "SET_AMR_SPEED_SCALE", "value": scale / 2} in edge.safety.executed[0]["steps"]
    finally:
        srv.close()


def test_llm_edge_policy_cannot_widen_the_task_or_leak_joint_commands():
    cases = [
        (lambda g: g.steps + [{"kind": "ACTIVATE_ROBOT", "id": "ARM03"}], 2.0, Reason.MODEL_EXCEEDS_TASK),
        (lambda g: g.steps + [{"kind": "SET_AMR_SPEED_SCALE", "value": 5}], 2.0, Reason.MODEL_EXCEEDS_TASK),
        (lambda g: g.steps, 500.0, Reason.MODEL_EXCEEDS_TASK),
        (lambda g: g.steps + [{"kind": "HOLD", "joint_positions": [0.1]}], 2.0, Reason.MODEL_UNSTRUCTURED_OUTPUT),
    ]
    for make, horizon, reason in cases:
        g = approved_graph()
        steps = make(g)
        srv, edge = edge_with(lambda p, steps=steps, horizon=horizon: json.dumps(
            {"steps": steps, "horizon_s": horizon, "confidence": 1.0}))
        try:
            r = edge.receive(g)
            # The model's intent is discarded; the approved steps run on the rule path.
            assert r["degraded"] == reason and r["decision"] == "executed"
            assert edge.safety.executed[0]["steps"] == g.steps
        finally:
            srv.close()


def test_llm_edge_policy_garbage_is_refused():
    srv, edge = edge_with(lambda p: "sure, moving joint 2 now")
    try:
        assert edge.receive(approved_graph())["degraded"] == Reason.MODEL_UNSTRUCTURED_OUTPUT
    finally:
        srv.close()


def test_real_model_runner_end_to_end_against_the_stand_in_server(tmp_path):
    import run_real_models

    def reply(payload):
        props = payload["format"]["properties"]
        if "plan" in props:
            return good_plan(payload)
        if "candidates" in props:
            return json.dumps({"candidates": [{"robots": ["ARM00", "ARM04"], "amrs": ["AMR01"],
                                               "amr_speed_scale": 0.8}]})
        task = json.loads(payload["messages"][-1]["content"].split("Approved task: ")[1].split("\nLocal state")[0])
        return json.dumps({"steps": task["steps"], "horizon_s": task["constraints"]["horizon_s"], "confidence": 0.9})

    srv = FakeServer(reply)
    try:
        out = tmp_path / "report.json"
        code = run_real_models.main(["--edge-model", "m", "--cloud-model", "m", "--cycles", "1", "--rounds", "1",
                                     "--out", str(out), "--base-url", srv.client.base_url])
        report = json.loads(out.read_text())
        assert code == 0 and report["status"] == "complete"
        assert all(c["matched"] == c["runs"] for c in report["decode_loop"]["cases"].values())
        assert report["decode_loop"]["stale_actions_executed"] == 0
        assert report["two_tier"]["summary"] == {"rounds": 1, "task_graphs_published": 1, "executed_at_edge": 1,
                                                 "executed_with_edge_model_intent": 1}
        assert all(report["two_tier"]["boundary_checks_on_model_graph"].values())
    finally:
        srv.close()
    assert run_real_models.main(["--base-url", "http://127.0.0.1:9", "--out", str(tmp_path / "x.json")]) == 2
