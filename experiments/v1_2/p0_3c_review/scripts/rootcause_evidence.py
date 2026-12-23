import sys, json, numpy as np
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]; ROOT=Path('/mnt/data/DV')
sys.path.insert(0,str(HERE/'scripts'))
from model import *
sys.path.insert(0,str(ROOT/'work/reverse_tone'))
from cm_offline_tone import fast_cbrt as old_cbrt
F=np.float32
def ulp(a,b):
    ia=int(np.asarray(F(a)).view(np.int32)); ib=int(np.asarray(F(b)).view(np.int32))
    if np.isnan(float(a)) and np.isnan(float(b)): return 0
    return abs(ia-ib)
NEU=ROOT/'work/cmtest/neutral_cm29_v205.xml'
cases={'caa':('code',2700,NEU),'cdd':('code',35040,NEU),'cee':('code',39780,NEU),
       'cgg':('code',48120,NEU),'cii':('code',12345,NEU)}
res={}
for name,(kind,val,xml) in cases.items():
    d=json.load(open(HERE/f'data/cap_{name}.json')); pts=d['points']
    p=get_params(xml); ipt=np.array([rgb16_to_ipt((int(val),)*3)],dtype=np.float32)
    ch=chain(ipt,p,'exact',clamp=False)
    # recompute variants from the captured (or model) intermediates
    tone_in=ch['I_adj']; lnI=ch['fast_ln']; x=ch['x']; rat=ch['rational']; lnr=ch['ln_rat']; cbrt=ch['cbrt']; y=ch['y_clamped']; lny=ch['ln_y']
    x_dbl=np.power(np.maximum(tone_in.astype(np.float64),0),float(p.sor)).astype(np.float32)
    x_dbl=np.where(tone_in>0,x_dbl,F(0.0)).astype(np.float32)
    # non-FMA rational (separate f32 mul then add)
    num_nf=(F(p.c2)*x).astype(F)+F(p.c1); den_nf=(F(p.c3)*x).astype(F)+F(1.0)
    rat_nf=(num_nf/den_nf).astype(np.float32)
    # cbrt with two roundings (old cm_offline_tone fast_cbrt)
    cbrt_2r=np.array([old_cbrt(float(r)) for r in rat],dtype=np.float32)
    # final: skip fast_pow
    If_skip=y
    If_dbl=np.where(y>0,np.power(np.maximum(y.astype(np.float64),0),float(p.power)),0.0).astype(np.float32)
    if float(p.power)==1.0: If_dbl=y
    row={'code':int(val),'power':float(p.power)}
    def cmp(tag,jit,model,alt,altname):
        row[tag]={'jit':float(jit),'model':float(model),'ulp_model':ulp(jit,model),
                  'alt':float(alt),'alt_name':altname,'ulp_alt':ulp(jit,alt)}
    cmp('x',pts['A_x']['v'][0],x[0],x_dbl[0],'double_pow')
    cmp('rational',pts['A_rational']['v'][0],rat[0],rat_nf[0],'nonFMA_mul_add')
    cmp('cbrt',pts['A_cbrt']['v'][0],cbrt[0],cbrt_2r[0],'two_rounding_r')
    cmp('If',pts['A_If']['v'][0],ch['If'][0],If_skip[0],'skip_fast_pow')
    row['y_clamped_vs_If']={'y':float(y[0]),'If':float(ch['If'][0]),'ulp':ulp(y[0],ch['If'][0])}
    row['ln_y_vs_If']={'ln_y':float(lny[0]),'If':float(ch['If'][0])}
    res[name]=row
    print(name,'x: model ulp=%d alt(%s) ulp=%d | rat: model=%d alt(%s)=%d | cbrt: model=%d alt(%s)=%d | If: model=%d alt(%s)=%d | y_vs_If ulp=%d'%(
        row['x']['ulp_model'],row['x']['alt_name'],row['x']['ulp_alt'],
        row['rational']['ulp_model'],row['rational']['alt_name'],row['rational']['ulp_alt'],
        row['cbrt']['ulp_model'],row['cbrt']['alt_name'],row['cbrt']['ulp_alt'],
        row['If']['ulp_model'],row['If']['alt_name'],row['If']['ulp_alt'],row['y_clamped_vs_If']['ulp']))
json.dump(res,open(HERE/'data/rootcause_evidence.json','w'),indent=1)
