import unittest, math, json, subprocess, os, py_compile
from pathlib import Path
from botranch_robot_core import RobotArm3DOF, trajectory, BotRanchPipeline, build_dataset

HERE=Path(__file__).resolve().parent
VIDEO=HERE/'BotRanch_V2_Demo_1080p.mp4'
class Tests(unittest.TestCase):
 def test_01_diameter(self): self.assertAlmostEqual(RobotArm3DOF().diameter_m,0.03)
 def test_02_fk_zero(self):
  p=RobotArm3DOF().forward_kinematics(0,0,0); self.assertAlmostEqual(p['end_effector'][2],1.26,6)
 def test_03_trajectory_xyz(self):
  r=RobotArm3DOF()
  for i in range(900):
   p=r.forward_kinematics(*trajectory(i,30))['end_effector']; self.assertTrue(all(math.isfinite(x) for x in p))
 def test_04_pipeline_states(self):
  d=build_dataset(60,30); self.assertEqual(d[0]['active_buffer'],'A'); self.assertEqual(d[1]['active_buffer'],'B'); self.assertIn(d[29]['prefetch_status'],['READY','FETCHING'])
 def test_05_blender_script_compiles(self): py_compile.compile(str(HERE/'blender_botranch_robot_demo.py'),doraise=True)
 def test_06_video(self):
  if not VIDEO.exists(): self.skipTest('Generated video is not bundled with the source-only release')
  self.assertGreater(VIDEO.stat().st_size,1_000_000)
  cmd=['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=width,height,r_frame_rate,duration','-of','json',str(VIDEO)]
  s=json.loads(subprocess.check_output(cmd)); v=s['streams'][0]; self.assertEqual((v['width'],v['height']),(1920,1080)); self.assertEqual(v['r_frame_rate'],'30/1'); self.assertGreaterEqual(float(v['duration']),29.9)
if __name__=='__main__': unittest.main(verbosity=2)
