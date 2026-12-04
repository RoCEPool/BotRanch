from __future__ import annotations
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple
import yaml

@dataclass(frozen=True)
class RobotConfig:
    link_diameter_m: float
    face_count: int
    min_face_count: int
    max_face_count: int
    link_lengths_m: Tuple[float, float, float]
    fps: int
    duration_sec: int
    resolution: Tuple[int, int]
    camera_orbit_degrees: float
    tensor_pack_mb: float
    buffer_switch_frames: int
    prefetch_depth: int


def load_config(path: str | Path) -> RobotConfig:
    raw = yaml.safe_load(Path(path).read_text(encoding='utf-8'))
    r, a, p = raw['robot'], raw['animation'], raw['pipeline']
    faces = int(r['face_count'])
    minf, maxf = int(r.get('min_face_count', 4)), int(r.get('max_face_count', 12))
    if not minf <= faces <= maxf:
        raise ValueError(f'face_count must be between {minf} and {maxf}, got {faces}')
    if float(r['link_diameter_m']) <= 0:
        raise ValueError('link_diameter_m must be positive')
    return RobotConfig(float(r['link_diameter_m']), faces, minf, maxf,
                       tuple(map(float, r['link_lengths_m'])), int(a['fps']),
                       int(a['duration_sec']), tuple(map(int, a['resolution'])),
                       float(a.get('camera_orbit_degrees', 360)),
                       float(p['tensor_pack_mb']), int(p['buffer_switch_frames']),
                       int(p['prefetch_depth']))


def joint_angles(frame: int, cfg: RobotConfig) -> Tuple[float, float, float]:
    t = frame / cfg.fps
    q1 = math.radians(115 * math.sin(2 * math.pi * t / 12.0))
    q2 = math.radians(35 + 28 * math.sin(2 * math.pi * t / 8.0 + 0.5))
    q3 = math.radians(-48 + 38 * math.sin(2 * math.pi * t / 6.0 + 1.2))
    return q1, q2, q3


def forward_kinematics(q: Tuple[float,float,float], cfg: RobotConfig) -> List[Tuple[float,float,float]]:
    q1,q2,q3=q; l1,l2,l3=cfg.link_lengths_m
    p0=(0.0,0.0,0.0)
    p1=(0.0,0.0,l1)
    r2=l2*math.sin(q2); z2=l1+l2*math.cos(q2)
    p2=(r2*math.cos(q1), r2*math.sin(q1), z2)
    r3=r2+l3*math.sin(q2+q3); z3=z2+l3*math.cos(q2+q3)
    p3=(r3*math.cos(q1), r3*math.sin(q1), z3)
    return [p0,p1,p2,p3]


def pipeline_state(frame: int, cfg: RobotConfig) -> Dict[str, object]:
    active=(frame//cfg.buffer_switch_frames)%2
    return {
        'compute_frame': frame,
        'fetch_frame': frame+1,
        'write_buffer': 'A' if active==0 else 'B',
        'ready_buffer': 'B' if active==0 else 'A',
        'prefetch_queue': (frame % cfg.prefetch_depth)+1,
        'tensor_pack_mb': cfg.tensor_pack_mb,
        'throughput_fps': cfg.fps * 31.7,
    }


def facet_angles(face_count: int) -> List[float]:
    return [i * 360.0 / face_count for i in range(face_count)]
