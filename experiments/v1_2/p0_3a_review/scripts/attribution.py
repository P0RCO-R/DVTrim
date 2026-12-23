#!/usr/bin/env python3
"""Independent residual attribution for kernel A on the NEW 64 cases.

Variants: LUT1-direct vs LUT2-inversion; exact vs 6-decimal matrix constants;
M fused vs non-fused.  Reference = GDB-captured pre-tone IPT.
"""
import json, sys, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3a_input')
import input_exact as E
F32=np.float32
cases=json.load(open('inputs/newcases.json'))['cases']
cap=np.load('data/a_full_planes.npy')[:, :64].T.astype(np.float64)

def r6(x): return F32(round(float(x),6))
RGB6=[r6(v) for v in E.RGB2XYZ]; LMS6=[r6(v) for v in E.XYZ2LMS]

def nl(c, mode):
    c=F32(min(max(float(c),0.0),10000.0)); c=F32(abs(c))
    x=E.fma(F32(8),c,F32(1)); u=F32(E.fast_ln(x)*F32(83.4796219))
    j0=int(np.trunc(u)); fr=F32(u-F32(j0)); j0=max(0,min(j0,942))
    z0=E.fma(F32(E.LUT1[j0+1]-E.LUT1[j0]),fr,E.LUT1[j0])
    if mode=='lut1':
        return z0
    j=int(np.trunc(z0)); L2=lambda k: F32(E.LUT2[max(0,min(k,1024))])
    a=L2(j); b=L2(j+1)
    if c<=a: idx,lo,hi=j-1,L2(j-1),a
    elif c>b: idx,lo,hi=j+1,b,L2(j+2)
    else: idx,lo,hi=j,a,b
    if idx<0 or idx>=1024: return z0
    den=F32(hi-lo); frac=F32(F32(c-lo)/den) if den!=0 else F32(0)
    z=F32(F32(idx)+frac); return F32(min(max(float(z),0.0),1024.0))

def ipt(rgb, nl_mode='lut2', const='exact', mfusion=False):
    r,g,b=(F32(F32(int(v))*F32(1/65535)) for v in rgb)
    R,G,B=E._decode_pq(r),E._decode_pq(g),E._decode_pq(b)
    Mx = E.RGB2XYZ if const=='exact' else RGB6
    Lx = E.XYZ2LMS if const=='exact' else LMS6
    Z=E.fma(F32(Mx[8]),B,F32(F32(Mx[5])*G))
    X=E.fma(F32(Mx[6]),B,E.fma(F32(Mx[0]),R,F32(F32(Mx[3])*G)))
    Y=E.fma(F32(Mx[7]),B,E.fma(F32(Mx[4]),G,F32(F32(Mx[1])*R)))
    L=E.fma(F32(Lx[3]),Y,E.fma(F32(Lx[0]),X,F32(F32(Lx[6])*Z)))
    if mfusion:
        # old-model style: fuse the X*M_X + Z*M_Z pair
        M=E.fma(F32(Lx[4]),Y,E.fma(F32(Lx[1]),X,F32(F32(Lx[7])*Z)))
    else:
        M=E.fma(F32(Lx[4]),Y,F32(F32(F32(Lx[1])*X)+F32(F32(Lx[7])*Z)))
    S=F32(F32(Lx[8])*Z)
    Lp,Mp,Sp=nl(L,nl_mode),nl(M,nl_mode),nl(S,nl_mode)
    P=E.fma(E._M4,Mp,E.fma(E._M3,Lp,F32(E._M5*Sp)))
    T=E.fma(E._M7,Mp,E.fma(E._M6,Lp,F32(E._M8*Sp)))
    I=E.fma(E._M1,Mp,E.fma(E._M0,Lp,F32(E._M2*Sp)))
    return np.array([float(I),float(P),float(T)])

variants={
 'LUT2inv+exact+M_nonfused (P0-3a model)': dict(nl_mode='lut2',const='exact',mfusion=False),
 'LUT1direct+exact+M_nonfused': dict(nl_mode='lut1',const='exact',mfusion=False),
 'LUT2inv+6dec+M_nonfused': dict(nl_mode='lut2',const='six',mfusion=False),
 'LUT2inv+exact+M_fused': dict(nl_mode='lut2',const='exact',mfusion=True),
 'LUT1direct+6dec+M_nonfused (old tone model)': dict(nl_mode='lut1',const='six',mfusion=False),
 'LUT2inv+6dec+M_fused': dict(nl_mode='lut2',const='six',mfusion=True),
}
res={}
for name,kw in variants.items():
    m=np.array([ipt(c['rgb16'],**kw) for c in cases])
    d=np.abs(m-cap)
    res[name]={'maxI':float(d[:,0].max()),'maxP':float(d[:,1].max()),'maxT':float(d[:,2].max()),
               'nonzero_cases':int((d.max(axis=1)>0).sum())}
    print('%-42s max|dI|=%.3e max|dP|=%.3e max|dT|=%.3e  nz=%d/64'%(name,d[:,0].max(),d[:,1].max(),d[:,2].max(),(d.max(axis=1)>0).sum()))
json.dump(res,open('data/attribution.json','w'),indent=1)
