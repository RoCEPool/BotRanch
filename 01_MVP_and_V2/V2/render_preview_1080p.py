import argparse, math, subprocess, json, time
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from botranch_robot_core import RobotArm3DOF, BotRanchPipeline, trajectory

W,H=1920,1080
BG=(8,12,20); CYAN=(34,211,238); GREEN=(74,222,128); AMBER=(251,191,36); WHITE=(236,242,248); DIM=(115,132,150)

def font(size,bold=False):
    paths=['/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf' if bold else '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf']
    for p in paths:
        try:return ImageFont.truetype(p,size)
        except: pass
    return ImageFont.load_default()

def project(p,cam_yaw=0.72,cam_pitch=0.30,scale=500):
    x,y,z=p
    x1=x*math.cos(cam_yaw)-y*math.sin(cam_yaw); y1=x*math.sin(cam_yaw)+y*math.cos(cam_yaw)
    y2=y1*math.cos(cam_pitch)-z*math.sin(cam_pitch); z2=y1*math.sin(cam_pitch)+z*math.cos(cam_pitch)
    return (960+scale*x1, 760-scale*z2)

def line3d(draw,a,b,width=18,fill=CYAN): draw.line([project(a),project(b)],fill=fill,width=width)

def panel(draw,box,title):
    draw.rounded_rectangle(box,16,fill=(12,20,32),outline=(42,58,78),width=2)
    draw.text((box[0]+20,box[1]+16),title,font=font(26,True),fill=WHITE)

def render_frame(i,fps,total):
    robot=RobotArm3DOF(); pipe=BotRanchPipeline(); q=trajectory(i,fps); pos=robot.forward_kinematics(*q); st=pipe.state(i,i/fps,q,pos['end_effector'])
    im=Image.new('RGB',(W,H),BG); d=ImageDraw.Draw(im)
    # grid
    for k in range(-6,7):
        d.line([project((k*.15,-.9,0)),project((k*.15,.9,0))],fill=(25,36,50),width=1)
        d.line([project((-.9,k*.15,0)),project((.9,k*.15,0))],fill=(25,36,50),width=1)
    pts=[pos['joint_0'],pos['joint_1'],pos['joint_2'],pos['end_effector']]
    for a,b in zip(pts[:-1],pts[1:]): line3d(d,a,b)
    for n,p in enumerate(pts):
        x,y=project(p); r=22 if n<3 else 16
        d.ellipse((x-r,y-r,x+r,y+r),fill=AMBER if n<3 else GREEN,outline=WHITE,width=3)
    # trajectory trail
    trail=[]
    for j in range(max(0,i-180),i+1,3):
        qq=trajectory(j,fps); ee=robot.forward_kinematics(*qq)['end_effector']; trail.append(project(ee))
    if len(trail)>1:d.line(trail,fill=(45,120,145),width=3)
    d.text((55,35),'BOTRANCH 3-DOF DIGITAL TWIN',font=font(34,True),fill=WHITE)
    d.text((55,80),'NVIDIA-style real-time telemetry demo / 30 mm arm diameter',font=font(22),fill=DIM)
    panel(d,(45,135,480,390),'REAL-TIME TELEMETRY')
    lines=[f'Frame ID      {i:04d} / {total-1}',f'FPS           {fps:.1f}',f'Throughput    {fps*st.tensor_pack_mb:.1f} MB/s',f'Joint1        {math.degrees(q[0]):+7.2f}°',f'Joint2        {math.degrees(q[1]):+7.2f}°',f'Joint3        {math.degrees(q[2]):+7.2f}°']
    for n,s in enumerate(lines): d.text((70,190+n*31),s,font=font(22),fill=CYAN if n<3 else WHITE)
    panel(d,(1425,135,1875,455),'BotRanch PIPELINE')
    entries=[('Tensor Pack',f'{st.tensor_pack_mb:.2f} MB',GREEN),('Double Buffer',f'ACTIVE {st.active_buffer}',CYAN),('Prefetch',st.prefetch_status,GREEN if st.prefetch_status=='READY' else AMBER),('RDMA Queue','HEALTHY',GREEN),('Pack Alignment','1 MB',WHITE),('Overlap','Compute + Fetch',CYAN)]
    for n,(k,v,c) in enumerate(entries):
        y=195+n*40; d.text((1450,y),k,font=font(20),fill=DIM); d.text((1690,y),v,font=font(20,True),fill=c)
    ee=st.end_effector
    panel(d,(1425,485,1875,675),'END EFFECTOR / XYZ')
    for n,(k,v) in enumerate(zip('XYZ',ee)): d.text((1470,545+n*37),f'{k}   {v:+.4f} m',font=font(24,True),fill=WHITE)
    panel(d,(280,900,1640,1035),'PIPELINE TIMELINE')
    d.rounded_rectangle((340,955,865,1000),10,fill=(19,78,100),outline=CYAN,width=2)
    d.text((465,963),st.compute_stage,font=font(23,True),fill=WHITE)
    d.rounded_rectangle((915,955,1580,1000),10,fill=(51,66,34),outline=GREEN,width=2)
    d.text((1080,963),st.fetch_stage,font=font(23,True),fill=WHITE)
    d.text((820,840),f'End Effector  X {ee[0]:+.3f}  Y {ee[1]:+.3f}  Z {ee[2]:+.3f} m',font=font(23),fill=WHITE)
    return im

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--output',default='BotRanch_V2_Demo_1080p.mp4'); ap.add_argument('--duration',type=int,default=30); ap.add_argument('--fps',type=int,default=30); args=ap.parse_args()
    total=args.duration*args.fps; out=Path(args.output)
    cmd=['ffmpeg','-y','-f','rawvideo','-vcodec','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r',str(args.fps),'-i','-','-an','-c:v','libx264','-preset','veryfast','-crf','20','-pix_fmt','yuv420p',str(out)]
    p=subprocess.Popen(cmd,stdin=subprocess.PIPE,stderr=subprocess.DEVNULL)
    t0=time.time()
    for i in range(total): p.stdin.write(render_frame(i,args.fps,total).tobytes())
    p.stdin.close(); rc=p.wait()
    if rc: raise SystemExit(rc)
    meta={'output':str(out),'resolution':'1920x1080','fps':args.fps,'duration_sec':args.duration,'frames':total,'render_time_sec':round(time.time()-t0,3)}
    Path(str(out)+'.json').write_text(json.dumps(meta,indent=2),encoding='utf-8'); print(json.dumps(meta,indent=2))
if __name__=='__main__': main()
