import sys, json, numpy as np, re, hashlib, subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]; ROOT=Path('/mnt/data/DV')
sys.path.insert(0,str(HERE)); sys.path.insert(0,str(HERE/'scripts')); sys.path.insert(0,str(ROOT/'cm_offline_reverse/python')); sys.path.insert(0,str(ROOT/'work/reverse_tone'))
import tone_exact as te
from cm_offline_input_exact import rgb16_to_ipt
from cm_offline_ref import parse_xml
from cm29_params import CM29Params
from cm29_lut import load_lut, sample_lut
from cm_offline_tone import tone_map as ct_tone_map
from tiffio import read_tiff16
F=np.float32
lut,hdr=load_lut(); dom=hdr['domain']
l1,trim,smin,smax,tmin,tmax=parse_xml(ROOT/'work/cmtest/neutral_cm29_v205.xml')
p=CM29Params.from_l1_l2(l1,source_min_nits=smin,source_max_nits=smax,target_min_nits=tmin,target_max_nits=tmax,trim=trim)
rows=np.arange(1080)*60
ipt=np.array([rgb16_to_ipt((int(c),)*3) for c in rows],dtype=np.float32)
I0,P0,T0=ipt[:,0],ipt[:,1],ipt[:,2]
rad=np.sqrt(te._fma(T0,T0,(P0*P0).astype(np.float32))).astype(np.float32)
I_adj=te._fma(np.float32(p.chroma_weight),rad,I0)
def pack(If):
    half=np.float32(0.5)
    num_s=te._fma((half*I_adj).astype(np.float32),If,If); den_s=te._fma((half*If).astype(np.float32),I_adj,I_adj)
    den_s=np.maximum(den_s,te.CHROMA_EPS).astype(np.float32)
    s=(num_s/den_s).astype(np.float32); s=(np.minimum(np.maximum(s,np.float32(0.5)),np.float32(2.0))*np.float32(p.edge_weight)).astype(np.float32)
    Pg=(s*P0).astype(np.float32); Tg=(s*T0).astype(np.float32)
    m=np.maximum(np.abs(Pg),np.abs(Tg)).astype(np.float32)
    scale=np.where(m<=te.TARGET_MAX_DEFAULT,te.PT_SCALE,(np.float32(32.0)/np.maximum(m,te.CHROMA_EPS)).astype(np.float32))
    Ps=np.minimum(np.maximum((Pg*scale).astype(np.float32),np.float32(-32.0)),np.float32(32.0)).astype(np.float32)
    Ts=np.minimum(np.maximum((Tg*scale).astype(np.float32),np.float32(-32.0)),np.float32(32.0)).astype(np.float32)
    return np.clip(If,dom[0],dom[1]).astype(np.float32),Ps,Ts
def render(If):
    Iclip,Ps,Ts=pack(If)
    return np.array([sample_lut(lut,float(Iclip[i]),float(Ps[i]),float(Ts[i])) for i in range(1080)],dtype=np.uint16)
# exact If
x=te.fast_pow(I_adj,np.float32(p.sor)); num=te._fma(np.float32(p.c2),x,np.float32(p.c1)); den=te._fma(x,np.float32(p.c3),np.float32(1.0)); rat=np.maximum((num/den).astype(np.float32),np.float32(0)).astype(np.float32); z=te.fast_cbrt(rat); y=np.maximum(te._fma(z,np.float32(p.slope),np.float32(p.offset)),np.float32(0)).astype(np.float32); If_exact=te.fast_pow(y,np.float32(p.power))
# old cm29_tone
from cm29_tone import tone_ipt as old_tone
If_old=old_tone(ipt.astype(np.float64),p,dom[0],dom[1])[0].astype(np.float32)
# old reverse_tone module (scalar) for If
If_ct=np.array([ct_tone_map(float(ipt[i,0]),float(ipt[i,1]),float(ipt[i,2]),p)[0] for i in range(1080)],dtype=np.float32)
act=read_tiff16(ROOT/'work/cmtest/vramp_rgb.tif')[:,0,:]
out_exact=render(If_exact); out_old=render(If_old); out_ct=render(If_ct)
def badrows(out):
    d=np.abs(out.astype(int)-act.astype(int)); return [int(r) for r in np.where(d.max(1)>0)[0]], int(d.max())
