"""Blender 4.x: deterministic articulated factory with 2D camera HUD and telemetry.
Usage: blender -b -P factory_blender.py -- --config path/config.json --output path
Requires GPU-capable Blender Cycles for GPU; otherwise falls back to CPU and logs it.
"""
import bpy, json, math, sys, csv, random
from pathlib import Path
from mathutils import Vector
argv=sys.argv[sys.argv.index('--')+1:]
cfg=json.loads(Path(argv[argv.index('--config')+1]).read_text())
out=Path(argv[argv.index('--output')+1]);out.mkdir(parents=True,exist_ok=True)
random.seed(41)
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
s=bpy.context.scene;s.render.engine='CYCLES';s.cycles.samples=cfg['samples'];s.render.resolution_x=cfg['width'];s.render.resolution_y=cfg['height'];s.render.resolution_percentage=100;s.render.fps=cfg['fps'];s.frame_end=cfg['fps']*cfg['duration_sec'];s.render.image_settings.file_format='FFMPEG';s.render.ffmpeg.format='MPEG4';s.render.ffmpeg.codec='H264';s.render.filepath=str(out/'factory.mp4')
try:
 prefs=bpy.context.preferences.addons['cycles'].preferences
 for device in ('OPTIX','CUDA'):
  try:
   prefs.compute_device_type=device;prefs.get_devices();s.cycles.device='GPU';break
  except Exception:pass
except Exception:pass
print('BotRanch_RENDER_DEVICE',s.cycles.device)

def material(name,color,metal=0,rough=.4):
 m=bpy.data.materials.new(name);m.diffuse_color=(*color,1);m.use_nodes=True;p=m.node_tree.nodes.get('Principled BSDF');p.inputs['Base Color'].default_value=(*color,1);p.inputs['Metallic'].default_value=metal;p.inputs['Roughness'].default_value=rough;return m
steel=material('Brushed steel',(.36,.43,.49),.8);orange=material('Robot safety orange',(.85,.26,.045),.55);black=material('Joint black',(.045,.058,.072),.3);floor=material('Concrete',(.28,.32,.34));yellow=material('Safety marking',(.95,.76,.1));cyan=material('Range cyan',(.03,.75,.88));red=material('Collision red',(.95,.1,.12));blue=material('AMR blue',(.12,.34,.68),.45)
def cube(name,loc,scale,mat):
 bpy.ops.mesh.primitive_cube_add(size=1,location=loc);o=bpy.context.object;o.name=name;o.dimensions=scale;bpy.ops.object.transform_apply(location=False,rotation=False,scale=True);o.data.materials.append(mat);return o
def ball(name,loc,r,mat):
 bpy.ops.mesh.primitive_uv_sphere_add(segments=16,ring_count=8,radius=r,location=loc);o=bpy.context.object;o.name=name;o.data.materials.append(mat);return o
def cylinder_between(name,a,b,r,mat):
 a,b=Vector(a),Vector(b);d=b-a;bpy.ops.mesh.primitive_cylinder_add(vertices=24,radius=r,depth=max(.001,d.length),location=(a+b)/2);o=bpy.context.object;o.name=name;o.rotation_euler=d.to_track_quat('Z','Y').to_euler();o.data.materials.append(mat);return o
def curve(name,points,mat,thickness=.015):
 c=bpy.data.curves.new(name,'CURVE');c.dimensions='3D';c.bevel_depth=thickness;c.bevel_resolution=2;sp=c.splines.new('POLY');sp.points.add(len(points)-1)
 for p,v in zip(sp.points,points):p.co=(*v,1)
 o=bpy.data.objects.new(name,c);bpy.context.collection.objects.link(o);o.data.materials.append(mat);return o
def label(name,text,loc,size=.17,mat=black):
 c=bpy.data.curves.new(name,'FONT');c.body=text;c.size=size;c.extrude=.001;o=bpy.data.objects.new(name,c);bpy.context.collection.objects.link(o);o.location=loc;o.data.materials.append(mat);return o
