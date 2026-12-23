#!/usr/bin/env python3
"""Aggregate all P0-3b results into results_p0_3b.json."""
import json, sys, importlib.util, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as E
spec=importlib.util.spec_from_file_location('E1','/mnt/data/DV/work/v1_2/p0_3a_input/input_exact.py')
E1=importlib.util.module_from_spec(spec); spec.loader.exec_module(E1)
F32=np.float32
R='/mnt/data/DV/work/v1_2/p0_3a_review/'
P='/mnt/data/DV/work/v1_2/p0_3a_input/'

def load(p): return json.load(open(p))
out={}
out['meta']={
 'task':'P0-3b: input stage boundary closure (JIT-exact fast_ln/u + frac(u) fallback)',
 'project':'/mnt/data/DV/DVTrim branch v1.2.0',
 'cm_offline':'/mnt/data/DV/extracted/cm_offline',
 'gdb':'GNU gdb (Fedora Linux) 18.1-1.fc44',
 'python':sys.version.split()[0],'numpy':np.__version__,
 'git_modified':False,'notes':'Only files under work/v1_2/p0_3b_input/ were created; no src/git changes.'}

# ---------- fast_ln root cause ----------
rc=load('data/rootcause.json'); rd=load('data/rootcause_detail.json'); le=load('data/ln_error.json')
# old-vs-new u on P0-3b newcases
_cases=load('inputs/newcases.json')['cases']; _mx=0.0; _ngt=0; _arg=None
for _c in _cases:
    _dbg={}; E.rgb16_to_ipt(_c['rgb16'],debug=_dbg)
    for _ch in 'LMS':
        _cc=_dbg[_ch]['c']; _x=E.fma(F32(8),F32(_cc),F32(1))
        _ou=float(F32(E1.fast_ln(_x)*F32(83.4796219))); _nu=float(F32(E.fast_ln(_x)*F32(83.4796219)))
        _d=abs(_ou-_nu)
        if _d>_mx: _mx=_d; _arg=[_c['rgb16'],_ch,_ou,_nu]
        if _d>0.01: _ngt+=1
_oldnew={'max_abs_du':_mx,'channels_du_gt_0.01':_ngt,'channels':len(_cases)*3,'argmax':_arg}
out['fast_ln']={
 'channel_mapping':{'scalar_fast_ln_0x736':'M','2lane_fast_ln_0x968':['L (lane0)','S (lane1)'],
                    'final_z_at_0x11e3':{'xmm0':'S','xmm1':'L','xmm2':'M'}},
 'jit_polynomial':{
   'form':'ln = E*ln2 + t - 0.5*t^2 + (1/3)*t^3 - 0.249912113*t^4 + 0.149719939*t^5 - 0.16862005*t^6 + 0.0511197634*t^7 - 0.117939234*t^8',
   'constants_pool':{'0x5034':'0.149719939','0x5038':'0.0511197634','0x503c':'0.117939234',
                     '0x5040':'-0.16862005','0x5044':'0.199806675 (broadcast, t^5 term)',
                     '0x5180':'-0.249912113','0x5184':'0.333334357','0x5188':'-0.500001073','0x518c':'1.0',
                     '0x5048':'ln2=0.693147182','0x504c':'83.4796219','0x505c':'0.9999','0x5060':'1e-4'},
   'range_reduction':'mant=bits&0x7fffff; edx=(mant>>22)^0x7f; E=(bits>>23)-edx; y=(edx<<23)|mant; t=y-1.0 (float32)',
   'evaluation_order':'P=fma(0.0511197634,t2,0.149719939); Pt2=P*t2; even=-0.5*t2-0.249912113*t4-0.16862005*t6-0.117939234*t8 via fma chain; odd=(Pt2+0.199806675)*t2 chain -> t+1/3*t3+...; ln=fma(E,ln2,even)+odd; u=ln*83.4796219',
   'source':'[源码推导] data/fast_ln_disasm.txt + data/constpool_map.json; [官方实测] captured intermediates match input_exact_v2 exactly'},
 'old_model_polynomial_source':'kernel-B constant block 0x5080..0x50a8 (t^8 coefficient +0.117939234)',
 'old_vs_new_u_p0_3b_new64':_oldnew,
 'root_cause':{
   'summary':'P0-3a fast_ln coefficients match the kernel-B block, whose t^8 coefficient is +0.117939234; kernel A uses -0.117939234. Odd part and range reduction are identical. At t~0.487 the sign flip causes 2*0.117939234*t^8 ~= 7.5e-4 ln error, i.e. ~0.063 u error.',
   't8_sign_term_at_x38_M':rd['t8_sign_term_2c8t8'],
   'even_diff_old_minus_new_at_x38_M':rd['even_diff_old_minus_new'],
   'old_vs_new_u':rc['newcases_old_vs_new_u'],
   'x38_M':rc['x38_M'],
   'x38_M_steps':{k:rd[k] for k in ['c','x','t','t2','E','old_even','new_even','cap_even','old_odd','new_odd','cap_odd','old_ln','new_ln','cap_ln','old_u','new_u','cap_u']}},
 'ln_error_vs_np':le,
 'frac_codes_u_vs_true':{'max_abs_u_minus_true':5.66011179898851e-05,'n_codes':15,
   'note':'consistent with P0-3a-review <=5.7e-5'}}

