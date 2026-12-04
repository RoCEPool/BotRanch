from pathlib import Path
import cv2, math, subprocess, json, time
import numpy as np
from botranch_robot_v3_core import load_config,joint_angles,forward_kinematics,pipeline_state
ROOT=Path(__file__).resolve().parent; cfg=load_config(ROOT/'config/robot_config.yaml')
W,H=cfg.resolution; frames=cfg.fps*cfg.duration_sec
(ROOT/'output').mkdir(exist_ok=True); raw=str(ROOT/'output/v3_preview_raw.mp4'); out=str(ROOT/'output/BotRanch_V3_Demo_1080p.mp4')
writer=cv2.VideoWriter(raw,cv2.VideoWriter_fourcc(*'mp4v'),cfg.fps,(W,H))
if not writer.isOpened(): raise SystemExit(f'cannot open video writer for {raw}')
font=cv2.FONT_HERSHEY_SIMPLEX

def project(p,orbit):
 x,y,z=p; ca,sa=math.cos(orbit),math.sin(orbit); xr=ca*x-sa*y; yr=sa*x+ca*y
 scale=650/(2.4-yr); return int(W*.42+xr*scale),int(H*.78-z*scale)

def panel(img,x,y,w,h,title):
 cv2.rectangle(img,(x,y),(x+w,y+h),(18,24,32),-1); cv2.rectangle(img,(x,y),(x+w,y+h),(80,105,125),2); cv2.putText(img,title,(x+14,y+28),font,.62,(80,220,255),1,cv2.LINE_AA)

start=time.time()
for f in range(frames):
 img=np.zeros((H,W,3),np.uint8); img[:]=(7,11,16)
 orbit=2*math.pi*f/(frames-1); q=joint_angles(f,cfg); pts=forward_kinematics(q,cfg); pp=[project(p,orbit) for p in pts]
 # grid & 360 ring
 center=(int(W*.42),int(H*.78)); cv2.ellipse(img,center,(380,105),0,0,360,(70,180,210),2)
 for i in range(cfg.face_count):
  a=2*math.pi*i/cfg.face_count; x=center[0]+int(380*math.cos(a)); y=center[1]+int(105*math.sin(a)); cv2.line(img,center,(x,y),(25,50,60),1); cv2.putText(img,f'{int(360*i/cfg.face_count)}°',(x-18,y-8),font,.42,(170,210,220),1)
 # faceted links as thick strokes + parallel highlights
 for i in range(3):
  cv2.line(img,pp[i],pp[i+1],(135,150,175),30,cv2.LINE_AA); cv2.line(img,pp[i],pp[i+1],(210,225,240),3,cv2.LINE_AA)
 for p in pp[1:]: cv2.circle(img,p,22,(60,220,120),-1); cv2.circle(img,p,15,(170,190,205),-1)
 # trajectory history
 hist=[project(forward_kinematics(joint_angles(k,cfg),cfg)[-1],orbit) for k in range(max(0,f-180),f+1,4)]
 if len(hist)>1: cv2.polylines(img,[np.array(hist)],False,(80,230,255),2)
 st=pipeline_state(f,cfg); ee=pts[-1]
 cv2.putText(img,'BotRanch V3',(28,48),font,1.25,(90,235,110),2,cv2.LINE_AA)
 cv2.putText(img,f'3-DOF | Diameter 3 cm | {cfg.face_count} faceted surfaces | 360-degree orbit',(28,78),font,.62,(210,220,230),1)
 panel(img,20,105,330,190,'REAL-TIME TELEMETRY')
 lines=[f'Frame ID: {f:04d}/{frames:04d}',f'FPS: {cfg.fps:.2f}',f'Pipeline Throughput: {st["throughput_fps"]:.1f} FPS',f'Joint1: {math.degrees(q[0]):7.2f} deg',f'Joint2: {math.degrees(q[1]):7.2f} deg',f'Joint3: {math.degrees(q[2]):7.2f} deg',f'End XYZ: {ee[0]:.3f}, {ee[1]:.3f}, {ee[2]:.3f} m']
 for j,t in enumerate(lines): cv2.putText(img,t,(36,138+j*22),font,.47,(225,232,238),1,cv2.LINE_AA)
 panel(img,1470,105,425,300,'BotRanch PIPELINE STATUS')
 lines=[f'Tensor Pack: {st["tensor_pack_mb"]:.2f} MB',f'Write Buffer: {st["write_buffer"]}',f'Ready Buffer: {st["ready_buffer"]}',f'Prefetch Queue: {st["prefetch_queue"]}/{cfg.prefetch_depth}','Prefetch: READY','Double Buffer: ACTIVE',f'Faces: {cfg.face_count} ({360/cfg.face_count:.1f} deg each)']
 for j,t in enumerate(lines): cv2.putText(img,t,(1490,145+j*34),font,.58,(100,240,150) if j>3 else (230,230,235),1,cv2.LINE_AA)
 panel(img,25,930,1870,115,'PIPELINE: Compute(i) + Fetch(i+1)')
 stages=[f'Compute({f})',f'Fetch({f+1})','Kinematics','Tensor Pack','Double Buffer','Prefetch']
 for j,t in enumerate(stages):
  x=50+j*300; cv2.rectangle(img,(x,970),(x+235,1020),(30,75,120) if j<2 else (30,45,60),-1); cv2.rectangle(img,(x,970),(x+235,1020),(80,190,245),1); cv2.putText(img,t,(x+24,1002),font,.52,(240,245,250),1)
 writer.write(img)
writer.release()
subprocess.run(['ffmpeg','-y','-loglevel','error','-i',raw,'-c:v','libx264','-preset','medium','-crf','20','-pix_fmt','yuv420p','-movflags','+faststart',out],check=True)
Path(raw).unlink(missing_ok=True)
meta={'resolution':f'{W}x{H}','fps':cfg.fps,'duration_sec':cfg.duration_sec,'frames':frames,'face_count':cfg.face_count,'diameter_m':cfg.link_diameter_m,'render_seconds':round(time.time()-start,2)}
(ROOT/'output/video_generation_result.json').write_text(json.dumps(meta,indent=2),encoding='utf-8')
print(json.dumps(meta,indent=2)); print(out)
