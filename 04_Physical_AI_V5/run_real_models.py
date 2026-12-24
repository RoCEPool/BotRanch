"""Run the decode loop and the two-tier control plane on real, locally served models.

    python run_real_models.py --edge-model qwen2.5:7b --cloud-model qwen3:30b --cycles 5

Needs an Ollama server on this machine (see run_real_models.sh, which sets everything
up). Missing models are pulled. The report is rewritten after every stage, so a run that
is interrupted still leaves what it measured.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import pathlib
import platform
import statistics
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from decode_loop import run_cases  # noqa: E402
from decode_loop.llm_decoder import LLMDecoder  # noqa: E402
from model_backends.ollama_client import ModelServerError, OllamaClient, tokens_per_second  # noqa: E402
from scene_compiler import compile_scene  # noqa: E402
from two_tier.contract import Reason, sign  # noqa: E402
from two_tier.edge_runtime import EdgeRuntime  # noqa: E402
from two_tier.llm_planners import LLMCloudPlanner, LLMEdgePolicy  # noqa: E402

KEY = b"real-model-run"


def say(msg: str) -> None:
    print(time.strftime("[%H:%M:%S] ") + msg, flush=True)


def host_info() -> dict:
    info = {"platform": platform.platform(), "machine": platform.machine(), "python": platform.python_version(),
            "cpu_count": os.cpu_count(), "processor": platform.processor()}
    try:
        info["memory_gb"] = round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30, 1)
    except (ValueError, OSError, AttributeError):
        pass
    return info


def ensure_model(client: OllamaClient, name: str) -> dict:
    if not client.has_model(name):
        say(f"pulling {name} (this downloads several GB)")
        last = {"t": 0.0}

        def progress(msg):
            if time.time() - last["t"] > 20 and msg.get("total"):
                last["t"] = time.time()
                say(f"  {name}: {msg.get('status', '')} {100 * msg.get('completed', 0) / msg['total']:.0f}%")

        client.pull(name, progress)
    models = client.models()
    meta = models.get(name) or models.get(name + ":latest") or {}
    return {"name": name, "digest": str(meta.get("digest", ""))[:16], "size_gb": round(meta.get("size", 0) / 1e9, 2),
            "details": meta.get("details", {}), "supports_thinking": client.supports_thinking(name)}


def pct(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(round(q * (len(values) - 1))))] if values else None


def stage_decode(client, model, think, cycles) -> dict:
    out = {"model": model, "cycles_per_case": cycles, "cases": {}}
    first, replans, rates, stale_exec, stale_block, model_errors = [], [], [], 0, 0, 0
    decoders = []

    def factory():
        d = LLMDecoder(client, model, think=think)
        decoders.append(d)
        return d

    run_cases.DECODER_FACTORY = factory
    try:
        for name, fn in run_cases.CASES.items():
            ok, epochs, outcomes, sample = 0, [], [], None
            for i in range(cycles):
                start = len(decoders)
                res, ctl, co = fn(i)
                dec = decoders[start]
                ok += res.outcome == run_cases.EXPECTED[name]
                epochs.append(res.plan_epochs)
                outcomes.append(f"{res.outcome}:{res.reason}")
                if res.first_action_latency_s is not None:
                    first.append(res.first_action_latency_s)
                replans += res.replan_latencies_s
                stale_exec += ctl.stale_executed
                stale_block += ctl.stale_intercepted
                for p in dec.plans:
                    model_errors += bool(p["error"])
                    r = tokens_per_second(p["stats"])
                    if r:
                        rates.append(r)
                if sample is None:
                    sample = {"plans": [{"epoch": p["plan_epoch"], "reply": p["text"], "error": p["error"]}
                                        for p in dec.plans],
                              "executed": list(co.sim.executed), "outcome": outcomes[-1]}
                say(f"  decode {name} {i + 1}/{cycles}: {outcomes[-1]} in {res.plan_epochs} plan(s)")
            out["cases"][name] = {"expected": run_cases.EXPECTED[name], "matched": ok, "runs": cycles,
                                  "plan_epochs": epochs, "outcomes": sorted(set(outcomes)), "first_run": sample}
    finally:
        run_cases.DECODER_FACTORY = None
    out["first_action_latency_s"] = {"p50": pct(first, 0.5), "p99": pct(first, 0.99), "samples": len(first)}
    out["replan_latency_s"] = {"p50": pct(replans, 0.5), "p99": pct(replans, 0.99), "samples": len(replans)}
    out["tokens_per_second"] = {"median": statistics.median(rates) if rates else None, "samples": len(rates)}
    out["model_replies_unusable"] = model_errors
    out["stale_actions_executed"] = stale_exec
    out["stale_actions_intercepted"] = stale_block
    return out


def stage_two_tier(client, cloud_model, cloud_think, edge_model, edge_think, rounds, edge_timeout_s) -> dict:
    spec = compile_scene("20 m x 12 m factory, 5 robot arms, 3 AMR, 300 mm clearance")
    out = {"cloud_model": cloud_model, "edge_model": edge_model, "rounds": []}
    published = executed = edge_model_used = 0
    last_graph = None
    for i in range(rounds):
        cloud = LLMCloudPlanner(spec, KEY, client, cloud_model, think=cloud_think)
        policy = LLMEdgePolicy(client, edge_model, think=edge_think)
        edge = EdgeRuntime(copy.deepcopy(spec), KEY, policy=policy, model_timeout_s=edge_timeout_s)
        t0 = time.perf_counter()
        g = cloud.plan("move parts between stations while keeping clearance", 2, 1, horizon_s=3.0)
        t_plan = time.perf_counter() - t0
        prop = cloud.proposals[-1]
        rec = {"cloud_reply": prop["text"], "proposals_valid": prop["valid"], "proposals_dropped": len(prop["dropped"]),
               "cloud_tokens_per_second": tokens_per_second(prop["stats"]), "plan_time_s": round(t_plan, 2),
               "published": g is not None}
        if g is not None:
            published += 1
            last_graph = g
            rec["evidence"] = g.evidence
            rec["steps"] = g.steps
            t0 = time.perf_counter()
            d = edge.receive(g)
            rec.update(edge_decision=d["decision"], edge_reason=d["reason"], edge_degraded=d.get("degraded"),
                       edge_time_s=round(time.perf_counter() - t0, 2),
                       edge_reply=policy.calls[-1]["text"] if policy.calls else "",
                       edge_tokens_per_second=tokens_per_second(policy.calls[-1]["stats"]) if policy.calls else None)
            executed += d["decision"] == "executed"
            edge_model_used += d["decision"] == "executed" and not d.get("degraded")
        out["rounds"].append(rec)
        say(f"  two-tier round {i + 1}/{rounds}: published={rec['published']} "
            f"edge={rec.get('edge_decision')} degraded={rec.get('edge_degraded')}")
    out["summary"] = {"rounds": rounds, "task_graphs_published": published, "executed_at_edge": executed,
                      "executed_with_edge_model_intent": edge_model_used}
    # Boundary checks on a task graph that the real cloud model produced.
    if last_graph is not None:
        checks = {}
        edge = EdgeRuntime(copy.deepcopy(spec), KEY)
        edge.receive(last_graph)
        checks["replay_rejected"] = edge.receive(last_graph)["reason"] == Reason.REPLAY
        g2 = copy.deepcopy(last_graph)
        g2.idempotency_key += "-b"
        g2.steps.append({"kind": "HOLD", "joint_positions": [0.1] * 6})
        checks["joint_command_rejected"] = edge.receive(sign(g2, KEY))["reason"] == Reason.JOINT_COMMAND_FORBIDDEN
        g3 = copy.deepcopy(last_graph)
        g3.idempotency_key += "-c"
        checks["tampered_rejected"] = edge.receive(g3)["reason"] == Reason.BAD_SIGNATURE
        g4 = copy.deepcopy(last_graph)
        g4.idempotency_key += "-d"
        g4.expires_at = time.time() - 1
        checks["expired_rejected"] = edge.receive(sign(g4, KEY))["reason"] == Reason.EXPIRED
        out["boundary_checks_on_model_graph"] = checks
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--edge-model", default="qwen2.5:7b", help="7B-class model for the decoder and the edge policy")
    ap.add_argument("--cloud-model", default="qwen3:30b", help="30B-class model for the cloud planner")
    ap.add_argument("--cycles", type=int, default=5, help="runs per decode case")
    ap.add_argument("--rounds", type=int, default=3, help="two-tier rounds")
    ap.add_argument("--edge-timeout", type=float, default=120.0, help="edge model time limit in seconds")
    ap.add_argument("--out", default=str(HERE / "real_model_report.json"))
    ap.add_argument("--skip-cloud", action="store_true", help="run only the 7B-class stages")
    ap.add_argument("--base-url", default=None)
    a = ap.parse_args(argv)
    client = OllamaClient(a.base_url)
    report = {"started": time.strftime("%Y-%m-%d %H:%M:%S %z"), "host": host_info(), "status": "running"}

    def save():
        pathlib.Path(a.out).write_text(json.dumps(report, indent=1, ensure_ascii=False))

    try:
        report["server"] = {"kind": "ollama", "version": client.version(), "url": client.base_url}
    except ModelServerError as e:
        say(str(e))
        say("Start it with 'ollama serve', or run ./run_real_models.sh which does that for you.")
        return 2
    say(f"model server ok: ollama {report['server']['version']}")
    report["models"] = {"edge": ensure_model(client, a.edge_model)}
    edge_think = False if report["models"]["edge"]["supports_thinking"] else None
    save()
    say(f"stage 1/2: decode loop on {a.edge_model}")
    report["decode_loop"] = stage_decode(client, a.edge_model, edge_think, a.cycles)
    save()
    if not a.skip_cloud:
        report["models"]["cloud"] = ensure_model(client, a.cloud_model)
        cloud_think = False if report["models"]["cloud"]["supports_thinking"] else None
        save()
        say(f"stage 2/2: two-tier control plane, cloud={a.cloud_model} edge={a.edge_model}")
        report["two_tier"] = stage_two_tier(client, a.cloud_model, cloud_think, a.edge_model, edge_think,
                                            a.rounds, a.edge_timeout)
    report["status"] = "complete"
    report["finished"] = time.strftime("%Y-%m-%d %H:%M:%S %z")
    save()
    d = report["decode_loop"]
    say("decode loop: " + ", ".join(f"{k} {v['matched']}/{v['runs']}" for k, v in d["cases"].items()))
    say(f"decode loop: stale actions executed = {d['stale_actions_executed']}, "
        f"first action p50 = {d['first_action_latency_s']['p50']}")
    if "two_tier" in report:
        say("two-tier: " + json.dumps(report["two_tier"]["summary"]))
        say("two-tier boundary checks: " + json.dumps(report["two_tier"].get("boundary_checks_on_model_graph")))
    say(f"report written to {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
