import math, time, json
from dataclasses import dataclass, asdict

@dataclass
class FrameState:
    frame_id:int; t:float; q1:float; q2:float; q3:float
    end_effector:tuple; tensor_pack_mb:float; active_buffer:str
    prefetch_status:str; compute_stage:str; fetch_stage:str

class RobotArm3DOF:
    def __init__(self, link_lengths=(0.50,0.42,0.34), diameter_m=0.03):
        self.link_lengths=tuple(link_lengths); self.diameter_m=diameter_m
    def forward_kinematics(self,q1,q2,q3):
        l1,l2,l3=self.link_lengths
        j0=(0.,0.,0.); j1=(0.,0.,l1)
        r2=l2*math.sin(q2); j2=(r2*math.cos(q1),r2*math.sin(q1),l1+l2*math.cos(q2))
        r3=r2+l3*math.sin(q2+q3); ee=(r3*math.cos(q1),r3*math.sin(q1),j2[2]+l3*math.cos(q2+q3))
        return {'joint_0':j0,'joint_1':j1,'joint_2':j2,'end_effector':ee}

def trajectory(frame_id,fps=30):
    t=frame_id/fps
    q1=0.75*math.sin(0.48*t)
    q2=0.48*math.cos(0.62*t)+0.10*math.sin(0.17*t)
    q3=0.72*math.sin(0.83*t+0.4)
    return q1,q2,q3

class BotRanchPipeline:
    def __init__(self,pack_mb=1.0): self.pack_mb=pack_mb
    def state(self,frame_id,t,angles,ee):
        active='A' if frame_id%2==0 else 'B'; nxt='B' if active=='A' else 'A'
        phase=frame_id%30
        prefetch='READY' if phase<22 else 'FETCHING'
        return FrameState(frame_id,t,*angles,tuple(ee),self.pack_mb,active,prefetch,
                          f'Compute({frame_id}) / Buffer {active}',f'Fetch({frame_id+1}) / Buffer {nxt}')

def build_dataset(frames=900,fps=30):
    robot=RobotArm3DOF(); pipe=BotRanchPipeline(); out=[]
    for i in range(frames):
        qs=trajectory(i,fps); pos=robot.forward_kinematics(*qs)
        out.append(asdict(pipe.state(i,i/fps,qs,pos['end_effector'])))
    return out
