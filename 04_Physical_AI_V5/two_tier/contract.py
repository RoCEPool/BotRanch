"""Task graph contract, canonical encoding, signing and rejection reason codes."""
from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import asdict, dataclass, field
from typing import Dict, List

SCHEMA_VERSIONS = ("botranch.taskgraph.v1",)

# Structured step kinds the cloud may publish. Anything else is rejected at the edge.
STEP_KINDS = ("ACTIVATE_ROBOT", "ACTIVATE_AMR", "SET_AMR_SPEED_SCALE", "HOLD", "CHECKPOINT")
# Keys that would make a step a real-time joint command. Never allowed from the cloud.
JOINT_COMMAND_KEYS = ("joint_positions", "joint_velocities", "joint_torques", "joint_angles_rad",
                      "servo", "trajectory_points")


class Reason:
    OK = "OK"
    BAD_SIGNATURE = "BAD_SIGNATURE"
    UNKNOWN_VERSION = "UNKNOWN_VERSION"
    EXPIRED = "EXPIRED"
    REPLAY = "REPLAY"
    JOINT_COMMAND_FORBIDDEN = "JOINT_COMMAND_FORBIDDEN"
    UNKNOWN_STEP = "UNKNOWN_STEP"
    PERMISSION_EXCEEDED = "PERMISSION_EXCEEDED"
    SCENE_VERSION_MISMATCH = "SCENE_VERSION_MISMATCH"
    LOCAL_INFEASIBLE = "LOCAL_INFEASIBLE"
    CLOUD_DISCONNECTED = "CLOUD_DISCONNECTED"
    MODEL_TIMEOUT = "MODEL_TIMEOUT"
    MODEL_UNSTRUCTURED_OUTPUT = "MODEL_UNSTRUCTURED_OUTPUT"
    MODEL_ISOLATED = "MODEL_ISOLATED"
    MODEL_EXCEEDS_TASK = "MODEL_EXCEEDS_TASK"
    SAFETY_CHECK_FAILED = "SAFETY_CHECK_FAILED"


@dataclass
class TaskGraph:
    task_id: str
    idempotency_key: str
    goal: str
    scene_version: str
    constraints: Dict[str, float]            # max_amr_speed_scale, min_clearance_m, horizon_s
    steps: List[Dict[str, object]]
    evidence: Dict[str, object]              # simulation evidence; never replaces on-site checks
    issued_at: float
    expires_at: float
    issuer: str = "cloud-planner"
    schema: str = SCHEMA_VERSIONS[0]
    signature: str = field(default="", compare=False)

    def body(self) -> bytes:
        d = asdict(self)
        d.pop("signature")
        return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sign(graph: TaskGraph, key: bytes) -> TaskGraph:
    graph.signature = hmac.new(key, graph.body(), hashlib.sha256).hexdigest()
    return graph


def verify(graph: TaskGraph, key: bytes) -> bool:
    expected = hmac.new(key, graph.body(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, graph.signature or "")


def scene_version(spec: Dict[str, object]) -> str:
    """Stable identity of a scene: both tiers must be talking about the same one."""
    body = {k: v for k, v in spec.items() if k != "source_description"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]
