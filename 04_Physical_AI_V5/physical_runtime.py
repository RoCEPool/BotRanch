"""Deterministic synchronized kinematics, geometric clearance, and synthetic ray-cast sensors.
Uses analytic capsule centerlines and AABB/sphere primitives; not calibrated CAD physics.
"""
import math, json, csv
from pathlib import Path
import numpy as np

def fk(robot,t):
    p=np.array(robot['base_xyz_m'],float); pts=[p.copy()]; angles=[]
    for j,L in enumerate(robot['link_lengths_m']):
        a=0.52*math.sin(t*.7+j*.63+int(robot['id'][-2:])*.8)
        angles.append(a)
        az=angles[0]+.24*math.sin(a+j*.4)
        el=.85 if j==0 else .34+.24*math.sin(a)
        p=p+L*np.array([math.cos(az)*math.cos(el),math.sin(az)*math.cos(el),math.sin(el)])
        pts.append(p.copy())
    return np.array(pts),angles

def point_seg(p,a,b):
    ab=b-a; u=np.clip(np.dot(p-a,ab)/max(np.dot(ab,ab),1e-12),0,1)
    return float(np.linalg.norm(p-(a+u*ab)))

def seg_seg(a,b,c,d):
    u=b-a;v=d-c;w=a-c;A=np.dot(u,u);B=np.dot(u,v);C=np.dot(v,v);D=np.dot(u,w);E=np.dot(v,w)
    den=A*C-B*B;s=0 if den<1e-12 else np.clip((B*E-C*D)/den,0,1)
    t=np.clip((B*s+E)/max(C,1e-12),0,1);s=np.clip((B*t-D)/max(A,1e-12),0,1)
    return float(np.linalg.norm(w+s*u-t*v))

def seg_box_distance(a,b,lo,hi):
    # Convex 1D minimization of squared point-to-AABB distance along a segment.
    def dist2(u):
        p=a+u*(b-a);v=np.maximum(lo-p,0)+np.maximum(p-hi,0);return float(np.dot(v,v))
    left,right=0.,1.
    for _ in range(36):
        p=left+(right-left)/3;q=right-(right-left)/3
        if dist2(p)<dist2(q):right=q
        else:left=p
    return math.sqrt(min(dist2(0),dist2(1),dist2((left+right)/2)))

def ray_aabb(o,d,lo,hi):
    t0=0.;t1=1e6
    for i in range(3):
        if abs(d[i])<1e-10:
            if o[i]<lo[i] or o[i]>hi[i]:return math.inf
            continue
        a=(lo[i]-o[i])/d[i];b=(hi[i]-o[i])/d[i]
        t0=max(t0,min(a,b));t1=min(t1,max(a,b))
        if t1<t0:return math.inf
    return t0

def ray_sphere(o,d,c,r):
    q=o-c;b=float(np.dot(q,d));cc=float(np.dot(q,q)-r*r);disc=b*b-cc
    if disc<0:return math.inf
    h=math.sqrt(disc);near=-b-h;far=-b+h
    return near if near>=0 else (far if far>=0 else math.inf)

def state_at(spec,frame,fps):
    t=frame/fps;robots=[];amrs=[]
    for r in spec['robots']:
        pts,angles=fk(r,t)
        robots.append({'id':r['id'],'joint_angles_rad':[round(v,7) for v in angles],'joint_positions_xyz_m':pts.round(6).tolist(),'link_radius_m':r['link_radius_m']})
    for a in spec['amrs']:
        x=a['start_xyz_m'][0]+a['speed_mps']*t;bound=spec['factory_m'][0]-1.1
        x=1.1+abs((x-1.1)%(2*(bound-1.1))-(bound-1.1)) if bound>1.1 else 1.1
        amrs.append({'id':a['id'],'xyz_m':[round(x,6),a['start_xyz_m'][1],a['start_xyz_m'][2]],'radius_m':a['radius_m']})
    checks=[]
    for i,r in enumerate(robots):
        pts=np.array(r['joint_positions_xyz_m']);rr=r['link_radius_m']
        for j in range(len(pts)-1):
            for a in amrs:
                dist=point_seg(np.array(a['xyz_m']),pts[j],pts[j+1])-rr-a['radius_m']
                checks.append((dist,f"{r['id']}/L{j}",a['id']))
            for obs in spec['obstacles']:
                dist=seg_box_distance(pts[j],pts[j+1],np.array(obs['min_xyz_m']),np.array(obs['max_xyz_m']))-rr
                checks.append((dist,f"{r['id']}/L{j}",obs['id']))
            for k in range(i+1,len(robots)):
                other=robots[k];op=np.array(other['joint_positions_xyz_m'])
                for z in range(len(op)-1):
                    dist=seg_seg(pts[j],pts[j+1],op[z],op[z+1])-rr-other['link_radius_m']
                    checks.append((dist,f"{r['id']}/L{j}",f"{other['id']}/L{z}"))
    for i,a in enumerate(amrs):
        for b in amrs[i+1:]:checks.append((np.linalg.norm(np.array(a['xyz_m'])-np.array(b['xyz_m']))-a['radius_m']-b['radius_m'],a['id'],b['id']))
        for obs in spec['obstacles']:
            p=np.array(a['xyz_m']);lo=np.array(obs['min_xyz_m']);hi=np.array(obs['max_xyz_m']);checks.append((np.linalg.norm(p-np.clip(p,lo,hi))-a['radius_m'],a['id'],obs['id']))
    minimum=min(checks,key=lambda x:x[0]) if checks else (math.inf,'','')
    return {'frame':frame,'sim_time_s':round(t,9),'timestamp_ns':round(t*1e9),'robots':robots,'amrs':amrs,'collision':{'minimum_clearance_m':round(float(minimum[0]),6),'pair':[minimum[1],minimum[2]],'overlap':bool(minimum[0]<0),'safety_violation':bool(minimum[0]<spec['constraints']['minimum_clearance_m'])},'coordinate_frame':spec['coordinate_frame']}

