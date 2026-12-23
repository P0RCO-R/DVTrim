#!/usr/bin/env python3
"""Assemble results_p0_3a_review.json from the review's data files."""
import json, sys, math, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3a_input')
import input_exact as E
F32=np.float32
cases=json.load(open('inputs/newcases.json'))['cases']
cap=np.load('data/a_full_planes.npy')[:, :64].T.astype(np.float64)
mod=np.array([[float(v) for v in E.rgb16_to_ipt(c['rgb16'])] for c in cases])
per=[]
for x,c in enumerate(cases):
    d=np.abs(cap[x]-mod[x])
    per.append({'x':x,'kind':c['kind'],'rgb16':c['rgb16'],
                'capture':{'I':float(cap[x,0]),'P':float(cap[x,1]),'T':float(cap[x,2])},
                'model':{'I':float(mod[x,0]),'P':float(mod[x,1]),'T':float(mod[x,2])},
                'max_abs_diff':float(d.max()),'bit_exact':bool(d.max()==0.0)})
# z vs z0 stats
def internals(rgb):
    r,g,bb=(F32(F32(int(v))*F32(1/65535)) for v in rgb)
    R,G,B=E._decode_pq(r),E._decode_pq(g),E._decode_pq(bb)
    Z=E.fma(F32(E.RGB2XYZ[8]),B,F32(F32(E.RGB2XYZ[5])*G))
    X=E.fma(F32(E.RGB2XYZ[6]),B,E.fma(F32(E.RGB2XYZ[0]),R,F32(F32(E.RGB2XYZ[3])*G)))
    Y=E.fma(F32(E.RGB2XYZ[7]),B,E.fma(F32(E.RGB2XYZ[4]),G,F32(F32(E.RGB2XYZ[1])*R)))
    L=E.fma(F32(E.XYZ2LMS[3]),Y,E.fma(F32(E.XYZ2LMS[0]),X,F32(F32(E.XYZ2LMS[6])*Z)))
    M=E.fma(F32(E.XYZ2LMS[4]),Y,F32(F32(F32(E.XYZ2LMS[1])*X)+F32(F32(E.XYZ2LMS[7])*Z)))
    S=F32(F32(E.XYZ2LMS[8])*Z)
    return L,M,S
def z0_of(c):
    c=F32(min(max(float(c),0.0),10000.0)); c=F32(abs(c))
    x=E.fma(F32(8),c,F32(1)); u=F32(E.fast_ln(x)*F32(83.4796219))
    j0=int(np.trunc(u)); fr=F32(u-F32(j0)); j0=max(0,min(j0,942))
    return float(E.fma(F32(E.LUT1[j0+1]-E.LUT1[j0]),fr,E.LUT1[j0]))
nzd=0; mxd=0.0; tot=0
for c in cases:
    for cc in internals(c['rgb16']):
        z0=z0_of(cc); z=float(E.nonlinearity(cc)); tot+=1
        if z!=z0:
            nzd+=1; mxd=max(mxd,abs(z-z0))