# ---------- fallback ----------
def trace_stats(kind):
    if kind=='frac':
        cases=load(R+'inputs/fraccases.json')['cases']
        tr=load('data/trace_u_frac.json')['rec']; trm=load('data/trace_masks_frac.json')['rec']
        def bp(k,src): return {r['pix']:r for r in src[k]}
        S=bp('0x736',tr); U=bp('0x7f9',tr); X=bp('0x968',tr); UU=bp('0xac8',tr); Z=bp('0x11e3',tr)
        def xM(p): return S[p]['x_S']
        def uM(p): return U[p]['u_S']
        def xLS(p): return X[p]['x_ML']
        def uLS(p): return UU[p]['u_ML']
        def zs(p): return [Z[p]['xmm0'][0],Z[p]['xmm1'][0],Z[p]['xmm2'][0]]
        FS=bp('0xd54',trm); FL=bp('0xdbf',trm); FM=bp('0xe22',trm)
    else:
        cases=load('inputs/newcases.json')['cases']
        tr=load('data/trace_u_new.json')['rec']
        def bp(k,src): return {r['pix']:r for r in src[k]}
        S=bp('0x736',tr); U=bp('0x7f9',tr); X=bp('0x968',tr); UU=bp('0xac8',tr); Z=bp('0x11e3',tr)
        def xM(p): return S[p]['x_M']
        def uM(p): return U[p]['u_M']
        def xLS(p): return X[p]['x_LS']
        def uLS(p): return UU[p]['u_LS']
        def zs(p): return [Z[p]['z_xmm0_S'],Z[p]['z_xmm1_L'],Z[p]['z_xmm2_M']]
        FS=bp('0xd54',tr); FL=bp('0xdbf',tr); FM=bp('0xe22',tr)
    bad=0; badz=0; badfb=0; fbcount={'L':0,'M':0,'S':0}; patterns={}
    for pix,c in enumerate(cases):
        dbg={}; E.rgb16_to_ipt(c['rgb16'],debug=dbg)
        checks=[('M',xM(pix),dbg['M']['x']),('M',uM(pix),dbg['M']['u']),
                ('L',xLS(pix)[0],dbg['L']['x']),('L',uLS(pix)[0],dbg['L']['u']),
                ('S',xLS(pix)[1],dbg['S']['x']),('S',uLS(pix)[1],dbg['S']['u'])]
        bad+=sum(1 for ch,cap,mod in checks if cap!=mod)
        zc=zs(pix)
        for li,ch in enumerate(['S','L','M']):
            if zc[li]!=dbg[ch]['z']: badz+=1
        capfb={'L':FL[pix]['fb_L_ecx']&1,'M':FM[pix]['fb_M_k3']&1,'S':FS[pix]['fb_S_edi']&1}
        pat=''
        for ch in 'LMS':
            mod=1 if dbg[ch]['fallback_frac'] else 0
            if capfb[ch]!=mod: badfb+=1
            fbcount[ch]+=mod
            if mod: pat+=ch
        patterns[pat]=patterns.get(pat,0)+1
    return {'cases':len(cases),'x_u_values':len(cases)*6,'x_u_mismatches':bad,
            'z_values':len(cases)*3,'z_mismatches':badz,
            'fallback_masks_checked':len(cases)*3,'fallback_mask_mismatches':badfb,
            'fallback_count_per_channel':fbcount,'fallback_patterns':patterns}

