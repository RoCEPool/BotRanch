from __future__ import annotations
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple
import yaml

Point=Tuple[float,float,float]

@dataclass(frozen=True)
class V4Config:
    arm_count:int; link_diameter_m:float; face_count:int; min_face_count:int; max_face_count:int
    link_lengths_m:Tuple[float,float,float]; mount_levels_m:Tuple[float,...]; mount_azimuth_deg:Tuple[float,...]
    chamber_diameter_m:float; chamber_min_diameter_m:float; chamber_max_diameter_m:float
    chamber_length_m:float; chamber_face_count:int; base_diameter_m:float; base_height_m:float
    fps:int; duration_sec:int; resolution:Tuple[int,int]; camera_orbit_degrees:float
    tensor_pack_mb:float; buffer_switch_frames:int; prefetch_depth:int

def load_config(path:str|Path)->V4Config:
    raw=yaml.safe_load(Path(path).read_text(encoding='utf-8'))
    r,c,a,p=raw['robot'],raw['control_chamber'],raw['animation'],raw['pipeline']
    faces=int(r['face_count']); cfaces=int(c.get('face_count',faces)); minf=int(r.get('min_face_count',4)); maxf=int(r.get('max_face_count',12))
    if not minf<=faces<=maxf: raise ValueError(f'robot face_count must be {minf}-{maxf}')
    if not minf<=cfaces<=maxf: raise ValueError(f'chamber face_count must be {minf}-{maxf}')
    dia=float(c['diameter_m']); mind=float(c['min_diameter_m']); maxd=float(c['max_diameter_m'])
    if not mind<=dia<=maxd: raise ValueError(f'control chamber diameter must be {mind}-{maxd} m')
    arms=int(r['arm_count']); levels=tuple(map(float,r['mount_levels_m'])); az=tuple(map(float,r['mount_azimuth_deg']))
    if arms!=4 or len(levels)!=arms or len(az)!=arms: raise ValueError('V4 requires exactly four mounts')
    if abs(float(r['link_diameter_m'])-.03)>1e-9: raise ValueError('V4 arm diameter must be 0.03 m')
    return V4Config(arms,float(r['link_diameter_m']),faces,minf,maxf,tuple(map(float,r['link_lengths_m'])),levels,az,
      dia,mind,maxd,float(c['length_m']),cfaces,float(c['base_diameter_m']),float(c['base_height_m']),
      int(a['fps']),int(a['duration_sec']),tuple(map(int,a['resolution'])),float(a['camera_orbit_degrees']),
      float(p['tensor_pack_mb']),int(p['buffer_switch_frames']),int(p['prefetch_depth']))

def facet_angles(n:int)->List[float]: return [i*360.0/n for i in range(n)]

def joint_angles(frame:int,arm:int,cfg:V4Config)->Tuple[float,float,float]:
    t=frame/cfg.fps; phase=arm*math.pi/2
    q1=math.radians(42*math.sin(2*math.pi*t/10+phase))
    q2=math.radians(28+24*math.sin(2*math.pi*t/8+phase*.65))
    q3=math.radians(-42+34*math.sin(2*math.pi*t/6+phase*.8))
    return q1,q2,q3

def arm_mount(arm:int,cfg:V4Config)->Point:
    a=math.radians(cfg.mount_azimuth_deg[arm]); radius=cfg.chamber_diameter_m/2+cfg.link_diameter_m*.52
    return radius*math.cos(a),radius*math.sin(a),cfg.base_height_m+cfg.mount_levels_m[arm]

def forward_kinematics_local(q:Tuple[float,float,float],cfg:V4Config)->List[Point]:
    q1,q2,q3=q; l1,l2,l3=cfg.link_lengths_m
    # local X points radially outward, local Z vertically upward
    p0=(0.,0.,0.); p1=(l1*math.cos(q2),0.,l1*math.sin(q2))
    p2=(p1[0]+l2*math.cos(q2+q3),0.,p1[2]+l2*math.sin(q2+q3))
    p3=(p2[0]+l3*math.cos(q2+q3*.55),0.,p2[2]+l3*math.sin(q2+q3*.55))
    out=[]
    for x,y,z in (p0,p1,p2,p3):
        out.append((x*math.cos(q1)-y*math.sin(q1),x*math.sin(q1)+y*math.cos(q1),z))
    return out

def arm_points(frame:int,arm:int,cfg:V4Config)->List[Point]:
    pts=forward_kinematics_local(joint_angles(frame,arm,cfg),cfg); m=arm_mount(arm,cfg); a=math.radians(cfg.mount_azimuth_deg[arm])
    # rotate local radial direction around chamber and translate
    return [(m[0]+x*math.cos(a)-y*math.sin(a),m[1]+x*math.sin(a)+y*math.cos(a),m[2]+z) for x,y,z in pts]

def all_arm_points(frame:int,cfg:V4Config)->List[List[Point]]: return [arm_points(frame,i,cfg) for i in range(cfg.arm_count)]

def pipeline_state(frame:int,cfg:V4Config)->Dict[str,object]:
    active=(frame//cfg.buffer_switch_frames)%2
    return {'compute_frame':frame,'fetch_frame':frame+1,'write_buffer':'A' if active==0 else 'B','ready_buffer':'B' if active==0 else 'A',
      'prefetch_queue':(frame%cfg.prefetch_depth)+1,'tensor_pack_mb':cfg.tensor_pack_mb,'throughput_fps':cfg.fps*54.2,'active_arms':cfg.arm_count}
