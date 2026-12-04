import argparse,json,os,statistics,time,hashlib
from storage_backend import StorageBackend
p=argparse.ArgumentParser(); p.add_argument('--local',default='/tmp/robot_factory_local_bench'); p.add_argument('--rocepool',required=True,help='EXISTING mounted RoCEPool FUSE directory'); p.add_argument('--size-mb',type=int,default=16); p.add_argument('--iterations',type=int,default=5); p.add_argument('--out',default='output/storage_comparison.json'); a=p.parse_args()
if a.size_mb<1 or a.iterations<1: p.error('size and iterations must be positive')
if not os.path.ismount(a.rocepool): p.error('RoCEPool path is not a mountpoint; refusing to benchmark local disk as remote storage')
blob=os.urandom(a.size_mb*1024*1024); result={}
for name,root in [('local',a.local),('rocepool',a.rocepool)]:
 b=StorageBackend(root); rows=[]
 for i in range(a.iterations):
  key=f'robot_bench_{os.getpid()}_{i}.bin'
  try:
   w=b.write(key,blob); data,read_s=b.read(key)
   if hashlib.sha256(data).hexdigest()!=w['sha256']: raise RuntimeError('data corruption')
   rows.append({'write_s':w['seconds'],'read_s':read_s,'correct':True})
  finally: b.remove(key)
 result[name]={'runs':rows,'write_MiBps_median':statistics.median(a.size_mb/r['write_s'] for r in rows),'read_MiBps_median':statistics.median(a.size_mb/r['read_s'] for r in rows)}
result['ratios_rocepool_over_local']={k:result['rocepool'][k]/result['local'][k] for k in ('write_MiBps_median','read_MiBps_median')}; result['note']='Client POSIX end-to-end; OS cache and fsync semantics may differ. EFA hardware path not independently proven.'
os.makedirs(os.path.dirname(a.out) or '.',exist_ok=True); open(a.out,'w').write(json.dumps(result,indent=2)); print(json.dumps(result,indent=2))
