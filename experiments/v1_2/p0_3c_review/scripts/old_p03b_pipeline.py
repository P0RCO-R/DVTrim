"""P0-3b pipeline negative control: exact input + work/reverse_tone tone_map + work/reverse_lut post_tone_pt/sample_rgb_u16."""
import sys, json, numpy as np
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]; ROOT=Path('/mnt/data/DV')
sys.path.insert(0,str(HERE/'scripts')); sys.path.insert(0,str(ROOT/'cm_offline_reverse/python'))
sys.path.insert(0,str(ROOT/'work/reverse_tone')); sys.path.insert(0,str(ROOT/'work/reverse_lut'))
from model import get_params, chain, rgb16_to_ipt
from cm_offline_tone import tone_map
import cm_offline_lut as oldlut
from cm_offline_ref import read_rgb16_tiff
lut,hdr=oldlut.load_lut()
def run(codes, xml, act):
    p=get_params(xml); out=np.empty((len(codes),3),dtype=np.uint16)
    for i,c in enumerate(codes):
        ipt=rgb16_to_ipt((int(c),)*3)
        If,Pg,Tg=tone_map(float(ipt[0]),float(ipt[1]),float(ipt[2]),p)
        Ps,Ts,I_post,E,gain,scale=oldlut.post_tone_pt(float(ipt[1]),float(ipt[2]),float(ipt[0]),
            chroma_weight=p.chroma_weight,edge_weight=p.edge_weight,slope=p.slope,offset=p.offset,
            power=p.power,i_post=If)
        out[i]=oldlut.sample_rgb_u16(lut,I_post,Ps,Ts)
    d=np.abs(out.astype(int)-act.astype(int)); bad=np.where(d.max(1)>0)[0]
    return out,bad,int(d.max())
res={}
# P0-3c ramp
rows=np.arange(1080)*60; act=read_rgb16_tiff(ROOT/'work/cmtest/vramp_rgb.tif')[:,0,:]
out,bad,md=run(rows,ROOT/'work/cmtest/neutral_cm29_v205.xml',act)
res['vramp_p03b']={'bad_rows':[int(x) for x in bad],'maxdiff':md}; print('vramp_p03b',res['vramp_p03b'])
# new ramp
mapnew=json.load(open(HERE/'inputs/rampnew_map.json')); codes=np.array(mapnew['codes'])
act2=read_rgb16_tiff(HERE/'out/rnneutral.tif')[:,0,:]
out,bad,md=run(codes,HERE.parent/'..'/'..'/'..'/'work/cmtest/neutral_cm29_v205.xml' if False else ROOT/'work/cmtest/neutral_cm29_v205.xml',act2)
res['rampnew_p03b']={'bad_rows':[int(x) for x in bad],'maxdiff':md}; print('rampnew_p03b',res['rampnew_p03b'])
# 16 colours neutral / field_6
colmap=json.load(open(HERE/'inputs/colorsnew_map.json'))
for label,xml,actf in [('colors_neutral',ROOT/'work/cmtest/neutral_cm29_v205.xml',HERE/'out/colneutral.tif'),
                       ('colors_field6',ROOT/'work/cmtest/field_6.xml',HERE/'out/colfieldx.tif')]:
    a=read_rgb16_tiff(actf)[:16,0,:]; out=np.empty((16,3),dtype=np.uint16); p=get_params(xml)
    for i,c in enumerate(colmap['colors']):
        ipt=rgb16_to_ipt(tuple(int(x) for x in c))
        If,Pg,Tg=tone_map(float(ipt[0]),float(ipt[1]),float(ipt[2]),p)
        Ps,Ts,I_post,E,gain,scale=oldlut.post_tone_pt(float(ipt[1]),float(ipt[2]),float(ipt[0]),
            chroma_weight=p.chroma_weight,edge_weight=p.edge_weight,slope=p.slope,offset=p.offset,
            power=p.power,i_post=If)
        out[i]=oldlut.sample_rgb_u16(lut,I_post,Ps,Ts)
    d=np.abs(out.astype(int)-a.astype(int)); bad=np.where(d.max(1)>0)[0]
    res[label]={'bad_rows':[int(x) for x in bad],'maxdiff':int(d.max())}; print(label,res[label])
json.dump(res,open(HERE/'data/old_p03b_pipeline.json','w'),indent=1)
