# BotRanch

English | [日本語](README.ja.md)

[![BotRanch CI](https://github.com/RoCEPool/BotRanch/actions/workflows/ci.yml/badge.svg)](https://github.com/RoCEPool/BotRanch/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

BotRanch is a robot-factory simulation and Physical AI data pipeline. You
describe a factory floor in text or by voice; BotRanch compiles the description
into a validated scene, simulates robot arms and AMRs frame by frame, checks
clearances and collisions, emits world state and synthetic sensor data, and
renders the result in Blender. Output can be written to local disk or to a
[RoCEPool](https://github.com/RoCEPool/rocepool-fs) mount.

This repository is a **Community Technology Preview**. It is an executable
engineering foundation, not a production simulator. Read
[Status and limits](#status-and-limits) before relying on any result.

## What is in the box

| Stage | Directory | What it does |
|---|---|---|
| MVP | `01_MVP_and_V2/MVP/` | 3-DOF arm data generator that runs with or without Blender (falls back to a mock `bpy`) |
| V2 | `01_MVP_and_V2/V2/` | Shared kinematics core, Blender demo scene, 1080p preview renderer |
| V3 | `02_V3/` | Faceted arm with 4-12 faces set in YAML, 360-degree camera orbit |
| V4 | `03_V4_RoCEPool/` | Four-arm control-chamber model, POSIX storage backend, RoCEPool benchmark |
| V5 | `04_Physical_AI_V5/` | Scene compiler, physical runtime, FastAPI service, web UI, Blender factory renderer |
| Data | `05_Simulation_and_Telemetry/` | Sample clearance time series |
| Docs | `06_Design_Documents_and_Business_Plan/`, `04_Physical_AI_V5/docs/` | Design documents in English and Japanese |

Each stage is self-contained and keeps its own tests, so the history of the
design can be read stage by stage. V5 is the current line of work.

## Milestones

BotRanch was built in clear stages. Each stage folder opens with a milestone
document (`00_MILESTONE.md`, Japanese edition `00_マイルストーン.md`) that states
its goal, what it delivered, the tests that define completion, its limits and
what it handed to the next stage.

| Milestone | Stage | Period | Status | Document |
|---|---|---|---|---|
| M1 | MVP | 2026-07-20 to 2026-07-21 | Completed | [01_MVP_and_V2](01_MVP_and_V2/00_MILESTONE.md) |
| M2 | V2 | July to October 2026 | Completed | [01_MVP_and_V2](01_MVP_and_V2/00_MILESTONE.md) |
| M3 | V3 | July to October 2026 | Completed | [02_V3](02_V3/00_MILESTONE.md) |
| M4 | V4 and RoCEPool integration | July to October 2026 | Completed | [03_V4_RoCEPool](03_V4_RoCEPool/00_MILESTONE.md) |
| M5 | Physical AI V5 | 2026-10-25 onward | Current | [04_Physical_AI_V5](04_Physical_AI_V5/00_MILESTONE.md) |

## How V5 works

```
description (text or voice)
        |
        v
  scene_compiler.py   ->  scene.json   (factory size, robots, AMRs, obstacles, clearance)
        |
        v
  physical_runtime.py ->  world_state.jsonl, trajectory.csv,
        |                 depth_*.npy, lidar_*.json, validation.json
        v
  factory_blender.py  ->  factory.mp4  (Blender consumes the simulated motion)
```

- **Scene compiler.** Reads factory dimensions, arm count, AMR count and the
  safety clearance from an English or Chinese description, validates them
  (floor 8-200 m by 6-200 m, 1-30 arms, 0-30 AMRs, clearance 0-3 m) and refuses
  layouts where the robot workcells do not fit.
- **Physical runtime.** Deterministic per-frame simulation with nanosecond
  timestamps. Collision checks cover robot links against other links, AMRs and
  obstacles, plus AMR-to-AMR and AMR-to-obstacle. Depth images and 360-ray
  LiDAR clouds are produced by analytic ray casting.
- **Service and UI.** `app.py` exposes `POST /api/jobs`, `GET /api/jobs/{id}`,
  file download and `POST /api/transcribe` (OpenAI speech-to-text). The web UI
  lets you record or type a description, edit the transcript, choose
  720p to 4K, 12-60 FPS, 1-120 s and 8-512 Cycles samples, then poll the job.
- **Storage.** The default backend expects a RoCEPool FUSE mount at
  `/mnt/rocepool` and fails closed if it is absent. Local output must be
  selected explicitly (`local_demo`).

## Reference implementations

Three parts of the design documents are implemented in V5 as tested software
references. Each has its own README stating what it covers and what it does not.

| Package | Implements | Stand-ins used |
|---|---|---|
| [`decode_loop/`](04_Physical_AI_V5/decode_loop/README.md) | Phase 1 continuous decoding closed loop: one submission, token loop with a constrained action grammar, versioned actions, execution gate, feedback, replanning | Table-driven policy instead of a model; simulated workstation |
| [`two_tier/`](04_Physical_AI_V5/two_tier/README.md) | Edge/cloud control plane: signed, expiring task graphs, simulation evidence, edge gate, local safety check, offline behaviour | Rule-based planners instead of the 30B and 7B models; both tiers in one process |
| [`distributed_render/`](04_Physical_AI_V5/distributed_render/README.md) | Multi-node rendering: frame shards, lease locks, retry, takeover after a crash, verified deterministic merge | Worker processes on one machine; software preview renderer |

```bash
cd 04_Physical_AI_V5
python -m decode_loop.run_cases --cycles 200
python -m two_tier.run_demo
python -m distributed_render.cli run-local /tmp/botranch_job --workers 3 --seconds 4
```

## Quick start

Python 3.12 is the version exercised in CI.

```bash
git clone https://github.com/RoCEPool/BotRanch.git
cd BotRanch
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
```

### Run a simulation without Blender

```bash
cd 04_Physical_AI_V5
python -c "from scene_compiler import compile_scene; from physical_runtime import generate; \
generate(compile_scene('20 m x 12 m factory, 5 robot arms, 3 AMR, 500 mm clearance'), 'demo_simulation', fps=30, seconds=2)"
```

This writes `scene.json`, `world_state.jsonl`, `trajectory.csv`, depth and
LiDAR samples, and `validation.json` (frame count, minimum clearance, collision
frames and the methods used) into `demo_simulation/`.

### Run the web service

```bash
cd 04_Physical_AI_V5
export BLENDER_BIN=/path/to/blender        # Blender 4.x, needed for rendering
export OPENAI_API_KEY=...                  # optional, only for voice input
export BOTRANCH_OUTPUT_ROOT=/mnt/rocepool/botranch   # default
uvicorn app:app --host 0.0.0.0 --port 8080
```

Open `http://localhost:8080`. For a machine without a RoCEPool mount, choose
**Local validation mode** in the storage menu. Browser microphone access needs
HTTPS or localhost. The API key stays on the server. Do not expose this demo
server publicly without authentication, TLS and rate limits.

### Benchmark storage on a RoCEPool mount

```bash
cd 03_V4_RoCEPool
python benchmark_storage.py --rocepool /mnt/rocepool --size-mb 16 --iterations 5
```

The benchmark writes, fsyncs, reads back and SHA-256-verifies the same data on
local disk and on the mount, and reports median MiB/s for each. It refuses to
run if the RoCEPool path is not a mountpoint. See
[ROCEPOOL_INTEGRATION.md](03_V4_RoCEPool/ROCEPOOL_INTEGRATION.md).

### Earlier stages

Each stage has its own guide: [V2](01_MVP_and_V2/V2/README_MACOS.md),
[V3](02_V3/README_MACOS_V3.md), [V4](03_V4_RoCEPool/README_MACOS_V4.md).

## Demo videos

Each stage has a 1080p reference video in its `demo/` folder.

| Stage | Video | Length |
|---|---|---|
| V2 | `01_MVP_and_V2/V2/demo/BotRanch_V2_Demo_1080p.mp4` | 30 s, 30 FPS |
| V3 | `02_V3/demo/BotRanch_V3_Demo_1080p.mp4` | 30 s, 30 FPS |
| V4 | `03_V4_RoCEPool/demo/BotRanch_V4_Demo_1080p.mp4` | 30 s, 30 FPS |
| V5 | `04_Physical_AI_V5/demo/BotRanch_V5_Telemetry_Dashboard_1080p.mp4` | 12 s, 20 FPS |

The V2, V3 and V4 videos are rendered by the preview scripts in this repository
(`render_preview_1080p.py`, `render_preview_v3.py`, `render_preview_v4.py`),
so you can reproduce them. The V5 telemetry dashboard is a visual reference for
the target dashboard; it is not produced by the V5 code, and its depth and
LiDAR panels are illustrative.

## Tests

```bash
python 01_MVP_and_V2/MVP/test_runner.py
python 01_MVP_and_V2/V2/test_runner_v2.py
python 02_V3/tests/test_runner_v3.py
python 03_V4_RoCEPool/tests/test_runner_v4.py
python 03_V4_RoCEPool/tests/test_storage_backend.py
python -m pytest -q 04_Physical_AI_V5/test_app.py 04_Physical_AI_V5/tests
```

CI runs exactly these on every push and pull request. Tests that check a
freshly rendered video are skipped unless you render one first (for example
with `02_V3/run_v3_all.sh`). None of the tests needs Blender.

## Documentation

All documents are provided in English, with Japanese editions in a `ja/`
folder next to them.

| Document | Location |
|---|---|
| Phase 1 single-model continuous decoding design | `04_Physical_AI_V5/docs/` |
| Four-corner camera 3D layout, edge inference box concept figures | `04_Physical_AI_V5/docs/` |
| 7B edge + 30B AWS two-tier architecture design | `06_Design_Documents_and_Business_Plan/` |
| Supermicro standard hardware configuration | `06_Design_Documents_and_Business_Plan/` |
| MVP macOS installation and operating guide | `01_MVP_and_V2/` |

The design documents describe the target architecture: a small real-time model
at the factory edge that holds final execution authority, a larger model in the
cloud for simulation and scheduling, and RoCEPool as the shared data plane.
The control flow of that architecture now exists here as software references
(see [Reference implementations](#reference-implementations)); the models,
the edge hardware and the multi-node deployment do not.

## Status and limits

What CI verifies: every source file compiles, and the MVP, V2, V3, V4, storage
round-trip and V5 scene-compiler, physical-runtime, API, decode-loop, two-tier
and distributed-render tests pass.

What has **not** been verified here:

- Blender headless rendering. No render is run in CI.
- A live RoCEPool mount, and RDMA or AWS EFA counters. No measured
  RoCEPool performance result is claimed.
- Multi-node operation on real nodes. Frame dispatch, worker retry, lease
  locks and deterministic merge are implemented in `distributed_render/` and
  tested with several processes on one machine, not on three nodes or on a
  RoCEPool mount. Its Blender shard mode has not been run, and the web service
  still submits single-worker jobs.
- The models and devices of the design. The decode loop and the two-tier
  control plane run rule-based stand-ins for the models against a simulated
  workstation; there is no trained model, FPGA or ASIC, network transport or
  safety PLC behind them.

Limits of the simulation itself:

- Factory geometry is synthetic and the kinematics are illustrative, not
  calibrated industrial robot models.
- Collision checking is discrete, using capsule centerlines, spheres and
  axis-aligned boxes. It is not continuous or mesh-accurate.
- Depth and LiDAR are analytic ray casts against simplified shapes, not
  Blender mesh-level sensor simulation.
- A requested clearance is a threshold that is checked and reported, not a
  guarantee of a collision-free trajectory.
- Only factory size, arm count, AMR count and clearance are read from a
  description. Detailed instructions such as assembly sequencing are not
  compiled.

More detail is in [OPEN_SOURCE_READINESS.md](OPEN_SOURCE_READINESS.md) and the
[V5 README](04_Physical_AI_V5/README.md).

## Project history

Development began in July 2026 and the project was consolidated under the
BotRanch name in November 2026. There was no original Git history: the staged
versions here are reconstructed from archived release snapshots. See
[PROJECT_HISTORY.md](00_Project_Overview/PROJECT_HISTORY.md).
`00_Project_Overview/SOURCE_MANIFEST.csv` lists the size and SHA-256 of every
file in the repository.

## Contributing

Issues and pull requests are welcome. Please keep contributions in English and
make sure the test commands above pass.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

RoCEPool, AWS, Blender, Supermicro, NVIDIA and other names belong to their
respective owners and are used here only to identify those components.
