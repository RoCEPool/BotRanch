"""Shared digital-twin evaluation used by the cloud for evidence and by the edge for its own check."""
from __future__ import annotations

import copy
import pathlib
import sys
from typing import Dict, List, Optional

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from physical_runtime import state_at  # noqa: E402


def apply_steps(spec: Dict[str, object], steps: List[Dict[str, object]]) -> Dict[str, object]:
    """The scene a plan would run: only activated robots and AMRs move, at the planned speed scale."""
    robots = {s["id"] for s in steps if s["kind"] == "ACTIVATE_ROBOT"}
    amrs = {s["id"] for s in steps if s["kind"] == "ACTIVATE_AMR"}
    scale = 1.0
    for s in steps:
        if s["kind"] == "SET_AMR_SPEED_SCALE":
            scale = float(s["value"])
    sub = copy.deepcopy(spec)
    sub["robots"] = [r for r in spec["robots"] if r["id"] in robots]
    sub["amrs"] = [dict(a, speed_mps=a["speed_mps"] * scale) for a in spec["amrs"] if a["id"] in amrs]
    return sub


def evaluate(spec: Dict[str, object], steps: List[Dict[str, object]], horizon_s: float, fps: int = 5,
             start_frame: int = 0) -> Dict[str, object]:
    """Simulate a plan over a horizon. Discrete, simplified geometry; see the V5 limits."""
    sub = apply_steps(spec, steps)
    frames = max(1, int(round(horizon_s * fps)))
    minimum, pair, overlaps = float("inf"), ["", ""], 0
    for f in range(start_frame, start_frame + frames):
        c = state_at(sub, f, fps)["collision"]
        if c["minimum_clearance_m"] < minimum:
            minimum, pair = c["minimum_clearance_m"], c["pair"]
        overlaps += c["overlap"]
    return {"frames": frames, "fps": fps, "minimum_clearance_m": round(minimum, 6), "pair": pair,
            "collision_frames": int(overlaps), "robots": len(sub["robots"]), "amrs": len(sub["amrs"])}
