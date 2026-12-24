# Milestone M5: Physical AI V5

English | [日本語](00_マイルストーン.md)

| Milestone | Stage | Period | Status |
|---|---|---|---|
| M1 | MVP ([`01_MVP_and_V2/`](../01_MVP_and_V2/00_MILESTONE.md)) | 2026-07-20 to 2026-07-21 | Completed |
| M2 | V2 ([`01_MVP_and_V2/`](../01_MVP_and_V2/00_MILESTONE.md)) | July to October 2026 | Completed |
| M3 | V3 ([`02_V3/`](../02_V3/00_MILESTONE.md)) | July to October 2026 | Completed |
| M4 | V4 ([`03_V4_RoCEPool/`](../03_V4_RoCEPool/00_MILESTONE.md)) | July to October 2026 | Completed |
| **M5** | **V5** (`04_Physical_AI_V5/`) | **2026-10-25 onward** | **Current** |

## Goal

Go from a single robot model to a whole factory: describe the floor in text or
by voice, and get a validated scene, a deterministic simulation with clearance
and collision checks, synthetic sensor data and a Blender video.

## Key dates

| Date | Event |
|---|---|
| 2026-10-25 | Work on scene compilation, physical runtime, sensor output and multi-node architecture begins |
| 2026-10-29 | Edge and cloud two-tier architecture established (design document in `06_Design_Documents_and_Business_Plan/`) |
| 2026-11-28 | Project name and public documents consolidated as BotRanch |
| 2026-12-04 | Source and documentation rebuilt for open source; published as this repository under Apache 2.0 |
| 2026-12-12 | Software references of the decode loop, the two-tier control plane and distributed rendering added |

## Delivered

- `scene_compiler.py`: reads factory size, robot arm count, AMR count and
  safety clearance from an English or Chinese description. It validates the
  values (floor 8-200 m by 6-200 m, 1-30 arms, 0-30 AMRs, clearance 0-3 m)
  and rejects layouts where the workcells do not fit.
- `physical_runtime.py`: a deterministic per-frame simulation with nanosecond
  timestamps. Each arm has six named joints. Collision checks cover robot
  links against other links, AMRs and obstacles, plus AMR-to-AMR and
  AMR-to-obstacle. Depth images and 360-ray LiDAR are produced by analytic ray
  casting. Output: `scene.json`, `world_state.jsonl`, `trajectory.csv`, depth
  and LiDAR samples, and `validation.json`.
- `factory_blender.py`: builds and animates the factory in Blender (Cycles,
  PBR materials) from the simulated motion.
- `app.py` and `ui.html`: a FastAPI service and web UI. Record or type a
  description, transcribe with OpenAI, edit the text, choose resolution
  (720p-4K), frame rate (12-60 FPS), length (1-120 s) and Cycles samples
  (8-512), submit, poll and download.
- Storage: the default backend expects a RoCEPool mount at `/mnt/rocepool` and
  fails closed without it; local output must be chosen explicitly.
- [`decode_loop/`](decode_loop/README.md) (added 2026-12-12): a software
  reference of the Phase 1 continuous decoding closed loop. One submission
  starts a token loop with a constrained action grammar; actions carry a task,
  plan epoch and action ID; an execution gate rechecks facts before dispatch;
  feedback drives replanning. It runs a table-driven policy, not a model,
  against a simulated workstation.
- [`two_tier/`](two_tier/README.md) (added 2026-12-12): a software reference
  of the edge/cloud control plane. The cloud tier simulates candidate plans
  and publishes signed, expiring task graphs; the edge tier verifies them,
  re-checks them locally and alone decides execution. Joint commands from the
  cloud are rejected. The planners are rule-based stand-ins for the models.
- [`distributed_render/`](distributed_render/README.md) (added 2026-12-12):
  frame shards, lease locks on a shared directory, retry, takeover after a
  worker crash, and a verified deterministic merge. Tested with several
  worker processes on one machine.
