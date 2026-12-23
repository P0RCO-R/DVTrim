import sys, json, numpy as np
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]; ROOT=Path('/mnt/data/DV')
sys.path.insert(0,str(HERE)); sys.path.insert(0,str(ROOT/'cm_offline_reverse/python'))
import tone_exact as te
from cm_offline_input_exact import rgb16_to_ipt
from cm_offline_ref import parse_xml
from cm29_params import CM29Params
F=np.float32
val=np.load(HERE/'data/ramp_JIT_If_all.npy'); off=np.load(HERE/'data/ramp_JIT_If_all_off.npy')
# The B kernel instance at 0x7ffff7788270 processes the even rows of the
# 1080-row ramp (540 rows x 15 column tiles = 8100 row instances per pass).
# The capture contains two such passes (16200 row instances).  Offsets in the
# first pass are valid I-plane offsets; the second pass uses a different
# buffer base, so map it by value.
first=val[:8100]; off1=off[:8100]; rows=(off1//1920).astype(int)
uniq=sorted(set(rows.tolist()))
missing_even=sorted(set(range(0,1080,2))-set(uniq))
print('first pass instances',len(first),'unique rows',len(uniq),'min/max',min(uniq),max(uniq),'missing even',len(missing_even))
incons=[]; rowval={}
for r in uniq:
    v=first[rows==r]
    if not np.all(v==v[0]): incons.append(int(r))
    rowval[int(r)]=F(v[0])
print('rows inconsistent across tile columns:',len(incons),incons[:10])
# second pass: check it is the same set of even rows
second=val[8100:]
u2=np.unique(second)
print('second pass unique values',len(u2),'matches first-pass values:',len(set(u2.tolist())&set(np.array(list(rowval.values()),dtype=np.float32).tolist())))
# expected unclipped If
l1,trim,smin,smax,tmin,tmax=parse_xml(ROOT/'work/cmtest/neutral_cm29_v205.xml')
p=CM29Params.from_l1_l2(l1,source_min_nits=smin,source_max_nits=smax,target_min_nits=tmin,target_max_nits=tmax,trim=trim)
ipt=np.array([rgb16_to_ipt((int(60*r),)*3) for r in range(1080)],dtype=np.float32)
I0,P0,T0=ipt[:,0],ipt[:,1],ipt[:,2]
x=te.fast_pow(I0,np.float32(p.sor)); num=te._fma(np.float32(p.c2),x,np.float32(p.c1)); den=te._fma(x,np.float32(p.c3),np.float32(1.0)); rat=np.maximum((num/den).astype(np.float32),np.float32(0)).astype(np.float32); z=te.fast_cbrt(rat); y=np.maximum(te._fma(z,np.float32(p.slope),np.float32(p.offset)),np.float32(0)).astype(np.float32); If=te.fast_pow(y,np.float32(p.power))
ulps=[]; bad=[]
for r in range(1080):
    if r not in rowval: continue
    u=int(abs(int(rowval[r].view(np.int32))-int(If[r].view(np.int32))))
    ulps.append(u)
    if u: bad.append({'row':r,'ulp':u,'jit':float(rowval[r]),'exact':float(If[r])})
print('even rows compared',len(ulps),'nonzero ULP',len(bad),'max ULP',max(ulps))
arr=np.full(1080,np.nan,dtype=np.float32)
for r,v in rowval.items(): arr[r]=v
np.save(HERE/'data/ramp_JIT_If_byrow.npy',arr)
json.dump({'kernel_instance':'0x7ffff7788270','rows_directly_captured':'even rows 0..1078 (540 rows)','instances_first_pass':int(len(first)),'instances_second_pass':int(len(second)),'unique_rows':len(uniq),'missing_even_rows':missing_even,'inconsistent_rows':incons,'rows_compared':len(ulps),'nonzero_ulp':len(bad),'max_ulp':int(max(ulps)),'bad':bad,'note':'Odd rows are not processed by this JIT instance (or use another module); they are validated end-to-end (0 LSB) but not directly If-captured.'},open(HERE/'data/ramp_JIT_If_compare.json','w'),indent=2)
