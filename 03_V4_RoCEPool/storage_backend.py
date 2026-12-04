"""Storage abstraction: POSIX local baseline or an already mounted RoCEPool FUSE filesystem.
No claim is made that a mount uses EFA/RDMA without independent provider counters.
"""
from pathlib import Path
import os, time, hashlib
class StorageBackend:
 def __init__(self, root):
  self.root=Path(root).expanduser().resolve(); self.root.mkdir(parents=True,exist_ok=True)
 def write(self, name, payload):
  p=self.root/name; p.parent.mkdir(parents=True,exist_ok=True)
  t=time.perf_counter()
  with p.open('wb') as f: f.write(payload); f.flush(); os.fsync(f.fileno())
  return {'bytes':len(payload),'seconds':time.perf_counter()-t,'sha256':hashlib.sha256(payload).hexdigest()}
 def read(self,name):
  t=time.perf_counter(); data=(self.root/name).read_bytes()
  return data,time.perf_counter()-t
 def remove(self,name): (self.root/name).unlink(missing_ok=True)
