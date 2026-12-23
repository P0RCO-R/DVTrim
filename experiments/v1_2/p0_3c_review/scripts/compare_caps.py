import sys, json, numpy as np
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]; ROOT=Path('/mnt/data/DV')
sys.path.insert(0,str(HERE/'scripts'))
from model import *
F=np.float32
NEU=ROOT/'work/cmtest/neutral_cm29_v205.xml'
F6=ROOT/'work/cmtest/field_6.xml'
CASES={
 'caa':      ('code',2700,NEU),
 'cdd':      ('code',35040,NEU),
 'cee':      ('code',39780,NEU),
 'cgg':      ('code',48120,NEU),
 'cii':      ('code',12345,NEU),
 'cnn_f6':   ('color',(65535,65535,0),F6),
 'coo_f6':   ('color',(0,65535,65535),F6),
 'ckk':      ('color',(40000,10000,10000),NEU),
 'ckk_f6':   ('color',(40000,10000,10000),F6),
 'caa_lg':   ('code',2700,HERE/'inputs/newliftgamma025.xml'),
 'caa_gain': ('code',2700,HERE/'inputs/newgain025.xml'),
 'caa_gamma':('code',2700,HERE/'inputs/newgamma025.xml'),
}
def ulp(a,b):
    a=F(a); b=F(b)
    ia=int(np.asarray(a).view(np.int32)); ib=int(np.asarray(b).view(np.int32))
    if np.isnan(float(a)) and np.isnan(float(b)): return 0
    return abs(ia-ib)
PT={'I_adj':'I_adj','fast_ln':'fast_ln','x':'x','rational':'rational','ln_rat':'ln_rat','cbrt':'cbrt',
    'z':'z','y_raw':'y_raw','y_clamped':'y_clamped','ln_y':'ln_y','If':'If',
    'P_gain':'P_gain','T_gain':'T_gain','scale':'scale','P_scaled':'P_scaled'}
res={'cases':{},'summary':{}}
for name,(kind,val,xml) in CASES.items():
    capf=HERE/f'data/cap_{name}.json'
    if not capf.exists():
        print('missing',name); continue
    d=json.load(open(capf))
    p=get_params(xml)
    if kind=='code':
        ipt=np.array([rgb16_to_ipt((int(val),)*3)],dtype=np.float32); desc={'code':int(val)}
    else:
        ipt=np.array([rgb16_to_ipt(tuple(int(x) for x in val))],dtype=np.float32); desc={'color':list(val)}
    ch=chain(ipt,p,'exact',clamp=False)
    chc=chain(ipt,p,'exact',clamp=True)
    pts=d['points']
    out={'desc':desc,'xml':str(xml),'entry':d['entry'],'points':{},'params':{}}
    for key,modelkey in PT.items():
        for tag in ('A_','B_'):
            k=tag+key
            if k not in pts: continue
            v=pts[k]['v'][0] if isinstance(pts[k]['v'],list) else pts[k]['v']
            mv=float(ch[modelkey][0]); mvc=float(chc[modelkey][0])
            out['points'][k]={'jit':v,'model':mv,'ulp':ulp(v,mv),'model_clamped':mvc,'ulp_clamped':ulp(v,mvc)}
    # T_scaled
    if 'A_P_scaled' in pts and 'T_scaled' in pts['A_P_scaled']:
        v=pts['A_P_scaled']['T_scaled'][0]; mv=float(ch['T_scaled'][0]); mvc=float(chc['T_scaled'][0])
        out['points']['A_T_scaled']={'jit':v,'model':mv,'ulp':ulp(v,mv),'model_clamped':mvc,'ulp_clamped':ulp(v,mvc)}
    # captured params
    def st(k,slot):
        return pts.get(k,{}).get('stack',{}).get(slot)
    for k,slot,pv in [('A_fast_ln','sor_slot',p.sor),('B_fast_ln','sor_slot',p.sor),
                      ('A_x','c1',p.c1),('A_x','c2',p.c2),('A_x','c3',p.c3),('A_x','power',p.power),
                      ('B_x','c1',p.c1),('B_x','c2',p.c2),('B_x','c3',p.c3),('B_x','power',p.power),
                      ('A_scale','targetMax',float(te.TARGET_MAX_DEFAULT)),('A_scale','scale32',32.0)]:
        v=st(k,slot)
        if v is not None:
            out['params'][f'{k}:{slot}']={'jit':v,'model':float(pv),'ulp':ulp(v,pv)}
    # P/T at I_adj vs pre-tone IPT
    if 'A_I_adj' in pts and 'stack' in pts['A_I_adj']:
        for slot,idx in [('P',1),('T',2)]:
            v=pts['A_I_adj']['stack'].get(slot); mv=float(ipt[0,idx])
            if v is not None: out['points']['A_IPT_'+slot]={'jit':v,'model':mv,'ulp':ulp(v,mv),'model_clamped':mv,'ulp_clamped':ulp(v,mv)}
    nz=[k for k,v in out['points'].items() if v['ulp']!=0]
    nzc=[k for k,v in out['points'].items() if v['ulp_clamped']!=0]
    nzp=[k for k,v in out['params'].items() if v['ulp']!=0]
    out['nonzero_points']=nz; out['nonzero_points_clamped']=nzc; out['nonzero_params']=nzp
    out['n_points']=len(out['points'])
    out['I_adj']=float(ch['I_adj'][0]); out['I_adj_gt_1']=bool(float(ch['I_adj'][0])>1.0)
    res['cases'][name]=out
    print(name,'I_adj=%.6f'%float(ch['I_adj'][0]),'points=%d nz=%d nz_clamped=%d params_nz=%s'%(len(out['points']),len(nz),len(nzc),nzp))
res['summary']={'cases':len(res['cases']),
 'total_points':sum(c['n_points'] for c in res['cases'].values()),
 'total_nonzero_points':sum(len(c['nonzero_points']) for c in res['cases'].values()),
 'total_nonzero_params':sum(len(c['nonzero_params']) for c in res['cases'].values()),
 'total_nonzero_points_clamped':sum(len(c['nonzero_points_clamped']) for c in res['cases'].values())}
json.dump(res,open(HERE/'data/cap_compare_review.json','w'),indent=1)
print(res['summary'])
