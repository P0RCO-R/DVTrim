#!/usr/bin/env python3
"""End-to-end RGB16 check on the NEW 64 cases: input_exact A + verified LUT/P/T stage.

Neutral XML and L2 lift=0.4/gamma=0.4 XML.  Also a negative control using the
tone module's own (unverified) lut_sample for domain-outside P/T.
"""
import json, sys, struct, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3a_input')
sys.path.insert(0,'/mnt/data/DV/work/reverse_tone')
sys.path.insert(0,'/mnt/data/DV/work/reverse_lut')
import input_exact as E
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
lut,_=L.load_lut()
capA=np.load('data/a_full_planes.npy')[:, :64]
refN=read_tif('out/revNeutral.tif')[0]
refL=read_tif('out/revLift.tif')[0]

def run(ref, p, label):
    out_model=np.zeros((64,3),np.int64); out_cap=np.zeros((64,3),np.int64)
    out_tone=np.zeros((64,3),np.int64); dom=[]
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
        # negative control: tone module's own B stage
        If,Pf,Tf=T.tone_map(*ipt,p)
        rgb2=T.lut_sample(lut,If,Pf,Tf)
        out_tone[x]=[int(np.clip(np.round(float(v)*65535.0),0,65535)) for v in rgb2]
        m=max(abs(float(Pf)),abs(float(Tf)))
        dom.append(m)
    for name,out in [('modelA',out_model),('capA',out_cap),('toneB',out_tone)]:
        d=out-ref.astype(np.int64)
        nz=int((np.abs(d).max(axis=1)>0).sum())
        print('%-6s %-6s max|d|=%d LSB  nonzero=%d/64  max|d| per channel=%s'%(label,name,np.abs(d).max(),nz,np.abs(d).max(axis=0).tolist()))
        if name!='toneB' and nz:
            for x in np.where(np.abs(d).max(axis=1)>0)[0][:10]:
                print('    x',x,cases[x]['rgb16'],'ref',ref[x].tolist(),'out',out[x].tolist(),'d',d[x].tolist())
        if name=='toneB':
            worst=np.argsort(-np.abs(d).max(axis=1))[:8]
            print('    toneB worst cases:',[(int(x),cases[x]['rgb16'],int(np.abs(d[x]).max()),round(dom[x],4)) for x in worst])
    return out_model,out_cap,out_tone,np.array(dom)

print('=== neutral XML (L2 all zero) ===')
mN,cN,tN,dN=run(refN,T.CM29Params(),'neutral')
print('=== L2 lift=0.4, gamma=0.4 XML ===')
pL=T.CM29Params(slope=0.8,offset=0.2,power=1.0/1.2,chroma_weight=0.0,edge_weight=1.0)
mL,cL,tL,dL=run(refL,pL,'L2')
json.dump({'neutral':{'model_max_lsb':int(np.abs(mN-refN.astype(np.int64)).max()),
  'cap_max_lsb':int(np.abs(cN-refN.astype(np.int64)).max()),
  'toneB_max_lsb':int(np.abs(tN-refN.astype(np.int64)).max())},
 'L2_lift04_gamma04':{'model_max_lsb':int(np.abs(mL-refL.astype(np.int64)).max()),
  'cap_max_lsb':int(np.abs(cL-refL.astype(np.int64)).max()),
  'toneB_max_lsb':int(np.abs(tL-refL.astype(np.int64)).max())},
 'L2_params':{'slope':0.8,'offset':0.2,'power':1/1.2}},
 open('data/e2e.json','w'),indent=1)