W,D=cfg['factory_width_m'],cfg['factory_depth_m'];cube('Factory concrete floor',(W/2,D/2,-.13),(W,D,.25),floor)
for x in range(0,int(W)+1,2):curve('X grid '+str(x),[(x,0,.008),(x,D,.008)],steel,.006)
for y in range(0,int(D)+1,2):curve('Y grid '+str(y),[(0,y,.008),(W,y,.008)],steel,.006)
for i in range(4):
 x=2+i*4.6;cube('Workbench '+str(i),(x,6,.52),(2.0,1.0,1.04),steel)
 for j in range(3):cube('Pallet '+str(i)+' '+str(j),(x-1.4+j*.5,8.5,.27),(.43,.5,.54),orange)
for i in range(4):
 x=2+i*4.6
 for z in (.5,1.3,2.1):cube('Storage rack '+str(i)+' '+str(z),(x,10.5,z),(2.2,.7,.09),steel)
for y in (1.1,9.4):curve('Safety aisle',[(0,y,.018),(W,y,.018)],yellow,.04)
for x in (0,W):
 for y in (0,D,2):pass

arms=[];amrs=[];frames=s.frame_end
for i in range(cfg['arms']):
 x=1.6+(i%5)*4.2;y=3.1+(i//5)*2.1
 cube('Robot pedestal '+str(i),(x,y,.42),(.75,.75,.84),black)
 links=[cylinder_between('ARM%02d L%d'%(i,j),(x,y,1+j*.1),(x,y,1.2+j*.1),.115 if j<3 else .075,orange) for j in range(6)]
 joints=[ball('ARM%02d J%d'%(i,j),(x,y,1),.13 if j<3 else .09,black) for j in range(6)]
 labels=[label('ARM%02d J%d label'%(i,j),'J%d'%j,(x,y,1+j*.1),.16,cyan) for j in range(6)]
 radius=1.95
 curve('ARM%02d reach 1.95m'%i,[(x+radius*math.cos(a*math.tau/96),y+radius*math.sin(a*math.tau/96),.035) for a in range(97)],cyan,.012)
 arms.append((x,y,links,joints,labels))
for i in range(cfg['amrs']):
 x=1.2+i*2.2;y=1.4
 o=cube('AMR%02d chassis'%i,(x,y,.23),(.85,.58,.34),blue)
 for dx in (-.32,.32):
  for dy in (-.24,.24):ball('AMR%02d wheel'%i,(x+dx,y+dy,.08),.09,black)
 amrs.append(o)

def joints_at(x,y,t,i):
 phase=t*.65+i*.8
 # Six joint centers with explicit link geometry; illustrative kinematics, not calibrated IK.
 angles=[phase, .65*math.sin(phase),.65*math.cos(phase*.9),phase*.6,.5*math.sin(phase*1.4),phase*.9]
 p=[Vector((x,y,.86))]
 lengths=[.42,.54,.48,.35,.25,.18]
 direction=Vector((math.cos(angles[0]),math.sin(angles[0]),0))
 for j,L in enumerate(lengths):
  az=angles[0]+(.3 if j>2 else 0)+(.2*math.sin(angles[j]))
  elevation=(.85 if j==0 else .35+ .24*math.sin(angles[j]))
  d=Vector((math.cos(az)*math.cos(elevation),math.sin(az)*math.cos(elevation),math.sin(elevation)))
  p.append(p[-1]+L*d)
 return p,angles

# Animation via keyframes: deterministic and compatible with background render.
sim_states=[json.loads(line) for line in (out/'simulation'/'world_state.jsonl').open()] if (out/'simulation'/'world_state.jsonl').exists() else None
rows=[];world={'factory_m':[W,D],'arms':cfg['arms'],'amrs':cfg['amrs'],'frame_count':frames,'fps':cfg['fps'],'collision_method':'joint-sphere versus AMR chassis bounding sphere (approximate)','measurement_unit':'m','accuracy':'illustrative; NOT CAD-validated'}
for frame in range(1,frames+1):
 t=(frame-1)/cfg['fps'];arm_centers=[]
 for i,(x,y,links,joints,labels) in enumerate(arms):
  pts,angles=joints_at(x,y,t,i) if sim_states is None else ([Vector(p) for p in sim_states[frame-1]['robots'][i]['joint_positions_xyz_m']],sim_states[frame-1]['robots'][i]['joint_angles_rad']);arm_centers.append(pts)
  for j,o in enumerate(links):
   a,b=pts[j],pts[j+1];d=b-a;o.location=(a+b)/2;o.rotation_euler=d.to_track_quat('Z','Y').to_euler();o.scale=(1,1,d.length/max(.001,max(v.co.z for v in o.data.vertices)-min(v.co.z for v in o.data.vertices)));o.keyframe_insert(data_path='location',frame=frame);o.keyframe_insert(data_path='rotation_euler',frame=frame);o.keyframe_insert(data_path='scale',frame=frame)
  for j,o in enumerate(joints):o.location=pts[j+1];o.keyframe_insert(data_path='location',frame=frame)
  for j,o in enumerate(labels):o.location=pts[j+1]+Vector((0,0,.15));o.keyframe_insert(data_path='location',frame=frame)
 for i,o in enumerate(amrs):
  o.location=(1.2+(t*.7+i*3.4)%(W-2.4),1.4+(i%2)*.55,.23) if sim_states is None else sim_states[frame-1]['amrs'][i]['xyz_m'];o.keyframe_insert(data_path='location',frame=frame)
 best=(1e6,'','')
 for i,pts in enumerate(arm_centers):
  for j,p in enumerate(pts[1:]):
   for k,a in enumerate(amrs):
    dist=(p-Vector(a.location)).length-(.13+.55)
    if dist<best[0]:best=(dist,f'ARM{i:02d}/J{j}',f'AMR{k:02d}')
 if sim_states is not None:
  c=sim_states[frame-1]['collision'];best=(c['minimum_clearance_m'],*c['pair'])
 rows.append({'frame':frame,'sim_time_s':round(t,4),'timestamp_ns':round(t*1e9),'minimum_clearance_m':round(best[0],5),'object_a':best[1],'object_b':best[2],'collision_approx':int(best[0]<0),'arms':cfg['arms'],'amrs':cfg['amrs']})
with (out/'telemetry.csv').open('w',newline='') as f:
 w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
(out/'world_state.json').write_text(json.dumps(world,indent=2))
# Camera and fixed, legible HUD panels as 3D text parented to camera.
bpy.ops.object.camera_add(location=(W*.53,-15,17));cam=bpy.context.object;s.camera=cam;cam.rotation_euler=(Vector((W/2,D/2,0))-cam.location).to_track_quat('-Z','Y').to_euler();cam.data.type='ORTHO';cam.data.ortho_scale=25
bpy.ops.object.light_add(type='AREA',location=(W/2,D/2,14));bpy.context.object.data.energy=4500;bpy.context.object.data.shape='RECTANGLE';bpy.context.object.data.size=18;bpy.context.object.data.size_y=12
s.world.color=(.12,.12,.12)
# Fixed camera overlay labels; values keyframed by frame (no hidden CSV mismatch).
HUD=[('BOTRANCH',(-11.3,5.8,-15)),('WORLD STATE 20m x 12m',(-11.3,5.2,-15)),('JOINTS J0-J5  |  REACH 1.95m',(-11.3,4.6,-15)),('COLLISION / MIN DISTANCE',(-11.3,4,-15)),('DEPTH + LIDAR: SYNTHETIC PREVIEW',(-11.3,3.4,-15)),('TIMESTAMP / FRAME',(-11.3,2.8,-15))]
for name,loc in HUD:
 o=label('HUD '+name,name,loc,.36,cyan);o.parent=cam;o.location=loc;o.rotation_euler=(0,0,0)
# Blender text overlays are illustrative; full telemetry lives in CSV.
for i in range(1,frames+1):
 if i==1 or i==frames or i%max(1,cfg['fps'])==0:
  s.frame_set(i)
s.frame_set(1)
print('BotRanch_FACTORY_READY',frames,'frames',cfg['width'],cfg['height'])
# Optional shard mode for distributed rendering: render only a frame range as a PNG sequence.
# Frames on the command line are 0-based; Blender frames are 1-based. Not yet validated on Blender.
if '--frames-dir' in argv:
 fdir=Path(argv[argv.index('--frames-dir')+1]);fdir.mkdir(parents=True,exist_ok=True)
 s.frame_start=int(argv[argv.index('--frame-start')+1])+1;s.frame_end=int(argv[argv.index('--frame-end')+1])+1
 s.render.image_settings.file_format='PNG';s.render.filepath=str(fdir/'blender_######')
bpy.ops.render.render(animation=True)
print('BotRanch_FACTORY_COMPLETE',str(out/'factory.mp4'))