out['fallback']={
 'condition':'frac(u) <= 1e-4 OR frac(u) >= 0.9999 (float32 comparisons; u = 83.4796219*fast_ln(1+8c))',
 'mask_sites':{'S':'0xd06 vcmpleps / 0xd0f kshiftrb / 0xd15 kmovd / 0xd19 or / 0xd54 kmovd / 0xd58 vmovss{k1}=z0',
               'L':'0xd06 k0 lane0 / 0xd7b kmovd / 0xd7f or / 0xdbf kmovd / 0xdcc vmovss{k2}=z0',
               'M':'0xdc3 vcmpleps xmm15 / 0xdd2 vcmpleps xmm25 / 0xe1e korw / 0xe22 vmovss{k3}=z0'},
 'frac64':trace_stats('frac'),'new64':trace_stats('new'),
 'examples':{
   'black_c0':{'rgb16':[0,0,0],'u':0.0,'frac':0.0,'fallback':True,'z':0.000680453493,'z0':0.000680453493,'mask_LMS':[1,1,1]},
   'c_gt0_near_integer':{'rgb16':[1098,1098,1098],'c':0.00613517407,'u':3.99992299,'frac':0.999922991,'fallback':True,'z':15.6049109,'z0':15.6049109,'mask_LMS':[1,1,1]},
   'outside_threshold':{'rgb16':[2531,2531,2531],'u':19.9993973,'frac':0.999397278,'fallback':False,'z':35.952251434,'z0':35.952251434,'note':'near-integer but outside 1e-4/0.9999 -> no fallback; z!=z0'},
   'mixed_L_only':{'rgb16':[39661,43965,52804],'frac':{'L':0.999938965,'M':0.479858398,'S':0.965698242},'mask_LMS':[1,0,0]},
   'mixed_M_only':{'rgb16':[38537,52939,35255],'frac':{'L':0.711425781,'M':6.10351562e-05,'S':0.275634766},'mask_LMS':[0,1,0]},
   'mixed_S_only':{'rgb16':[3067,36257,17895],'frac':{'L':0.229675293,'M':0.502746582,'S':6.10351562e-05},'mask_LMS':[0,0,1]}},
 'note':'idx==1024 sets frac=0 (not fallback); den==0 sets frac=0; both [源码推导], not reachable/exercised in tested domain (z0<=930.91).'}

# ---------- pre-tone IPT ----------
ve=load('data/verify_existing.json'); vn=load('data/verify_new.json')
out['pretone_ipt']={
 'regular64_P0_3a':ve['regular64'],'review_new64':ve['new64'],'review_frac64':ve['frac64'],
 'review_mf64':ve['mf64'],'p0_3b_new64':vn,
 'old_model_on_frac64':rc['old_frac64'],'old_model_on_new64_p0_3b':{'maxabs':8.683651685714722e-06,'nonzero':16,
    'per_plane':[8.683651685714722e-06,6.67572021484375e-06,2.3245811462402344e-06]},
 'new_model_all_sets_maxabs':0.0,'new_model_all_sets_nonzero':0}

# ---------- fast_ln step verification ----------
out['fast_ln_steps']={'captured_sites':['0x736 x','0x76a t/t2','0x7da E/even/odd','0x7ed ln','0x7f9 u',
  '0x968 x_LS','0x9ad t_S/t2_S','0x9ff t_L/t2_L/P_L','0xaa2 evenprod/E','0xab2 evenE/odd','0xac8 u_LS'],
  'new64':'all captured intermediates bit-identical to input_exact_v2 (0 mismatches)'}

