# Milestones M1 and M2: MVP and V2

English | [日本語](00_マイルストーン.md)

| Milestone | Stage | Period | Status |
|---|---|---|---|
| **M1** | **MVP** (`01_MVP_and_V2/MVP/`) | **2026-07-20 to 2026-07-21** | **Completed** |
| **M2** | **V2** (`01_MVP_and_V2/V2/`) | **July to October 2026** | **Completed** |
| M3 | V3 ([`02_V3/`](../02_V3/00_MILESTONE.md)) | July to October 2026 | Completed |
| M4 | V4 ([`03_V4_RoCEPool/`](../03_V4_RoCEPool/00_MILESTONE.md)) | July to October 2026 | Completed |
| M5 | V5 ([`04_Physical_AI_V5/`](../04_Physical_AI_V5/00_MILESTONE.md)) | 2026-10-25 onward | Current |

Exact start and end dates of V2, V3 and V4 were not recorded; the project
history only places them between July and October 2026.

## M1: MVP

### Goal

Prove that robot joint data can be generated as a synthetic data stream and
packed into batches suitable for a memory-pool data path, with automated tests
from day one.

### Delivered

- A 3-DOF arm model (base yaw, shoulder pitch, elbow pitch; links 1.0, 0.8 and
  0.6 m) with forward kinematics.
- A synthetic trajectory generator that packs each frame's joint angles and
  Cartesian positions into an MB-level "Tensor Pack" (padded to about 1 MB)
  and simulates double buffering: compute frame *i* while fetching frame *i+1*.
- Runs inside Blender when `bpy` is available and falls back to a mock mode
  otherwise, so it works on any machine with Python and NumPy.
- A macOS installation and operating guide (in this folder, English and
  Japanese).

### Completion criteria (`MVP/test_runner.py`)

- Forward kinematics at the zero pose places the end effector at
  1.0 + 0.8 + 0.6 m.
- A Tensor Pack is at least 1 MiB and carries the frame ID and three joint
  angles.
- 100 frames are generated in under 5 seconds.

## M2: V2

### Goal

Turn the MVP into a reusable kinematics core with a visible result: a Blender
scene and a 1080p video that show the arm, its trajectory and the data
pipeline state frame by frame.

### Delivered

- `botranch_robot_core.py`: a shared core with a 3-DOF arm (links 0.50, 0.42
  and 0.34 m, 3 cm diameter), a smooth trajectory function and a pipeline
  model with A/B buffers and prefetch status per frame.
- `blender_botranch_robot_demo.py`: a Blender scene that animates the arm and
  writes a `.blend` file and a 1080p/30 FPS video.
- `render_preview_1080p.py`: a renderer that needs no Blender and draws the
  same trajectory with live telemetry panels.
- Demo video: [`V2/demo/BotRanch_V2_Demo_1080p.mp4`](V2/demo/BotRanch_V2_Demo_1080p.mp4),
  30 s at 30 FPS, rendered by `render_preview_1080p.py`.

### Completion criteria (`V2/test_runner_v2.py`)

- Link diameter is 3 cm; the zero pose reaches 1.26 m.
- Every trajectory point over 900 frames is finite.
- Buffers alternate A/B frame by frame and prefetch status is reported.
- The Blender script compiles.
- A rendered video, when present, is 1920x1080 at 30 FPS.

## How to run

```bash
python 01_MVP_and_V2/MVP/test_runner.py
python 01_MVP_and_V2/V2/test_runner_v2.py
cd 01_MVP_and_V2/V2 && ./run_all_tests.sh   # also renders the 1080p preview
```

See [V2/README_MACOS.md](V2/README_MACOS.md) for the Blender render.

## Limits at this stage

- One arm, illustrative link lengths and a scripted trajectory; no collision
  checking and no scene description.
- The Tensor Pack and double buffer are simulated in memory; no real storage
  or network path is involved.

## Carried forward

The kinematics core, the frame-by-frame pipeline state and the
"render without Blender, render with Blender" pattern are reused in V3
([M3](../02_V3/00_MILESTONE.md)), which adds a configurable arm geometry.
