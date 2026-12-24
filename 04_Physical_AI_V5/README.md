# BotRanch Blender V5 — Voice-to-Physical-AI Video

This extends the BotRanch V4 foundation with a new web control plane, scene compiler, physical runtime and Blender factory renderer.

## Features

- Browser microphone → OpenAI transcription → **editable text** → explicit submit.
- Select 720p/1080p/1440p/4K, 12–60 FPS, 1–120 s, Cycles samples 8–512.
- Default backend `rocepool_aws_3node` with fail-closed check for `/mnt/rocepool` mount; local demo mode must be selected explicitly.
- Parametric robot arms, six individually named joints per arm, reach circles, AMRs, shelves, benches, safety aisles, camera, Cycles PBR scene, animated keyframes.
- Per-frame `telemetry.csv` (time, minimum approximate clearance, pair, collision flag) and `world_state.json`.
- Blender rendering runs asynchronously; browser polls status and downloads outputs.

## Run

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export OPENAI_API_KEY='YOUR_KEY'  # server only; never in browser
export BLENDER_BIN=/path/to/blender
# AWS RoCEPool FUSE mount must already be active at /mnt/rocepool for default mode
uvicorn app:app --host 0.0.0.0 --port 8080
```

Open `http://localhost:8080` (or use HTTPS for remote microphone access). Browser microphone typically requires HTTPS or localhost. For local testing select **local_demo** in UI. API key is never sent to browser. Never expose this demo server publicly without auth/TLS, quotas, and rate limits.

## AWS three-node operation — integration contract

1. Deploy and verify the RoCEPool FUSE mount at `/mnt/rocepool` on **all 3 nodes**; verify mount identity, RW, durability and actual RDMA/EFA provider counters separately.
2. The web service (`app.py`) submits **single-worker Blender jobs** and shared mount output. It does not provision AWS or verify EFA. Do not infer distributed rendering from the selected backend.
3. Distributed rendering is implemented separately in [`distributed_render/`](distributed_render/README.md): frame shards, lease locks on the shared directory, retry, takeover after a worker crash and a verified deterministic merge. It is tested with several worker processes on one machine. It has not been run on three nodes or on a RoCEPool mount, and its Blender shard mode has not been run.
4. AWS L40S `g6e` instance EFA availability is SKU-dependent; verify specific type and region before purchase. RoCEPool's EFA/libfabric support and FUSE mounts must be validated on the deployed instances.

## Important limits

- Geometry is **synthetic** and kinematics illustrative, not calibrated six-axis industrial robot IK. Collision results are **joint sphere–AMR sphere approximations**, not link mesh/continuous collision detection.
- The latest telemetry dashboard is a visual **reference**, not pixel-identical output. The current renderer adds basic camera HUD labels; separate inset depth and LiDAR visualizations and per-frame dynamic HUD compositing remain future integration work. Depth/LiDAR are **not physically simulated** here.
- No actual Blender/AWS/EFA run was performed in this delivery environment. To obtain a final 4K video, run on a machine with Blender and GPU.
- Voice requires OpenAI API key and internet. Recording uses browser MediaRecorder; transcription fails clearly if key unavailable.

## V5 core update: Scene Compiler + Physical Simulation Runtime

New modules: `scene_compiler.py`, `physical_runtime.py`, `tests/test_physical.py`.
The job endpoint now compiles the editable description to `scene.json` (validated factory dimensions, robot placements, six joint constraints, workcell capacity, AMR starts, minimum safety clearance), then runs deterministic per-frame world-state simulation **before** Blender. Blender consumes the generated world-state joint/AMR positions, so its visual motions are tied to simulation output rather than an independent animation formula.

Simulation artifacts in `simulation/`:
- `scene.json`: canonical compiled scene and constraints
- `world_state.jsonl`: all robot joint positions/angles, AMR positions, synchronized nanosecond timestamps and minimum clearance per frame
- `trajectory.csv`: per-frame, per-joint positions/angles and collision status
- `depth_*.npy`: low-resolution analytic raycast range images, generated every ~3 frames per second by default
- `lidar_*.json`: analytic 360-ray point clouds, with timestamps
- `validation.json`: discrete collision statistics and method disclosure

The collision checker covers robot link capsule centerlines against other robot links, AMR spheres, and obstacle AABBs; it also covers AMR-to-AMR and AMR-to-obstacle. It is **discrete** (not continuous/swept), and the factory models are **synthetic**, not calibrated industrial CAD. The depth and LiDAR models raycast joint spheres, AMR spheres and AABB obstacles; they are **not Blender mesh-level sensor simulations**. A requested clearance is a *threshold checked and reported*, not a guarantee of collision-free trajectories. Unsupported nuanced instructions (e.g., exact assembly sequencing) are **not** semantically compiled; use the schema directly for detailed constraints. This is an executable engineering foundation, not a production-grade physical simulator.

No Blender binary or AWS RoCEPool mount is present in the authoring environment; the new core was tested with pytest, while Blender rendering and 3-node integration remain unverified.

Run standalone without Blender:
```
python -m pip install numpy pytest
python -m pytest -q tests/test_physical.py
python -c "from scene_compiler import compile_scene; from physical_runtime import generate; generate(compile_scene('20 m x 12 m factory, 5 robot arms, 3 AMR, 500 mm clearance'),'demo_simulation',fps=30,seconds=2)"
```

## Reference implementations of the design documents

- [`decode_loop/`](decode_loop/README.md): Phase 1 continuous decoding closed loop at a fixed workstation.
- [`two_tier/`](two_tier/README.md): edge/cloud control plane with signed task graphs and an edge gate.
- [`distributed_render/`](distributed_render/README.md): multi-node frame rendering over a shared directory.

Each is a tested software reference. By default the decoder and planners are rule-based stand-ins for models; `./run_real_models.sh` runs the decode loop and the two-tier flow on real models served locally by Ollama (7B-class and 30B-class) and writes `real_model_report.json`. Apart from that, the workstation is simulated, and nothing here has run on target hardware or on multiple nodes. Each README lists exactly what is covered.

## Real-model closed loop

`vla_loop/` holds the first end-to-end run with real models (Qwen2.5 7B for task understanding, SmolVLA for actions,
a deterministic gate, LIBERO/MuJoCo for execution), its test report and all recorded data. See
[`vla_loop/README.md`](vla_loop/README.md).
