#!/usr/bin/env python3
import json, hashlib, os

def sha(p): return hashlib.sha256(open(p, 'rb').read()).hexdigest()

cases = json.load(open('inputs/review_cases.json'))
vp = json.load(open('data/verify_pre.json'))
ta = json.load(open('data/trace_analysis.json'))
e2e = json.load(open('data/e2e.json'))
md = json.load(open('data/model_decomp.json'))
pb = json.load(open('data/probe_b_analysis.json'))
cp = json.load(open('data/constpool_review.json'))
pc = json.load(open('data/probe_calls.json'))
cs = json.load(open('data/cap_a/capture_state.json'))
sm = json.load(open('data/summary.json'))
tr = json.load(open('data/trace.json'))['rec']

# per-case merged rows
bypix = {r['pix']: r for r in ta['cases']}
vpmap = {r['x']: r for r in vp['cases']}
rows = []
for c in cases['cases']:
    x = c['x']; r = bypix[x]; v = vpmap[x]
    rows.append({
        'x': x, 'kind': c['kind'], 'rgb16': c['rgb16'],
        'cap_ipt': v['cap'], 'v2_ipt': v['v2'], 'old_ipt': v['old'],
        'v2_maxabs': v['maxabs_v2'], 'old_maxabs': v['maxabs_old'],
        'v2_bitdiff': v['bitdiff_v2'], 'old_bitdiff': v['bitdiff_old'],
        'u_jit': r['jit_u'], 'u_v2': r['v2_u'], 'u_old': r['old_u'],
        'frac_jit': r['jit_frac'], 'fb_jit': r['jit_fb'], 'fb_v2': r['v2_fb'],
        'mask_bit0': r['mask'], 'z_jit': r['jit_z'], 'z_v2': r['v2_z'], 'z0': r['v2_z0'],
        'fb_pattern': c['fallback_pattern']})

