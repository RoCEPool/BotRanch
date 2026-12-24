"""Distributed rendering: shard dispatch, lease locks, retry, takeover after a crash, deterministic merge."""
import json
import multiprocessing
import os
import pathlib
import subprocess
import sys
import time

V5 = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V5))

from distributed_render import job as jobs
from distributed_render.locks import LeaseLock, LostLock, selfcheck
from scene_compiler import compile_scene

SPEC = compile_scene("20 m x 12 m factory, 2 robot arms, 1 AMR, 300 mm clearance")
SMALL = dict(total_frames=24, shard_size=4, fps=12, width=320, height=180)


def workers(job_dir, n, fault="", ids=None):
    env = dict(os.environ, BOTRANCH_RENDER_FAULT=fault)
    return [subprocess.Popen([sys.executable, "-m", "distributed_render.cli", "worker", str(job_dir),
                              "--worker-id", (ids[i] if ids else f"w{i}")], cwd=V5, env=env,
                             stdout=subprocess.PIPE, text=True) for i in range(n)]


def finish(procs):
    out = []
    for p in procs:
        stdout, _ = p.communicate(timeout=120)
        out.append((p.returncode, json.loads(stdout) if p.returncode == 0 else None))
    return out


def test_filesystem_selfcheck(tmp_path):
    assert all(selfcheck(tmp_path).values())


def test_lock_is_exclusive_renewable_and_expires(tmp_path):
    a = LeaseLock(tmp_path / "x.lock", "a", lease_s=0.3, skew_s=0.0)
    b = LeaseLock(tmp_path / "x.lock", "b", lease_s=0.3, skew_s=0.0)
    assert a.acquire() and not b.acquire()
    time.sleep(0.2)
    a.renew()
    time.sleep(0.2)
    assert not b.acquire()                      # renewed lease is still live
    time.sleep(0.4)
    assert b.acquire() and b.took_over          # expired lease can be taken over
    try:
        a.renew()
    except LostLock:
        pass
    else:
        assert False
    a.release()                                 # a stale owner's release must not free b's lock
    assert b.holds()
    b.release()
    assert not (tmp_path / "x.lock").exists()


def _race(path, q):
    lock = LeaseLock(path, f"p{os.getpid()}", lease_s=30)
    q.put(lock.acquire())


def test_only_one_process_wins_a_lock(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    q = ctx.Queue()
    procs = [ctx.Process(target=_race, args=(str(tmp_path / "race.lock"), q)) for _ in range(6)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(60)
    assert sorted(q.get(timeout=5) for _ in procs) == [False] * 5 + [True]


def test_three_workers_split_the_job_and_merge_is_deterministic(tmp_path):
    single, multi = tmp_path / "single", tmp_path / "multi"
    jobs.plan_job(single, SPEC, **SMALL)
    jobs.run_worker(single, "solo")
    reference = jobs.merge(single)

    jobs.plan_job(multi, SPEC, **SMALL)
    results = finish(workers(multi, 3))
    assert [code for code, _ in results] == [0, 0, 0]
    rendered = sorted(s for _, summary in results for s in summary["rendered"])
    assert rendered == [0, 1, 2, 3, 4, 5]       # every shard exactly once across the workers
    manifest = jobs.merge(multi)
    assert manifest["total_frames"] == 24 and len(manifest["frames_sha256"]) == 24
    # Same frames and same manifest no matter which worker rendered which shard.
    assert manifest["manifest_sha256"] == reference["manifest_sha256"]
    assert (multi / "merged_preview.mp4").stat().st_size > 1000
    report = json.loads((multi / "report.json").read_text())["shards"]
    assert all(s["attempts"] == 1 for s in report)
    assert not list((multi / "locks").glob("shard_*.lock"))


def test_render_error_is_retried(tmp_path):
    jobs.plan_job(tmp_path / "j", SPEC, **SMALL)
    results = finish(workers(tmp_path / "j", 2, fault="error:2:1"))
    assert [code for code, _ in results] == [0, 0]
    jobs.merge(tmp_path / "j", video=False)
    report = json.loads((tmp_path / "j" / "report.json").read_text())["shards"]
    assert report[2]["history"] == ["error", "done"] and report[2]["attempts"] == 2
    assert sum(s["attempts"] for s in report) == 7


def test_crashed_worker_shard_is_taken_over_after_lease_expiry(tmp_path):
    jd = tmp_path / "j"
    jobs.plan_job(jd, SPEC, lease_s=1.5, **SMALL)
    # Whichever worker makes the first attempt on shard 1 dies after rendering, still holding the lock.
    results = finish(workers(jd, 3, fault="crash:1:1"))
    codes = sorted(code for code, _ in results)
    assert codes == [0, 0, 17]                  # one worker died, the other two finished the job
    manifest = jobs.merge(jd, video=False)
    report = json.loads((jd / "report.json").read_text())["shards"]
    assert report[1]["history"] == ["started", "done"]         # first attempt never reported back
    takeovers = [s for _, summary in results if summary for s in summary["takeovers"]]
    assert takeovers == [1]
    reference = tmp_path / "ref"
    jobs.plan_job(reference, SPEC, **SMALL)
    jobs.run_worker(reference, "solo")
    assert manifest["manifest_sha256"] == jobs.merge(reference, video=False)["manifest_sha256"]


def test_shard_fails_after_max_attempts_and_merge_refuses(tmp_path):
    jd = tmp_path / "j"
    jobs.plan_job(jd, SPEC, max_attempts=2, **SMALL)
    results = finish(workers(jd, 2, fault="error:3:1,error:3:2"))
    assert [code for code, _ in results] == [0, 0]
    st = jobs.status(jd)
    assert st["failed"] == [3] and st["pending"] == [] and len(st["done"]) == 5
    try:
        jobs.merge(jd)
    except RuntimeError as e:
        assert "not complete" in str(e)
    else:
        assert False


def test_merge_detects_a_corrupted_frame(tmp_path):
    jd = tmp_path / "j"
    jobs.plan_job(jd, SPEC, **SMALL)
    jobs.run_worker(jd, "solo")
    frame = jd / "frames" / "frame_000007.png"
    frame.write_bytes(frame.read_bytes()[:-4] + b"\x00\x00\x00\x00")
    try:
        jobs.merge(jd, video=False)
    except RuntimeError as e:
        assert "frame 7" in str(e)
    else:
        assert False


def test_stale_owner_does_not_commit_after_losing_its_lock(tmp_path):
    jd = tmp_path / "j"
    job = jobs.plan_job(jd, SPEC, lease_s=0.2, **SMALL)
    job["job_dir"] = str(jd)
    lock = LeaseLock(jd / "locks" / "shard_0000.lock", "slow", lease_s=0.2, skew_s=0.0)
    assert lock.acquire()
    time.sleep(0.5)
    thief = LeaseLock(jd / "locks" / "shard_0000.lock", "thief", lease_s=30, skew_s=0.0)
    assert thief.acquire()
    summary = {"rendered": [], "errors": [], "takeovers": []}
    jobs._work_on(jd, job, SPEC, jobs.RENDERERS["preview"](), 0, lock, "slow", summary)
    assert summary["rendered"] == [] and "LostLock" in summary["errors"][0]
    assert not (jd / "done" / "shard_0000.json").exists() and not list((jd / "frames").glob("*.png"))
    assert thief.holds()
