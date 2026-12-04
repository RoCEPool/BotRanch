"""Run with Blender 4.x: blender -b -P blender_botranch_robot_demo.py -- --output demo.mp4 --duration 30"""
import bpy, math, sys, argparse
from mathutils import Vector
sys.path.append(bpy.path.abspath('//'))
from botranch_robot_core import RobotArm3DOF, trajectory

def cylinder_between(name,a,b,r=0.015):
    a,b=Vector(a),Vector(b); mid=(a+b)/2; vec=b-a
    bpy.ops.mesh.primitive_cylinder_add(vertices=48,radius=r,depth=vec.length,location=mid)
    o=bpy.context.object; o.name=name; o.rotation_mode='QUATERNION'; o.rotation_quaternion=vec.to_track_quat('Z','Y'); return o

def sphere(name,p,r=.028):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48,ring_count=24,radius=r,location=p); o=bpy.context.object; o.name=name; return o

def text_obj(name,body,loc,size=.04):
    bpy.ops.object.text_add(location=loc); o=bpy.context.object; o.name=name; o.data.body=body; o.data.size=size; return o

def build_scene(duration=30,fps=30):
    bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False)
    scene=bpy.context.scene; scene.render.engine='BLENDER_EEVEE_NEXT'; scene.render.resolution_x=1920; scene.render.resolution_y=1080; scene.render.resolution_percentage=100; scene.render.fps=fps
    scene.frame_start=1; scene.frame_end=duration*fps
    robot=RobotArm3DOF(); links=[]; joints=[]
    q=trajectory(0,fps); p=robot.forward_kinematics(*q); pts=[p['joint_0'],p['joint_1'],p['joint_2'],p['end_effector']]
    for i in range(3): links.append(cylinder_between(f'Link{i+1}',pts[i],pts[i+1]))
    for i in range(3): joints.append(sphere(f'Joint{i+1}',pts[i]))
    ee=sphere('EndEffector',pts[3],.022)
    cam_data=bpy.data.cameras.new('Camera'); cam=bpy.data.objects.new('Camera',cam_data); scene.collection.objects.link(cam); scene.camera=cam; cam.location=(2.3,-2.5,1.8); cam.rotation_euler=(math.radians(68),0,math.radians(40))
    bpy.ops.object.light_add(type='AREA',location=(1,-1,3)); bpy.context.object.data.energy=1500; bpy.context.object.data.shape='DISK'; bpy.context.object.data.size=5
    hud=text_obj('HUD','BOTRANCH',(0,0,2.1),.08)
    for f in range(1,scene.frame_end+1):
        q=trajectory(f-1,fps); p=robot.forward_kinematics(*q); pts=[p['joint_0'],p['joint_1'],p['joint_2'],p['end_effector']]
        for i,o in enumerate(links):
            a,b=Vector(pts[i]),Vector(pts[i+1]); o.location=(a+b)/2; o.rotation_quaternion=(b-a).to_track_quat('Z','Y'); o.dimensions.z=(b-a).length; o.keyframe_insert('location',frame=f); o.keyframe_insert('rotation_quaternion',frame=f); o.keyframe_insert('dimensions',frame=f)
        for i,o in enumerate(joints): o.location=pts[i]; o.keyframe_insert('location',frame=f)
        ee.location=pts[3]; ee.keyframe_insert('location',frame=f)
        hud.data.body=f'Frame {f-1:04d} | J1 {math.degrees(q[0]):+.1f}° J2 {math.degrees(q[1]):+.1f}° J3 {math.degrees(q[2]):+.1f}° | EE {pts[3][0]:+.3f},{pts[3][1]:+.3f},{pts[3][2]:+.3f}'
        hud.data.keyframe_insert('body',frame=f)
    return scene

def main():
    argv=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []; ap=argparse.ArgumentParser(); ap.add_argument('--output',default='BotRanch_Blender_Demo.mp4'); ap.add_argument('--duration',type=int,default=30); args=ap.parse_args(argv)
    scene=build_scene(args.duration,30); scene.render.image_settings.file_format='FFMPEG'; scene.render.ffmpeg.format='MPEG4'; scene.render.ffmpeg.codec='H264'; scene.render.filepath=args.output; bpy.ops.wm.save_as_mainfile(filepath='BotRanch_V2.blend'); bpy.ops.render.render(animation=True)
if __name__=='__main__': main()
