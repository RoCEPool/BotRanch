"""Two-tier control plane: the blocking tests of the architecture design, plus the normal flow."""
import copy
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from scene_compiler import compile_scene
from two_tier.cloud_planner import CloudPlanner
from two_tier.contract import Reason, scene_version, sign, verify
from two_tier.edge_runtime import EdgePolicy, EdgeRuntime, SitePolicy

KEY = b"test-shared-key"
SPEC = compile_scene("20 m x 12 m factory, 5 robot arms, 3 AMR, 300 mm clearance")


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def setup(spec=SPEC, **edge_kwargs):
    clock = Clock()
    cloud = CloudPlanner(spec, KEY, clock)
    edge = EdgeRuntime(copy.deepcopy(spec), KEY, clock=clock, **edge_kwargs)
    return clock, cloud, edge


def plan(cloud):
    g = cloud.plan("move parts", robots_wanted=2, amrs_wanted=1, horizon_s=2.0, max_per_speed=3)
    assert g is not None
    return g


def test_normal_flow_plans_simulates_signs_and_executes():
    clock, cloud, edge = setup()
    g = plan(cloud)
    assert verify(g, KEY) and g.evidence["collision_frames"] == 0
    assert g.evidence["minimum_clearance_m"] >= 0.3 and g.evidence["candidates_evaluated"] >= 1
    r = edge.receive(g)
    assert r["decision"] == "executed" and r["reason"] == Reason.OK
    assert edge.safety.executed[0]["gate_passed"] and r["local"]["collision_frames"] == 0
    assert edge.flush_telemetry(cloud) == 1 and cloud.telemetry_received


def test_cloud_filters_candidates_that_violate_clearance():
    tight = compile_scene("20 m x 12 m factory, 5 robot arms, 3 AMR, 3 m clearance")
    assert CloudPlanner(tight, KEY).plan("impossible", 5, 3) is None


def test_cloud_joint_command_is_rejected():
    clock, cloud, edge = setup()
    g = plan(cloud)
    g.steps.append({"kind": "HOLD", "joint_positions": [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]})
    sign(g, KEY)                                            # even correctly signed
    assert edge.receive(g)["reason"] == Reason.JOINT_COMMAND_FORBIDDEN
    g2 = plan(cloud)
    g2.steps.append({"kind": "SERVO_JOINTS", "values": [0.1]})
    sign(g2, KEY)
    assert edge.receive(g2)["reason"] == Reason.UNKNOWN_STEP
    assert edge.safety.executed == []


def test_bad_signature_and_tampering_rejected():
    clock, cloud, edge = setup()
    g = plan(cloud)
    g.constraints["max_amr_speed_scale"] = 0.9              # tampered after signing
    assert edge.receive(g)["reason"] == Reason.BAD_SIGNATURE
    g2 = sign(plan(cloud), b"another-key")
    assert edge.receive(g2)["reason"] == Reason.BAD_SIGNATURE
    assert edge.safety.executed == []


def test_expired_task_rejected():
    clock, cloud, edge = setup()
    g = plan(cloud)
    clock.t += 31
    assert edge.receive(g)["reason"] == Reason.EXPIRED


def test_replayed_task_rejected():
    clock, cloud, edge = setup()
    g = plan(cloud)
    assert edge.receive(g)["decision"] == "executed"
    assert edge.receive(g)["reason"] == Reason.REPLAY
    assert len(edge.safety.executed) == 1


def test_unknown_version_rejected():
    clock, cloud, edge = setup()
    g = plan(cloud)
    g.schema = "botranch.taskgraph.v99"
    sign(g, KEY)
    assert edge.receive(g)["reason"] == Reason.UNKNOWN_VERSION


def test_permission_cannot_be_widened():
    clock, cloud, edge = setup(site=SitePolicy(max_amr_speed_scale=0.5))
    g = plan(cloud)                                         # cloud picked a faster scale than the site allows
    assert g.constraints["max_amr_speed_scale"] > 0.5
    assert edge.receive(g)["reason"] == Reason.PERMISSION_EXCEEDED
    clock, cloud, edge = setup()
    g = plan(cloud)
    g.constraints["min_clearance_m"] = 0.0                  # tries to relax the site clearance
    sign(g, KEY)
    assert edge.receive(g)["reason"] == Reason.PERMISSION_EXCEEDED
    clock, cloud, edge = setup(site=SitePolicy(allowed_devices=["ARM00"]))
    assert edge.receive(plan(cloud))["reason"] == Reason.PERMISSION_EXCEEDED


def test_scene_version_mismatch_forces_replan():
    clock, cloud, edge = setup()
    g = plan(cloud)
    changed = copy.deepcopy(SPEC)
    changed["obstacles"].append({"id": "CRATE", "type": "aabb", "min_xyz_m": [9, 5, 0], "max_xyz_m": [10, 6, 1]})
    edge.update_spec(changed)
    assert edge.receive(g)["reason"] == Reason.SCENE_VERSION_MISMATCH
    assert edge.safety.executed == []
    cloud.spec = changed                                    # the cloud replans against the current scene
    g2 = plan(cloud)
    assert g2.scene_version == scene_version(changed)
    assert edge.receive(g2)["decision"] in ("executed", "rejected")


