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

`test_app.py`:

- A Chinese description is parsed into the right arm and AMR counts.
- A 4K, 30-second render request passes validation.
- Selecting `local_demo` resolves to the local output directory.

## How to run

```bash
python -m pytest -q 04_Physical_AI_V5/test_app.py 04_Physical_AI_V5/tests/test_physical.py
cd 04_Physical_AI_V5 && uvicorn app:app --host 0.0.0.0 --port 8080
```

See the [V5 README](README.md) and the [root README](../README.md) for the
full setup.

## Still open in this milestone

- Blender headless rendering, a live RoCEPool mount and AWS EFA counters have
  not been validated by this repository's CI.
- V5 runs single-worker Blender jobs. Three-node frame dispatch, worker retry,
  distributed locking and deterministic merge are not implemented.
- Collision checking is discrete and uses simplified shapes; depth and LiDAR
  are analytic, not mesh-level.
- Only size, arm count, AMR count and clearance are read from a description.

## Next

The design documents set the direction after this milestone: the Phase 1
continuous decoding loop at a fixed workstation (`docs/`), and the two-tier
architecture with a small real-time model at the edge and a larger model in
the cloud for simulation and scheduling
(`06_Design_Documents_and_Business_Plan/`). These are designs; they are not
implemented in this repository yet.
