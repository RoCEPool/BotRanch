"""Frame renderers. A renderer turns a list of frame indices into ``frame_NNNNNN.png`` files."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
from pathlib import Path
from typing import Dict, List

import cv2
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from physical_runtime import state_at  # noqa: E402


def frame_name(index: int) -> str:
    return f"frame_{index:06d}.png"


class PreviewRenderer:
    """Deterministic top-down software render of the simulated world state. Needs no Blender or GPU."""

    def render(self, job: Dict[str, object], spec: Dict[str, object], frames: List[int], out_dir: Path) -> None:
        w, h, fps = int(job["width"]), int(job["height"]), int(job["fps"])
        fw, fd = spec["factory_m"][0], spec["factory_m"][1]
        scale = min((w - 40) / fw, (h - 70) / fd)
        ox, oy = (w - fw * scale) / 2, 50 + (h - 70 - fd * scale) / 2

        def px(p):
            return int(round(ox + p[0] * scale)), int(round(oy + (fd - p[1]) * scale))

        base = np.full((h, w, 3), (24, 20, 16), np.uint8)
        cv2.rectangle(base, px((0, fd)), px((fw, 0)), (90, 90, 90), 1)
        for obs in spec["obstacles"]:
            cv2.rectangle(base, px((obs["min_xyz_m"][0], obs["max_xyz_m"][1])),
                          px((obs["max_xyz_m"][0], obs["min_xyz_m"][1])), (70, 110, 150), -1)
        for index in frames:
            st = state_at(spec, index, fps)
            img = base.copy()
            for r in st["robots"]:
                pts = np.array([px(p) for p in r["joint_positions_xyz_m"]], np.int32)
                cv2.polylines(img, [pts], False, (60, 200, 255), 2)
                for p in pts:
                    cv2.circle(img, tuple(int(v) for v in p), 3, (255, 255, 255), -1)
            for a in st["amrs"]:
                cv2.circle(img, px(a["xyz_m"]), max(2, int(a["radius_m"] * scale)), (90, 220, 120), 2)
            c = st["collision"]
            text = f"frame {index:06d}  t={st['sim_time_s']:.3f}s  min clearance {c['minimum_clearance_m']:.3f} m"
            cv2.putText(img, text, (16, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (230, 230, 230), 1, cv2.LINE_8)
            if not cv2.imwrite(str(out_dir / frame_name(index)), img):
                raise RuntimeError(f"could not write frame {index}")


class BlenderRenderer:
    """Renders a contiguous shard with ``factory_blender.py``. Written against Blender 4.x; not yet validated."""

    def render(self, job: Dict[str, object], spec: Dict[str, object], frames: List[int], out_dir: Path) -> None:
        if frames != list(range(frames[0], frames[-1] + 1)):
            raise ValueError("BlenderRenderer needs a contiguous frame range")
        script = pathlib.Path(__file__).resolve().parents[1] / "factory_blender.py"
        config = Path(job["job_dir"]) / "config.json"
        cmd = [os.getenv("BLENDER_BIN", "blender"), "--background", "--python", str(script), "--",
               "--config", str(config), "--output", str(out_dir), "--frames-dir", str(out_dir),
               "--frame-start", str(frames[0]), "--frame-end", str(frames[-1])]
        with (out_dir / "render.log").open("w") as log:
            code = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=False).returncode
        if code:
            raise RuntimeError(f"Blender exited {code}")
        for index in frames:                                   # Blender frames are 1-based
            src = out_dir / f"blender_{index + 1:06d}.png"
            if not src.exists():
                raise RuntimeError(f"Blender did not write frame {index}")
            os.replace(src, out_dir / frame_name(index))


RENDERERS = {"preview": PreviewRenderer, "blender": BlenderRenderer}
