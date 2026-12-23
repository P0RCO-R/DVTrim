import sys, numpy as np, json
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]; ROOT=Path('/mnt/data/DV')
sys.path.insert(0,str(HERE/'scripts'))
from model import *
from cm_offline_ref import read_rgb16_tiff
lut,hdr=load_lut(); dom=hdr['domain']
p=get_params(ROOT/'work/cmtest/neutral_cm29_v205.xml')
act=read_rgb16_tiff(ROOT/'work/cmtest/vramp_rgb.tif')[:,0,:]
rows=np.arange(1080)*60
ipt=np.array([rgb16_to_ipt((int(c),)*3) for c in rows],dtype=np.float32)
res={}
for var in ['exact','old_main','old_tone','no_finalpow','double_x','double_cbrt','double_rat','double_final']:
    ch=chain(ipt,p,var)
    out,_,_,_=pack_render(ch['If'],ipt,p,lut,dom)
    d=np.abs(out.astype(int)-act.astype(int)); bad=np.where(d.max(1)>0)[0]
    res[var]={'bad_rows':[int(x) for x in bad],'maxdiff':int(d.max())}
    print(var, res[var])
json.dump(res,open(HERE/'data/validate_old_on_vramp.json','w'),indent=1)
