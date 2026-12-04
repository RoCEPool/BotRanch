"""BotRanch: voice -> editable brief -> render job."""
import json, os, re, shutil, subprocess, threading, uuid, wave, math
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel, Field

BASE=Path(__file__).resolve().parent
OUTPUT=Path(os.getenv('BOTRANCH_OUTPUT_ROOT','/mnt/rocepool/botranch')).resolve()
BLENDER=os.getenv('BLENDER_BIN','blender')
app=FastAPI(title='BotRanch Blender V5')
jobs={}

class Request(BaseModel):
    description:str=Field(min_length=3,max_length=5000)
    width:int=1920
    height:int=1080
    fps:int=30
    duration_sec:int=12
    samples:int=64
    storage_backend:str='rocepool_aws_3node'


def parse_description(text):
    """Deterministic defaults; model parsing is optional and never fabricates measurements."""
    def number(pattern,default,lo,hi):
        m=re.search(pattern,text,re.I)
        return max(lo,min(hi,int(m.group(1)))) if m else default
    return {'arms':number(r'(\d+)\s*(?:台|个|只)?\s*(?:机械臂|robot\s*arms?)',5,1,30),
            'amrs':number(r'(\d+)\s*(?:台|个|辆)?\s*(?:AMR|移动机器人)',3,0,30),
            'factory_width_m':20.0,'factory_depth_m':12.0,
            'show_joint_labels':True,'show_reach':True,'show_clearance':True,
            'show_world_state':True,'show_depth':True,'show_lidar':True,'show_timestamps':True}

def check_storage(backend):
    if backend=='local_demo':
        return BASE/'local_output'
    if backend!='rocepool_aws_3node':
        raise ValueError('Unknown storage backend')
    mount=Path('/mnt/rocepool')
    if not mount.is_mount():
        raise RuntimeError('RoCEPool mount missing at /mnt/rocepool; refusing silent local fallback')
    return OUTPUT

def validate(req):
    if req.width not in (1280,1920,2560,3840) or req.height not in (720,1080,1440,2160) or (req.width,req.height) not in ((1280,720),(1920,1080),(2560,1440),(3840,2160)):
        raise ValueError('Resolution must be 720p, 1080p, 1440p, or 4K')
    if not 1<=req.duration_sec<=120 or not 12<=req.fps<=60 or not 8<=req.samples<=512:
        raise ValueError('Duration 1–120s, FPS 12–60, samples 8–512')

@app.get('/',response_class=HTMLResponse)
def index(): return (BASE/'ui.html').read_text()

@app.post('/api/transcribe')
async def transcribe(audio:UploadFile=File(...)):
    key=os.getenv('OPENAI_API_KEY')
    if not key: raise HTTPException(503,'OPENAI_API_KEY is not configured')
    data=await audio.read()
    if len(data)>20*1024*1024: raise HTTPException(413,'Audio too large')
    try:
        from openai import OpenAI
        import io
        f=io.BytesIO(data); f.name=audio.filename or 'recording.webm'
        out=OpenAI(api_key=key).audio.transcriptions.create(model=os.getenv('OPENAI_TRANSCRIBE_MODEL','gpt-4o-mini-transcribe'),file=f)
        return {'text':out.text}
    except Exception as e:
        raise HTTPException(502,f'Transcription failed: {type(e).__name__}')

@app.post('/api/jobs')
def submit(req:Request):
    try: validate(req); root=check_storage(req.storage_backend)
    except (ValueError,RuntimeError) as e: raise HTTPException(400,str(e))
    jid=uuid.uuid4().hex[:12]; folder=root/jid; folder.mkdir(parents=True,exist_ok=False)
    from scene_compiler import compile_scene
    try: scene_spec=compile_scene(req.description)
    except ValueError as e: raise HTTPException(422,str(e))
    cfg={**req.model_dump(),**parse_description(req.description),'job_id':jid}
    cfg['arms']=len(scene_spec['robots']);cfg['amrs']=len(scene_spec['amrs'])
    cfg['factory_width_m'],cfg['factory_depth_m']=scene_spec['factory_m'][:2]
    (folder/'scene.json').write_text(json.dumps(scene_spec,ensure_ascii=False,indent=2))
    (folder/'config.json').write_text(json.dumps(cfg,ensure_ascii=False,indent=2))
    jobs[jid]={'id':jid,'status':'queued','folder':str(folder),'config':cfg}
    threading.Thread(target=run_job,args=(jid,),daemon=True).start()
    return {'id':jid,'status':'queued','config':cfg}

def run_job(jid):
    job=jobs[jid]; folder=Path(job['folder']); cfg=job['config']
    job['status']='running'
    try:
        from physical_runtime import generate
        spec=json.loads((folder/'scene.json').read_text())
        generate(spec,folder/'simulation',fps=cfg['fps'],seconds=cfg['duration_sec'],sensor_stride=max(1,cfg['fps']//3))
    except Exception as e:
        job['status']='failed';job['error']='Simulation failed: '+str(e);return
    cmd=[BLENDER,'--background','--python',str(BASE/'factory_blender.py'),'--','--config',str(folder/'config.json'),'--output',str(folder)]
    try:
        with (folder/'render.log').open('w') as log:
            result=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=False)
        if result.returncode: raise RuntimeError(f'Blender exited {result.returncode}; inspect render.log')
        job['status']='complete'
    except Exception as e:
        job['status']='failed'; job['error']=str(e)

@app.get('/api/jobs/{jid}')
def status(jid:str):
    job=jobs.get(jid)
    if not job: raise HTTPException(404,'Job not found in this process')
    return {k:v for k,v in job.items() if k!='folder'} | {'files': [p.name for p in Path(job['folder']).iterdir()]}

@app.get('/api/jobs/{jid}/files/{name}')
def download(jid:str,name:str):
    job=jobs.get(jid)
    if not job: raise HTTPException(404,'Job not found')
    if name not in ('factory.mp4','telemetry.csv','config.json','render.log','world_state.json','scene.json'):
        raise HTTPException(400,'Invalid filename')
    p=Path(job['folder'])/name
    if not p.exists(): raise HTTPException(404,'File not ready')
    return FileResponse(p,filename=name)