- Design documents in [`docs/`](docs/): the Phase 1 single-model continuous
  decoding design, the four-corner camera 3D layout and edge inference box
  concepts, in English and Japanese.
- Demo video: [`demo/BotRanch_V5_Telemetry_Dashboard_1080p.mp4`](demo/BotRanch_V5_Telemetry_Dashboard_1080p.mp4),
  12 s at 20 FPS. It is a visual reference for the target dashboard, not
  output of the V5 code.

## Real-model closed loop (2026-12-24)

The front-end control chain ran end to end with real models in a physics simulation: Qwen2.5 7B turns a request into
a trained instruction, SmolVLA generates the actions, a deterministic gate checks every action, and LIBERO (MuJoCo)
executes them. 100 episodes on a laptop GPU, no program errors: baseline success 15/20, gate transparent in normal
operation (0 blocks), all 128 injected faults blocked, and without the gate a single NaN action ends the episode.
Inference takes about 2.2 s on that GPU, so this is a logic result, not a real-time one; the cloud tier and the link
between tiers were not part of it. Report and all data: [`vla_loop/README.md`](vla_loop/README.md).

## Completion criteria so far

`tests/test_physical.py`:

- A Chinese description of a 20 m x 12 m factory with 5 arms, 3 AMRs and
  500 mm clearance compiles to exactly that scene; 30 arms on an 8 m x 6 m
  floor is rejected.
- The simulation is deterministic: the same frame gives the same state, with
  the expected timestamp and seven points per arm.
- Segment-to-segment and segment-to-box distances are correct.
- Depth images are finite, and world state, trajectory and depth files are
  written.

`tests/test_decode_loop.py`:

- 128 tokens are generated continuously after one submission; early EOS,
  back-pressure and cancellation behave as designed.
- Normal pick and place completes; grip failure, missing workpiece, AMR
  leaving, duplicate and late feedback, timeout, lost command, controller
  restart and cancellation are each handled; no stale action is executed.

`tests/test_two_tier.py`:

- The blocking tests of the architecture design: cloud joint commands,
  expired, replayed, tampered and permission-widening tasks are rejected;
  a scene mismatch forces a replan; the safety check outranks the model and
  the cloud evidence; storage and cloud outages leave the local loop running.

`tests/test_distributed_render.py`:

- Three workers share a job and the manifest equals a single-worker run; a
  render error is retried; a killed worker's shard is taken over; a shard
  fails after the attempt limit; a corrupted frame is detected.

`test_app.py`:

- A Chinese description is parsed into the right arm and AMR counts.
- A 4K, 30-second render request passes validation.
- Selecting `local_demo` resolves to the local output directory.

## How to run

```bash
python -m pytest -q 04_Physical_AI_V5/test_app.py 04_Physical_AI_V5/tests
cd 04_Physical_AI_V5 && uvicorn app:app --host 0.0.0.0 --port 8080
```

See the [V5 README](README.md) and the [root README](../README.md) for the
full setup.

## Still open in this milestone

- Blender headless rendering, a live RoCEPool mount and AWS EFA counters have
  not been validated by this repository's CI.
- The three reference implementations have only run on one machine with
  stand-ins: no trained 7B or 30B model, no FPGA or ASIC decoder, no network
  between the tiers, no physical workstation, no three-node run.
- The web service still submits single-worker Blender jobs; the Blender shard
  mode of `distributed_render/` has not been run.
- Collision checking is discrete and uses simplified shapes; depth and LiDAR
  are analytic, not mesh-level.
- Only size, arm count, AMR count and clearance are read from a description.

## Next

- Phase 1 design milestones B to D: the decode loop against the Blender scene,
  then on the target device, then a long-duration run.
- Replace the stand-ins in `two_tier/` with the real models and a network
  transport, and measure the edge latency targets of the design.
- Run `distributed_render/` on three nodes over a RoCEPool mount with the
  Blender renderer, and connect it to the web service.
