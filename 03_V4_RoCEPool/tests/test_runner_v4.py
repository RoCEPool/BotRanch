import json,math,subprocess,sys,tempfile,unittest,yaml
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from botranch_robot_v4_core import load_config,facet_angles,all_arm_points,pipeline_state
CFG=ROOT/'config/robot_config_v4.yaml'
class TestV4(unittest.TestCase):
 def setUp(self): self.c=load_config(CFG)
 def test_01_four_arms(self): self.assertEqual(self.c.arm_count,4)
 def test_02_arm_diameter_3cm(self): self.assertAlmostEqual(self.c.link_diameter_m,.03,9)
 def test_03_chamber_dimensions(self): self.assertAlmostEqual(self.c.chamber_length_m,.50,9); self.assertTrue(.15<=self.c.chamber_diameter_m<=.50)
 def test_04_face_range_and_uniformity(self):
  for n in range(4,13):
   a=facet_angles(n); d=[(a[(i+1)%n]-a[i])%360 for i in range(n)]; self.assertTrue(all(abs(x-360/n)<1e-9 for x in d))
 def test_05_default_12_faces(self): self.assertEqual(self.c.face_count,12); self.assertEqual(self.c.chamber_face_count,12)
 def test_06_mount_top_and_middle(self): self.assertEqual(sorted(self.c.mount_levels_m),[.30,.30,.50,.50])
 def test_07_xyz_trajectory(self):
  for f in range(self.c.fps*self.c.duration_sec):
   arms=all_arm_points(f,self.c); self.assertEqual(len(arms),4)
   for pts in arms:
    for p in pts: self.assertTrue(all(math.isfinite(v) for v in p))
 def test_08_double_buffer(self): self.assertNotEqual(pipeline_state(0,self.c)['write_buffer'],pipeline_state(self.c.buffer_switch_frames,self.c)['write_buffer'])
 def test_09_blender_and_render_scripts_compile(self):
  for n in ('blender_botranch_robot_v4.py','render_preview_v4.py'): compile((ROOT/n).read_text(),n,'exec')
 def test_10_video_1080p_30fps_30sec(self):
  p=ROOT/'output/BotRanch_V4_Demo_1080p.mp4'
  if not p.exists(): self.skipTest('Generated video is not bundled with the source-only release')
  d=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=width,height,r_frame_rate,nb_frames,codec_name','-show_entries','format=duration,size,bit_rate','-of','json',str(p)])); s=d['streams'][0]
  self.assertEqual((s['width'],s['height']),(1920,1080)); self.assertEqual(s['r_frame_rate'],'30/1'); self.assertGreaterEqual(float(d['format']['duration']),29.9); (ROOT/'output/video_probe_v4.json').write_text(json.dumps(d,indent=2),encoding='utf-8')
if __name__=='__main__': unittest.main(verbosity=2)
