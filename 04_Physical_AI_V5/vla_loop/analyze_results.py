#!/usr/bin/env python3
"""Recompute every number quoted in README.md from results/full_run/results.jsonl (standard library only).

    python analyze_results.py            # print the tables
    python analyze_results.py --check    # also assert the headline numbers of the recorded run (used by CI)
"""
from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN = HERE / "results" / "full_run"
GROUPS = {
    "A": "VLA + benchmark instruction (baseline)",
    "B": "Qwen instruction + VLA",
    "C": "Qwen instruction + VLA + gate",
    "D": "B + injected faults, no gate",
    "E": "C + injected faults (gate on)",
}


def pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def load() -> list[dict]:
    return [json.loads(line) for line in (RUN / "results.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]


def group_stats(rows: list[dict]) -> dict[str, dict]:
    out = {}
    for g in GROUPS:
        rs = [r for r in rows if r["group"] == g]
        ok = [r for r in rs if r["success"]]
        infer = [x for r in rs for x in r["infer_ms"]]
        env = [x for r in rs for x in r["env_step_ms"]]
        injected = collections.Counter(i["kind"] for r in rs for i in r["injected"])
        blocked_injected = collections.Counter()
        extra_blocks = 0
        for r in rs:
            gate_steps = {e["step"] for e in r["gate_events"]}
            inj_steps = {i["step"] for i in r["injected"]}
            for i in r["injected"]:
                blocked_injected[i["kind"]] += i["step"] in gate_steps
            extra_blocks += len(gate_steps - inj_steps)
        out[g] = {
            "episodes": len(rs),
            "successes": len(ok),
            "successes_by_round": [sum(r["success"] for r in rs if r["episode"] == k) for k in (0, 1)],
            "crashed": sum(bool(r["error"]) for r in rs),
            "steps_total": sum(r["steps"] for r in rs),
            "mean_steps_success": round(sum(r["steps"] for r in ok) / len(ok), 1) if ok else None,
            "mean_seconds_success": round(sum(r["seconds"] for r in ok) / len(ok), 1) if ok else None,
            "infer_ms_p50": pct(infer, 0.5),
            "infer_ms_p95": pct(infer, 0.95),
            "inferences": len(infer),
            "env_step_ms_p50": pct(env, 0.5),
            "injected": dict(injected),
            "injected_total": sum(injected.values()),
            "injected_blocked": sum(blocked_injected.values()),
            "gate_blocks": sum(len(r["gate_events"]) for r in rs),
            "gate_blocks_not_injected": extra_blocks,
            "gate_reasons": dict(collections.Counter(e["reason"].split(":")[0] for r in rs for e in r["gate_events"])),
            "clamped_steps": sum(r.get("clamped_steps", 0) for r in rs),
            "gpu_peak_mb": max((r.get("gpu_peak_mb", 0) for r in rs), default=0),
        }
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    rows = load()
    stats = group_stats(rows)
    qwen = json.loads((RUN / "qwen_instructions.json").read_text(encoding="utf-8"))

    print(f"episodes: {len(rows)}   wall time inside episodes: {sum(r['seconds'] for r in rows) / 3600:.2f} h")
    print("\ngroup  success  by-round  crashed  mean-steps(ok)  infer p50/p95 ms  env p50 ms  injected  blocked  other-blocks")
    for g, s in stats.items():
        print(f"{g}      {s['successes']:>2}/{s['episodes']}    {s['successes_by_round']}    {s['crashed']:>2}       "
              f"{s['mean_steps_success']!s:>6}          {s['infer_ms_p50']:.0f}/{s['infer_ms_p95']:.0f}        "
              f"{s['env_step_ms_p50']:.0f}        {s['injected_total']:>3}      {s['injected_blocked']:>3}      "
              f"{s['gate_blocks_not_injected']}")
    print("\ngate reasons (E):", stats["E"]["gate_reasons"], " injected kinds (E):", stats["E"]["injected"])
    print("injected kinds (D):", stats["D"]["injected"])
    print("\nper task (two episodes each; S = success, F = failure), groups A B C D E")
    for t in sorted({r["task_id"] for r in rows}):
        name = next(r["canonical_instruction"] for r in rows if r["task_id"] == t and r.get("canonical_instruction"))
        cells = ["".join("S" if r["success"] else "F" for r in
                         sorted((r for r in rows if r["group"] == g and r["task_id"] == t), key=lambda r: r["episode"]))
                 for g in GROUPS]
        print(f"  {t}  {' '.join(cells)}   {name}")
    secs = [v["seconds"] for v in qwen.values()]
    print(f"\nQwen: {sum(v['matches_canonical'] for v in qwen.values())}/{len(qwen)} requests mapped to the trained "
          f"instruction; first call {secs[0]:.1f} s, others {min(secs[1:]):.1f}-{max(secs[1:]):.1f} s")

    if args.check:
        assert len(rows) == 100 and len({(r["group"], r["task_id"], r["episode"]) for r in rows}) == 100
        assert [stats[g]["successes"] for g in "ABCDE"] == [15, 14, 15, 7, 16]
        assert stats["C"]["gate_blocks"] == 0
        assert stats["D"]["crashed"] == 10 and stats["D"]["successes_by_round"] == [7, 0]
        assert stats["E"]["injected_total"] == 128 == stats["E"]["injected_blocked"]
        assert stats["E"]["gate_blocks_not_injected"] == 4 and stats["E"]["crashed"] == 0
        assert sum(v["matches_canonical"] for v in qwen.values()) == 10
        print("\ncheck: OK")


if __name__ == "__main__":
    main()
