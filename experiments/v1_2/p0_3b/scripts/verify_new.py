import json, sys, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as E
cases=json.load(open('inputs/newcases.json'))['cases']
A=np.load('data/cap_new/a_full_planes.npy')
cap=A[:, :64].T.astype(np.float64)
mod=np.array([[float(v) for v in E.rgb16_to_ipt(c['rgb16'])] for c in cases],dtype=np.float64)
d=np.abs(cap-mod); nz=int((d.max(axis=1)>0).sum())
bitsdiff=int((cap.astype(np.float32).view(np.uint32)!=mod.astype(np.float32).view(np.uint32)).sum())
print('new64: max|d|=%.3g'%d.max(),'nonzero',nz,'/64','bit_diffs',bitsdiff,'per-plane',d.max(axis=0).tolist())
if nz:
    for x in np.where(d.max(axis=1)>0)[0][:10]:
        print(' ',x,cases[x]['rgb16'],'d',d[x].tolist(),'fb',cases[x]['fallback_pattern'])
# LUT/mat check vs model data
for n,N in [('lut0',932),('lut1',944),('lut2',1025)]:
    a=np.load('data/%s.npy'%n); b=np.load('data/cap_new/%s.npy'%n)
    print(n,'prefix equal',np.array_equal(a,b[:N]))
m=json.load(open('data/mats_f32.json')); mc=json.load(open('data/cap_new/mats.json'))
for k in ['rgb2xyz','xyz2lms','ipt']:
    print(k,'equal',[float(np.float32(v)) for v in mc[k]]==[float(np.float32(v)) for v in m[k]])
json.dump({'maxabs':float(d.max()),'per_plane_max':d.max(axis=0).tolist(),'nonzero_cases':nz,'bit_diffs':bitsdiff,'n':64},open('data/verify_new.json','w'),indent=1)
