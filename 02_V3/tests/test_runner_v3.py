import json, math, subprocess, sys, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from botranch_robot_v3_core import load_config,facet_angles,joint_angles,forward_kinematics,pipeline_state
CFG=ROOT/'config/robot_config.yaml'
class TestV3(unittest.TestCase):
 def setUp(self): self.c=load_config(CFG)
 def test_01_diameter_3cm(self): self.assertAlmostEqual(self.c.link_diameter_m,.03,9)
 def test_02_face_count_range(self): self.assertTrue(4<=self.c.face_count<=12)
 def test_03_default_12_uniform_faces(self):
  a=facet_angles(self.c.face_count); d=[(a[(i+1)%len(a)]-a[i])%360 for i in range(len(a))]; self.assertTrue(all(abs(x-360/self.c.face_count)<1e-9 for x in d))
 def test_04_xyz_finite(self):
  for f in range(self.c.fps*self.c.duration_sec):
   for p in forward_kinematics(joint_angles(f,self.c),self.c): self.assertTrue(all(math.isfinite(v) for v in p))
 def test_05_pipeline_double_buffer(self):
  a=pipeline_state(0,self.c); b=pipeline_state(self.c.buffer_switch_frames,self.c); self.assertNotEqual(a['write_buffer'],b['write_buffer'])
 def test_06_blender_script_compiles(self): compile((ROOT/'blender_botranch_robot_v3.py').read_text(),'blender_botranch_robot_v3.py','exec')
 def test_07_video(self):
  p=ROOT/'output/BotRanch_V3_Demo_1080p.mp4'
  if not p.exists(): self.skipTest('Generated video is not bundled with the source-only release')
  cmd=['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=width,height,r_frame_rate,nb_frames','-show_entries','format=duration','-of','json',str(p)]
  d=json.loads(subprocess.check_output(cmd)); s=d['streams'][0]; self.assertEqual((s['width'],s['height']),(1920,1080)); self.assertEqual(s['r_frame_rate'],'30/1'); self.assertGreaterEqual(float(d['format']['duration']),30)
if __name__=='__main__': unittest.main(verbosity=2)