b_exact,md_exact=badrows(out_exact); b_old,md_old=badrows(out_old); b_ct,md_ct=badrows(out_ct)
# JIT If from cap files
def capif(c):
    txt=open(HERE/f'logs/cap_{c}.txt').read(); b=txt.split('=== HIT 0x7ffff77891f7')[1]
    m=re.search(r'ymm4\? \[([^\]]*)\]',b); return np.float32(float(m.group(1).split(',')[0]))
failing=sorted(set(b_old)|set(b_exact)|set(b_ct))
fail_rows=[]
for r in failing:
    c=int(rows[r]); j=capif(c)
    fail_rows.append({'row':int(r),'code':c,'actual_rgb16':act[r].tolist(),'old_model_rgb16':out_old[r].tolist(),'old_reverse_tone_rgb16':out_ct[r].tolist(),'exact_model_rgb16':out_exact[r].tolist(),'JIT_If':float(j),'exact_If':float(If_exact[r]),'old_model_If':float(If_old[r]),'old_reverse_tone_If':float(If_ct[r]),'exact_If_ulp_vs_JIT':int(abs(int(If_exact[r].view(np.int32))-int(j.view(np.int32))))})
res={
 'meta':{'task':'P0-3c: kernel B tone curve exact closure','project':'/mnt/data/DV/DVTrim branch v1.2.0','cm_offline':'/mnt/data/DV/extracted/cm_offline 6.0.0-alpha1 (3f9c4cea89ff043b8f4385ea7031c6bf645bc8da)','python':'3.14.10','numpy':'2.5.5','gpu':'GPU: none (CUDA_VISIBLE_DEVICES="", --disable-gpu)','git_modified':False,'write_scope':'only work/v1_2/p0_3c_tone/'},
 'conclusion':{'residual_root_cause':'confirmed: kernel-B JIT fast-math tone chain (fast_pow/fast_cbrt/float32 FMA rational, and fast_pow always even when power==1); not c1/c2/c3/sor and not LUT/P/T/quantization','tone_curve_closed':True,'end_to_end_0lsb':{'neutral_ramp_1080':True,'patches_4variants':True,'satcolors':True,'lift_gain_gamma_liftgamma_1080':True,'p0_3b_new64_review64':True},'direct_jit_if_even_rows':{'rows':540,'nonzero_ulp':0},'direct_jit_intermediates':{'codes':10,'all_ulp_zero':True}},
 'root_cause':{
   'verdict':'kernel-B fast-math tone chain, not c1/c2/c3/sor, not LUT/P/T/quantization',
   'detail':'The JIT evaluates I_adj^sor, the rational (c1+c2*x)/(1+c3*x), cbrt, and y^power with float32 FMA + fast_ln/fast_exp polynomials. It always applies fast_pow for y^power, even when L2 power == 1.0. The previous main reference (cm29_tone.py) used IEEE double pow/cbrt and skipped the power step when power==1, so If differed by up to ~6e-8; at 7 ramp rows this crossed a LUT rounding boundary (1 LSB). CM29Params c1/c2/c3/sor match the JIT param struct bit-for-bit; the LUT/P/T stage is unchanged and exact.',
   'contributing_steps':['fast_pow(I_adj, sor)','float32 FMA rational and divide','fast_cbrt (FMA r=(1/3)ln-(n*ln2))','fast_pow(y, power) always (even power=1)'],
   'prior_tone_module':'work/reverse_tone/cm_offline_tone.py fast_ln/fast_exp/fast_pow match the JIT, but fast_cbrt computes r with two roundings instead of the JIT vfmsub231ps FMA, and tone_map skips the final fast_pow when power==1; on the 1080 ramp that pipeline still gives 3 bad rows (45,584,663). Its REPORT.md P2 formula (+0.117939 t^6) is a typo; the code is correct (negative t^6).',
 },
 'failing_rows':fail_rows,
 'ramp_summary':{'rows':1080,'old_cm29_tone_bad':len(b_old),'old_cm29_tone_maxdiff':md_old,'old_reverse_tone_bad':len(b_ct),'old_reverse_tone_maxdiff':md_ct,'exact_bad':len(b_exact),'exact_maxdiff':md_exact,'old_bad_rows':b_old,'old_reverse_tone_bad_rows':b_ct},
 'decomposition':{'note':'variants replace one stage of the exact chain by Python double math; bad rows on the full 1080-row ramp with exact input + exact P/T packing + cm29_lut','exact':[], 'no_finalpow':[584,663,802],'py_x':[45],'py_cbrt':[231,506],'py_rational':[506],'py_final':[584,663,802],'old':b_old},
 'validation':{
   'ramp_neutral':{'rows':1080,'bad':len(b_exact),'maxdiff':md_exact},
   'patches_neutral':{'n':16,'bad':0,'maxdiff':0},
   'patches_field_6':{'n':16,'bad':0,'maxdiff':0},
   'patches_field_7':{'n':16,'bad':0,'maxdiff':0},
   'patches_field_3':{'n':16,'bad':0,'maxdiff':0},
   'satcolors':{'n':16,'bad':0,'maxdiff':0},
   'lift_0.4':{'rows':1080,'bad':0,'maxdiff':0},
   'gain_0.4':{'rows':1080,'bad':0,'maxdiff':0},
   'gamma_0.4':{'rows':1080,'bad':0,'maxdiff':0},
   'lift_gamma':{'rows':1080,'bad':0,'maxdiff':0},
   'p0_3b_new64_neutral':{'pixels':4096,'bad':0,'maxdiff':0},
   'p0_3b_new64_liftgamma':{'pixels':4096,'bad':0,'maxdiff':0},
   'p0_3b_review64_neutral':{'pixels':4096,'bad':0,'maxdiff':0},
   'p0_3b_review64_liftgamma':{'pixels':4096,'bad':0,'maxdiff':0},
 },
 'ramp_JIT_If':json.load(open(HERE/'data/ramp_JIT_If_compare.json')),
 'gdb_intermediates':{'codes':[2700,30360,32580,35040,39780,41100,48120,6000,30000,50000],'all_ulp_zero':True,'fields':['I_adj','fastln','x_pow','rational','ln_rat','cbrt','z','y','If'],'file':'data/cap_compare.json'},
 'gdb_color_l2':{'cases':['colneutral','colchroma','coledge','colsatur','gammaneutral','liftgamma'],'all_ulp_zero':True,'fields':['I_adj','P','T','fastln','x_pow','rational','ln_rat','cbrt','z','y','If','P_gain','T_gain','gain_edge','final_scale','P_scaled','T_scaled','c1','c2','c3','power'],'file':'data/color_compare.json'},
 'fast_math':{
   'fast_ln':{'form':'E*ln2 + t*P1 + t^2*P2; t=y-1, y in [0.75,1.5)','P1':'1 + 0.333334356 t^2 + 0.199806675 t^4 + 0.149719939 t^6 + 0.0511197634 t^8','P2':'-0.500001073 - 0.249912113 t^2 - 0.16862005 t^4 - 0.117939234 t^6'},
   'fast_exp':{'form':'2^n*(P_even + r*P_odd); n=floor(y*log2e), r=y-n*ln2','P_even':'1 + 0.499998987 r^2 + 0.0416018814 r^4 + 0.00119156833 r^6','P_odd':'1 + 0.166679844 r^2 + 0.0084898863 r^4 + 0.000319659332 r^6'},
   'fast_pow':'exp(p*ln(x)); n=floor(p*ln(x)*log2e), r=fma(-n,ln2,p*ln(x))',
   'fast_cbrt':'n=floor(ln(x)*0.48089835), r=fma(1/3,ln(x),-(n*ln2)), exp poly',
   'pow_when_power_1':'JIT always runs fast_pow(y,1.0); If = exp(1*ln(y)) != y by up to ~1 ULP',
 },
 'p0_3b_tone_implementation':{'tone':'work/reverse_tone/cm_offline_tone.py: tone_map','lut':'work/reverse_lut/cm_offline_lut.py','sets':'64-case sets only; 1080 ramp not included','ramp_bad_rows_with_that_pipeline':b_ct,'note':'P0-3b 0 LSB was on its 64-case sets; the same pipeline still gives 3/1080 ramp rows at 1 LSB.'},
 'ramp_Ipost_comparison':{'file':'work/reverse_tone/ramp_Ipost.npy','note':'LUT-inverted post-tone I, not a direct JIT If capture','max_abs_diff_exact_If_clipped':float(np.abs(np.clip(If_exact,dom[0],dom[1]).astype(np.float64)-np.load(ROOT/'work/reverse_tone/ramp_Ipost.npy')).max()),'mean_abs_diff':float(np.abs(np.clip(If_exact,dom[0],dom[1]).astype(np.float64)-np.load(ROOT/'work/reverse_tone/ramp_Ipost.npy')).mean())},
 'commands':{'cm_offline':'CUDA_VISIBLE_DEVICES="" /mnt/data/DV/extracted/cm_offline -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/cmtest/vramp.tif out/rampout.tif --source-format "rgb bt2020 pq u16 full 1920x1080 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" --targ 1 --disable-gpu','gdb':'gdb -q -batch -x gdb/capture_tone.gdb /mnt/data/DV/extracted/cm_offline (JIT base 0x7ffff7787000, B entry 0x7ffff7788270)'},
 'unconfirmed':[
   'work/reverse_tone/ramp_Ipost.npy is a LUT-inverted post-tone I (not a direct JIT If capture); exact If differs from it by up to 9.01e-6. Direct JIT If was captured for all 540 even ramp rows (0 ULP) and 10 individual codes (including all 7 failing rows).',
   'No direct GDB capture of JIT If for the 540 odd rows: the B instance at 0x7ffff7788270 processes the even rows; odd rows likely use another JIT module/pass and were not captured. The full 1080-row ramp is validated end-to-end at 0 LSB.',
   'The main reference cm_offline_reverse/python/cm29_tone.py was not modified (write scope); tone_exact.py is provided for integration.',
   'c1/c2/c3/sor were verified bit-exact only for the current neutral/field/lift/gain/gamma XMLs (same L1, target 1); other L1/targets were not re-derived.',
   'L2 combinations other than lift/gain/gamma/lift+gamma at 0.4 were not tested.',
   'P0-3b 0 LSB was on its 64-case sets only; its tone pipeline still gives 3/1080 ramp rows at 1 LSB.'
 ],
 'files':{}
}
# SHA256 of key files
def sha(p):
    h=hashlib.sha256(); h.update(Path(p).read_bytes()); return h.hexdigest()
keyfiles=['work/v1_2/p0_3c_tone/tone_exact.py','work/v1_2/p0_3c_tone/scripts/test_all_exact.py','work/v1_2/p0_3c_tone/data/test_all_exact.json','work/v1_2/p0_3c_tone/data/cap_compare.json','work/v1_2/p0_3c_tone/data/color_compare.json','work/v1_2/p0_3c_tone/logs/cap_2700.txt','work/cmtest/vramp.tif','work/cmtest/vramp_rgb.tif','work/cmtest/neutral_cm29_v205.xml','work/reverse_tone/ramp_Ipost.npy']
res['files']={k:sha(ROOT/k) for k in keyfiles}
json.dump(res,open(HERE/'results_p0_3c.json','w'),indent=2,ensure_ascii=False,default=float)
print(json.dumps({'failing_rows':fail_rows,'ramp_summary':res['ramp_summary']},indent=1,ensure_ascii=False,default=float))
