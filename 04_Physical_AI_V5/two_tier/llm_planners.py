"""Cloud planner and edge policy backed by real language models served locally.

The models only propose. A cloud proposal still has to survive the digital-twin
filter before it is signed, and an edge proposal still has to be structured, on
time, within the approved task and safe in the local check before it can execute.
"""
from __future__ import annotations

import json
from typing import Dict, List, Optional

from .cloud_planner import CloudPlanner
from .contract import STEP_KINDS, TaskGraph
from .edge_runtime import EdgePolicy

CLOUD_SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array", "minItems": 1, "maxItems": 6,
            "items": {
                "type": "object",
                "properties": {
                    "robots": {"type": "array", "items": {"type": "string"}},
                    "amrs": {"type": "array", "items": {"type": "string"}},
                    "amr_speed_scale": {"type": "number"},
                    "rationale": {"type": "string"},
                },
                "required": ["robots", "amrs", "amr_speed_scale"],
            },
        }
    },
    "required": ["candidates"],
}

CLOUD_SYSTEM = """You are the cloud planning tier of a robot factory. You propose candidate plans; a digital-twin
simulation will then reject any candidate that collides or violates the minimum clearance.

A candidate selects which robot arms and which AMRs are active and one AMR speed scale between 0.25 and 1.0.
Use only the device ids given. Select exactly the requested number of robots and AMRs.
Robots whose bases are far apart, and AMRs that do not pass close to active robots, keep more clearance.
Propose up to 6 different candidates, most promising first. You never output joint angles or motion commands."""

EDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "steps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": list(STEP_KINDS)},
                    "id": {"type": "string"},
                    "value": {"type": "number"},
                },
                "required": ["kind"],
            },
        },
        "horizon_s": {"type": "number"},
        "confidence": {"type": "number"},
    },
    "required": ["steps", "horizon_s", "confidence"],
}

EDGE_SYSTEM = """You are the edge tier of a robot factory. You receive a task that the cloud planned and the site
already approved. Output the local intent: the structured steps to run now.

Rules: use only step kinds ACTIVATE_ROBOT, ACTIVATE_AMR, SET_AMR_SPEED_SCALE, HOLD, CHECKPOINT.
You may keep the task as it is or make it more conservative (fewer devices, lower AMR speed, shorter horizon).
You must not add devices, raise the speed or extend the horizon. Never output joint angles or motion commands.
"confidence" is between 0 and 1."""


class LLMCloudPlanner(CloudPlanner):
    """Stands where the 30B-class model sits: the model proposes candidates, the twin decides."""

    def __init__(self, spec, key, client, model: str, think: Optional[bool] = None, **kwargs) -> None:
        super().__init__(spec, key, **kwargs)
        self.client, self.model, self.think = client, model, think
        self.planner_name = model
        self.proposals: List[Dict[str, object]] = []          # one record per model call

    def candidates(self, robots_wanted: int, amrs_wanted: int) -> List[List[Dict[str, object]]]:
        scene = {
            "factory_m": self.spec["factory_m"][:2],
            "minimum_clearance_m": self.spec["constraints"]["minimum_clearance_m"],
            "robots": [{"id": r["id"], "base_xy_m": r["base_xyz_m"][:2], "reach_m": r["reach_m"]}
                       for r in self.spec["robots"]],
            "amrs": [{"id": a["id"], "start_xy_m": a["start_xyz_m"][:2], "speed_mps": a["speed_mps"],
                      "moves_along": "x"} for a in self.spec["amrs"]],
        }
        user = (f"Goal: {self.goal}\nRobots to activate: {robots_wanted}. AMRs to activate: {amrs_wanted}.\n"
                f"Scene: {json.dumps(scene)}")
        reply = self.client.chat_json(self.model, [{"role": "system", "content": CLOUD_SYSTEM},
                                                   {"role": "user", "content": user}], CLOUD_SCHEMA, think=self.think)
        robot_ids = {r["id"] for r in self.spec["robots"]}
        amr_ids = {a["id"] for a in self.spec["amrs"]}
        valid, dropped = [], []
        for c in ((reply["data"] or {}).get("candidates") or []):
            try:
                rs, as_, scale = list(dict.fromkeys(c["robots"])), list(dict.fromkeys(c["amrs"])), float(c["amr_speed_scale"])
                ok = (set(rs) <= robot_ids and set(as_) <= amr_ids and 0 < scale <= 1.0
                      and len(rs) == min(robots_wanted, len(robot_ids)) and len(as_) == min(amrs_wanted, len(amr_ids)))
            except (KeyError, TypeError, ValueError):
                ok = False
            if not ok:
                dropped.append(c)
                continue
            steps = [{"kind": "ACTIVATE_ROBOT", "id": r} for r in rs]
            steps += [{"kind": "ACTIVATE_AMR", "id": a} for a in as_]
            steps += [{"kind": "SET_AMR_SPEED_SCALE", "value": round(scale, 3)}, {"kind": "CHECKPOINT", "id": "end"}]
            if steps not in valid:
                valid.append(steps)
        self.proposals.append({"model": self.model, "text": reply["text"], "stats": reply["stats"],
                               "valid": len(valid), "dropped": dropped})
        return valid


class LLMEdgePolicy(EdgePolicy):
    """Stands where the 7B-class model sits. Its output is passed on unmodified for the runtime to judge."""

    def __init__(self, client, model: str, think: Optional[bool] = None) -> None:
        self.client, self.model, self.think = client, model, think
        self.calls: List[Dict[str, object]] = []

    def propose(self, g: TaskGraph, world: Dict[str, object]):
        user = ("Approved task: " + json.dumps({"goal": g.goal, "steps": g.steps, "constraints": g.constraints})
                + "\nLocal state: " + json.dumps(world))
        reply = self.client.chat_json(self.model, [{"role": "system", "content": EDGE_SYSTEM},
                                                   {"role": "user", "content": user}], EDGE_SCHEMA, think=self.think)
        self.calls.append({"model": self.model, "text": reply["text"], "stats": reply["stats"]})
        data = reply["data"]
        if not isinstance(data, dict):
            return reply["text"]                               # unstructured: the runtime will refuse it
        steps = [{k: v for k, v in s.items() if v is not None} for s in data.get("steps", []) if isinstance(s, dict)]
        return {"type": "local_intent", "task_id": g.task_id, "steps": steps,
                "horizon_s": data.get("horizon_s"), "confidence": data.get("confidence")}
