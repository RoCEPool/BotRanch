"""Blender V4 generator.
Run: blender --background --python blender_botranch_robot_v4.py -- --config config/robot_config_v4.yaml --render
Without --render it saves a .blend scene.
"""
import bpy,math,sys
from pathlib import Path
from mathutils import Vector
ROOT=Path(__file__).resolve().parent; sys.path.insert(0,str(ROOT))
from botranch_robot_v4_core import load_config,all_arm_points,joint_angles,pipeline_state
args=sys.argv; cp=ROOT/'config/robot_config_v4.yaml'
if '--config' in args: cp=Path(args[args.index('--config')+1]).resolve()
cfg=load_config(cp)
bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False)
scene=bpy.context.scene; scene.render.engine='BLENDER_EEVEE_NEXT'; scene.render.resolution_x,scene.render.resolution_y=cfg.resolution; scene.render.resolution_percentage=100; scene.render.fps=cfg.fps
scene.frame_start=1; scene.frame_end=cfg.fps*cfg.duration_sec; scene.render.image_settings.file_format='FFMPEG'; scene.render.ffmpeg.format='MPEG4'; scene.render.ffmpeg.codec='H264'; scene.render.ffmpeg.constant_rate_factor='MEDIUM'
(ROOT/'output').mkdir(exist_ok=True); scene.render.filepath=str(ROOT/'output/BotRanch_V4_Blender_1080p.mp4')

def mat(name,c,metal=.75,rough=.25):
 m=bpy.data.materials.new(name); m.diffuse_color=(*c,1); m.metallic=metal; m.roughness=rough; return m
body=mat('12_Face_Titanium',(.26,.33,.43)); accent=mat('BotRanch_Green',(.17,.95,.35),.45); dark=mat('Base_Dark',(.035,.055,.075)); cyan=mat('Trajectory_Cyan',(.1,.75,1),.25)
# floor
bpy.ops.mesh.primitive_plane_add(size=3); bpy.context.object.data.materials.append(dark)
# fixed base and 12-face chamber
bpy.ops.mesh.primitive_cylinder_add(vertices=cfg.chamber_face_count,radius=cfg.base_diameter_m/2,depth=cfg.base_height_m,location=(0,0,cfg.base_height_m/2)); bpy.context.object.name='Fixed_Base'; bpy.context.object.data.materials.append(dark)
bpy.ops.mesh.primitive_cylinder_add(vertices=cfg.chamber_face_count,radius=cfg.chamber_diameter_m/2,depth=cfg.chamber_length_m,location=(0,0,cfg.base_height_m+cfg.chamber_length_m/2)); chamber=bpy.context.object; chamber.name='Control_Chamber_Faceted'; chamber.data.materials.append(body)
# rings visually mark facets/levels
for z in (cfg.base_height_m+.30,cfg.base_height_m+.50):
 bpy.ops.mesh.primitive_torus_add(major_radius=cfg.chamber_diameter_m/2+.003,minor_radius=.003,major_segments=cfg.chamber_face_count,minor_segments=6,location=(0,0,z)); bpy.context.object.data.materials.append(accent)

def cyl_between(name,a,b,r,vertices,material):
 a,b=Vector(a),Vector(b); d=b-a; bpy.ops.mesh.primitive_cylinder_add(vertices=vertices,radius=r,depth=d.length,location=(a+b)/2); o=bpy.context.object; o.name=name; o.rotation_mode='QUATERNION'; o.rotation_quaternion=d.to_track_quat('Z','Y'); o.data.materials.append(material); return o

def sphere(name,p):
 bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2,radius=cfg.link_diameter_m*.68,location=p); o=bpy.context.object; o.name=name; o.data.materials.append(accent); return o
pts0=all_arm_points(0,cfg); links=[]; joints=[]
for arm,pts in enumerate(pts0):
 links.append([cyl_between(f'Arm{arm+1}_Link{i+1}',pts[i],pts[i+1],cfg.link_diameter_m/2,cfg.face_count,body) for i in range(3)])
 joints.append([sphere(f'Arm{arm+1}_Joint{i+1}',pts[i+1]) for i in range(3)])
 # full trajectory
 curve=bpy.data.curves.new(f'Arm{arm+1}_XYZ_Trajectory','CURVE'); curve.dimensions='3D'; curve.bevel_depth=.0018; curve.bevel_resolution=2; poly=curve.splines.new('POLY'); poly.points.add(scene.frame_end-1)
 for f in range(scene.frame_end): poly.points[f].co=(*all_arm_points(f,cfg)[arm][-1],1)
 obj=bpy.data.objects.new(f'Arm{arm+1}_Trajectory',curve); bpy.context.collection.objects.link(obj); obj.data.materials.append(cyan)
# lighting and camera
bpy.ops.object.light_add(type='AREA',location=(1.4,-1.5,1.8)); bpy.context.object.data.energy=1200; bpy.context.object.data.size=3
bpy.ops.object.light_add(type='AREA',location=(-1.2,1.1,.9)); bpy.context.object.data.energy=750; bpy.context.object.data.size=2
bpy.ops.object.camera_add(location=(1.1,-1.1,.85)); cam=bpy.context.object; scene.camera=cam

def look(obj,target): obj.rotation_euler=(Vector(target)-obj.location).to_track_quat('-Z','Y').to_euler()
def update(scene):
 f=scene.frame_current-1; allp=all_arm_points(f,cfg)
 for arm,pts in enumerate(allp):
  for i,o in enumerate(links[arm]):
   a,b=Vector(pts[i]),Vector(pts[i+1]); d=b-a; o.location=(a+b)/2; o.rotation_quaternion=d.to_track_quat('Z','Y'); o.dimensions.z=d.length
  for i,o in enumerate(joints[arm]): o.location=pts[i+1]
 angle=math.radians(cfg.camera_orbit_degrees*f/max(1,scene.frame_end-1)); cam.location=(1.0*math.cos(angle),1.0*math.sin(angle),.82); look(cam,(0,0,.38))
 st=pipeline_state(f,cfg); scene['HUD']=f'Frame {f:04d} | 4 Arms | {cfg.face_count} faces | Chamber {cfg.chamber_diameter_m*100:.1f} cm | Compute({f}) + Fetch({f+1}) | Buffer {st["write_buffer"]}'
bpy.app.handlers.frame_change_pre.clear(); bpy.app.handlers.frame_change_pre.append(update); update(scene); scene.world.color=(.003,.006,.012)
print(f'[V4] arms=4 arm_diameter=.03 chamber={cfg.chamber_diameter_m}x{cfg.chamber_length_m} faces={cfg.face_count} frames={scene.frame_end}')
if '--render' in args: bpy.ops.render.render(animation=True)
else: bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/'output/BotRanch_V4.blend'))