res={
 'meta':{
  'date':'2026-12-23','reviewer':'independent subagent p0-3a-review',
  'binary':'/mnt/data/DV/extracted/cm_offline','binary_sha256':'9d77554a521e457858ee239e45d698505c89293b02829e1462b527da8485a437',
  'version':'cm_offline 6.0.0-alpha1 (3f9c4cea89ff043b8f4385ea7031c6bf645bc8da) built Dec 11 2026 06:22:09',
  'gdb':'GNU gdb (Fedora Linux) 18.1-1.fc44','python':'3.14.10','numpy':'2.5.5',
  'xml_neutral':{'path':'work/cmtest/neutral_cm29_v205.xml','sha256':'e342c23bd576d7dd17deb9e70b5e7e64874eb3d0c0a3eaebe89cd949e834ac32'},
  'xml_l2':{'path':'work/cmtest/t_lift_gamma.xml','sha256':'f6573e3b094de073ee41856920e1e5ed08dd9f0952537a47df3229001affba49','trim':'0,0,0,0.4,0,0.4,0,0,0 (lift=0.4, gamma=0.4)'},
  'flags':'--source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu',
  'inputs':{
   'inputs/newcases.tif':'94a9b57ce6b3d8831c9ee5d110af1d7838a5136f28077bcdc081fce5dcb0c7df',
   'inputs/fraccases.tif':'922173ebffe43268dcbe2e1bf8b3deb2e63bf235f867187a870c1e4dcebfeb15',
   'inputs/mfcases.tif':'41c2be9fe84801693d6af20aae2c8707ca847f517456c21d1d62b0499e94c279'},
  'outputs':{
   'out/revNeutral.tif':'861296564130e569c861e8245a35454db6e4c73bc8d416231b259b4771bc56d0',
   'out/revLift.tif':'eda9f9d00a78f5c18c8bf2ad852fa7785d87c3156fae09376085fdac82d7ca07'},
  'model_under_test':'work/v1_2/p0_3a_input/input_exact.py sha256 7e702eac698c13e6d974a36e55882992fcc6abf72889e34798a5a42cd0e33782',
  'no_git_changes':True,
  'note':'All cm_offline runs use --disable-gpu. GDB runs disable ASLR (gdb default), JIT module base 0x7ffff7787000, B entry 0x7ffff7788270.'},
 'model_vs_capture':{
  'input':'inputs/newcases.tif (64 new cases, all rows identical)',
  'row0_max_abs_diff_per_plane_I_P_T':[0.0,0.0,0.0],
  'row0_overall_max_abs_diff':0.0,'row0_bit_exact_cases':'64/64',
  'all_4096_pixels_max_abs_diff':0.0,'capture_rows_identical':True,
  'note':'capture = A output read at B entry (rsi=0), B buffer == A output buffer'},
 'per_case':per,
 'lut_check':{
  'lut0':{'valid_entries':932,'indices':'0..931','formula':'PQ_EOTF(i*1.1/1024)','max_rel_err_0_931':2.521e-07,'lut0_932':'garbage (-6.18e26)'},
  'lut1':{'valid_entries':944,'indices':'0..943','formula':'930.909*PQ_OETF((exp(i/83.4796219)-1)/8)','max_rel_err_0_943':1.028e-07,
          'lut1_943':931.5302124023438,'lut1_944':0.0,
          'lut1_944_is_lut2_0':True,'lut1_ptr_to_lut2_ptr_bytes':3776,'lut1_ptr_to_lut2_ptr_floats':944},
  'lut2':{'valid_entries':1025,'indices':'0..1024','formula':'PQ_EOTF(i*1.1/1024)','max_rel_err_0_1024':2.788e-07,'lut2_1025':'garbage (4.59e-41)'},
  'lut0_vs_lut2_overlap_0_931_max_abs_diff':0.0,
  'lut1_943_used_at_c_10000':True,'u_max_at_c_10000':942.4678955078125,
  'jit_clamp_constants_live_pool':{'0x5170':1024,'0x5178':1023},
  'note':'LUT0 and LUT1 pointers are 944 floats apart; LUT1 allocation is exactly 944 floats and is immediately followed by LUT2 (LUT1[944]=LUT2[0]=0.0). LUT1[943] is used for c=10000 (u=942.468, j0=942, frac=0.468).'},
 'matrices':{'captured':json.load(open('data/mats.json')),
  'matches_p0_3a_mats_f32':True,
  'ipt_premultiplied_by_s':{'s':0.00107421877,'live_pool_0x5000':0.00107421877,'trace_stack_slots':{'s*0.2':0.000214843763387762,'s*0.4':0.000429687526775524},
     'ipt_row_major':[0.4,0.4,0.2,4.455,-4.851,0.396,0.8056,0.3572,-1.1628]}},
 'constants_live_pool':{'0x5000_s':0.00107421877,'0x5004_1/65535':1.52590219e-05,'0x500c_930.909058':930.909058,'0x5010_1.1':1.1,'0x5014_1024':1024,'0x5018_floor_v':7.3095589e-07,'0x501c_10000':10000,'0x5024_8':8,'0x504c_83.4796219':83.4796219,'0x505c_0.9999':0.9998999834060669,'0x5060_1e-4':9.999999747378752e-05,'0x5064_62.983181':62.983181},
 'trace':json.load(open('data/trace1_check.json')),
 'lut2_role':{
  'trace_result':'c/lo/hi/idx/z all bit-exact vs model; idx mismatches 0/192; branch counts j-1=4, j=161, j+1=27; branch mismatches 0',
  'z_vs_z0':{'channels_with_z_ne_z0':nzd,'total_channels':tot,'max_abs_z_minus_z0':mxd},
  'lut1_perturbation':{'patch':'LUT1[0..943] += 0.05 at A entry','output_change_max_abs':0.0,'cases_changed':0,'cases_with_j_changed':2,
     'note':'j changed for x=40 (M 532->533) and x=47 (M 684->685), yet pre-tone IPT unchanged 0.0 -> final z is not derived from LUT1 z0'},
  'lut1_direct_model_error':{'max_abs_I':0.001620,'max_abs_P':0.0003639,'max_abs_T':4.807e-05,'nonzero_cases':'63/64'},
  'examples':{'x0_RGB000':{'z0':0.000680453493,'z':0.000680453493,'branch':'j-1','idx':-1},
              'x30_RGB256':{'z0':2.14196587,'z':3.63641906,'branch':'j+1','idx':3},
              'x2_RGB300':{'z0':2.81101513,'z':4.31921005,'branch':'j+1','idx':3},
              'x52_RGB65535_0_0_S':{'z0':0.000680453493,'z':0.000680453493,'branch':'j-1','idx':-1}},
  'verdict':'LUT2 is the final z source; LUT1 provides j and boundary fallback. Old tone claim (LUT2 auxiliary / final z from LUT1) REFUTED.'},
 'attribution':json.load(open('data/attribution.json')),
 'm_fusion':{'nonfused_max_abs_I_P_T':[0.0,0.0,0.0],'nonfused_bit_exact_cases':'64/64',
             'fused_max_abs_I_P_T':[5.96e-08,3.278e-07,5.96e-08],'fused_nonzero_cases':'64/64',
             'input':'inputs/mfcases.tif (64 colors selected to discriminate fused vs non-fused M)',
             'note':'Non-fused M = fma(M_Y,Y,(X*M_X)+(Z*M_Z)); fused variant = fma(M_Y,Y,fma(M_X,X,M_Z*Z)).'},
 'e2e':json.load(open('data/e2e.json')),
 'e2e_note':'Verified stage = work/reverse_lut/cm_offline_lut.py post_tone_pt + sample_rgb_u16; tone module B-stage negative control uses cm_offline_tone.lut_sample.',
 'l2_independence':{'neutral_vs_l2_A_output_max_abs_diff':0.0,'bit_identical':True,
    'e2e_l2_params':{'slope':0.8,'offset':0.2,'power':0.8333333333333334,'chroma_weight':0.0,'edge_weight':1.0},
    'note':'A output under t_lift_gamma.xml (lift=0.4, gamma=0.4) is bit-identical to neutral; L2 e2e 0 LSB 64/64.'},
 'fallback':{
  'c0_RGB000':{'z':0.0006804534932598472,'equals_LUT1_0':True,'z_trace_xmm0_xmm1_xmm2':[0.0006804534932598472]*3,
               'I':7.309559464374615e-07},
  'mask_constants':{'frac_low_1e-4':9.999999747378752e-05,'frac_high_0.9999':0.9998999834060669},
  's_mask_trace':'S fallback bit0 = (frac(u_S)<=1e-4) OR (frac(u_S)>=0.9999), confirmed on 15 near-integer-u codes and 64 normal cases',
  'c_gt_0_fallback_example':{'rgb16':[1098,1098,1098],'c':0.006135174073278904,'u_frac_jit':0.999923,'idx':15,'z':0.0156049109,'z0':0.0156049109,
      'note':'idx=15>=0, x=1+8c=1.049>1, yet fallback to z0 -> neither idx<0 nor x<=1 is the literal condition'},
  'literal_condition':'u is within 1e-4 of an integer: frac(u)<=1e-4 OR frac(u)>=0.9999 (JIT u; constants at 0x5060/0x505c)',
  'verdict':'idx<0->z0 and x<=1 are behaviorally equivalent to the literal condition only at c=0; both REFUTED as literal. L/M masks consistent with the same frac rule (verified via JIT z0 reconstruction).'},
 'frac_boundary':{'input':'inputs/fraccases.tif (15 neutral codes with u near integer + code+1 + randoms)',
   'idx_model_nonzero_cases':'11/64','idx_model_max_abs_I':8.684e-06,'idx_model_max_abs_P':3.181e-07,'idx_model_max_abs_T':4.679e-08,
   'idx_model_nonzero_indices':[0,2,4,5,6,7,8,10,12,13,14],
   'frac_model_nonzero_cases':'7/64','frac_model_max_abs_I':3.061e-05,'frac_model_nonzero_indices':[1,3,8,9,10,11,13],
   'model_fast_ln_u_vs_true_u':{'max_abs':0.06264,'channels_gt_0.01':'7/192'},
   'jit_u_vs_true_u':'JIT frac from trace matches true frac modulo 1 to <=1e-5 on the 15 codes',
   'conclusion':'input_exact is bit-exact on normal inputs but NOT universally: near-integer u it differs (11/64, max 8.7e-6 I). Root causes: (a) model fallback is idx<0 not frac(u); (b) model fast_ln u differs from JIT/true u by up to 0.063, so z0 and frac can differ.'},
 'claims':{
  '1_kernelA_closed':'confirmed (new 64 cases x 3 planes 0.0; all 4096 px 0.0; e2e 0 LSB neutral and L2)',
  '2_LUT2_role':'confirmed (LUT2 is final z source; LUT1 only j/fallback; old claim refuted)',
  '3_LUT1_944_clamp942':'confirmed (944 valid 0..943; LUT1[943] used at c=10000; LUT1[944]=LUT2[0]; old 943 refuted). Nuance: JIT clamp constants are 1024/1023; old clamp 1022 is latent/unreachable since u_max=942.468, so it was not an active OOB bug, but clamp 942 is the correct table bound.',
  '4_residual_root_cause':'confirmed (LUT1-direct max|dI|=1.62e-3; 6-dec constants max|dP|=9.06e-6; M non-fusion: non-fused 0 vs fused max 3.28e-7 on 64 discriminating cases)',
  '5_exact_model':'confirmed for LUT counts/formulas, exact float32 matrices, M non-fusion, IPT pre-multiplied by s. Caveats: fallback condition is frac(u)-based not idx<0; fast_ln is approximate (u error <=0.063); model not bit-exact on near-integer-u inputs.',
  '6_e2e_verified_stage':'confirmed (verified stage 0 LSB 64/64 neutral and L2; tone-module B stage negative control max 29739 LSB neutral / 22694 LSB L2 on 3-5/64 high-saturation cases)'},
 'unresolved':[
  'Exact per-channel L/M fallback mask instructions were not fully decoded; S mask and L/M behavior are consistent with the frac(u) rule, but L/M anomalies at x=10,13 were explained only by reconstructing JIT z0 (not by reading the mask).',
  'Model fast_ln is not the JIT fast_ln; a bit-exact fast_ln was not derived. Only j/z outputs were compared.',
  'No non-neutral L1 / non-neutral L2 other than lift=0.4+gamma=0.4; other target/TID and other JIT module variants not tested.',
  'Kernel A output is identical under the L2 XML tested; whether other L2 trims (chroma/sat/ms) or other targets affect A was not tested (by design A is before tone map).'
 ]
}
json.dump(res,open('results_p0_3a_review.json','w'),indent=1)
print('wrote results_p0_3a_review.json; per_case',len(per))
