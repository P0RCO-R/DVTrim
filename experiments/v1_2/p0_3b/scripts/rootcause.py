#!/usr/bin/env python3
"""Quantify the two P0-3a model defects and their root causes."""
import json, sys, importlib.util, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as E2
spec=importlib.util.spec_from_file_location('E1','/mnt/data/DV/work/v1_2/p0_3a_input/input_exact.py')
E1=importlib.util.module_from_spec(spec); spec.loader.exec_module(E1)
F32=np.float32
R='/mnt/data/DV/work/v1_2/p0_3a_review/'
P='/mnt/data/DV/work/v1_2/p0_3a_input/'
out={}

# --- old vs new u across P0-3a review newcases ---
cases=json.load(open(R+'inputs/newcases.json'))['cases']
maxdu=0; ngt=0; tot=0; maxold_ln=0; maxnew_ln=0
for c in cases:
    dbg={}; E2.rgb16_to_ipt(c['rgb16'], debug=dbg)
    for ch in 'LMS':
        cc=dbg[ch]['c']; x=E2.fma(F32(8),F32(cc),F32(1))
        old_ln=float(E1.fast_ln(x)); old_u=float(F32(old_ln*F32(83.4796219)))
        new_ln=float(E2.fast_ln(x)); new_u=float(F32(new_ln*F32(83.4796219)))
        true_ln=float(np.log(np.float64(x)))
        du=abs(old_u-new_u); maxdu=max(maxdu,du); tot+=1
        if du>0.01: ngt+=1
        maxold_ln=max(maxold_ln,abs(old_ln-true_ln)); maxnew_ln=max(maxnew_ln,abs(new_ln-true_ln))
out['newcases_old_vs_new_u']={'max_abs_du':maxdu,'channels_du_gt_0.01':ngt,'channels':tot,
    'max_old_ln_err_vs_np':maxold_ln,'max_new_ln_err_vs_np':maxnew_ln}
print('newcases: old-vs-new u max %.6g, >0.01: %d/%d; old ln err %.3g, new ln err %.3g'%(maxdu,ngt,tot,maxold_ln,maxnew_ln))

# --- x=38 M detailed ---
dbg={}; E2.rgb16_to_ipt((45000,12000,30000), debug=dbg)
cc=dbg['M']['c']; x=E2.fma(F32(8),F32(cc),F32(1))
old_ln=float(E1.fast_ln(x)); new_ln=float(E2.fast_ln(x)); true_ln=float(np.log(np.float64(x)))
out['x38_M']={'c':float(cc),'x':float(x),'old_ln':old_ln,'new_ln':new_ln,'true_ln':true_ln,
              'old_u':float(F32(old_ln*F32(83.4796219))),'new_u':float(F32(new_ln*F32(83.4796219))),
              'true_u':true_ln*83.4796219}
print('x=38 M:',out['x38_M'])

# --- old vs new IPT on frac64 (reproduce review's 11/64 mismatch) ---
cases=json.load(open(R+'inputs/fraccases.json'))['cases']
cap=np.load(R+'data/frac/a_full_planes.npy')[:, :64].T.astype(np.float64)
for name,E in [('old',E1),('new',E2)]:
    mod=np.array([[float(v) for v in E.rgb16_to_ipt(c['rgb16'])] for c in cases])
    d=np.abs(cap-mod); nz=int((d.max(axis=1)>0).sum())
    out[name+'_frac64']={'maxabs':float(d.max()),'nonzero':nz,'per_plane':d.max(axis=0).tolist()}
    print(name,'frac64 max|d|=%.3g nonzero %d/64'%(d.max(),nz))
# --- old vs new on new64 ---
cases=json.load(open(R+'inputs/newcases.json'))['cases']
cap=np.load(R+'data/a_full_planes.npy')[:, :64].T.astype(np.float64)
for name,E in [('old',E1),('new',E2)]:
    mod=np.array([[float(v) for v in E.rgb16_to_ipt(c['rgb16'])] for c in cases])
    d=np.abs(cap-mod); nz=int((d.max(axis=1)>0).sum())
    out[name+'_new64']={'maxabs':float(d.max()),'nonzero':nz}
    print(name,'new64 max|d|=%.3g nonzero %d/64'%(d.max(),nz))
json.dump(out,open('data/rootcause.json','w'),indent=1)