out = {
 'meta': {
   'title': 'P0-3b independent review',
   'project': '/mnt/data/DV/DVTrim', 'branch': 'v1.2.0',
   'date': '2026-12-23',
   'scope': 'independent re-verification of P0-3b input-stage boundary closure',
   'source_modified': False, 'git_modified': False,
   'dee_used': False,
   'tool': '/mnt/data/DV/extracted/cm_offline', 'tool_sha256': sha('/mnt/data/DV/extracted/cm_offline'),
   'xml_neutral': {'path': '/mnt/data/DV/work/cmtest/neutral_cm29_v205.xml', 'sha256': sha('/mnt/data/DV/work/cmtest/neutral_cm29_v205.xml')},
   'xml_l2': {'path': '/mnt/data/DV/work/cmtest/t_lift_gamma.xml', 'sha256': sha('/mnt/data/DV/work/cmtest/t_lift_gamma.xml')},
   'gdb': 'GNU gdb 18.1-1.fc44 (batch)', 'python': '3.14.10', 'numpy': '2.5.5',
 },
 'inputs': {
   'tiff': 'inputs/review_cases.tif', 'tiff_sha256': cases['sha256'], 'n': 64,
   'regular': 32, 'boundary': 32,
   'overlap_with_p0_3b_new64': 14,
   'fallback_pattern_counts': {'': 41, 'M': 9, 'L': 6, 'S': 5, 'LMS': 3},
   'refs': {'refNeutral.tif': sha('out/refNeutral.tif'), 'refLift.tif': sha('out/refLift.tif')},
 },
 'capture': {
   'jit_base': hex(0x7ffff7787000), 'A_entry': hex(0x7ffff7787000), 'B_entry': hex(0x7ffff7788270),
   'A_calls': len(pc['A']), 'B_calls': len(pc['B']),
   'A_rsi_sequence_first8': pc['A'][:8], 'A_rsi_sequence_last4': pc['A'][-4:],
   'note': 'A called 128 times = 2 passes over 64 rows; B called 2 times (rsi=0).',
   'state': cs,
 },
 'pre_tone': {
   'v2': {'maxabs': vp['v2']['maxabs'], 'nonzero_cases': vp['v2']['nonzero_cases'], 'bit_diffs': vp['v2']['bit_diffs']},
   'old': {'maxabs': vp['old']['maxabs'], 'nonzero_cases': vp['old']['nonzero_cases'], 'bit_diffs': vp['old']['bit_diffs']},
   'lut_prefix_equal': vp['lut'], 'mats_equal': vp['mats'],
   'old_nonzero_regular': 0, 'old_nonzero_boundary': 21,
 },
 'trace': {
   'channel_attribution': ta['channel_attribution'],
   'v2_step_mismatches': ta['v2_step_mismatches'],
   'old_u_mismatches': ta['old_u_mismatches'],
   'old_u_diff': ta['old_u_diff'],
   'v2_u_diff': ta['v2_u_diff'],
   'mask_inconsistencies': ta['mask_inconsistencies'],
   'final_z_mismatches': ta['final_z_mismatches'],
   'fallback_z0_mismatches': ta['fallback_z0_mismatches'],
   'jit_fallback_patterns': {'': 41, 'S': 5, 'LMS': 3, 'M': 9, 'L': 6},
   'fallback_channels': 29,
 },
 'fast_ln': {
   'constpool': cp,
   'A_even_chain': 'vsubps xmm11,xmm7,xmm16 with xmm7=-0.16862005, xmm16=0.117939234*t2 -> effective t^8 = -0.117939234',
   'B_even_chain': 'vfmsub/vfnmadd chain at 0x8b8e..0x8bd1 with 0.117939234 (0x5094), -0.16862005 (0x5098) -> effective t^8 = -0.117939234',
   'B_probe': {'hits': 32, 'samples': pb['n'], 'even_match': pb['even_match'], 'odd_match': pb['odd_match']},
   'old_model_u_decomposition': md['u_decomposition'],
   'old_model_z_decomposition': md['z_decomposition'],
   'old_z_overlap': {
     'note': 'old model (25 z mismatches) vs old-fast_ln+frac-fb (19): overlap is not nested; 12 both, 13 old-only (mostly fallback-rule-only), 7 frac-only (old fast_ln error moves frac across 0.9999 but old idx rule happens not to fall back).',
     'both': 12, 'old_only': 13, 'frac_only': 7,
     'old_only_cases': [[35,'L'],[35,'M'],[35,'S'],[36,'L'],[36,'M'],[36,'S'],[44,'L'],[46,'L'],[47,'L'],[50,'M'],[52,'M'],[59,'M'],[61,'S']],
     'frac_only_cases': [[37,'L'],[37,'M'],[37,'S'],[38,'L'],[38,'M'],[38,'S'],[40,'M']],
   },
   'grid_old_vs_A': md['grid'],
   'anchor_x38_M': {'rgb16': [45000, 12000, 30000], 'jit_u': 553.913635, 'v2_u': 553.913635, 'old_u': 553.976318,
                    'old_minus_jit_u': 0.06268310546875, 'jit_even': -0.13548322, 'old_even': -0.1347327,
                    'even_diff': -0.0007505267858505249, 'two_c_117_t8': 0.0007505290842458182},
 },
 'fallback': {
   'rule': 'frac(u) <= float32(1e-4) OR frac(u) >= float32(0.9999)',
   'constants': {'1e-4': {'hex': '0x38d1b717', 'float': 9.999999747378752e-05},
                 '0.9999': {'hex': '0x3f7ff972', 'float': 0.9998999834060669}},
   'mask_sites': {'S': '0x7d06 vcmpleps + 0x7cfd vucomiss/setae + 0x7d0f kshiftrb + 0x7d19 or + 0x7d54/0x7d58 vmovss{k1}=z0',
                  'L': '0x7d06 k0 lane0 + 0x7d72 vucomiss/setae + 0x7d7f or + 0x7dbf/0x7dcc vmovss{k2}=z0',
                  'M': '0x7dc3 vcmpleps(frac,1e-4) + 0x7dd2 vcmpleps(0.9999,frac) + 0x7e1e korw + 0x7e22 vmovss{k3}=z0'},
   'mask_inconsistencies': 0,
   'old_idx_rule_mismatches_vs_jit': 25,
   'old_idx_rule_agrees_only_on_c0': True,
   'key_cases': [r for r in sm['key_cases'] if r['kind'].startswith('boundary')],
   'threshold_brackets': {
     'low_side': {'inside_frac': 9.1552734375e-05, 'outside_frac': 0.0001220703125, 'cases': ['x=42 M (7890)', 'x=43 M (7891)']},
     'high_side': {'inside_frac': 0.99993896484375, 'outside_frac': 0.9998779296875, 'cases': ['x=39 M (7887)', 'x=40 M (7886)']},
   },
   'c0_single_channel': {'case': 'x=13 (65535,0,0) S c=0, u=0, frac=0, fallback S only',
                         'note': 'single-channel c=0 is reachable for S at pure red; black gives all three'},
 },
 'e2e': e2e,
 'conclusions': {
   '1_fast_ln_root_cause': {
     'verdict': 'confirmed_for_numerical_root_cause; corrected_for_kernel_B_sign',
     'evidence': 'v2 u 0/192 bit diffs; old u max 0.06268311 at x=25 M, 18/192 >0.01, 72/192 >0; even diff = -2*0.117939234*t^8; old even chain matches sign+1 192/192; kernel-B live even poly also has -0.117939234 (256/256 vs old 60/256).'},
   '2_fallback_condition': {'verdict': 'confirmed',
     'evidence': '0/192 mask inconsistencies vs frac rule; c=0 (black + pure red S) fallback; c>0 exact integer u (u=799,733,452,0 at 4593) fallback; threshold-in/out bracketed; L-only 6, M-only 9, S-only 5, all-3; (2531) frac=0.999397 no fallback.'},
   '3_pre_tone_ipt': {'verdict': 'confirmed', 'evidence': 'new 64 cases: v2 max|d|=0, 0/64, 0/192 bit diffs; old max 8.68365e-6, 21/64, 60/192.'},
   '4_e2e': {'verdict': 'confirmed', 'evidence': 'neutral v2 0/64, cap 0/64, old max 3 LSB 8/64; L2 v2 0/64, cap 0/64, old max 4 LSB 6/64.'},
   '5_channel_attribution': {'verdict': 'confirmed', 'evidence': 'x@0x736=M 64/64; x@0x968=[L,S] 64/64; u@0x7f9=M; u@0xac8=[L,S]; z xmm0=S,xmm1=L,xmm2=M 64/64. P0-3a review scalar=S label wrong; numerical conclusions unaffected.'},
   '6_v2_preserved': {'verdict': 'confirmed', 'evidence': 'LUT shapes 932/944/1025; live LUT prefixes equal; matrices equal; IPT pre-scale 0x5000=0.00107421877; M non-fusion; LUT2 inversion; v2 bit-exact.'},
 },
 'unconfirmed': [
   'kernel-B fast_ln exact range-reduction/FMA order not fully decoded (effective even/odd polynomial signs and match to A polynomial confirmed on 256 samples).',
   'idx==1024 and den==0 non-fallback branches not triggered (idx<=930, u<=942.47; den==0 only c=0 which is overridden by fallback).',
   'Only target 1, neutral and one non-neutral L2 (lift=0.4, gain=0, gamma=0.4); other targets/L1/L2 not tested.',
   'Reason for A running two passes per frame not investigated.',
 ],
 'anomalies': [
   'P0-3b statement that kernel-A and kernel-B have opposite t^8 signs is not supported: live kernel-B effective even polynomial also has -0.117939234 (old + sign matches only 60/256 samples). The old model sign is wrong relative to both.',
   'P0-3b statement that old odd/range-reduction parts are identical is imprecise: range reduction identical, odd polynomial values same, but old odd FMA order differs (1 ulp in 12/250000 grid) and old final ln sum order differs (15/192 u differences with sign corrected). Neither is the cause of the 0.063 error.',
   'Old model fallback rule is idx-based; on this set it differs from JIT on 25/192 channels and agrees only on the 4 c=0 channels.',
   'P0-3a review scalar=S channel label is wrong; scalar is M.',
 ],
 'cases': rows,
}
json.dump(out, open('results_p0_3b_review.json', 'w'), indent=1)
print('wrote results_p0_3b_review.json', os.path.getsize('results_p0_3b_review.json'), 'bytes')
