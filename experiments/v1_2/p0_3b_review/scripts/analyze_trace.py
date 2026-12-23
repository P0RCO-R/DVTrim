#!/usr/bin/env python3
"""Analyze fresh GDB trace: channel attribution, fast_ln steps, u, fallback masks, final z."""
import json, sys, importlib.util
import numpy as np
sys.path.insert(0, '/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as E2
spec = importlib.util.spec_from_file_location('E1', '/mnt/data/DV/work/v1_2/p0_3a_input/input_exact.py')
E1 = importlib.util.module_from_spec(spec); spec.loader.exec_module(E1)
F32 = np.float32
cases = json.load(open('inputs/review_cases.json'))['cases']
tr = json.load(open('data/trace.json'))['rec']
def bypix(k): return {r['pix']: r for r in tr[k]}
R = {k: bypix(k) for k in ['0x736','0x76a','0x7da','0x7ed','0x7f9','0x968','0x9ad','0x9ff','0xaa2','0xab2','0xac8','0xd54','0xdbf','0xe22','0x11e3']}
for k, v in R.items():
    assert sorted(v) == list(range(64)), (k, sorted(v)[:5], len(v))

def steps(c):
    c = F32(c)
    x = E2.fma(F32(8.0), c, F32(1.0))
    bits = int(np.float32(x).view(np.uint32)); mant = bits & 0x7fffff; edx = (mant >> 22) ^ 0x7f
    Ev = (bits >> 23) - edx
    y = np.uint32((edx << 23) | mant).view(np.float32)
    t = F32(y + F32(-1.0)); t2 = F32(t * t)
    P = E2.fma(F32(0.0511197634), t2, F32(0.149719939)); Pt2 = F32(P * t2)
    a0 = F32(F32(-0.16862005) - F32(F32(0.117939234) * t2))
    b0 = E2.fma(a0, t2, F32(-0.249912113)); c0 = E2.fma(b0, t2, F32(-0.500001073)); even = F32(c0 * t2)
    d1 = F32(Pt2 + F32(0.199806675)); b1 = E2.fma(d1, t2, F32(0.333334357)); c1 = E2.fma(b1, t2, F32(1.0))
    odd = F32(c1 * t)
    evenE = E2.fma(F32(Ev), F32(0.693147182), even)
    ln = F32(evenE + odd); u = F32(ln * F32(83.4796219))
    return dict(x=float(x), t=float(t), t2=float(t2), E=float(Ev), P=float(P), even=float(even),
                odd=float(odd), evenE=float(evenE), ln=float(ln), u=float(u))

def old_u(c):
    x = E1.fma(F32(8.0), F32(c), F32(1.0))
    return float(F32(E1.fast_ln(x) * F32(83.4796219)))

# per-case model values
recs = []
for pix, c in enumerate(cases):
    d = {}; E2.rgb16_to_ipt(c['rgb16'], debug=d)
    s = {ch: steps(d[ch]['c']) for ch in 'LMS'}
    ou = {ch: old_u(d[ch]['c']) for ch in 'LMS'}
    rec = {'pix': pix, 'rgb16': c['rgb16'], 'kind': c['kind'], 'fbpat': c['fallback_pattern'],
           'v2_u': {ch: float(F32(d[ch]['u'])) for ch in 'LMS'},
           'old_u': ou,
           'v2_frac': {ch: float(F32(d[ch]['frac'])) for ch in 'LMS'},
           'v2_z': {ch: float(F32(d[ch]['z'])) for ch in 'LMS'},
           'v2_z0': {ch: float(F32(d[ch]['z0'])) for ch in 'LMS'},
           'v2_fb': {ch: bool(d[ch]['fallback_frac']) for ch in 'LMS'},
           'jit_u': {}, 'jit_frac': {}, 'jit_fb': {}, 'jit_z': {}, 'steps': s}
    # JIT u
    rec['jit_u']['M'] = R['0x7f9'][pix]['u_M']
    rec['jit_u']['L'] = R['0xac8'][pix]['u_LS'][0]
    rec['jit_u']['S'] = R['0xac8'][pix]['u_LS'][1]
    for ch in 'LMS':
        u = float(F32(rec['jit_u'][ch])); j = int(np.trunc(u))
        fr = float(F32(u - F32(j))) if j < 1024 else 0.0
        rec['jit_frac'][ch] = fr
        rec['jit_fb'][ch] = bool(fr <= float(F32(1e-4)) or fr >= float(F32(0.9999)))
    # masks
    rec['mask_raw'] = {'L': R['0xdbf'][pix]['fb_L_ecx'], 'S': R['0xd54'][pix]['fb_S_edi'], 'M': R['0xe22'][pix]['fb_M_k3']}
    rec['mask'] = {ch: (rec['mask_raw'][ch] & 1) if rec['mask_raw'][ch] is not None else None for ch in 'LMS'}
    rec['jit_z'] = {'L': R['0x11e3'][pix]['z_xmm1_L'], 'S': R['0x11e3'][pix]['z_xmm0_S'], 'M': R['0x11e3'][pix]['z_xmm2_M']}
    recs.append(rec)

# ---- channel attribution checks ----
att = {}
for pix, rec in enumerate(recs):
    d = {}; E2.rgb16_to_ipt(rec['rgb16'], debug=d)
    x = {ch: steps(d[ch]['c'])['x'] for ch in 'LMS'}
    att.setdefault('x736_eq_M', []).append(R['0x736'][pix]['x_M'] == x['M'])
    att.setdefault('x968_eq_LS', []).append(R['0x968'][pix]['x_LS'] == [x['L'], x['S']])
print('channel attribution: x@0x736 == x_M:', sum(att['x736_eq_M']), '/64; x@0x968 == [x_L,x_S]:', sum(att['x968_eq_LS']), '/64')

# ---- step comparison ----
bad = {k: 0 for k in ['x_M','t_M','t2_M','E_M','even_M','odd_M','ln_M','u_M','x_LS','t_S','t2_S','t_L','t2_L','P_L','evenprod_LS','E_LS','evenE_LS','odd_LS','u_LS']}
old_bad = {'u_M':0,'u_LS':0}
examples = []
for pix, rec in enumerate(recs):
    s = rec['steps']
    # scalar M
    for k, capk, key in [('x_M','0x736','x'),('t_M','0x76a','t'),('t2_M','0x76a','t2'),('E_M','0x7da','E'),
                         ('even_M','0x7da','even'),('odd_M','0x7da','odd'),('ln_M','0x7ed','ln'),('u_M','0x7f9','u')]:
        if R[capk][pix][k] != s['M'][key]:
            bad[k] += 1
            if len(examples) < 8: examples.append((pix, k, R[capk][pix][k], s['M'][key]))
    # 2-lane L,S
    if R['0x968'][pix]['x_LS'] != [s['L']['x'], s['S']['x']]: bad['x_LS'] += 1
    if R['0x9ad'][pix]['t_S'] != s['S']['t']: bad['t_S'] += 1
    if R['0x9ad'][pix]['t2_S'] != s['S']['t2']: bad['t2_S'] += 1
    if R['0x9ff'][pix]['t_L'] != s['L']['t']: bad['t_L'] += 1
    if R['0x9ff'][pix]['t2_L'] != s['L']['t2']: bad['t2_L'] += 1
    if R['0x9ff'][pix]['P_L'] != s['L']['P']: bad['P_L'] += 1
    if R['0xaa2'][pix]['evenprod_LS'] != [s['L']['even'], s['S']['even']]: bad['evenprod_LS'] += 1
    if R['0xaa2'][pix]['E_LS'] != [s['L']['E'], s['S']['E']]: bad['E_LS'] += 1
    if R['0xab2'][pix]['evenE_LS'] != [s['L']['evenE'], s['S']['evenE']]: bad['evenE_LS'] += 1
    if R['0xab2'][pix]['ln_LS'] != [s['L']['odd'], s['S']['odd']]: bad['odd_LS'] += 1
    if R['0xac8'][pix]['u_LS'] != [s['L']['u'], s['S']['u']]: bad['u_LS'] += 1
    # old model u
    if float(F32(rec['old_u']['M'])) != R['0x7f9'][pix]['u_M']: old_bad['u_M'] += 1
    if [float(F32(rec['old_u']['L'])), float(F32(rec['old_u']['S']))] != R['0xac8'][pix]['u_LS']: old_bad['u_LS'] += 1
print('v2 step mismatches:', {k: v for k, v in bad.items() if v} or 'NONE (all 64 cases, all captured intermediates)')
if examples: print('  examples', examples)
print('old model u mismatches: scalar M', old_bad['u_M'], '/64; 2-lane L,S', old_bad['u_LS'], '/64')

# ---- u diff stats ----
du = [(abs(rec['old_u'][ch] - rec['jit_u'][ch]), pix, ch, rec['rgb16']) for pix, rec in enumerate(recs) for ch in 'LMS']
du.sort(reverse=True)
print('old-vs-JIT u: max %.7g at pix %d ch %s %s; >0.01: %d/192; >0: %d/192' % (du[0][0], du[0][1], du[0][2], du[0][3], sum(1 for d in du if d[0] > 0.01), sum(1 for d in du if d[0] > 0)))
# v2 u diff
dv = [(abs(rec['v2_u'][ch] - rec['jit_u'][ch]), pix, ch) for pix, rec in enumerate(recs) for ch in 'LMS']
print('v2-vs-JIT u: max %.7g; nonzero %d/192' % (max(d[0] for d in dv), sum(1 for d in dv if d[0] > 0)))

# ---- mask / fallback checks ----
mask_bad = []
for pix, rec in enumerate(recs):
    for ch in 'LMS':
        m = rec['mask'][ch]
        if m is None: mask_bad.append((pix, ch, 'mask None')); continue
        exp = 1 if rec['jit_fb'][ch] else 0
        if m != exp: mask_bad.append((pix, ch, 'jitmask', m, 'recon', exp, rec['jit_u'][ch], rec['jit_frac'][ch]))
        if rec['v2_fb'][ch] != rec['jit_fb'][ch]: mask_bad.append((pix, ch, 'v2fb', rec['v2_fb'][ch], 'jitfb', rec['jit_fb'][ch]))
        if m != (1 if rec['v2_fb'][ch] else 0): mask_bad.append((pix, ch, 'mask-vs-v2fb', m, rec['v2_fb'][ch]))
print('fallback mask inconsistencies:', len(mask_bad))
for b in mask_bad[:10]: print('  ', b)
# patterns
from collections import Counter
print('JIT fallback patterns:', dict(Counter(''.join(ch for ch in 'LMS' if rec['jit_fb'][ch]) for rec in recs)))

# ---- final z ----
zbad = []
for pix, rec in enumerate(recs):
    for ch in 'LMS':
        if rec['jit_z'][ch] != rec['v2_z'][ch]: zbad.append((pix, ch, rec['jit_z'][ch], rec['v2_z'][ch]))
print('final z mismatches (JIT vs v2):', len(zbad))
for b in zbad[:10]: print('  ', b)
# fallback z == z0?
z0bad = []
for pix, rec in enumerate(recs):
    for ch in 'LMS':
        if rec['jit_fb'][ch] and rec['jit_z'][ch] != rec['v2_z0'][ch]: z0bad.append((pix, ch, rec['jit_z'][ch], rec['v2_z0'][ch]))
print('fallback channels where JIT z != v2 z0:', len(z0bad), z0bad[:5])

# x=38 anchor
for pix, rec in enumerate(recs):
    if rec['rgb16'] == [45000,12000,30000]:
        print('anchor x=38 (45000,12000,30000):')
        for ch in 'LMS':
            print('  %s: JIT u=%.9g v2 u=%.9g old u=%.9g  du(old-JIT)=%.7g  fb(JIT)=%s' % (ch, rec['jit_u'][ch], rec['v2_u'][ch], rec['old_u'][ch], rec['old_u'][ch]-rec['jit_u'][ch], rec['jit_fb'][ch]))
        s = rec['steps']['M']
        print('  M steps: x=%.9g t=%.9g t2=%.9g E=%g even=%.9g odd=%.9g ln=%.9g u=%.9g' % (s['x'],s['t'],s['t2'],s['E'],s['even'],s['odd'],s['ln'],s['u']))
        print('  M captured: even=%.9g odd=%.9g ln=%.9g u=%.9g' % (R['0x7da'][pix]['even_M'], R['0x7da'][pix]['odd_M'], R['0x7ed'][pix]['ln_M'], R['0x7f9'][pix]['u_M']))

json.dump({'channel_attribution': {'x736_eq_M': sum(att['x736_eq_M']), 'x968_eq_LS': sum(att['x968_eq_LS']), 'n': 64},
           'v2_step_mismatches': {k:v for k,v in bad.items() if v},
           'old_u_mismatches': old_bad,
           'old_u_diff': {'max': du[0][0], 'max_at': du[0][1:], 'gt_0.01': sum(1 for d in du if d[0] > 0.01), 'gt_0': sum(1 for d in du if d[0] > 0)},
           'v2_u_diff': {'max': max(d[0] for d in dv), 'nonzero': sum(1 for d in dv if d[0] > 0)},
           'mask_inconsistencies': mask_bad,
           'final_z_mismatches': zbad,
           'fallback_z0_mismatches': z0bad,
           'cases': recs}, open('data/trace_analysis.json', 'w'), indent=1)
