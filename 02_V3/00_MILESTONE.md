# Milestone M3: V3

English | [日本語](00_マイルストーン.md)

| Milestone | Stage | Period | Status |
|---|---|---|---|
| M1 | MVP ([`01_MVP_and_V2/`](../01_MVP_and_V2/00_MILESTONE.md)) | 2026-07-20 to 2026-07-21 | Completed |
| M2 | V2 ([`01_MVP_and_V2/`](../01_MVP_and_V2/00_MILESTONE.md)) | July to October 2026 | Completed |
| **M3** | **V3** (`02_V3/`) | **July to October 2026** | **Completed** |
| M4 | V4 ([`03_V4_RoCEPool/`](../03_V4_RoCEPool/00_MILESTONE.md)) | July to October 2026 | Completed |
| M5 | V5 ([`04_Physical_AI_V5/`](../04_Physical_AI_V5/00_MILESTONE.md)) | 2026-10-25 onward | Current |

Exact start and end dates of V2, V3 and V4 were not recorded; the project
history only places them between July and October 2026.

## Goal

Make the robot geometry configurable instead of hard-coded, and show the
model from every side, so that the same code can produce different robot
variants for synthetic data.

## Delivered

- `config/robot_config.yaml`: the robot, animation, pipeline and render
  settings in one file. The arm has links of 0.42, 0.36 and 0.28 m and a
  3 cm diameter.
- A faceted arm: each link is a prism with 4 to 12 equal flat faces, 12 by
  default (30 degrees per face). Values outside 4-12 are rejected.
- `blender_botranch_robot_v3.py`: builds the faceted arm in Blender
  (`vertices=face_count`), animates it, and renders with EEVEE while the camera
  orbits 360 degrees so every face is visible.
- `render_preview_v3.py`: a 1080p/30 FPS preview without Blender, with
  telemetry, pipeline status and an orbit scale.
- Pipeline model: a 2.37 MB Tensor Pack, write/ready buffers that switch every
  15 frames, prefetch depth 4.
- Demo video: [`demo/BotRanch_V3_Demo_1080p.mp4`](demo/BotRanch_V3_Demo_1080p.mp4),
  30 s at 30 FPS, rendered by `render_preview_v3.py`.

## Completion criteria (`tests/test_runner_v3.py`)

- Link diameter is 3 cm and the face count is within 4-12.
- The default 12 faces are evenly spaced at 30 degrees.
- Every joint position over the trajectory is finite.
- The write buffer switches after `buffer_switch_frames`.
- The Blender script compiles.
- A rendered video, when present, is 1920x1080 at 30 FPS.

## How to run

```bash
python 02_V3/tests/test_runner_v3.py
cd 02_V3 && ./run_v3_all.sh     # renders the preview, then runs the tests
```

See [README_MACOS_V3.md](README_MACOS_V3.md) for the Blender model and render.

## Limits at this stage

- Still a single arm with a scripted trajectory and no collision checking.
- Pipeline figures (pack size, buffer switch, prefetch) are modelled values,
  not measurements of a storage system.

## Carried forward

The YAML configuration, the face-count validation and the orbiting camera are
reused in V4 ([M4](../03_V4_RoCEPool/00_MILESTONE.md)), which scales to four arms
on a control chamber and adds a real storage path.