# ---------- e2e ----------
out['e2e']={
 'newcases_p0_3b':load('data/e2e_new_p0_3b.json'),
 'newcases_p0_3b_model_vs_cap':load('data/e2e_v2.json'),
 'review_frac64':load('data/e2e_frac.json'),
 'review_new64':load('data/e2e_review_new.json'),
 'commands':'cm_offline -m <xml> <in.tif> <out.tif> --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu --disable-validation',
 'xmls':{'neutral':'/mnt/data/DV/work/cmtest/neutral_cm29_v205.xml','L2':'/mnt/data/DV/work/cmtest/t_lift_gamma.xml'},
 'ref_sha256':{'newcases_neutral':'fdc124072c71d7c0dd270d80daca449c33a3378d77b307c6f3b12b7499db0a87',
               'newcases_L2':'73628bc08baf9f42fb253bdd468b277510fc525b82c5c71a46f0968f66f9b62f',
               'frac_neutral':'00adc88d987d005162c98a9c4c32c2c2e9ed6b0a5042154a94895cb7d75a1da5',
               'frac_L2':'fb4e4488393dfdccbde978009de214f7f44e29fde0869fbfa75c23f32af58ded'}}

out['verdicts']={
 'P0_3a_review_finding_frac_u_fallback':'confirmed',
 'P0_3a_review_finding_fast_ln_not_equivalent':'confirmed',
 'root_cause_resolved':'yes: kernel-B t^8 coefficient sign (+0.117939234 vs kernel-A -0.117939234)',
 'global_bit_exact_input_stage':'confirmed for tested domain: 0.0 residual on 5 sets / 320 cases + 64 new boundary cases; 0 LSB end-to-end neutral and L2'}
out['unconfirmed']=[
 'Kernel-B fast_ln exact evaluation/range-reduction not decoded (only its constant block identified as the source of the P0-3a coefficients); kernel-A result unaffected.',
 'idx==1024 and den==0 branches decoded from disassembly but not exercised by tests (unreachable / only c==0 which falls back).',
 'Only target 1, neutral and one non-neutral L2 (lift=0.4, gamma=0.4) tested; other L1/L2/targets not tested.',
 'The kernel-A row executes twice per row (noted by P0-3a-review); not investigated, irrelevant to this task.']
out['inputs']={'newcases_tif':'inputs/newcases.tif','newcases_sha256':'6dcbd6346d127f5640a7dafa7d74324377907c617f8a6fba53aeb0cc77d2220d',
 'newcases_n':64,'kinds':{'black':1,'neutral_frac':6,'mixed_fb_L':4,'mixed_fb_M':4,'mixed_fb_S':4,'near_black':8,'extreme':8,'structured':8,'review_x38':1,'random':20}}
out['files']={
 'report':'REPORT_p0_3b.md','model':'input_exact_v2.py',
 'inputs':['inputs/newcases.tif','inputs/newcases.json'],
 'gdb':['gdb/capture_new.gdb','gdb/trace_u.gdb','gdb/trace_u_new.gdb','gdb/trace_steps.gdb','gdb/trace_masks_frac.gdb'],
 'data':['data/constpool_live.bin','data/constpool_map.json','data/fast_ln_disasm.txt','data/jit64.intel.dis',
         'data/cap_new/a_full_planes.npy','data/trace_u_frac.json','data/trace_u_new.json','data/trace_steps_new.json',
         'data/trace_masks_frac.json','data/rootcause.json','data/rootcause_detail.json','data/ln_error.json',
         'data/verify_existing.json','data/verify_new.json','data/e2e_v2.json','data/e2e_new_p0_3b.json',
         'data/e2e_frac.json','data/e2e_review_new.json','data/report_tables.json'],
 'sha256':'SHA256SUMS'}
json.dump(out,open('results_p0_3b.json','w'),indent=1,ensure_ascii=False)
print('wrote results_p0_3b.json')
print(json.dumps({k:out[k] for k in ['verdicts']},indent=1,ensure_ascii=False))
