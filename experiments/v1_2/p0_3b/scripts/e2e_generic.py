#!/usr/bin/env python3
"""Generic e2e check: input_exact (old/new) A + verified LUT/P/T stage vs cm_offline RGB16."""
import json, sys, struct, importlib.util, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3b_input')
sys.path.insert(0,'/mnt/data/DV/work/reverse_tone')
sys.path.insert(0,'/mnt/data/DV/work/reverse_lut')
import input_exact_v2 as E2
spec=importlib.util.spec_from_file_location('E1','/mnt/data/DV/work/v1_2/p0_3a_input/input_exact.py')
E1=importlib.util.module_from_spec(spec); spec.loader.exec_module(E1)
import cm_offline_tone as T
import cm_offline_lut as L

def read_tif(path):
    d=open(path,'rb').read(); ifd=struct.unpack('<I',d[4:8])[0]
    n=struct.unpack('<H',d[ifd:ifd+2])[0]; tags={}
    for i in range(n):
        o=ifd+2+i*12; tag,typ,cnt,val=struct.unpack('<HHII',d[o:o+12]); tags[tag]=(typ,cnt,val)
    w,h=tags[256][2],tags[257][2]
    return np.frombuffer(d,dtype='<u2',offset=8,count=w*h*3).reshape(h,w,3)

cases=json.load(open(sys.argv[1]))['cases']
capA=np.load(sys.argv[2])[:, :64]
refN=read_tif(sys.argv[3])[0]; refL=read_tif(sys.argv[4])[0]
lut,_=L.load_lut()
res={}
def run(ref,p,label,E):
    out=np.zeros((64,3),np.int64)
    for x,c in enumerate(cases):
        ipt=E.rgb16_to_ipt(c['rgb16'])
        If,Pf,Tf=T.tone_map(*ipt,p)
        P_s,T_s,ip,Ee,gain,scale=L.post_tone_pt(float(ipt[1]),float(ipt[2]),float(ipt[0]),
            chroma_weight=p.chroma_weight,edge_weight=p.edge_weight,slope=p.slope,offset=p.offset,
            power=p.power,i_post=float(If))
        out[x]=L.sample_rgb_u16(lut,ip,P_s,T_s)
    d=out-ref.astype(np.int64); nz=int((np.abs(d).max(axis=1)>0).sum())
    print('%-8s %-7s max|d|=%d LSB nonzero=%d/64 per-ch=%s'%(label,E.__name__,int(np.abs(d).max()),nz,np.abs(d).max(axis=0).tolist()))
    return {'max_lsb':int(np.abs(d).max()),'nonzero_cases':nz,'max_per_channel':np.abs(d).max(axis=0).tolist()}
pL=T.CM29Params(slope=0.8,offset=0.2,power=1.0/1.2,chroma_weight=0.0,edge_weight=1.0)
for label,ref in [('neutral',refN),('L2',refL)]:
    p=T.CM29Params() if label=='neutral' else pL
    for E in [E1,E2]:
        res[label+'_'+E.__name__]=run(ref,p,label,E)
json.dump(res,open(sys.argv[5],'w'),indent=1)
