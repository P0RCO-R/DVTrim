import sys, numpy as np, re
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]; ROOT=Path('/mnt/data/DV')
sys.path.insert(0,str(HERE)); sys.path.insert(0,str(HERE/'scripts')); sys.path.insert(0,str(ROOT/'cm_offline_reverse/python'))
import tone_exact as te
from cm_offline_input_exact import rgb16_to_ipt
from cm_offline_ref import parse_xml
from cm29_params import CM29Params
from cm29_lut import load_lut, sample_lut
from cm29_tone import tone_ipt as old_tone
from tiffio import read_tiff16
F=np.float32
lut,hdr=load_lut(); dom=hdr['domain']
l1,trim,smin,smax,tmin,tmax=parse_xml(ROOT/'work/cmtest/neutral_cm29_v205.xml')
p=CM29Params.from_l1_l2(l1,source_min_nits=smin,source_max_nits=smax,target_min_nits=tmin,target_max_nits=tmax,trim=trim)
rows=np.arange(1080)*60
ipt=np.array([rgb16_to_ipt((int(c),)*3) for c in rows],dtype=np.float32)
I0,P0,T0=ipt[:,0],ipt[:,1],ipt[:,2]
rad=np.sqrt(te._fma(T0,T0,(P0*P0).astype(np.float32))).astype(np.float32)
I_adj=te._fma(np.float32(p.chroma_weight),rad,I0)
def pack(If):
    half=np.float32(0.5)
    num_s=te._fma((half*I_adj).astype(np.float32),If,If)
    den_s=te._fma((half*If).astype(np.float32),I_adj,I_adj)
    den_s=np.maximum(den_s,te.CHROMA_EPS).astype(np.float32)
    s=(num_s/den_s).astype(np.float32)
    s=(np.minimum(np.maximum(s,np.float32(0.5)),np.float32(2.0))*np.float32(p.edge_weight)).astype(np.float32)
    Pg=(s*P0).astype(np.float32); Tg=(s*T0).astype(np.float32)
    m=np.maximum(np.abs(Pg),np.abs(Tg)).astype(np.float32)
    scale=np.where(m<=te.TARGET_MAX_DEFAULT,te.PT_SCALE,(np.float32(32.0)/np.maximum(m,te.CHROMA_EPS)).astype(np.float32))
    Ps=np.minimum(np.maximum((Pg*scale).astype(np.float32),np.float32(-32.0)),np.float32(32.0)).astype(np.float32)
    Ts=np.minimum(np.maximum((Tg*scale).astype(np.float32),np.float32(-32.0)),np.float32(32.0)).astype(np.float32)
    return np.clip(If,dom[0],dom[1]).astype(np.float32),Ps,Ts
sor=np.float32(p.sor)
x=te.fast_pow(I_adj,sor)
num=te._fma(np.float32(p.c2),x,np.float32(p.c1)); den=te._fma(x,np.float32(p.c3),np.float32(1.0))
rat=(num/den).astype(np.float32); rat=np.maximum(rat,np.float32(0)).astype(np.float32)
z=te.fast_cbrt(rat)
y=np.maximum(te._fma(z,np.float32(p.slope),np.float32(p.offset)),np.float32(0)).astype(np.float32)
If=te.fast_pow(y,np.float32(p.power))
V={'exact':If,'no_finalpow':y}
# python x^sor
x2=np.array([np.float32(float(v)**float(sor)) for v in I_adj],dtype=np.float32)
n2=te._fma(np.float32(p.c2),x2,np.float32(p.c1)); d2=te._fma(x2,np.float32(p.c3),np.float32(1.0)); r2=np.maximum((n2/d2).astype(np.float32),np.float32(0)).astype(np.float32)
z2=te.fast_cbrt(r2); y2=np.maximum(te._fma(z2,np.float32(p.slope),np.float32(p.offset)),np.float32(0)).astype(np.float32); V['py_x']=te.fast_pow(y2,np.float32(p.power))
# python cbrt
z3=np.array([np.float32(float(v)**(1.0/3.0)) if v>0 else np.float32(0) for v in rat],dtype=np.float32); y3=np.maximum(te._fma(z3,np.float32(p.slope),np.float32(p.offset)),np.float32(0)).astype(np.float32); V['py_cbrt']=te.fast_pow(y3,np.float32(p.power))
# python final pow (power=1 -> y)
V['py_final']=np.array([np.float32(float(v)**float(p.power)) if v>0 else np.float32(0) for v in y],dtype=np.float32)
# python rational
r4=np.array([np.float32((p.c1+p.c2*float(xx))/(1.0+p.c3*float(xx))) for xx in x],dtype=np.float32); r4=np.maximum(r4,np.float32(0)).astype(np.float32)
z4=te.fast_cbrt(r4); y4=np.maximum(te._fma(z4,np.float32(p.slope),np.float32(p.offset)),np.float32(0)).astype(np.float32); V['py_rational']=te.fast_pow(y4,np.float32(p.power))
V['old']=old_tone(ipt.astype(np.float64),p,dom[0],dom[1])[0].astype(np.float32)
act=read_tiff16(ROOT/'work/cmtest/vramp_rgb.tif')[:,0,:]
badmap={}
for name,Ifv in V.items():
    Iclip,Ps,Ts=pack(Ifv)
    out=np.array([sample_lut(lut,float(Iclip[i]),float(Ps[i]),float(Ts[i])) for i in range(1080)],dtype=np.uint16)
    d=np.abs(out.astype(int)-act.astype(int)); bad=np.where(d.max(1)>0)[0]
    badmap[name]=bad.tolist()
    print(f'{name:14s} bad={len(bad):3d} rows={bad.tolist()[:25]}')
# JIT captured If
def capif(c):
    txt=open(HERE/f'logs/cap_{c}.txt').read()
    b=txt.split('=== HIT 0x7ffff77891f7')[1]
    m=re.search(r'ymm4\? \[([^\]]*)\]',b)
    return np.float32(float(m.group(1).split(',')[0]))
print('\nIf comparison at failing rows (JIT captured vs variants):')
for r in [45,506,543,584,663,685,802]:
    c=int(rows[r]); j=capif(c)
    print(f'row {r} code {c}: JIT={float(j):.10f} ' + ' '.join(f'{k}={float(V[k][r]):.10f}' for k in ['exact','no_finalpow','py_x','py_cbrt','py_final','py_rational','old']))