def test_safety_check_outranks_cloud_evidence_and_model():
    # The site demands more clearance than the plan achieves. Evidence says fine; the local check decides.
    clock, cloud, edge = setup()
    g = plan(cloud)
    edge.gate.site.min_clearance_m = 0.0
    achieved = g.evidence["minimum_clearance_m"]
    g.constraints["min_clearance_m"] = achieved + 1.0       # tighter than anything the scene can give
    sign(g, KEY)
    r = edge.receive(g)
    assert r["decision"] == "rejected" and r["reason"] == Reason.SAFETY_CHECK_FAILED
    assert edge.safety.executed == []


def test_safety_controller_refuses_ungated_trajectory():
    clock, cloud, edge = setup()
    assert edge.safety.execute({"task_id": "x", "steps": []}) == "rejected"
    edge.safety.emergency_stop()
    assert edge.safety.execute({"task_id": "x", "steps": [], "gate_passed": True}) == "stopped"


class Unstructured(EdgePolicy):
    def propose(self, g, world):
        return "move joint 3 by 0.2 rad"


class JointLeak(EdgePolicy):
    def propose(self, g, world):
        return {"type": "local_intent", "steps": [{"kind": "HOLD", "joint_velocities": [1.0]}], "horizon_s": 1}


class Slow(EdgePolicy):
    def propose(self, g, world):
        time.sleep(0.05)
        return super().propose(g, world)


def test_unstructured_or_late_model_output_never_reaches_actuator():
    for policy, reason in ((Unstructured(), Reason.MODEL_UNSTRUCTURED_OUTPUT),
                           (JointLeak(), Reason.MODEL_UNSTRUCTURED_OUTPUT), (Slow(), Reason.MODEL_TIMEOUT)):
        clock, cloud, edge = setup(policy=policy, model_timeout_s=0.01)
        r = edge.receive(plan(cloud))
        # The rule path ran the approved steps; nothing from the model was executed.
        assert r["degraded"] == reason and r["decision"] == "executed"
        for t in edge.safety.executed:
            assert all("joint_velocities" not in s for s in t["steps"]) and t["steps"] != "move joint 3 by 0.2 rad"


def test_consecutive_model_anomalies_isolate_the_model():
    clock, cloud, edge = setup(policy=Unstructured(), anomaly_limit=3)
    for _ in range(3):
        edge.receive(plan(cloud))
    assert edge.model_isolated
    assert edge.receive(plan(cloud))["degraded"] == Reason.MODEL_ISOLATED


def test_cloud_disconnect_edge_continues_and_backfills_once():
    clock, cloud, edge = setup()
    assert edge.receive(plan(cloud))["decision"] == "executed"
    edge.set_cloud_connected(False)
    g = plan(cloud)
    assert edge.receive(g)["reason"] == Reason.CLOUD_DISCONNECTED       # no new cloud tasks
    assert edge.local_tick(30)["safety"] == "ok" and edge.active_task    # local loop keeps running
    assert edge.flush_telemetry(cloud) == 0 and len(edge.telemetry_queue) == 2
    edge.set_cloud_connected(True)
    queued = list(edge.telemetry_queue)
    assert edge.flush_telemetry(cloud) == 2
    assert cloud.ingest(queued) == 0                                     # resend is idempotent
    assert edge.receive(g)["decision"] == "executed"                    # the task was never consumed while offline


def test_data_plane_outage_does_not_touch_safety_loop():
    state = {"up": False, "stored": []}

    def store(item):
        if not state["up"]:
            raise OSError("RoCEPool mount unavailable")
        state["stored"].append(item)

    clock, cloud, edge = setup(telemetry_store=store)
    assert edge.record_bulk({"frame": 1}) == "queued" and edge.record_bulk({"frame": 2}) == "queued"
    assert edge.receive(plan(cloud))["decision"] == "executed"          # control and safety unaffected
    assert edge.local_tick()["safety"] == "ok"
    edge.safety.emergency_stop()
    assert edge.local_tick()["safety"] == "stopped"                      # e-stop works with storage down
    state["up"] = True
    assert edge.drain_bulk() == 2 and [i["frame"] for i in state["stored"]] == [1, 2]


def test_every_decision_is_audited_with_reason():
    clock, cloud, edge = setup()
    edge.receive(plan(cloud))
    g = plan(cloud)
    clock.t += 100
    edge.receive(g)
    assert [a["reason"] for a in edge.audit] == [Reason.OK, Reason.EXPIRED]
    assert all({"task_id", "decision", "reason", "scene_version", "frame"} <= set(a) for a in edge.audit)
