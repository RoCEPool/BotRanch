from pathlib import Path
import cv2,math,subprocess,json,time
import numpy as np
from botranch_robot_v4_core import load_config,all_arm_points,joint_angles,pipeline_state,facet_angles
ROOT=Path(__file__).resolve().parent; cfg=load_config(ROOT/'config/robot_config_v4.yaml')
W,H=cfg.resolution; frames=cfg.fps*cfg.duration_sec; (ROOT/'output').mkdir(exist_ok=True); raw=str(ROOT/'output/v4_raw.mp4'); out=str(ROOT/'output/BotRanch_V4_Demo_1080p.mp4')
writer=cv2.VideoWriter(raw,cv2.VideoWriter_fourcc(*'mp4v'),cfg.fps,(W,H)); font=cv2.FONT_HERSHEY_SIMPLEX
if not writer.isOpened(): raise SystemExit(f'cannot open video writer for {raw}')

def project(p,orbit):
 x,y,z=p; ca,sa=math.cos(orbit),math.sin(orbit); xr=ca*x-sa*y; yr=sa*x+ca*y; sc=980/(1.75-yr); return int(W*.48+xr*sc),int(H*.84-z*sc)
def panel(img,x,y,w,h,title):
 cv2.rectangle(img,(x,y),(x+w,y+h),(17,24,33),-1); cv2.rectangle(img,(x,y),(x+w,y+h),(70,110,135),2); cv2.putText(img,title,(x+14,y+28),font,.60,(85,225,255),1,cv2.LINE_AA)
def poly_cylinder(img,z0,z1,r,orbit,color,th=2):
 top=[]; bot=[]
 for a in facet_angles(cfg.chamber_face_count):
  ar=math.radians(a); top.append(project((r*math.cos(ar),r*math.sin(ar),z1),orbit)); bot.append(project((r*math.cos(ar),r*math.sin(ar),z0),orbit))
 cv2.polylines(img,[np.array(top)],True,color,th,cv2.LINE_AA); cv2.polylines(img,[np.array(bot)],True,color,th,cv2.LINE_AA)
 for i in range(len(top)): cv2.line(img,bot[i],top[i],color,1,cv2.LINE_AA)
