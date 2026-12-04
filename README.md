# BotRanch

[![BotRanch CI](https://github.com/RoCEPool/BotRanch/actions/workflows/ci.yml/badge.svg)](https://github.com/RoCEPool/BotRanch/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

BotRanch is a Community Technology Preview of a robot-factory simulation and
Physical AI data pipeline: robot kinematics and trajectory generation, Blender
scene construction and rendering, a scene compiler that turns a text or voice
description into a factory scene, a physical runtime that emits world state and
sensor telemetry, and a storage path that can run on a RoCEPool mount.

## Repository layout

| Directory | Contents |
|---|---|
| `00_Project_Overview/` | Project history and the SHA-256 source manifest |
| `01_MVP_and_V2/` | First 3-DOF arm prototype and the V2 demo |
| `02_V3/` | Configurable faceted arm (4-12 faces), YAML configuration |
| `03_V4_RoCEPool/` | Four-arm model, POSIX storage backend and RoCEPool benchmark |
| `04_Physical_AI_V5/` | Scene compiler, physical runtime, FastAPI service and web UI; design documents in `docs/` |
| `05_Simulation_and_Telemetry/` | Sample clearance time series |
| `06_Design_Documents_and_Business_Plan/` | Architecture design and hardware configuration (English; Japanese editions in `ja/`) |

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

python 01_MVP_and_V2/MVP/test_runner.py
python 01_MVP_and_V2/V2/test_runner_v2.py
python 02_V3/tests/test_runner_v3.py
python 03_V4_RoCEPool/tests/test_runner_v4.py
python 03_V4_RoCEPool/tests/test_storage_backend.py
python -m pytest -q 04_Physical_AI_V5/test_app.py 04_Physical_AI_V5/tests/test_physical.py
```

Python 3.12 is the version exercised in CI. Blender 4.x is needed only for the
native scene and render scripts; the tests do not require it.

## Status and limits

This is a preview, not a production system. See
[OPEN_SOURCE_READINESS.md](OPEN_SOURCE_READINESS.md) for what has been verified
and what has not. In particular: Blender headless rendering, a live RoCEPool
mount and AWS EFA counters have not been validated by this repository's CI, and
multi-node render dispatch is future work.

The historical versions here are reconstructed from archived release snapshots;
there was no original Git history. See
[00_Project_Overview/PROJECT_HISTORY.md](00_Project_Overview/PROJECT_HISTORY.md).

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
