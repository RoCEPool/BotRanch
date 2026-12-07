# Milestone M4: V4 and RoCEPool integration

English | [日本語](00_マイルストーン.md)

| Milestone | Stage | Period | Status |
|---|---|---|---|
| M1 | MVP ([`01_MVP_and_V2/`](../01_MVP_and_V2/00_MILESTONE.md)) | 2026-07-20 to 2026-07-21 | Completed |
| M2 | V2 ([`01_MVP_and_V2/`](../01_MVP_and_V2/00_MILESTONE.md)) | July to October 2026 | Completed |
| M3 | V3 ([`02_V3/`](../02_V3/00_MILESTONE.md)) | July to October 2026 | Completed |
| **M4** | **V4** (`03_V4_RoCEPool/`) | **July to October 2026** | **Completed** |
| M5 | V5 ([`04_Physical_AI_V5/`](../04_Physical_AI_V5/00_MILESTONE.md)) | 2026-10-25 onward | Current |

Exact start and end dates of V2, V3 and V4 were not recorded; the project
history only places them between July and October 2026.

## Goal

Move from one arm to a multi-arm system, and connect the generated data to a
real storage path: a local POSIX baseline and a RoCEPool mount, measured with
the same method.

## Delivered

- A four-arm control-chamber model. Each arm is 3-DOF with links of 0.13,
  0.11 and 0.09 m and a 3 cm diameter. Two arms mount at the top (0.50 m) and
  two at mid-height (0.30 m), at 90-degree intervals.
- A 12-faced control chamber, 0.15 m in diameter (adjustable 0.15-0.50 m) and
  0.50 m long, on a fixed base. Arms and chamber accept 4-12 faces.
- `blender_botranch_robot_v4.py` and `render_preview_v4.py`: the Blender scene
  and a 1080p/30 FPS preview with XYZ status for all four arms and the
  Compute(i) + Fetch(i+1) pipeline.
- Pipeline model: a 4.74 MB Tensor Pack, buffers that switch every 15 frames,
  prefetch depth 8.
- `storage_backend.py`: a storage layer that writes with `fsync`, reads back
  and reports SHA-256, used for local disk or an already mounted RoCEPool FUSE
  filesystem.
- `benchmark_storage.py`: writes, reads and verifies the same data on local
  disk and on the RoCEPool mount and reports median MiB/s for each. It refuses
  to run if the RoCEPool path is not a mountpoint.
- Demo video: [`demo/BotRanch_V4_Demo_1080p.mp4`](demo/BotRanch_V4_Demo_1080p.mp4),
  30 s at 30 FPS, rendered by `render_preview_v4.py`.

## Completion criteria

`tests/test_runner_v4.py`:

- Four arms, 3 cm links, a 0.50 m chamber with a diameter within 0.15-0.50 m.
- Face counts 4-12 are evenly spaced; the default is 12 for arms and chamber.
- Mount heights are 0.30, 0.30, 0.50 and 0.50 m.
- All four arm trajectories are finite; the write buffer switches on schedule.
- The Blender and render scripts compile.
- A rendered video, when present, is 1920x1080 at 30 FPS and at least 29.9 s.

`tests/test_storage_backend.py`:

- Data written through the storage backend reads back byte for byte, with the
  correct size reported.

## How to run

```bash
python 03_V4_RoCEPool/tests/test_runner_v4.py
python 03_V4_RoCEPool/tests/test_storage_backend.py
cd 03_V4_RoCEPool && ./run_v4_all.sh     # renders the preview, then runs the tests
python benchmark_storage.py --rocepool /mnt/rocepool --size-mb 16 --iterations 5
```

See [README_MACOS_V4.md](README_MACOS_V4.md) and
[ROCEPOOL_INTEGRATION.md](ROCEPOOL_INTEGRATION.md).

## Limits at this stage

- The storage benchmark needs a live RoCEPool mount. No measured RoCEPool
  result is recorded in this repository, and RDMA or AWS EFA use is not
  claimed without the provider's own counters.
- The arms still follow scripted trajectories; there is no collision checking
  between them.

## Carried forward

The storage backend and its fail-closed mount check become the default output
path of V5 ([M5](../04_Physical_AI_V5/00_MILESTONE.md)), which replaces scripted
robots with a factory scene compiled from a description.
