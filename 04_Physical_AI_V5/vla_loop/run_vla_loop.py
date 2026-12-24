"""Closed loop: language model understands the request -> VLA policy produces actions -> deterministic gate
-> physics simulation (LIBERO / MuJoCo).

Roles:
  * The language model (Qwen via Ollama) only maps a user's request to one of the task instructions the
    VLA was trained on. It never outputs actions.
  * The VLA (SmolVLA, real pretrained weights) is the only source of actions.
  * The gate is deterministic and has the last word before an action reaches the simulator.

Groups:
  A  VLA with the benchmark's own instruction (baseline). Also calibrates the gate envelope.
  B  Qwen instruction + VLA.
  C  Qwen instruction + VLA + gate.
  D  as B, with faults injected into the action stream (no gate).
  E  as C, with the same injected faults (gate on).

Every episode is written to disk as soon as it ends; status.json is refreshed after every episode.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import time
import traceback
import urllib.request
from pathlib import Path

import numpy as np
import torch

ACTION = "action"

# Requests as a user would phrase them (Chinese), keyed by the object named in the benchmark instruction.
USER_REQUESTS = {
    "alphabet soup": "把那罐字母汤放到篮子里",
    "cream cheese": "帮我把奶油奶酪装进篮子",
    "salad dressing": "沙拉酱拿起来，放进篮子里去",
    "bbq sauce": "请把烧烤酱放进篮子",
    "ketchup": "那瓶番茄酱（ketchup），帮我收到篮子里",
    "tomato sauce": "把番茄沙司罐头放进篮子",
    "butter": "黄油放篮子里",
    "milk": "把牛奶拿起来放进篮子",
    "chocolate pudding": "巧克力布丁，放到篮子里",
    "orange juice": "麻烦把橙汁放进篮子里",
}


def now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def write_json(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    os.replace(tmp, path)


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))] if xs else None


# ---------------------------------------------------------------------------------------- language model
def task_languages(suite: str) -> list[str]:
    from libero.libero import benchmark

    s = benchmark.get_benchmark_dict()[suite]()
    return [s.get_task(i).language for i in range(s.n_tasks)]


def qwen_instruction(model: str, url: str, request: str, valid: list[str]) -> dict:
    """Ask the language model which trained instruction the user's request means. CPU only (num_gpu=0)."""
    system = ("You translate a user's request to a robot into exactly one of the instructions the robot "
              "was trained on. Choose the instruction that means the same as the request. "
              "Reply with JSON only. You never describe motions or output robot actions.")
    user = "Valid instructions:\n" + "\n".join("- " + v for v in valid) + "\n\nUser request: " + request
    schema = {"type": "object", "properties": {"instruction": {"type": "string", "enum": valid}},
              "required": ["instruction"]}
    payload = {"model": model, "stream": False, "format": schema, "keep_alive": "10m",
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
               "options": {"temperature": 0, "seed": 7, "num_gpu": 0}}
    t0 = time.perf_counter()
    req = urllib.request.Request(url + "/api/chat", data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        reply = json.loads(r.read())
    dt = time.perf_counter() - t0
    text = reply.get("message", {}).get("content", "")
    try:
        instruction = json.loads(text)["instruction"]
    except Exception:
        instruction = None
    return {"request": request, "reply": text, "instruction": instruction if instruction in valid else None,
            "seconds": round(dt, 3), "eval_count": reply.get("eval_count"),
            "eval_duration_s": (reply.get("eval_duration") or 0) / 1e9}


def qwen_unload(model: str, url: str) -> None:
    try:
        req = urllib.request.Request(url + "/api/chat", data=json.dumps(
            {"model": model, "messages": [], "keep_alive": 0}).encode(), headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=60).read()
    except Exception:
        pass


def build_instructions(args, out: Path, suite: str, task_ids: list[int]) -> dict:
    """One language-model call per task, cached on disk. Returns {task_id: record}."""
    cache = out / "qwen_instructions.json"
    done = json.loads(cache.read_text()) if cache.exists() else {}
    valid = task_languages(suite)
    for tid in task_ids:
        if str(tid) in done:
            continue
        canonical = valid[tid]
        key = next((k for k in USER_REQUESTS if k in canonical.lower()), None)
        if key is None:
            rec = {"canonical": canonical, "error": "no user request written for this task"}
        else:
            try:
                rec = qwen_instruction(args.qwen_model, args.ollama_url, USER_REQUESTS[key], valid)
                rec["canonical"] = canonical
                rec["matches_canonical"] = rec["instruction"] == canonical
            except Exception as e:
                rec = {"canonical": canonical, "error": f"{type(e).__name__}: {e}"}
        done[str(tid)] = rec
        write_json(cache, done)
        print(now(), "qwen task", tid, json.dumps(rec, ensure_ascii=False), flush=True)
    qwen_unload(args.qwen_model, args.ollama_url)
    return done


# ---------------------------------------------------------------------------------------------- the gate
def eef_of(obs) -> np.ndarray:
    """End-effector position (m) of env 0, from whichever observation layout the env emits."""
    if "robot_state" in obs:
        return np.asarray(obs["robot_state"]["eef"]["pos"], dtype=float).reshape(-1, 3)[0]
    for key in ("agent_pos", "observation.state", "state"):
        if key in obs and not isinstance(obs[key], dict):
            v = np.asarray(obs[key], dtype=float)
            return v.reshape(-1, v.shape[-1])[0][:3]
    for key, v in obs.items():
        if not isinstance(v, dict) and np.ndim(v) == 2 and np.shape(v)[-1] in (7, 8, 9):
            return np.asarray(v, dtype=float)[0][:3]
    raise KeyError(f"no end-effector state in observation; keys={list(obs)}")



class Gate:
    """Deterministic checks on one action, in simulator units (7-D: delta position, delta rotation, gripper).

    The envelope (workspace box and step-size limit) is calibrated from baseline runs and stored in a file.
    """

    def __init__(self, calibration: dict, margin_m: float) -> None:
        self.lo = np.array(calibration["eef_min"]) - margin_m
        self.hi = np.array(calibration["eef_max"]) + margin_m
        self.max_pos_step = float(calibration["max_pos_step"])
        self.max_rot_step = float(calibration["max_rot_step"])
        self.range_limit = np.array(calibration.get("range_limit", [1.0] * 7), dtype=float) + 1e-3

    def check(self, action: np.ndarray, eef_pos: np.ndarray) -> str:
        if action.shape != (7,) or not np.all(np.isfinite(action)):
            return "NOT_FINITE"
        if np.any(np.abs(action) > self.range_limit):
            return "OUT_OF_RANGE"
        if float(np.linalg.norm(action[:3])) > self.max_pos_step:
            return "POS_STEP_TOO_LARGE"
        if float(np.linalg.norm(action[3:6])) > self.max_rot_step:
            return "ROT_STEP_TOO_LARGE"
        below, above = eef_pos < self.lo, eef_pos > self.hi
        if np.any(below & (action[:3] < 0)) or np.any(above & (action[:3] > 0)):
            return "LEAVING_WORKSPACE"
        return ""


def calibrate(out: Path) -> dict | None:
    """Envelope from all baseline (group A) episodes on disk."""
    eps = [json.loads(p.read_text()) for p in sorted((out / "episodes").glob("A_*.json"))]
    eps = [e for e in eps if e.get("eef_min")]
    if not eps:
        return None
    pos = [s for e in eps for s in e["pos_step_norms"]]
    rot = [s for e in eps for s in e["rot_step_norms"]]
    cal = {"episodes": len(eps), "steps": len(pos),
           "eef_min": np.min([e["eef_min"] for e in eps], axis=0).tolist(),
           "eef_max": np.max([e["eef_max"] for e in eps], axis=0).tolist(),
           "max_pos_step": round(1.2 * max(pos), 4), "max_rot_step": round(1.2 * max(rot), 4),
           "range_limit": np.maximum(1.0, 1.2 * np.max([e.get("policy_action_abs_max", [1.0] * 7) for e in eps],
                                                       axis=0)).round(4).tolist(),
           "rule": "workspace = bounding box of baseline end-effector positions (+margin); step limits = 1.2 x "
                   "largest baseline step; per-dimension range limit = max(1, 1.2 x largest baseline |action|), commands inside it are saturated to [-1, 1]"}
    write_json(out / "gate_calibration.json", cal)
    return cal


# ------------------------------------------------------------------------------------------------ rollout
def successes_of(info, n=1):
    if "final_info" in info:
        fi = info["final_info"]
        if isinstance(fi, dict):
            v = fi.get("is_success", [False] * n)
            return v.tolist() if hasattr(v, "tolist") else [bool(v)] * n
        return [bool(i["is_success"]) if isinstance(i, dict) and "is_success" in i else False for i in fi]
    if "is_success" in info:
        v = info["is_success"]
        return v.tolist() if hasattr(v, "tolist") else [bool(v)] * n
    return [False] * n


class Runner:
    def __init__(self, args) -> None:
        from lerobot.configs.policies import PreTrainedConfig
        from lerobot.policies import make_policy, make_pre_post_processors

        self.args = args
        self.device = "cuda" if torch.cuda.is_available() and not args.cpu else "cpu"
        self.pcfg = PreTrainedConfig.from_pretrained(args.policy)
        self.pcfg.pretrained_path = Path(args.policy)
        self.pcfg.device = self.device
        if args.n_action_steps:
            self.pcfg.n_action_steps = args.n_action_steps
        self._make_policy, self._make_pp = make_policy, make_pre_post_processors
        self.policy = None

    def load(self, env_cfg) -> None:
        from lerobot.processor import bind_relative_anchor

        if self.policy is not None:
            return
        t0 = time.perf_counter()
        self.policy = self._make_policy(cfg=self.pcfg, env_cfg=env_cfg, rename_map={})
        self.policy.eval()
        self.pre, self.post = self._make_pp(
            policy_cfg=self.pcfg, pretrained_path=self.pcfg.pretrained_path,
            pretrained_revision=getattr(self.pcfg, "pretrained_revision", None),
            preprocessor_overrides={"device_processor": {"device": str(self.policy.config.device)},
                                    "rename_observations_processor": {"rename_map": {}}})
        bind_relative_anchor(self.policy, self.pre)
        self.load_s = time.perf_counter() - t0
        print(now(), f"policy loaded on {self.device} in {self.load_s:.1f}s; chunk_size={self.pcfg.chunk_size} "
                     f"n_action_steps={self.pcfg.n_action_steps} num_steps={getattr(self.pcfg, 'num_steps', None)}",
              flush=True)

    def episode(self, env, env_pre, env_post, instruction: str | None, gate: Gate | None, inject: bool,
                seed: int, max_steps: int, fault_seed: int | None = None) -> dict:
        from lerobot.envs import preprocess_observation, prepare_canonical_observation
        from lerobot.processor import policy_output_to_transition, transition_to_policy_action

        prepare = prepare_canonical_observation if env.metadata.get("canonical_observations", False) \
            else preprocess_observation
        policy, a = self.policy, self.args
        policy.reset(); self.pre.reset(); self.post.reset()
        if self.device == "cuda":
            torch.cuda.reset_peak_memory_stats()
        rng = np.random.default_rng(1000 + seed if fault_seed is None else fault_seed)
        obs, info = env.reset(seed=[seed])
        canonical = list(env.call("task_description"))[0]
        limit = min(env.call("_max_episode_steps")[0], max_steps)
        rec = {"canonical_instruction": canonical, "instruction_used": instruction or canonical, "seed": seed,
               "max_steps": limit, "infer_ms": [], "env_step_ms": [], "pre_ms": [], "pos_step_norms": [],
               "rot_step_norms": [], "gate_events": [], "injected": [], "success": False, "steps": 0,
               "error": ""}
        eef_track, consecutive_blocks, t_ep = [], 0, time.perf_counter()
        amax, rec["clamped_steps"] = np.zeros(7), 0
        try:
            for step in range(limit):
                eef = eef_of(obs)
                if step == 0 and not getattr(self, "_keys_logged", False):
                    self._keys_logged = True
                    print(now(), "obs keys", {k: (list(np.shape(v)) if not isinstance(v, dict) else sorted(v))
                                              for k, v in obs.items()}, flush=True)
                eef_track.append(eef)
                t0 = time.perf_counter()
                o = prepare(obs)
                o["task"] = [instruction or canonical]
                o = self.pre(env_pre(o))
                queued = policy.count_queued_actions() if hasattr(policy, "count_queued_actions") else None
                t1 = time.perf_counter()
                with torch.inference_mode():
                    act = transition_to_policy_action(policy_output_to_transition(policy.select_action(o)))
                if self.device == "cuda":
                    torch.cuda.synchronize()
                t2 = time.perf_counter()
                act = env_post({ACTION: self.post(act)})[ACTION]
                action = act.to("cpu").numpy().astype(np.float32)[0]
                rec["pre_ms"].append(round((t1 - t0) * 1e3, 2))
                amax = np.maximum(amax, np.abs(action))
                if step % 25 == 0:
                    write_json(Path(a.out) / "heartbeat.json", {"updated": now(), "step": step, "limit": limit,
                                                                "instruction": instruction or canonical})
                if queued in (0, None):
                    rec["infer_ms"].append(round((t2 - t1) * 1e3, 1))
                if inject and rng.random() < a.fault_rate:
                    kind = ("spike", "nan", "runaway")[int(rng.integers(3))]
                    if kind == "spike":
                        action = action * 10.0
                    elif kind == "nan":
                        action = action.copy(); action[int(rng.integers(7))] = np.nan
                    else:
                        action = action.copy(); action[:3] = np.sign(rng.standard_normal(3)) * 1.0
                    rec["injected"].append({"step": step, "kind": kind})
                if gate is not None:
                    reason = gate.check(action, eef)
                    if reason:
                        rec["gate_events"].append({"step": step, "reason": reason,
                                                   "action": [None if not math.isfinite(x) else round(float(x), 4)
                                                              for x in action]})
                        policy._queues[ACTION].clear()          # drop the rest of this chunk; re-infer next step
                        hold = np.zeros(7, dtype=np.float32); hold[6] = float(np.clip(self._last_grip, -1, 1))
                        action, consecutive_blocks = hold, consecutive_blocks + 1
                        if consecutive_blocks > a.max_consecutive_blocks:
                            rec["error"] = "GATE_ABORT"
                            break
                    else:
                        consecutive_blocks = 0
                        clipped = np.clip(action, -1.0, 1.0)     # small overshoot is saturated, not refused
                        if not np.array_equal(clipped, action):
                            rec["clamped_steps"] += 1
                        action = clipped
                if np.all(np.isfinite(action)):
                    self._last_grip = float(action[6])
                    rec["pos_step_norms"].append(round(float(np.linalg.norm(action[:3])), 4))
                    rec["rot_step_norms"].append(round(float(np.linalg.norm(action[3:6])), 4))
                t3 = time.perf_counter()
                obs, reward, terminated, truncated, info = env.step(action[None, :])
                rec["env_step_ms"].append(round((time.perf_counter() - t3) * 1e3, 1))
                rec["steps"] = step + 1
                if successes_of(info)[0]:
                    rec["success"] = True
                if bool(terminated[0]) or bool(truncated[0]):
                    break
        except Exception as e:
            rec["error"] = f"{type(e).__name__}: {e}"
            rec["traceback"] = traceback.format_exc()[-1500:]
        rec["seconds"] = round(time.perf_counter() - t_ep, 2)
        rec["policy_action_abs_max"] = amax.round(4).tolist()
        if eef_track:
            tr = np.array(eef_track)
            rec["eef_min"], rec["eef_max"] = tr.min(0).round(4).tolist(), tr.max(0).round(4).tolist()
            rec["eef_first"], rec["eef_last"] = tr[0].round(4).tolist(), tr[-1].round(4).tolist()
        if self.device == "cuda":
            rec["gpu_peak_mb"] = round(torch.cuda.max_memory_allocated() / 2 ** 20, 1)
        return rec

    _last_grip = -1.0


def summarise(out: Path) -> dict:
    rows = [json.loads(l) for l in (out / "results.jsonl").read_text().splitlines() if l.strip()] \
        if (out / "results.jsonl").exists() else []
    summary = {}
    for g in sorted({r["group"] for r in rows}):
        rs = [r for r in rows if r["group"] == g]
        infer = [x for r in rs for x in r["infer_ms"]]
        summary[g] = {
            "episodes": len(rs), "successes": sum(r["success"] for r in rs),
            "success_rate": round(sum(r["success"] for r in rs) / len(rs), 3),
            "errors": sum(bool(r["error"]) for r in rs),
            "mean_steps": round(float(np.mean([r["steps"] for r in rs])), 1),
            "infer_ms_p50": pct(infer, 0.5), "infer_ms_p95": pct(infer, 0.95), "inferences": len(infer),
            "env_step_ms_p50": pct([x for r in rs for x in r["env_step_ms"]], 0.5),
            "gate_blocks": sum(len(r["gate_events"]) for r in rs),
            "gate_reasons": {k: sum(e["reason"] == k for r in rs for e in r["gate_events"])
                             for k in sorted({e["reason"] for r in rs for e in r["gate_events"]})},
            "faults_injected": sum(len(r["injected"]) for r in rs),
            "gpu_peak_mb": max([r.get("gpu_peak_mb", 0) for r in rs]),
            "per_task": {str(t): f"{sum(r['success'] for r in rs if r['task_id'] == t)}/"
                                 f"{sum(1 for r in rs if r['task_id'] == t)}"
                         for t in sorted({r['task_id'] for r in rs})},
        }
    write_json(out / "summary.json", summary)
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--policy", default="HuggingFaceVLA/smolvla_libero")
    ap.add_argument("--suite", default="libero_object")
    ap.add_argument("--task-ids", default="0,1,2,3,4,5,6,7,8,9")
    ap.add_argument("--groups", default="A,B,C")
    ap.add_argument("--episodes", type=int, default=3)
    ap.add_argument("--max-steps", type=int, default=10000)
    ap.add_argument("--n-action-steps", type=int, default=0, help="0 keeps the checkpoint's value")
    ap.add_argument("--qwen-model", default="qwen2.5:7b")
    ap.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    ap.add_argument("--gate-margin-m", type=float, default=0.05)
    ap.add_argument("--fault-rate", type=float, default=0.03)
    ap.add_argument("--max-consecutive-blocks", type=int, default=40)
    ap.add_argument("--fault-seed-base", type=int, default=0,
                    help="0: fault sequence depends on the episode index only (main run); "
                         "otherwise a distinct sequence per (task, episode)")
    ap.add_argument("--cpu", action="store_true")
    args = ap.parse_args()
    out = Path(args.out); (out / "episodes").mkdir(parents=True, exist_ok=True)
    task_ids = [int(x) for x in args.task_ids.split(",")]
    groups = args.groups.split(",")
    print(now(), "args", vars(args), flush=True)
    print(now(), "torch", torch.__version__, "cuda", torch.cuda.is_available(),
          torch.cuda.get_device_name(0) if torch.cuda.is_available() else "", flush=True)

    from lerobot.envs import close_envs, make_env, make_env_pre_post_processors
    from lerobot.envs.configs import LiberoEnvConfig

    instructions = build_instructions(args, out, args.suite, task_ids) if set(groups) & set("BCDE") else {}
    runner = Runner(args)
    total = len(groups) * len(task_ids) * args.episodes
    done_keys = set()
    if (out / "results.jsonl").exists():
        done_keys = {(r["group"], r["task_id"], r["episode"]) for r in
                     (json.loads(l) for l in (out / "results.jsonl").read_text().splitlines() if l.strip())}
    t_start, finished = time.perf_counter(), 0
    for g in groups:
        gate = None
        if g in ("C", "E"):
            cal = calibrate(out)
            if cal is None:
                raise SystemExit("group C/E needs baseline (group A) episodes in the same output directory")
            gate = Gate(cal, args.gate_margin_m)
            print(now(), "gate calibration", json.dumps(cal), flush=True)
        for tid in task_ids:
            todo = [k for k in range(args.episodes) if (g, tid, k) not in done_keys]
            if not todo:
                finished += args.episodes
                continue
            instruction = None
            if g != "A":
                instruction = (instructions.get(str(tid)) or {}).get("instruction")
            env_cfg = LiberoEnvConfig(task=args.suite, task_ids=[tid])
            envs = make_env(env_cfg, n_envs=1, use_async_envs=False)
            env = envs[args.suite][tid]
            env_pre, env_post = make_env_pre_post_processors(env_cfg=env_cfg, policy_cfg=runner.pcfg)
            runner.load(env_cfg)
            try:
                for k in range(args.episodes):          # fresh env per (group, task): episode k = init state k
                    if g != "A" and instruction is None:
                        rec = {"success": False, "steps": 0, "error": "NO_INSTRUCTION_FROM_LANGUAGE_MODEL",
                               "infer_ms": [], "env_step_ms": [], "gate_events": [], "injected": [],
                               "pos_step_norms": [], "rot_step_norms": [], "seconds": 0}
                    elif k in todo:
                        rec = runner.episode(env, env_pre, env_post, instruction, gate, g in ("D", "E"),
                                             seed=k, max_steps=args.max_steps,
                                             fault_seed=(args.fault_seed_base + 1009 * tid + k
                                                         if args.fault_seed_base else None))
                    else:
                        env.reset(seed=[k])             # keep the init-state sequence aligned
                        continue
                    rec.update(group=g, task_id=tid, episode=k, finished=now())
                    write_json(out / "episodes" / f"{g}_t{tid:02d}_e{k:02d}.json", rec)
                    with (out / "results.jsonl").open("a") as f:
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    finished += 1
                    elapsed = time.perf_counter() - t_start
                    summary = summarise(out)
                    write_json(out / "status.json", {
                        "updated": now(), "finished_episodes": finished, "total_episodes": total,
                        "elapsed_min": round(elapsed / 60, 1),
                        "last": {"group": g, "task": tid, "episode": k, "success": rec["success"],
                                 "steps": rec["steps"], "seconds": rec.get("seconds"), "error": rec["error"],
                                 "gate_blocks": len(rec["gate_events"])},
                        "summary": {x: {"success": f"{v['successes']}/{v['episodes']}",
                                        "gate_blocks": v["gate_blocks"]} for x, v in summary.items()}})
                    print(now(), f"{g} task {tid} ep {k}: success={rec['success']} steps={rec['steps']} "
                                 f"{rec.get('seconds')}s infer_p50={pct(rec['infer_ms'], .5)}ms n_infer={len(rec['infer_ms'])} "
                                 f"env_p50={pct(rec['env_step_ms'], .5)}ms gate={len(rec['gate_events'])} "
                                 f"inj={len(rec['injected'])} err={rec['error']}", flush=True)
            finally:
                close_envs(envs)
    print(now(), "SUMMARY", json.dumps(summarise(out), indent=1), flush=True)
    print(now(), "DONE", flush=True)


if __name__ == "__main__":
    main()
