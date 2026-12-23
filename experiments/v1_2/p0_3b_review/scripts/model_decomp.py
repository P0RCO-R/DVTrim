#!/usr/bin/env python3
"""Decompose old-model vs kernel-A differences: t^8 sign, odd order, final sum; fallback rule."""
import json, sys, importlib.util
import numpy as np
sys.path.insert(0, '/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as E2
spec = importlib.util.spec_from_file_location('E1', '/mnt/data/DV/work/v1_2/p0_3a_input/input_exact.py')
E1 = importlib.util.module_from_spec(spec); spec.loader.exec_module(E1)
F32 = np.float32
def fma(a,b,c): return F32(np.float64(F32(a))*np.float64(F32(b))+np.float64(F32(c)))

def ln_parts(x, sign, oddmode, combomode):
    bits = int(np.float32(x).view(np.uint32)); mant = bits & 0x7fffff; edx = (mant >> 22) ^ 0x7f
    Ev = (bits >> 23) - edx
    y = np.uint32((edx << 23) | mant).view(np.float32)
    t = F32(y + F32(-1.0)); t2 = F32(t * t)
    c5, c4, c8, c6, cd = 0.0511197634, 0.149719939, 0.117939234, -0.16862005, 0.199806675
    if sign > 0: a0 = fma(c8, t2, c6)
    else: a0 = F32(F32(c6) - F32(F32(c8) * t2))
    b0 = fma(a0, t2, -0.249912113); c0 = fma(b0, t2, -0.500001073); even = F32(c0 * t2)
    if oddmode == 'A':
        P = fma(c5, t2, c4); Pt2 = F32(P * t2); d1 = F32(Pt2 + F32(cd))
        b1 = fma(d1, t2, 0.333334357); c1 = fma(b1, t2, 1.0); odd = F32(c1 * t)
    else:
        P = fma(c5, t2, c4); P = fma(P, t2, cd); P = fma(P, t2, 0.333334357); P = fma(P, t2, 1.0)
        odd = F32(t * P)
    if combomode == 'A': ln = F32(fma(F32(Ev), 0.693147182, even) + odd)
    else: ln = F32(F32(F32(F32(Ev) * F32(0.693147182)) + odd) + even)
    return dict(x=float(x), t=float(t), t2=float(t2), E=float(Ev), even=float(even), odd=float(odd), ln=float(ln), u=float(F32(ln * F32(83.4796219))))

# --- grid: old vs A polynomial (even/odd/ln) ---
rng = np.random.default_rng(1)
cs = np.concatenate([rng.uniform(0, 10000, 200000), np.geomspace(1e-8, 10000, 50000)])
grid = {'n': len(cs), 'even_diff': 0, 'odd_diff': 0, 'ln_diff': 0, 'even_diff_same_odd': 0}
maxodd = 0.0
for c in cs:
    x = fma(8.0, F32(c), 1.0)
    a = ln_parts(x, -1, 'A', 'A'); b = ln_parts(x, +1, 'old', 'old')
    if a['even'] != b['even']: grid['even_diff'] += 1
    if a['odd'] != b['odd']:
        grid['odd_diff'] += 1; maxodd = max(maxodd, abs(a['odd'] - b['odd']))
    if a['ln'] != b['ln']: grid['ln_diff'] += 1
grid['max_odd_absdiff'] = maxodd

# --- 64 cases: decomposition against JIT u ---
cases = json.load(open('inputs/review_cases.json'))['cases']
ta = json.load(open('data/trace_analysis.json'))['cases']
jit = {(r['pix'], ch): r['jit_u'][ch] for r in ta for ch in 'LMS'}
old = {(r['pix'], ch): r['old_u'][ch] for r in ta for ch in 'LMS'}
counts = {}
for sign in [1, -1]:
    for oddmode in ['A', 'old']:
        for combomode in ['A', 'old']:
            mo = mj = 0
            for pix, c in enumerate(cases):
                d = {}; E2.rgb16_to_ipt(c['rgb16'], debug=d)
                for ch in 'LMS':
                    x = fma(8.0, F32(d[ch]['c']), 1.0)
                    u = ln_parts(x, sign, oddmode, combomode)['u']
                    if u == old[(pix, ch)]: mo += 1
                    if u == jit[(pix, ch)]: mj += 1
            counts['sign%+d_odd%s_combo%s' % (sign, oddmode, combomode)] = {'match_old': mo, 'match_jit': mj, 'n': 192}

# --- fallback rule: old idx-based vs JIT frac rule; z decomposition ---
def full_z(c, sign, oddmode, combomode, fb_rule):
    c = F32(c); c = F32(min(max(float(c), 0.0), 10000.0)); c = F32(abs(c))
    x = fma(8.0, c, 1.0)
    p = ln_parts(x, sign, oddmode, combomode); u = F32(p['u'])
    j0 = int(np.trunc(u)); fr = F32(u - F32(j0)) if j0 < 1024 else F32(0.0)
    jj = max(0, min(j0, 1023)); z0 = fma(F32(E2.LUT1[jj+1] - E2.LUT1[jj]), fr, E2.LUT1[jj])
    j = int(np.trunc(z0)); L2 = lambda k: F32(E2.LUT2[max(0, min(k, 1024))])
    a = L2(j); b = L2(j + 1)
    if c <= a: idx = j - 1; lo, hi = L2(j - 1), a
    elif c > b: idx = j + 1; lo, hi = b, L2(j + 2)
    else: idx = j; lo, hi = a, b
    fb = (fr <= F32(1e-4) or fr >= F32(0.9999)) if fb_rule == 'frac' else (idx < 0 or idx >= 1024)
    if fb: z = z0
    else:
        den = F32(hi - lo); frac = F32(F32(c - lo) / den) if den != 0.0 else F32(0.0)
        z = F32(F32(idx) + frac); z = F32(min(max(float(z), 0.0), 1024.0))
    return float(z)
zres = {}
for name, sign, oddmode, combomode, fb_rule in [
    ('old_model', +1, 'old', 'old', 'idx'),
    ('old_fastln_frac_fb', +1, 'old', 'old', 'frac'),
    ('v2_fastln_idx_fb', -1, 'A', 'A', 'idx'),
    ('v2', -1, 'A', 'A', 'frac')]:
    n = 0; ex = []
    for pix, c in enumerate(cases):
        d = {}; E2.rgb16_to_ipt(c['rgb16'], debug=d)
        for ch in 'LMS':
            z = full_z(d[ch]['c'], sign, oddmode, combomode, fb_rule)
            if z != ta[pix]['jit_z'][ch]:
                n += 1
                if len(ex) < 6: ex.append((pix, ch, z, ta[pix]['jit_z'][ch]))
    zres[name] = {'z_mismatches': n, 'examples': ex}

json.dump({'grid': grid, 'u_decomposition': counts, 'z_decomposition': zres},
          open('data/model_decomp.json', 'w'), indent=1)
print('grid:', grid)
for k, v in counts.items(): print(' ', k, v)
for k, v in zres.items(): print(' z', k, v['z_mismatches'], '/192')
