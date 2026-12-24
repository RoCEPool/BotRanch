"""Command line for distributed rendering.

    python -m distributed_render.cli plan   JOB_DIR --description "..." --seconds 4
    python -m distributed_render.cli worker JOB_DIR --worker-id node1      # one per node, same JOB_DIR
    python -m distributed_render.cli merge  JOB_DIR
    python -m distributed_render.cli run-local JOB_DIR --workers 3 --description "..."
    python -m distributed_render.cli selfcheck DIR
"""
from __future__ import annotations

import argparse
import json
import pathlib
import socket
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from scene_compiler import compile_scene  # noqa: E402

from . import job as jobs  # noqa: E402
from .locks import selfcheck  # noqa: E402

DEFAULT = "20 m x 12 m factory, 5 robot arms, 3 AMR, 500 mm clearance"


def _plan(a):
    spec = compile_scene(a.description)
    return jobs.plan_job(a.job_dir, spec, total_frames=round(a.fps * a.seconds), shard_size=a.shard_size,
                         fps=a.fps, width=a.width, height=a.height, renderer=a.renderer,
                         max_attempts=a.max_attempts, lease_s=a.lease)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="distributed_render")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "run-local"):
        p = sub.add_parser(name)
        p.add_argument("job_dir")
        p.add_argument("--description", default=DEFAULT)
        p.add_argument("--seconds", type=float, default=2.0)
        p.add_argument("--fps", type=int, default=30)
        p.add_argument("--width", type=int, default=640)
        p.add_argument("--height", type=int, default=360)
        p.add_argument("--shard-size", type=int, default=8)
        p.add_argument("--renderer", default="preview", choices=sorted(jobs.RENDERERS))
        p.add_argument("--max-attempts", type=int, default=3)
        p.add_argument("--lease", type=float, default=30.0)
        if name == "run-local":
            p.add_argument("--workers", type=int, default=3)
    p = sub.add_parser("worker")
    p.add_argument("job_dir")
    p.add_argument("--worker-id", default=socket.gethostname())
    p = sub.add_parser("merge")
    p.add_argument("job_dir")
    p.add_argument("--no-video", action="store_true")
    p = sub.add_parser("status")
    p.add_argument("job_dir")
    p = sub.add_parser("selfcheck")
    p.add_argument("directory")
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        out = _plan(a)
    elif a.cmd == "worker":
        out = jobs.run_worker(a.job_dir, a.worker_id)
    elif a.cmd == "merge":
        m = jobs.merge(a.job_dir, video=not a.no_video)
        out = {k: v for k, v in m.items() if k != "frames_sha256"}
    elif a.cmd == "status":
        out = jobs.status(a.job_dir)
    elif a.cmd == "selfcheck":
        out = selfcheck(a.directory)
    else:
        _plan(a)
        here = str(pathlib.Path(__file__).resolve().parents[1])
        procs = [subprocess.Popen([sys.executable, "-m", "distributed_render.cli", "worker", a.job_dir,
                                   "--worker-id", f"local{i}"], cwd=here, stdout=subprocess.DEVNULL)
                 for i in range(a.workers)]
        codes = [p.wait() for p in procs]
        m = jobs.merge(a.job_dir)
        out = {"worker_exit_codes": codes, "manifest_sha256": m["manifest_sha256"],
               "total_frames": m["total_frames"], "report": json.loads(
                   (pathlib.Path(a.job_dir) / "report.json").read_text())}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
