import re, json, sys, numpy as np
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]; ROOT=Path('/mnt/data/DV')
sys.path.insert(0,str(HERE)); sys.path.insert(0,str(ROOT/'cm_offline_reverse/python'))
import tone_exact as te
from cm_offline_input_exact import rgb16_to_ipt
from cm_offline_ref import parse_xml
from cm29_params import CM29Params
F=np.float32

def parse(path):
    txt=open(path).read()
    blocks=txt.split('=== HIT ')
    d={}
    for b in blocks[1:]:
        head=b.split('\n',1)[0]
        addr=int(head.split()[0],16)
        d[addr]=b
    def lane(block, key):
        m=re.search(key+r'\s*\[([^\]]*)\]',block)
        if not m: return None
        vals=[float(x) for x in m.group(1).split(',')]
        return F(vals[0])
    out={}
    b=d.get(0x7ffff7788a9f,''); out['I_adj']=lane(b,r'ymm0 I_adj')
    b=d.get(0x7ffff7788c3e,''); out['fastln']=lane(b,r'ymm6 fastln')
    b=d.get(0x7ffff7788de8,''); out['x_pow']=lane(b,r'ymm4 x_pow')
    b=d.get(0x7ffff7788e00,''); out['rational']=lane(b,r'ymm1 rational')
    b=d.get(0x7ffff7788f32,''); out['ln_rat']=lane(b,r'ymm4 ln_rat')
    b=d.get(0x7ffff7789004,''); out['cbrt']=lane(b,r'ymm8 cbrt')
    b=d.get(0x7ffff778907b,''); out['z']=lane(b,r'ymm1 z')
    b=d.get(0x7ffff7789089,''); out['y_raw']=lane(b,r'ymm1 y_raw')
    b=d.get(0x7ffff77890a3,''); out['y']=lane(b,r'ymm4 y_clamped')
    b=d.get(0x7ffff7789130,''); out['power_ln']=lane(b,r'ymm4 power_ln')
    b=d.get(0x7ffff77891f7,''); out['If']=lane(b,r'ymm4\?')
    # params from stack at 0x8de8
    b=d.get(0x7ffff7788de8,'')
    for nm,pat in [('c2',r'\[rsp\+0x570\] c2 = ([^ ]+)'),('c1',r'\[rsp\+0x670\] c1 = ([^ ]+)'),('c3',r'\[rsp\+0x380\] c3 = ([^ ]+)'),('power',r'\[rsp\+0x7a0\] power = ([^ ]+)')]:
        m=re.search(pat,b); out[nm]=F(float(m.group(1))) if m else None
    return out

def expected(code, xml):
    l1,trim,smin,smax,tmin,tmax=parse_xml(xml)
    p=CM29Params.from_l1_l2(l1,source_min_nits=smin,source_max_nits=smax,target_min_nits=tmin,target_max_nits=tmax,trim=trim)
    ipt=np.array(rgb16_to_ipt((code,code,code)),dtype=np.float32)
    I,P,T=te.tone_ipt(ipt.reshape(1,3),p,0.015076143681142613,0.5080721457564012)
    Iadj=te._fma(np.float32(p.chroma_weight),np.float32(0.0),ipt[0]).astype(np.float32)
    x=te.fast_pow(Iadj,np.float32(p.sor))
    num=te._fma(np.float32(p.c2),x,np.float32(p.c1)); den=te._fma(x,np.float32(p.c3),np.float32(1.0)); rat=(num/den).astype(np.float32)
    z=te.fast_cbrt(rat)
    y=te._fma(z,np.float32(p.slope),np.float32(p.offset)); y=np.maximum(y,np.float32(0)).astype(np.float32)
    return dict(I=ipt[0],I_adj=Iadj,fastln=te.fast_ln(np.array([Iadj],np.float32))[0],x_pow=x,rational=rat,ln_rat=te.fast_ln(np.array([rat],np.float32))[0],cbrt=z,z=z,y_raw=y,y=y,power_ln=te.fast_ln(np.array([y],np.float32))[0],If=te.fast_pow(y,np.float32(p.power)),If_clipped=I[0],c1=np.float32(p.c1),c2=np.float32(p.c2),c3=np.float32(p.c3),power=np.float32(p.power),sor=np.float32(p.sor))

codes=[2700,30360,32580,35040,39780,41100,48120,6000,30000,50000]
res={}
for c in codes:
    cap=parse(HERE/f'logs/cap_{c}.txt')
    exp=expected(c, ROOT/'work/cmtest/neutral_cm29_v205.xml')
    row={}
    for k in ['I_adj','fastln','x_pow','rational','ln_rat','cbrt','z','y_raw','y','power_ln','If']:
        cv=cap.get(k); ev=exp.get(k)
        if cv is None or ev is None: row[k]=None; continue
        row[k]={'cap':float(cv),'exp':float(ev),'ulp':int(abs(int(np.float32(cv).view(np.int32))-int(np.float32(ev).view(np.int32))))}
    row['params']={k:{'cap':float(cap[k]) if cap.get(k) is not None else None,'exp':float(exp[k])} for k in ['c1','c2','c3','power']}
    row['I_input']=float(exp['I'])
    res[c]=row
    print(f'code {c}: ' + ' '.join(f"{k}:{row[k]['ulp']}ulp" for k in ['I_adj','fastln','x_pow','rational','ln_rat','cbrt','z','y','power_ln','If'] if row[k]))
    print('   params',row['params'])
json.dump(res,open(HERE/'data/cap_compare.json','w'),indent=2,default=float)
