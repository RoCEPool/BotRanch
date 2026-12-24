"""Job layout on the shared directory, shard planning, the worker loop and the merge step.

    <job>/job.json, scene.json
    <job>/locks/shard_0003.lock
    <job>/attempts/shard_0003/0001.json      one record per attempt, written before rendering
    <job>/done/shard_0003.json               frame hashes; its presence means the shard is finished
    <job>/failed/shard_0003.json             attempts exhausted
    <job>/frames/frame_000123.png
    <job>/manifest.json                      deterministic: identical for any worker assignment
    <job>/report.json                        who rendered what, attempts, takeovers
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Dict, List, Optional

from .locks import LeaseLock, LostLock
from .renderers import RENDERERS, frame_name


def _write_atomic(path: Path, data: Dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp." + uuid.uuid4().hex)
    with tmp.open("w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def shard_name(i: int) -> str:
    return f"shard_{i:04d}"


def plan_job(job_dir, spec: Dict[str, object], total_frames: int, shard_size: int = 8, fps: int = 30,
             width: int = 640, height: int = 360, renderer: str = "preview", max_attempts: int = 3,
             lease_s: float = 30.0) -> Dict[str, object]:
    """Split a render into frame shards and write the job description. Safe to call once per job."""
    if total_frames < 1 or shard_size < 1:
        raise ValueError("total_frames and shard_size must be positive")
    if renderer not in RENDERERS:
        raise ValueError(f"unknown renderer {renderer}")
    job_dir = Path(job_dir)
    for sub in ("locks", "attempts", "done", "failed", "frames", "tmp"):
        (job_dir / sub).mkdir(parents=True, exist_ok=True)
    shards = [[a, min(a + shard_size, total_frames) - 1] for a in range(0, total_frames, shard_size)]
    job = {"schema": "botranch.render.job.v1", "job_id": job_dir.name, "total_frames": total_frames,
           "shard_size": shard_size, "shards": shards, "fps": fps, "width": width, "height": height,
           "renderer": renderer, "max_attempts": max_attempts, "lease_s": lease_s}
    _write_atomic(job_dir / "scene.json", spec)
    _write_atomic(job_dir / "job.json", job)
    return job


def load_job(job_dir) -> Dict[str, object]:
    job = json.loads((Path(job_dir) / "job.json").read_text())
    job["job_dir"] = str(job_dir)
    return job


def status(job_dir) -> Dict[str, List[int]]:
    job_dir = Path(job_dir)
    job = load_job(job_dir)
    done = [i for i in range(len(job["shards"])) if (job_dir / "done" / (shard_name(i) + ".json")).exists()]
    failed = [i for i in range(len(job["shards"])) if (job_dir / "failed" / (shard_name(i) + ".json")).exists()]
    pending = [i for i in range(len(job["shards"])) if i not in done and i not in failed]
    return {"done": done, "failed": failed, "pending": pending}


class _Heartbeat(threading.Thread):
    def __init__(self, lock: LeaseLock) -> None:
        super().__init__(daemon=True)
        self.lock, self.stop_event, self.lost = lock, threading.Event(), False

    def run(self) -> None:
        while not self.stop_event.wait(self.lock.lease_s / 3):
            try:
                self.lock.renew()
            except LostLock:
                self.lost = True
                return


def _fault(kind: str, shard: int, attempt: int) -> bool:
    """Test hook: BOTRANCH_RENDER_FAULT='crash:1:1,error:2:1' (kind:shard:attempt)."""
    return f"{kind}:{shard}:{attempt}" in os.getenv("BOTRANCH_RENDER_FAULT", "").split(",")


def run_worker(job_dir, worker_id: str, poll_s: float = 0.2, idle_timeout_s: float = 600.0) -> Dict[str, object]:
    """Claim, render and commit shards until none are pending. Run one per node on the shared directory."""
    job_dir = Path(job_dir)
    job = load_job(job_dir)
    spec = json.loads((job_dir / "scene.json").read_text())
    renderer = RENDERERS[job["renderer"]]()
    n = len(job["shards"])
    start = int(hashlib.sha256(worker_id.encode()).hexdigest(), 16) % n        # spread first picks
    summary = {"worker": worker_id, "rendered": [], "errors": [], "takeovers": []}
    idle_since = time.time()
    while True:
        pending = status(job_dir)["pending"]
        if not pending:
            return summary
        progressed = False
        for i in sorted(pending, key=lambda s: (s - start) % n):
            lock = LeaseLock(job_dir / "locks" / (shard_name(i) + ".lock"), worker_id, job["lease_s"])
            if not lock.acquire():
                continue
            try:
                progressed = _work_on(job_dir, job, spec, renderer, i, lock, worker_id, summary) or progressed
            finally:
                lock.release()
            if progressed:
                break
        if progressed:
            idle_since = time.time()
        else:
            if time.time() - idle_since > idle_timeout_s:
                summary["errors"].append("idle timeout")
                return summary
            time.sleep(poll_s)


def _work_on(job_dir: Path, job, spec, renderer, i: int, lock: LeaseLock, worker_id: str, summary) -> bool:
    name = shard_name(i)
    done_marker = job_dir / "done" / (name + ".json")
    if done_marker.exists() or (job_dir / "failed" / (name + ".json")).exists():
        return False                                            # finished while we were acquiring
    attempts_dir = job_dir / "attempts" / name
    attempts_dir.mkdir(parents=True, exist_ok=True)
    previous = sorted(attempts_dir.glob("*.json"))
    if len(previous) >= job["max_attempts"]:
        _write_atomic(job_dir / "failed" / (name + ".json"),
                      {"shard": i, "attempts": len(previous), "reason": "max attempts reached"})
        return True
    attempt = len(previous) + 1
    record = {"shard": i, "attempt": attempt, "worker": worker_id, "took_over_expired_lease": lock.took_over,
              "started": time.time(), "result": "started"}
    _write_atomic(attempts_dir / f"{attempt:04d}.json", record)   # counted even if this process dies
    if lock.took_over:
        summary["takeovers"].append(i)
    first, last = job["shards"][i]
    frames = list(range(first, last + 1))
    tmp = job_dir / "tmp" / f"{name}.{worker_id}.{attempt}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    beat = _Heartbeat(lock)
    beat.start()
    try:
        if _fault("error", i, attempt):
            raise RuntimeError("injected render error")
        renderer.render(job, spec, frames, tmp)
        if _fault("crash", i, attempt):
            os._exit(17)                                        # die holding the lock, frames uncommitted
        missing = [f for f in frames if not (tmp / frame_name(f)).exists()]
        if missing:
            raise RuntimeError(f"renderer left frames missing: {missing[:4]}")
        if beat.lost or not lock.holds():
            raise LostLock(name)                                # someone else owns this shard now
        hashes = []
        for f in frames:
            os.replace(tmp / frame_name(f), job_dir / "frames" / frame_name(f))
            hashes.append({"frame": f, "sha256": _sha256(job_dir / "frames" / frame_name(f))})
        _write_atomic(done_marker, {"shard": i, "frames": hashes, "worker": worker_id, "attempt": attempt})
        _write_atomic(attempts_dir / f"{attempt:04d}.json", dict(record, result="done", finished=time.time()))
        summary["rendered"].append(i)
    except Exception as e:                                      # retried by any worker, up to max_attempts
        _write_atomic(attempts_dir / f"{attempt:04d}.json",
                      dict(record, result="error", error=f"{type(e).__name__}: {e}", finished=time.time()))
        summary["errors"].append(f"{name} attempt {attempt}: {type(e).__name__}: {e}")
    finally:
        beat.stop_event.set()
        shutil.rmtree(tmp, ignore_errors=True)
    return True


def merge(job_dir, video: bool = True) -> Dict[str, object]:
    """Verify every frame against its shard marker and write the manifest (and a preview video)."""
    job_dir = Path(job_dir)
    job = load_job(job_dir)
    st = status(job_dir)
    if st["failed"] or st["pending"]:
        raise RuntimeError(f"job not complete: failed={st['failed']} pending={st['pending']}")
    lock = LeaseLock(job_dir / "locks" / "merge.lock", "merge-" + uuid.uuid4().hex[:6], job["lease_s"])
    if not lock.acquire():
        raise RuntimeError("another merge is running")
    try:
        frames: List[Optional[str]] = [None] * job["total_frames"]
        report = []
        for i in range(len(job["shards"])):
            marker = json.loads((job_dir / "done" / (shard_name(i) + ".json")).read_text())
            for entry in marker["frames"]:
                actual = _sha256(job_dir / "frames" / frame_name(entry["frame"]))
                if actual != entry["sha256"]:
                    raise RuntimeError(f"frame {entry['frame']} does not match its shard marker")
                frames[entry["frame"]] = actual
            attempts = sorted((job_dir / "attempts" / shard_name(i)).glob("*.json"))
            report.append({"shard": i, "worker": marker["worker"], "attempts": len(attempts),
                           "history": [json.loads(a.read_text())["result"] for a in attempts]})
        if any(f is None for f in frames):
            raise RuntimeError("missing frames")
        digest = hashlib.sha256("\n".join(frames).encode()).hexdigest()
        manifest = {"schema": "botranch.render.manifest.v1", "total_frames": job["total_frames"],
                    "fps": job["fps"], "width": job["width"], "height": job["height"],
                    "renderer": job["renderer"], "frames_sha256": frames, "manifest_sha256": digest}
        _write_atomic(job_dir / "manifest.json", manifest)
        _write_atomic(job_dir / "report.json", {"shards": report})
        if video:
            import cv2
            out = job_dir / "merged_preview.mp4"
            writer = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"mp4v"), job["fps"],
                                     (job["width"], job["height"]))
            if not writer.isOpened():
                raise RuntimeError("cannot open video writer")
            for f in range(job["total_frames"]):                 # strictly in frame order
                writer.write(cv2.imread(str(job_dir / "frames" / frame_name(f))))
            writer.release()
        return manifest
    finally:
        lock.release()
