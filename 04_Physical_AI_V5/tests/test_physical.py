import sys, pathlib, json, numpy as np
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from scene_compiler import compile_scene
from physical_runtime import state_at, sensor_botranch, generate,seg_seg,seg_box_distance

def test_compiler():
    s=compile_scene('创建20米×12米工厂，5台机械臂，3台AMR，500毫米安全距离')
    assert len(s['robots'])==5 and len(s['amrs'])==3
    assert s['constraints']['minimum_clearance_m']==.5

def test_invalid_layout():
    try:compile_scene('8米×6米工厂，30台机械臂')
    except ValueError:return
    assert False

def test_determinism():
    s=compile_scene('20m x 12m 5 robot arms 3 AMR')
    a=state_at(s,3,30);b=state_at(s,3,30)
    assert a==b and a['timestamp_ns']==100000000
    assert len(a['robots'][0]['joint_positions_xyz_m'])==7

def test_geometry():
    a=np.array([0.,0,0]);b=np.array([1.,0,0]);c=np.array([.5,1,0]);d=np.array([.5,-1,0]);assert seg_seg(a,b,c,d)<1e-5
    assert seg_box_distance(a,b,np.array([.5,-.1,-.1]),np.array([.6,.1,.1]))<1e-5

def test_sensors_and_output(tmp_path):
    s=compile_scene('20米×12米 2台机械臂 1台AMR');st=state_at(s,0,10)
    depth,lidar=sensor_botranch(s,st)
    assert depth.shape==(36,64) and np.isfinite(depth).all()
    generate(s,tmp_path,10,.2,1)
    assert len((tmp_path/'world_state.jsonl').read_text().splitlines())==2
    assert (tmp_path/'trajectory.csv').exists() and (tmp_path/'depth_000000.npy').exists()
