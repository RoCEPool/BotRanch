"""Run with: blender --background --python blender_botranch_robot_v3.py -- --config config/robot_config.yaml"""
import bpy, math, sys
from pathlib import Path
from mathutils import Vector
sys.path.insert(0, str(Path(__file__).resolve().parent))
from botranch_robot_v3_core import load_config, joint_angles, forward_kinematics, pipeline_state

ROOT=Path(__file__).resolve().parent
args=sys.argv
cfg_path=ROOT/'config/robot_config.yaml'
if '--config' in args: cfg_path=Path(args[args.index('--config')+1]).resolve()
cfg=load_config(cfg_path)

bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False)
scene=bpy.context.scene
scene.render.engine='BLENDER_EEVEE_NEXT'
scene.render.resolution_x,scene.render.resolution_y=cfg.resolution
scene.render.resolution_percentage=100; scene.render.fps=cfg.fps
scene.frame_start=1; scene.frame_end=cfg.fps*cfg.duration_sec
scene.render.image_settings.file_format='FFMPEG'; scene.render.ffmpeg.format='MPEG4'; scene.render.ffmpeg.codec='H264'
(ROOT/'output').mkdir(exist_ok=True); scene.render.filepath=str(ROOT/'output/BotRanch_V3_Blender_1080p.mp4')

# Materials
def mat(name,color,metal=0.8):
 m=bpy.data.materials.new(name); m.diffuse_color=(*color,1); m.metallic=metal; m.roughness=.28; return m
metal=mat('FacetedMetal',(0.36,.42,.52)); jointmat=mat('JointAccent',(.25,.9,.1),.4)

# floor and axes
bpy.ops.mesh.primitive_plane_add(size=4); floor=bpy.context.object; floor.data.materials.append(mat('Floor',(.015,.025,.04),.1))

def cylinder_between(name,a,b,r,vertices,material):
 a,b=Vector(a),Vector(b); mid=(a+b)/2; d=b-a
 bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=r, depth=d.length, location=mid)
 o=bpy.context.object; o.name=name; o.rotation_mode='QUATERNION'; o.rotation_quaternion=d.to_track_quat('Z','Y'); o.data.materials.append(material); return o

def joint(name,p):
 bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=cfg.link_diameter_m*.78, location=p)
 o=bpy.context.object; o.name=name; o.data.materials.append(jointmat); return o

# initial robot objects
pts=forward_kinematics(joint_angles(0,cfg),cfg)
links=[cylinder_between(f'Link{i+1}',pts[i],pts[i+1],cfg.link_diameter_m/2,cfg.face_count,metal) for i in range(3)]
joints=[joint(f'Joint{i+1}',pts[i+1]) for i in range(3)]

# trajectory curve
curve=bpy.data.curves.new('EndEffectorTrajectory','CURVE'); curve.dimensions='3D'; curve.bevel_depth=.003; curve.bevel_resolution=2
poly=curve.splines.new('POLY'); poly.points.add(scene.frame_end-1)
for f in range(scene.frame_end):
 p=forward_kinematics(joint_angles(f,cfg),cfg)[-1]; poly.points[f].co=(*p,1)
traj=bpy.data.objects.new('XYZ_EndEffector_Trajectory',curve); bpy.context.collection.objects.link(traj); traj.data.materials.append(jointmat)

# camera orbit and lighting
bpy.ops.object.light_add(type='AREA', location=(2,-2,3)); bpy.context.object.data.energy=1300; bpy.context.object.data.shape='DISK'; bpy.context.object.data.size=4
bpy.ops.object.light_add(type='AREA', location=(-2,1,1.5)); bpy.context.object.data.energy=700; bpy.context.object.data.size=3
bpy.ops.object.camera_add(location=(1.65,-1.65,1.15)); cam=bpy.context.object; scene.camera=cam

def look_at(obj,target): obj.rotation_euler=(Vector(target)-obj.location).to_track_quat('-Z','Y').to_euler()

def handler(scene):
 f=scene.frame_current-1; pts=forward_kinematics(joint_angles(f,cfg),cfg)
 for i,o in enumerate(links):
  a,b=Vector(pts[i]),Vector(pts[i+1]); d=b-a; o.location=(a+b)/2; o.rotation_quaternion=d.to_track_quat('Z','Y'); o.dimensions.z=d.length
 for i,o in enumerate(joints): o.location=pts[i+1]
 ang=math.radians(cfg.camera_orbit_degrees*f/max(1,scene.frame_end-1)); cam.location=(1.7*math.cos(ang),1.7*math.sin(ang),1.05); look_at(cam,(0,0,.55))
 q=joint_angles(f,cfg); p=pts[-1]; st=pipeline_state(f,cfg)
 scene['HUD']=f'Frame {f:04d} | J1 {math.degrees(q[0]):.1f}° J2 {math.degrees(q[1]):.1f}° J3 {math.degrees(q[2]):.1f}° | XYZ {p[0]:.3f},{p[1]:.3f},{p[2]:.3f} | Compute({f}) + Fetch({f+1}) | Buffer {st["write_buffer"]}'

bpy.app.handlers.frame_change_pre.clear(); bpy.app.handlers.frame_change_pre.append(handler)
handler(scene)
scene.world.color=(.005,.009,.015)
print(f'[V3] face_count={cfg.face_count}; diameter={cfg.link_diameter_m}; frames={scene.frame_end}')
if '--render' in args: bpy.ops.render.render(animation=True)
else: bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/'output/BotRanch_V3.blend'))