def sensor_botranch(spec,state):
    # Approximate geometry: robot joint spheres, AMR spheres, static boxes; not mesh-accurate depth.
    spheres=[]
    for r in state['robots']:
        for p in r['joint_positions_xyz_m']:spheres.append((np.array(p),r['link_radius_m']*1.5))
    for a in state['amrs']:spheres.append((np.array(a['xyz_m']),a['radius_m']))
    boxes=[(np.array(x['min_xyz_m']),np.array(x['max_xyz_m'])) for x in spec['obstacles']]
    origin=np.array([spec['factory_m'][0]/2,-1.5,2.5]); w=spec['sensors']['depth']['width'];h=spec['sensors']['depth']['height'];maxd=spec['sensors']['depth']['max_range_m']
    depths=np.empty((h,w),dtype=np.float32)
    for iy in range(h):
        for ix in range(w):
            direction=np.array([(ix-(w-1)/2)/w*1.3,1.,((h-1)/2-iy)/h*.85]);direction/=np.linalg.norm(direction)
            ds=[ray_sphere(origin,direction,c,r) for c,r in spheres]+[ray_aabb(origin,direction,lo,hi) for lo,hi in boxes]
            depths[iy,ix]=min(min(ds,default=math.inf),maxd)
    botranch=spec['sensors']['lidar']['botranch'];lidar=[]
    lo=np.array([0,0,0]);hi=np.array(spec['factory_m']);p=np.array([spec['factory_m'][0]/2,spec['factory_m'][1]/2,.8])
    for i in range(botranch):
        angle=2*math.pi*i/botranch;direction=np.array([math.cos(angle),math.sin(angle),0.]);ds=[ray_sphere(p,direction,c,r) for c,r in spheres]+[ray_aabb(p,direction,a,b) for a,b in boxes]+[ray_aabb(p,direction,lo,hi)]
        dd=min(ds,default=math.inf)
        if dd<=spec['sensors']['lidar']['max_range_m']:lidar.append([round(float(v),5) for v in p+dd*direction])
    return depths,lidar

def generate(spec,out,fps=30,seconds=2,sensor_stride=10):
    out=Path(out);out.mkdir(parents=True,exist_ok=True);(out/'scene.json').write_text(json.dumps(spec,ensure_ascii=False,indent=2))
    count=round(fps*seconds);summary=[]
    with (out/'trajectory.csv').open('w',newline='') as f, (out/'world_state.jsonl').open('w') as ws:
        writer=csv.writer(f);writer.writerow(['frame','timestamp_ns','robot_id','joint_id','angle_rad','x_m','y_m','z_m','min_clearance_m','collision'])
        for frame in range(count):
            st=state_at(spec,frame,fps);ws.write(json.dumps(st,ensure_ascii=False)+'\n')
            for r in st['robots']:
                for j,(ang,p) in enumerate(zip(r['joint_angles_rad'],r['joint_positions_xyz_m'][1:])):
                    writer.writerow([frame,st['timestamp_ns'],r['id'],j,ang,*p,st['collision']['minimum_clearance_m'],int(st['collision']['overlap'])])
            summary.append(st['collision']['minimum_clearance_m'])
            if frame%sensor_stride==0:
                dep,cloud=sensor_botranch(spec,st)
                np.save(out/f'depth_{frame:06d}.npy',dep)
                (out/f'lidar_{frame:06d}.json').write_text(json.dumps({'timestamp_ns':st['timestamp_ns'],'points_xyz_m':cloud}))
    (out/'validation.json').write_text(json.dumps({'frames':count,'minimum_clearance_m':min(summary),'collision_frames':sum(v<0 for v in summary),'sensor_stride_frames':sensor_stride,'collision_method':'discrete capsule centerlines + spheres + AABB; no continuous sweep or mesh precision','depth_method':'analytic ray casts against joint spheres, AMR spheres, obstacle AABBs'},indent=2))
    return {'frames':count,'minimum_clearance_m':min(summary)}
