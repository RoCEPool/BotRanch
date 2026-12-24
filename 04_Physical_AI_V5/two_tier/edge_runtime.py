"""Edge tier: gate, local policy, local planner check, safety controller, offline behaviour.

``EdgePolicy`` is a rule-based stand-in for the 7B model. Whatever it returns is
treated as untrusted: it must be structured, on time, and pass the same local
checks as everything else before the safety controller will accept it.
"""
from __future__ import annotations

import time
import uuid
from typing import Callable, Dict, List, Optional

from . import twin
from .contract import JOINT_COMMAND_KEYS, SCHEMA_VERSIONS, STEP_KINDS, Reason, TaskGraph, scene_version, verify


class SitePolicy:
    """What this site permits. A cloud task is intersected with it and can never widen it."""

    def __init__(self, max_amr_speed_scale: float = 1.0, min_clearance_m: float = 0.0,
                 allowed_devices: Optional[List[str]] = None, max_horizon_s: float = 60.0) -> None:
        self.max_amr_speed_scale = max_amr_speed_scale
        self.min_clearance_m = min_clearance_m
        self.allowed_devices = allowed_devices
        self.max_horizon_s = max_horizon_s


class EdgeGate:
    """Verifies identity, version, validity, replay and permission of a cloud task."""

    def __init__(self, key: bytes, site: SitePolicy, clock=time.time) -> None:
        self.key, self.site, self.clock = key, site, clock
        self.seen: set = set()

    def check(self, g: TaskGraph, spec: Dict[str, object]) -> str:
        if not verify(g, self.key):
            return Reason.BAD_SIGNATURE
        if g.schema not in SCHEMA_VERSIONS:
            return Reason.UNKNOWN_VERSION
        if self.clock() >= g.expires_at:
            return Reason.EXPIRED
        if g.idempotency_key in self.seen:
            return Reason.REPLAY
        for step in g.steps:
            if any(k in step for k in JOINT_COMMAND_KEYS):
                return Reason.JOINT_COMMAND_FORBIDDEN
            if step.get("kind") not in STEP_KINDS:
                return Reason.UNKNOWN_STEP
        c = g.constraints
        if c.get("max_amr_speed_scale", 0) > self.site.max_amr_speed_scale:
            return Reason.PERMISSION_EXCEEDED
        if c.get("min_clearance_m", 0) < max(self.site.min_clearance_m, spec["constraints"]["minimum_clearance_m"]):
            return Reason.PERMISSION_EXCEEDED            # a task may tighten clearance, never relax it
        if c.get("horizon_s", 0) > self.site.max_horizon_s:
            return Reason.PERMISSION_EXCEEDED
        scale = [s["value"] for s in g.steps if s["kind"] == "SET_AMR_SPEED_SCALE"]
        if scale and max(scale) > min(self.site.max_amr_speed_scale, c.get("max_amr_speed_scale", 0)):
            return Reason.PERMISSION_EXCEEDED
        if self.site.allowed_devices is not None:
            for s in g.steps:
                if s["kind"].startswith("ACTIVATE_") and s["id"] not in self.site.allowed_devices:
                    return Reason.PERMISSION_EXCEEDED
        known = {r["id"] for r in spec["robots"]} | {a["id"] for a in spec["amrs"]}
        if any(s["kind"].startswith("ACTIVATE_") and s["id"] not in known for s in g.steps):
            return Reason.SCENE_VERSION_MISMATCH
        if g.scene_version != scene_version(spec):
            return Reason.SCENE_VERSION_MISMATCH
        self.seen.add(g.idempotency_key)
        return Reason.OK


class EdgePolicy:
    """Stand-in for the 7B model: turns an approved task graph into a structured local intent."""

    def propose(self, g: TaskGraph, world: Dict[str, object]) -> Dict[str, object]:
        return {"type": "local_intent", "task_id": g.task_id, "steps": g.steps,
                "horizon_s": g.constraints["horizon_s"], "confidence": 0.9}


class SafetyController:
    """Deterministic last stage. Independent of the models, the cloud and storage."""

    def __init__(self) -> None:
        self.executed: List[Dict[str, object]] = []
        self.estop = False

    def execute(self, trajectory: Dict[str, object]) -> str:
        if self.estop:
            return "stopped"
        if not trajectory.get("gate_passed"):
            return "rejected"                     # only trajectories that passed the local gate are accepted
        self.executed.append(trajectory)
        return "executed"

    def emergency_stop(self) -> None:
        self.estop = True


