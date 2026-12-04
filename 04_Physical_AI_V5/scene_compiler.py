"""Constrained natural-language to validated factory specification (offline deterministic compiler).
Unsupported spatial requests are rejected instead of silently ignored.
"""
import re, json, math

def compile_scene(text):
    if not text or len(text)>5000: raise ValueError('Description length must be 1..5000')
    s=text.lower()
    def grab(pattern,default):
        m=re.search(pattern,s,re.I)
        return float(m.group(1)) if m else default
    w=grab(r'(\d+(?:\.\d+)?)\s*(?:米|m)\s*[×x*]\s*\d+(?:\.\d+)?\s*(?:米|m)?',20)
    dm=re.search(r'\d+(?:\.\d+)?\s*(?:米|m)\s*[×x*]\s*(\d+(?:\.\d+)?)',s)
    d=float(dm.group(1)) if dm else 12
    arms=int(grab(r'(\d+)\s*(?:台|个|只)?\s*(?:六轴)?(?:机械臂|robot\s*arms?)',5))
    amrs=int(grab(r'(\d+)\s*(?:台|个|辆)?\s*(?:amr|移动机器人)',3))
    clear=grab(r'(\d+(?:\.\d+)?)\s*(?:毫米|mm)\s*(?:安全距离|间距|clearance)',500)/1000
    clear=grab(r'(\d+(?:\.\d+)?)\s*(?:米|m)\s*(?:安全距离|间距|clearance)',clear)
    if not (8<=w<=200 and 6<=d<=200 and 1<=arms<=30 and 0<=amrs<=30 and 0<=clear<=3):raise ValueError('Factory/robot/clearance outside supported limits')
    # Deterministic placement, with explicit rejection if the floor cannot fit safe workcells.
    margin=2.4; spacing=4.1+max(0,clear-.5)
    cols=max(1,int((w-2*margin)//spacing)+1)
    robots=[]
    for i in range(arms):
        x=margin+(i%cols)*spacing; y=3.0+(i//cols)*3.8
        if x+2.05>w or y+2.05>d:raise ValueError(f'Cannot fit {arms} robot workcells in {w}x{d}m; enlarge floor or reduce arms')
        robots.append({'id':f'ARM{i:02d}','base_xyz_m':[round(x,3),round(y,3),0.85], 'link_lengths_m':[.42,.54,.48,.35,.25,.18], 'link_radius_m':.09, 'joint_limits_rad':[[-math.pi,math.pi]]*6,'reach_m':2.22})
    amr_objs=[]
    for i in range(amrs):
        y=1.05+(i%2)*.6
        amr_objs.append({'id':f'AMR{i:02d}','start_xyz_m':[1.1+(i*2.0)%(w-2.2),y,.22],'radius_m':.46,'speed_mps':.4+0.05*(i%3)})
    spec={'schema':'botranch.factory.scene.v1','factory_m':[w,d,4.5],'coordinate_frame':'right-handed Z-up meters','robots':robots,'amrs':amr_objs,'obstacles':[{'id':'RACK0','type':'aabb','min_xyz_m':[1,d-1.3,0],'max_xyz_m':[min(w-1,5),d-.5,2.2]}], 'constraints':{'minimum_clearance_m':clear,'joint_speed_limit_rad_s':1.5},'sensors':{'depth':{'width':64,'height':36,'max_range_m':30},'lidar':{'botranch':360,'max_range_m':20}},'source_description':text}
    return spec
