"""Walk through the two-tier flow once and print each edge decision.

    python -m two_tier.run_demo
"""
from __future__ import annotations

import copy
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from scene_compiler import compile_scene  # noqa: E402

from .cloud_planner import CloudPlanner  # noqa: E402
from .contract import sign  # noqa: E402
from .edge_runtime import EdgeRuntime  # noqa: E402

KEY = b"demo-key-change-me"


def main() -> None:
    spec = compile_scene("20 m x 12 m factory, 5 robot arms, 3 AMR, 300 mm clearance")
    cloud, edge = CloudPlanner(spec, KEY), EdgeRuntime(copy.deepcopy(spec), KEY)
    out = []

    def show(label, record):
        out.append({"case": label, "decision": record["decision"], "reason": record["reason"]})

    g = cloud.plan("move parts", 2, 1, horizon_s=3.0, max_per_speed=4)
    out.append({"case": "cloud plan", "steps": g.steps, "evidence": g.evidence})
    show("signed task graph", edge.receive(g))
    show("same task replayed", edge.receive(g))
    bad = cloud.plan("move parts", 2, 1, horizon_s=3.0, max_per_speed=4)
    bad.steps.append({"kind": "HOLD", "joint_positions": [0.1] * 6})
    show("cloud tries a joint command", edge.receive(sign(bad, KEY)))
    edge.set_cloud_connected(False)
    show("cloud disconnected", edge.receive(cloud.plan("move parts", 2, 1, horizon_s=3.0, max_per_speed=4)))
    out.append({"case": "local loop while offline", **edge.local_tick(30)})
    edge.set_cloud_connected(True)
    out.append({"case": "telemetry backfilled", "records": edge.flush_telemetry(cloud)})
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
