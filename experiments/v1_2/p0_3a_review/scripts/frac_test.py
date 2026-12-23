#!/usr/bin/env python3
"""Test the c==0 fallback mechanism: idx-based (P0-3a model) vs frac(u)-based (JIT disasm)."""
import json, sys, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3a_input')
import input_exact as E
F32=np.float32
cases=json.load(open('inputs/fraccases.json'))['cases']
cap=np.load('data/frac/a_full_planes.npy')[:, :64].T.astype(np.float64)  # [64,3]

def fma(a,b,c): return E.fma(a,b,c)
def nl_variant(cc, mode):
    c=F32(min(max(float(cc),0.0),10000.0)); c=F32(abs(c))
    x=fma(F32(8),c,F32(1)); u=F32(E.fast_ln(x)*F32(83.4796219))
    j0=int(np.trunc(u)); fr=F32(u-F32(j0)); j0=max(0,min(j0,942))
    z0=fma(F32(E.LUT1[j0+1]-E.LUT1[j0]),fr,E.LUT1[j0])
    j=int(np.trunc(z0)); L2=lambda k: F32(E.LUT2[max(0,min(k,1024))])
    a=L2(j); b=L2(j+1)
    if c<=a: idx,lo,hi=j-1,L2(j-1),a
    elif c>b: idx,lo,hi=j+1,b,L2(j+2)
    else: idx,lo,hi=j,a,b
    if mode=='idx':
        fb = (idx<0 or idx>=1024)
    else:
        fb = (float(fr)<=float(F32(1e-4))) or (float(fr)>=float(F32(0.9999)))
    if fb:
        z=z0
    else:
        den=F32(hi-lo); frac=F32(F32(c-lo)/den) if den!=0 else F32(0)
        z=F32(F32(idx)+frac); z=F32(min(max(float(z),0.0),1024.0))
    return z

def ipt_variant(rgb, mode):
    r,g,b=(F32(F32(int(v))*F32(1/65535)) for v in rgb)
    R,G,B=E._decode_pq(r),E._decode_pq(g),E._decode_pq(b)
    Z=fma(F32(E.RGB2XYZ[8]),B,F32(F32(E.RGB2XYZ[5])*G))
    X=fma(F32(E.RGB2XYZ[6]),B,fma(F32(E.RGB2XYZ[0]),R,F32(F32(E.RGB2XYZ[3])*G)))
    Y=fma(F32(E.RGB2XYZ[7]),B,fma(F32(E.RGB2XYZ[4]),G,F32(F32(E.RGB2XYZ[1])*R)))
    L=fma(F32(E.XYZ2LMS[3]),Y,fma(F32(E.XYZ2LMS[0]),X,F32(F32(E.XYZ2LMS[6])*Z)))
    M=fma(F32(E.XYZ2LMS[4]),Y,F32(F32(F32(E.XYZ2LMS[1])*X)+F32(F32(E.XYZ2LMS[7])*Z)))
    S=F32(F32(E.XYZ2LMS[8])*Z)
    Lp,Mp,Sp=nl_variant(L,mode),nl_variant(M,mode),nl_variant(S,mode)
    P=fma(E._M4,Mp,fma(E._M3,Lp,F32(E._M5*Sp)))
    T=fma(E._M7,Mp,fma(E._M6,Lp,F32(E._M8*Sp)))
    I=fma(E._M1,Mp,fma(E._M0,Lp,F32(E._M2*Sp)))
    return np.array([float(I),float(P),float(T)])

for mode in ['idx','frac']:
    m=np.array([ipt_variant(c['rgb16'],mode) for c in cases])
    d=np.abs(m-cap)
    nz=(d.max(axis=1)>0).sum()
    print('mode',mode,': max|d| =',d.max(),' nonzero cases',nz,'/64')
    if nz:
        for x in np.where(d.max(axis=1)>0)[0][:8]:
            print('  x',x,cases[x]['rgb16'],'d',d[x].tolist(),'cap',cap[x].tolist(),'model',m[x].tolist())
# compare idx vs frac model directly
mi=np.array([ipt_variant(c['rgb16'],'idx') for c in cases])
mf=np.array([ipt_variant(c['rgb16'],'frac') for c in cases])
dd=np.abs(mi-mf)
print('idx-model vs frac-model: max|d| =',dd.max(),' cases differing:',int((dd.max(axis=1)>0).sum()))
json.dump({'idx_vs_capture_max':float(np.abs(mi-cap).max()),'frac_vs_capture_max':float(np.abs(mf-cap).max()),
 'idx_vs_frac_max':float(dd.max()),'idx_vs_frac_cases':int((dd.max(axis=1)>0).sum())},open('data/frac/frac_check.json','w'),indent=1)
