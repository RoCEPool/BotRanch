"""Cloud tier: candidate task graphs, digital-twin filtering, signed publication.

``CloudPlanner`` is a rule-based stand-in for the 30B model: it enumerates
candidate plans instead of generating them. The contract it publishes is the
real one.
"""
from __future__ import annotations

import itertools
import time
import uuid
from typing import Dict, List, Optional

from . import twin
from .contract import TaskGraph, scene_version, sign


class CloudPlanner:
    def __init__(self, spec: Dict[str, object], key: bytes, clock=time.time) -> None:
        self.spec, self.key, self.clock = spec, key, clock
        self.telemetry_received: Dict[str, Dict[str, object]] = {}     # by idempotency key
        self.planner_name = "rule-enumeration"
        self.goal = ""

    # ------------------------------------------------------------ planning
    def candidates(self, robots_wanted: int, amrs_wanted: int) -> List[List[Dict[str, object]]]:
        """Every choice of robots and AMRs at several speed scales, fastest first."""
        robot_ids = [r["id"] for r in self.spec["robots"]]
        amr_ids = [a["id"] for a in self.spec["amrs"]]
        out = []
        for scale in (1.0, 0.75, 0.5):
            for rs in itertools.combinations(robot_ids, min(robots_wanted, len(robot_ids))):
                for as_ in itertools.combinations(amr_ids, min(amrs_wanted, len(amr_ids))):
                    steps = [{"kind": "ACTIVATE_ROBOT", "id": r} for r in rs]
                    steps += [{"kind": "ACTIVATE_AMR", "id": a} for a in as_]
                    steps += [{"kind": "SET_AMR_SPEED_SCALE", "value": scale}, {"kind": "CHECKPOINT", "id": "end"}]
                    out.append(steps)
        return out

    def plan(self, goal: str, robots_wanted: int, amrs_wanted: int, horizon_s: float = 6.0,
             ttl_s: float = 30.0, max_per_speed: int = 8) -> Optional[TaskGraph]:
        """Simulate candidates, drop those that collide or violate clearance, publish the best survivor.

        Candidates are searched fastest speed first; the search stops at the first speed that has a
        feasible plan, and looks at no more than ``max_per_speed`` candidates per speed.
        """
        required = float(self.spec["constraints"]["minimum_clearance_m"])
        evaluated, best, tried = 0, None, {}
        self.goal = goal

        def speed(steps):
            return next(s["value"] for s in steps if s["kind"] == "SET_AMR_SPEED_SCALE")

        for steps in sorted(self.candidates(robots_wanted, amrs_wanted), key=speed, reverse=True):
            scale = speed(steps)
            if best is not None and scale < best[3]:
                break
            if tried.get(scale, 0) >= max_per_speed:
                continue
            tried[scale] = tried.get(scale, 0) + 1
            ev = twin.evaluate(self.spec, steps, horizon_s)
            evaluated += 1
            if ev["collision_frames"] or ev["minimum_clearance_m"] < required:
                continue
            score = (scale, ev["minimum_clearance_m"])            # throughput first, then margin
            if best is None or score > best[0]:
                best = (score, steps, ev, scale)
        if best is None:
            return None
        _, steps, ev, scale = best
        now = self.clock()
        evidence = dict(ev, scene_version=scene_version(self.spec), candidates_evaluated=evaluated, planner=self.planner_name,
                        method="discrete capsule/sphere/AABB clearance; evidence only")
        graph = TaskGraph(
            task_id="tg-" + uuid.uuid4().hex[:10], idempotency_key=uuid.uuid4().hex, goal=goal,
            scene_version=scene_version(self.spec),
            constraints={"max_amr_speed_scale": scale, "min_clearance_m": required, "horizon_s": horizon_s},
            steps=steps, evidence=evidence, issued_at=now, expires_at=now + ttl_s)
        return sign(graph, self.key)

    # ------------------------------------------------------------ telemetry
    def ingest(self, records: List[Dict[str, object]]) -> int:
        """Idempotent backfill: a record already received is not stored twice. Returns new records."""
        new = 0
        for r in records:
            if r["idempotency_key"] not in self.telemetry_received:
                self.telemetry_received[r["idempotency_key"]] = r
                new += 1
        return new
