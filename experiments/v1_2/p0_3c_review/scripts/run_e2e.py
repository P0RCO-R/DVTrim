import sys, json, numpy as np
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]; ROOT=Path('/mnt/data/DV')
sys.path.insert(0,str(HERE/'scripts'))
from model import *
from cm_offline_ref import read_rgb16_tiff
lut,hdr=load_lut(); dom=hdr['domain']
mapnew=json.load(open(HERE/'inputs/rampnew_map.json'))
codes=np.array(mapnew['codes'])
ipt_ramp=np.array([rgb16_to_ipt((int(c),)*3) for c in codes],dtype=np.float32)
p_neu=get_params(ROOT/'work/cmtest/neutral_cm29_v205.xml')
p_lg=get_params(HERE/'inputs/newliftgamma025.xml')
p_gain=get_params(HERE/'inputs/newgain025.xml')
p_f6=get_params(ROOT/'work/cmtest/field_6.xml')
# read actual outputs: rows constant across width, use col 0
def act_rows(name):
    a=read_rgb16_tiff(HERE/'out'/name)[:,0,:]; return a
def run_case(label, act, p, ipt, n):
    # exact e2e via integrated main reference (render_rgb16 = exact input + exact tone + LUT)
    rgb=np.array([[codes[i]]*3 for i in range(n)],dtype=np.uint16).reshape(n,1,3)
    out_main=render_rgb16(rgb,p,lut,dom)[:,0,:]
    # exact tone with tone_exact.py + cm29_lut (independent of cm_offline_ref glue)
    ch=chain(ipt,p,'exact')
    out_te,_,_,_=pack_render(ch['If'],ipt,p,lut,dom)
    d1=np.abs(out_main.astype(int)-act.astype(int)); d2=np.abs(out_te.astype(int)-act.astype(int))
    return {'label':label,'n':int(n),'main_bad':int(np.sum(d1.max(1)>0)),'main_maxdiff':int(d1.max()),
            'tone_exact_bad':int(np.sum(d2.max(1)>0)),'tone_exact_maxdiff':int(d2.max()),
            'main_vs_te_equal':bool(np.array_equal(out_main,out_te))}
res={}
res['ramp_neutral']=run_case('ramp_neutral',act_rows('rnneutral.tif'),p_neu,ipt_ramp,1080)
res['ramp_liftgamma_025']=run_case('ramp_liftgamma_025',act_rows('rnliftgamma.tif'),p_lg,ipt_ramp,1080)
res['ramp_gain_025']=run_case('ramp_gain_025',act_rows('rngain.tif'),p_gain,ipt_ramp,1080)
# colours
colmap=json.load(open(HERE/'inputs/colorsnew_map.json'))
cols=np.array(colmap['colors'],dtype=np.uint16)
ipt_col=np.array([rgb16_to_ipt(tuple(int(x) for x in c)) for c in cols],dtype=np.float32)
rgb_col=cols.reshape(16,1,3)
for label,outname,p in [('colors_neutral','colneutral.tif',p_neu),('colors_field6','colfieldx.tif',p_f6)]:
    act=read_rgb16_tiff(HERE/'out'/outname)[:16,0,:]
    out_main=render_rgb16(rgb_col,p,lut,dom)[:,0,:]
    ch=chain(ipt_col,p,'exact',clamp=False); out_te,_,_,_=pack_render(ch['If'],ipt_col,p,lut,dom)
    chc=chain(ipt_col,p,'exact',clamp=True); out_cl,_,_,_=pack_render(chc['If'],ipt_col,p,lut,dom)
    d1=np.abs(out_main.astype(int)-act.astype(int)); d2=np.abs(out_te.astype(int)-act.astype(int)); d3=np.abs(out_cl.astype(int)-act.astype(int))
    res[label]={'n':16,'main_bad':int(np.sum(d1.max(1)>0)),'main_maxdiff':int(d1.max()),
                'tone_exact_bad':int(np.sum(d2.max(1)>0)),'tone_exact_maxdiff':int(d2.max()),
                'clamped_bad':int(np.sum(d3.max(1)>0)),'clamped_maxdiff':int(d3.max()),
                'main_vs_te_equal':bool(np.array_equal(out_main,out_te)),
                'bad_detail':[{'row':int(i),'actual':act[i].tolist(),'model':out_main[i].tolist(),
                               'model_clamped':out_cl[i].tolist()} for i in range(16) if d1[i].max()>0]}
# negative control: old tone on the NEW ramp (exact input + exact pack + cm29_lut)
for var in ['old_main','old_tone','no_finalpow','double_x','double_cbrt','double_rat','double_final']:
    ch=chain(ipt_ramp,p_neu,var); out,_,_,_=pack_render(ch['If'],ipt_ramp,p_neu,lut,dom)
    act=act_rows('rnneutral.tif'); d=np.abs(out.astype(int)-act.astype(int)); bad=np.where(d.max(1)>0)[0]
    res['neg_'+var]={'bad_rows':[int(x) for x in bad],'maxdiff':int(d.max())}
json.dump(res,open(HERE/'data/e2e_results.json','w'),indent=1)
for k,v in res.items(): print(k,v)
