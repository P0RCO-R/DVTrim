#!/usr/bin/env python3
"""End-to-end RGB16 check: input_exact_v2 A + verified LUT/P/T stage (neutral, L2 lift=0.4/gamma=0.4)."""
import json, sys, struct, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3b_input')
sys.path.insert(0,'/mnt/data/DV/work/reverse_tone')
sys.path.insert(0,'/mnt/data/DV/work/reverse_lut')
import input_exact_v2 as E
import cm_offline_tone as T
import cm_offline_lut as L

def read_tif(path):
    d=open(path,'rb').read(); ifd=struct.unpack('<I',d[4:8])[0]
    n=struct.unpack('<H',d[ifd:ifd+2])[0]; tags={}
    for i in range(n):
        o=ifd+2+i*12; tag,typ,cnt,val=struct.unpack('<HHII',d[o:o+12]); tags[tag]=(typ,cnt,val)
    w,h=tags[256][2],tags[257][2]
    return np.frombuffer(d,dtype='<u2',offset=8,count=w*h*3).reshape(h,w,3)

cases=json.load(open('inputs/newcases.json'))['cases']
capA=np.load('data/cap_new/a_full_planes.npy')[:, :64]
lut,_=L.load_lut()
refN=read_tif('out/refNeutral.tif')[0]
refL=read_tif('out/refLift.tif')[0]
res={}
def run(ref, p, label):
    out_model=np.zeros((64,3),np.int64); out_cap=np.zeros((64,3),np.int64)
    for x,c in enumerate(cases):
        ipt=E.rgb16_to_ipt(c['rgb16'])
        for tag,src in [('model',ipt),('cap',(capA[0,x],capA[1,x],capA[2,x]))]:
            If,Pf,Tf=T.tone_map(*src,p)
            P_s,T_s,ip,Ee,gain,scale=L.post_tone_pt(float(src[1]),float(src[2]),float(src[0]),
                chroma_weight=p.chroma_weight,edge_weight=p.edge_weight,slope=p.slope,offset=p.offset,
                power=p.power,i_post=float(If))
            rgb=L.sample_rgb_u16(lut,ip,P_s,T_s)
            if tag=='model': out_model[x]=rgb
            else: out_cap[x]=rgb
    for name,out in [('modelA',out_model),('capA',out_cap)]:
        d=out-ref.astype(np.int64); nz=int((np.abs(d).max(axis=1)>0).sum())
        res[label+'_'+name]={'max_lsb':int(np.abs(d).max()),'nonzero_cases':nz,
                             'max_per_channel':np.abs(d).max(axis=0).tolist()}
        print('%-7s %-6s max|d|=%d LSB  nonzero=%d/64  per-channel=%s'%(label,name,int(np.abs(d).max()),nz,np.abs(d).max(axis=0).tolist()))
        if nz:
            for x in np.where(np.abs(d).max(axis=1)>0)[0][:8]:
                print('    x',x,cases[x]['rgb16'],'ref',ref[x].tolist(),'out',out[x].tolist(),'d',d[x].tolist())
    return out_model,out_cap

print('=== neutral XML ===')
mN,cN=run(refN,T.CM29Params(),'neutral')
print('=== L2 lift=0.4 gamma=0.4 XML ===')
pL=T.CM29Params(slope=0.8,offset=0.2,power=1.0/1.2,chroma_weight=0.0,edge_weight=1.0)
mL,cL=run(refL,pL,'L2')
res['L2_params']={'slope':0.8,'offset':0.2,'power':1/1.2,'chroma_weight':0.0,'edge_weight':1.0}
res['refs']={'neutral_sha256':'fdc124072c71d7c0dd270d80daca449c33a3378d77b307c6f3b12b7499db0a87',
             'lift_sha256':'73628bc08baf9f42fb253bdd468b277510fc525b82c5c71a46f0968f66f9b62f'}
json.dump(res,open('data/e2e_v2.json','w'),indent=1)
