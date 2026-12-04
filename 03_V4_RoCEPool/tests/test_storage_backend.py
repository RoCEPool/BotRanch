import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from storage_backend import StorageBackend
class TestStorage(unittest.TestCase):
 def test_roundtrip(self):
  with tempfile.TemporaryDirectory() as d:
   b=StorageBackend(d); data=b'robot-data'*1000; r=b.write('a/b.bin',data); out,_=b.read('a/b.bin'); self.assertEqual(out,data); self.assertEqual(r['bytes'],len(data)); b.remove('a/b.bin'); self.assertFalse((Path(d)/'a/b.bin').exists())
if __name__=='__main__': unittest.main()
