#!/usr/bin/env python3
"""Compare input_exact_v2 against all existing P0-3a / P0-3a-review captures."""
import json, sys, numpy as np
sys.path.insert(0, '/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as E
F32=np.float32
R='/mnt/data/DV/work/v1_2/p0_3a_review/'
P='/mnt/data/DV/work/v1_2/p0_3a_input/'
sets=[('regular64', P+'inputs/cases.json', P+'data/a_row0_planes.npy'),
      ('new64',     R+'inputs/newcases.json', R+'data/a_full_planes.npy'),
      ('frac64',    R+'inputs/fraccases.json', R+'data/frac/a_full_planes.npy'),
      ('mf64',      R+'inputs/mfcases.json', R+'data/mf/a_full_planes.npy')]
out={}
for name, cj, ap in sets:
    cases=json.load(open(cj))['cases']
    A=np.load(ap)
    cap=A[:, :64].T.astype(np.float64) if A.shape[1]>=64 else A.T.astype(np.float64)
    mod=np.array([[float(v) for v in E.rgb16_to_ipt(c['rgb16'])] for c in cases],dtype=np.float64)
    d=np.abs(cap-mod)
    nz=int((d.max(axis=1)>0).sum())
    rec={'maxabs':float(d.max()),'per_plane_max':d.max(axis=0).tolist(),'nonzero_cases':nz,'n':len(cases)}
    # count bit-level differences (float32 bit patterns)
    cap32=cap.astype(np.float32); mod32=mod.astype(np.float32)
    bitsdiff=int((cap32.view(np.uint32)!=mod32.view(np.uint32)).sum())
    rec['bit_diffs']=bitsdiff
    out[name]=rec
    print(name, 'max|d|=%.3g'%d.max(), 'nonzero', nz, '/', len(cases), 'bit_diffs', bitsdiff)
    if nz:
        for x in np.where(d.max(axis=1)>0)[0][:5]:
            print('  ',x,cases[x]['rgb16'],'d',d[x].tolist())
json.dump(out,open('data/verify_existing.json','w'),indent=1)