class EdgeRuntime:
    def __init__(self, spec: Dict[str, object], key: bytes, site: Optional[SitePolicy] = None,
                 policy: Optional[EdgePolicy] = None, clock=time.time, model_timeout_s: float = 0.2,
                 anomaly_limit: int = 3, telemetry_store: Optional[Callable[[Dict[str, object]], None]] = None) -> None:
        self.spec, self.clock = spec, clock
        self.gate = EdgeGate(key, site or SitePolicy(), clock)
        self.policy = policy or EdgePolicy()
        self.safety = SafetyController()
        self.model_timeout_s, self.anomaly_limit = model_timeout_s, anomaly_limit
        self.cloud_connected = True
        self.model_isolated = False
        self.consecutive_anomalies = 0
        self.frame = 0                                  # local world-state clock
        self.audit: List[Dict[str, object]] = []
        self.telemetry_queue: List[Dict[str, object]] = []      # control-plane telemetry awaiting upload
        self.bulk_queue: List[Dict[str, object]] = []           # P3 bulk data awaiting the data plane
        self.telemetry_store = telemetry_store                  # data plane (e.g. RoCEPool); may fail
        self.active_task: Optional[str] = None

    # ------------------------------------------------------------ world state
    def update_spec(self, spec: Dict[str, object]) -> None:
        """The site changed (device added, obstacle moved...). Cloud plans for the old scene stop matching."""
        self.spec = spec

    # ------------------------------------------------------------ task intake
    def receive(self, g: TaskGraph) -> Dict[str, object]:
        if not self.cloud_connected:
            return self._decide(g, "rejected", Reason.CLOUD_DISCONNECTED)
        reason = self.gate.check(g, self.spec)
        if reason != Reason.OK:
            return self._decide(g, "rejected", reason)
        intent, reason = self._model_intent(g)
        if intent is None:
            # Degrade to the rule path: execute the approved steps conservatively, without the model.
            intent = {"type": "local_intent", "task_id": g.task_id, "steps": g.steps,
                      "horizon_s": g.constraints["horizon_s"], "confidence": 0.0, "degraded": reason}
        # Local planner: re-run the feasibility check on site, from the current local state.
        ev = twin.evaluate(self.spec, intent["steps"], intent["horizon_s"], start_frame=self.frame)
        required = max(g.constraints["min_clearance_m"], self.gate.site.min_clearance_m)
        if ev["collision_frames"] or ev["minimum_clearance_m"] < required:
            # The safety check outranks both the cloud evidence and the local model.
            return self._decide(g, "rejected", Reason.SAFETY_CHECK_FAILED, local=ev)
        trajectory = {"task_id": g.task_id, "steps": intent["steps"], "gate_passed": True, "local_check": ev}
        result = self.safety.execute(trajectory)
        self.active_task = g.task_id if result == "executed" else None
        return self._decide(g, result, Reason.OK if result == "executed" else Reason.SAFETY_CHECK_FAILED,
                            local=ev, degraded=intent.get("degraded"))

    def _model_intent(self, g: TaskGraph):
        if self.model_isolated:
            return None, Reason.MODEL_ISOLATED
        t0 = time.perf_counter()
        try:
            out = self.policy.propose(g, {"frame": self.frame})
        except Exception:
            out = None
        elapsed = time.perf_counter() - t0
        reason = None
        if elapsed > self.model_timeout_s:
            reason = Reason.MODEL_TIMEOUT
        elif not self._structured(out):
            reason = Reason.MODEL_UNSTRUCTURED_OUTPUT
        elif not self._within_task(g, out):
            reason = Reason.MODEL_EXCEEDS_TASK
        if reason:
            self.consecutive_anomalies += 1
            if self.consecutive_anomalies >= self.anomaly_limit:
                self.model_isolated = True
            return None, reason
        self.consecutive_anomalies = 0
        return out, Reason.OK

    @staticmethod
    def _structured(out) -> bool:
        if not isinstance(out, dict) or out.get("type") != "local_intent" or not isinstance(out.get("steps"), list):
            return False
        for s in out["steps"]:
            if not isinstance(s, dict) or s.get("kind") not in STEP_KINDS or any(k in s for k in JOINT_COMMAND_KEYS):
                return False
        return True

    @staticmethod
    def _within_task(g: TaskGraph, out) -> bool:
        """The local model may narrow an approved task, never widen it."""
        approved = {s["id"] for s in g.steps if s["kind"].startswith("ACTIVATE_")}
        limit = float(g.constraints.get("max_amr_speed_scale", 0))
        for s in out["steps"]:
            if s["kind"].startswith("ACTIVATE_") and s.get("id") not in approved:
                return False
            if s["kind"] == "SET_AMR_SPEED_SCALE":
                try:
                    if not 0 < float(s.get("value")) <= limit:
                        return False
                except (TypeError, ValueError):
                    return False
        try:
            return 0 < float(out.get("horizon_s", 0)) <= float(g.constraints["horizon_s"])
        except (TypeError, ValueError):
            return False

    def _decide(self, g: TaskGraph, decision: str, reason: str, **extra) -> Dict[str, object]:
        record = {"idempotency_key": uuid.uuid4().hex, "task_id": g.task_id, "task_key": g.idempotency_key,
                  "decision": decision, "reason": reason, "scene_version": scene_version(self.spec),
                  "frame": self.frame, "time": self.clock(), **{k: v for k, v in extra.items() if v is not None}}
        self.audit.append(record)
        self.telemetry_queue.append(record)
        return record

    # ------------------------------------------------------------ connectivity
    def set_cloud_connected(self, connected: bool) -> None:
        self.cloud_connected = connected

    def flush_telemetry(self, cloud) -> int:
        """Backfill queued records after reconnection. Safe to call repeatedly."""
        if not self.cloud_connected:
            return 0
        sent = cloud.ingest(list(self.telemetry_queue))
        self.telemetry_queue.clear()
        return sent

    def record_bulk(self, item: Dict[str, object]) -> str:
        """P3 data goes to the data plane. If it is unavailable the item queues; nothing else is affected."""
        if self.telemetry_store is None:
            self.bulk_queue.append(item)
            return "queued"
        try:
            self.telemetry_store(item)
            return "stored"
        except Exception:
            self.bulk_queue.append(item)
            return "queued"

    def drain_bulk(self) -> int:
        done = 0
        while self.bulk_queue and self.telemetry_store is not None:
            try:
                self.telemetry_store(self.bulk_queue[0])
            except Exception:
                break
            self.bulk_queue.pop(0)
            done += 1
        return done

    def local_tick(self, frames: int = 1) -> Dict[str, object]:
        """The local loop: perception clock, world state and safety status. Needs neither cloud nor storage."""
        self.frame += frames
        return {"frame": self.frame, "safety": "stopped" if self.safety.estop else "ok",
                "active_task": self.active_task, "cloud_connected": self.cloud_connected}
