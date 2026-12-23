#!/usr/bin/env python3
"""Compare input_exact.py (P0-3a model) against the NEW GDB capture (a_full_planes)."""
import json, sys, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3a_input')
import input_exact as E
F32=np.float32
cases=json.load(open('inputs/newcases.json'))['cases']
A=np.load('data/a_full_planes.npy')  # [3, 4096]
print('capture shape',A.shape)
# row0: x=0..63
cap=A[:, :64]
mod=np.array([[float(v) for v in E.rgb16_to_ipt(c['rgb16'])] for c in cases],dtype=np.float64) # [64,3]
d=np.abs(cap.T.astype(np.float64)-mod)
print('row0: max|d| per plane I,P,T =', d.max(axis=0).tolist())
print('row0: overall max|d| =', d.max(), ' bit-exact cases:', int((d.max(axis=1)==0).sum()), '/64')
# all rows (4096 pixels), input rows identical
allmod=np.tile(mod,(64,1))
capall=A.T.astype(np.float64)  # [4096,3]
dall=np.abs(capall-allmod)
print('all 4096 pixels: max|d| =', dall.max(), ' rows identical in capture:', bool(np.array_equal(A[:, :64], A[:, 64:128])))
# check capture rows identical
print('max diff row0 vs row1 in capture =', float(np.abs(A[:, :64]-A[:, 64:128]).max()))
json.dump({'row0_maxabs':d.max(axis=0).tolist(),'row0_overall_maxabs':float(d.max()),
 'row0_bit_exact_cases':int((d.max(axis=1)==0).sum()),'all_maxabs':float(dall.max())},
 open('data/model_check.json','w'),indent=1)