start=time.time()
for f in range(frames):
 img=np.zeros((H,W,3),np.uint8); img[:]=(6,10,16); orbit=2*math.pi*f/max(1,frames-1)
 # floor ring and 12 radial facets
 ctr=project((0,0,0),orbit); cv2.ellipse(img,ctr,(430,115),0,0,360,(55,155,190),2)
 for a in facet_angles(cfg.face_count):
  ar=math.radians(a); p=project((.33*math.cos(ar),.33*math.sin(ar),0),orbit); cv2.line(img,ctr,p,(22,48,60),1)
 # base + chamber facets
 poly_cylinder(img,0,cfg.base_height_m,cfg.base_diameter_m/2,orbit,(75,90,105),3)
 poly_cylinder(img,cfg.base_height_m,cfg.base_height_m+cfg.chamber_length_m,cfg.chamber_diameter_m/2,orbit,(145,165,190),2)
 # arms and paths
 allp=all_arm_points(f,cfg)
 armcols=[(90,230,120),(100,190,255),(255,190,80),(220,110,255)]
 for arm,pts in enumerate(allp):
  pp=[project(p,orbit) for p in pts]
  for i in range(3): cv2.line(img,pp[i],pp[i+1],(150,165,190),22,cv2.LINE_AA); cv2.line(img,pp[i],pp[i+1],armcols[arm],3,cv2.LINE_AA)
  for p in pp: cv2.circle(img,p,13,armcols[arm],-1); cv2.circle(img,p,8,(185,200,215),-1)
  hist=[project(all_arm_points(k,cfg)[arm][-1],orbit) for k in range(max(0,f-150),f+1,5)]
  if len(hist)>1: cv2.polylines(img,[np.array(hist)],False,armcols[arm],2,cv2.LINE_AA)
 st=pipeline_state(f,cfg)
 cv2.putText(img,'BotRanch V4',(28,48),font,1.18,(95,235,110),2,cv2.LINE_AA)
 cv2.putText(img,f'4 x 3-DOF Arms | Arm Diameter 3 cm | Chamber {cfg.chamber_diameter_m*100:.0f} x {cfg.chamber_length_m*100:.0f} cm | {cfg.face_count} Faces | 360 Orbit',(28,78),font,.57,(215,225,235),1)
 panel(img,20,105,390,305,'SYSTEM TELEMETRY')
 texts=[f'Frame ID: {f:04d}/{frames:04d}',f'FPS: {cfg.fps:.2f}',f'Pipeline Throughput: {st["throughput_fps"]:.1f} FPS',f'Active Arms: {cfg.arm_count}',f'Arm Faces: {cfg.face_count} ({360/cfg.face_count:.1f} deg)',f'Chamber Faces: {cfg.chamber_face_count}',f'Chamber Diameter: {cfg.chamber_diameter_m*100:.1f} cm',f'Chamber Length: {cfg.chamber_length_m*100:.1f} cm']
 for j,t in enumerate(texts): cv2.putText(img,t,(36,140+j*31),font,.49,(230,235,240),1,cv2.LINE_AA)
 panel(img,1480,105,410,430,'4-ARM JOINT / XYZ STATUS')
 y=145
 for arm,pts in enumerate(allp):
  q=joint_angles(f,arm,cfg); ee=pts[-1]; col=armcols[arm]
  cv2.putText(img,f'ARM {arm+1}',(1500,y),font,.58,col,2,cv2.LINE_AA); y+=27
  cv2.putText(img,f'J1/J2/J3: {math.degrees(q[0]):.1f} / {math.degrees(q[1]):.1f} / {math.degrees(q[2]):.1f}',(1500,y),font,.42,(230,235,240),1); y+=24
  cv2.putText(img,f'XYZ: {ee[0]:+.3f}, {ee[1]:+.3f}, {ee[2]:+.3f} m',(1500,y),font,.42,(230,235,240),1); y+=41
 panel(img,1480,555,410,250,'BotRanch PIPELINE STATUS')
 lines=[f'Tensor Pack: {st["tensor_pack_mb"]:.2f} MB',f'Write / Ready: {st["write_buffer"]} / {st["ready_buffer"]}',f'Prefetch Queue: {st["prefetch_queue"]}/{cfg.prefetch_depth}','Double Buffer: ACTIVE','Prefetch: READY']
 for j,t in enumerate(lines): cv2.putText(img,t,(1500,595+j*38),font,.54,(100,240,150) if j>=3 else (230,235,240),1,cv2.LINE_AA)
 panel(img,25,925,1870,120,'PIPELINE: Compute(i) + Fetch(i+1)')
 stages=[f'Compute({f})',f'Fetch({f+1})','4-Arm Kinematics','Tensor Pack','Double Buffer','Prefetch']
 for j,t in enumerate(stages):
  x=48+j*305; cv2.rectangle(img,(x,966),(x+245,1021),(28,76,125) if j<2 else (28,46,62),-1); cv2.rectangle(img,(x,966),(x+245,1021),(85,195,245),1); cv2.putText(img,t,(x+18,1001),font,.49,(245,248,250),1)
 writer.write(img)
writer.release(); subprocess.run(['ffmpeg','-y','-loglevel','error','-i',raw,'-c:v','libx264','-preset','fast','-crf','20','-pix_fmt','yuv420p','-movflags','+faststart',out],check=True); Path(raw).unlink(missing_ok=True)
meta={'resolution':f'{W}x{H}','fps':cfg.fps,'duration_sec':cfg.duration_sec,'frames':frames,'arms':cfg.arm_count,'arm_diameter_m':cfg.link_diameter_m,'face_count':cfg.face_count,'chamber_diameter_m':cfg.chamber_diameter_m,'chamber_length_m':cfg.chamber_length_m,'render_seconds':round(time.time()-start,2)}
(ROOT/'output/video_generation_v4.json').write_text(json.dumps(meta,indent=2),encoding='utf-8'); print(json.dumps(meta,indent=2)); print(out)
