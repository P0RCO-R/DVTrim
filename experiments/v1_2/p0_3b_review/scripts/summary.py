#!/usr/bin/env python3
import json, sys, importlib.util
import numpy as np
sys.path.insert(0, '/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as E2
spec = importlib.util.spec_from_file_location('E1', '/mnt/data/DV/work/v1_2/p0_3a_input/input_exact.py')
E1 = importlib.util.module_from_spec(spec); spec.loader.exec_module(E1)
cases = json.load(open('inputs/review_cases.json'))['cases']
tr = json.load(open('data/trace_analysis.json'))['cases']
by = {r['pix']: r for r in tr}

# old model z vs JIT z
oldz_bad = 0; oldz_examples = []
for pix, c in enumerate(cases):
    rec = by[pix]
    for ch in 'LMS':
        # old z per channel: same LMS c, old fast_ln/LUT2 logic
        dd = {}
        E2.rgb16_to_ipt(c['rgb16'], debug=dd)
        zold = float(E1.nonlinearity(np.float32(dd[ch]['c'])))
        if zold != rec['jit_z'][ch]:
            oldz_bad += 1
            if len(oldz_examples) < 10: oldz_examples.append((pix, ch, c['rgb16'], zold, rec['jit_z'][ch], zold-rec['jit_z'][ch]))
print('old model final z != JIT z: %d/192' % oldz_bad)
for e in oldz_examples: print('  ', e)

# key fallback table
keys = [0, 1, 2, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63]
rows = []
for pix in keys:
    c = cases[pix]; rec = by[pix]
    rows.append({'x': pix, 'kind': c['kind'], 'rgb16': c['rgb16'],
                 'c': {ch: round(c['channels'][ch]['x'], 7) for ch in 'LMS'},  # placeholder
                 'u_jit': {ch: rec['jit_u'][ch] for ch in 'LMS'},
                 'frac_jit': {ch: rec['jit_frac'][ch] for ch in 'LMS'},
                 'fb_jit': {ch: rec['jit_fb'][ch] for ch in 'LMS'},
                 'fb_v2': {ch: rec['v2_fb'][ch] for ch in 'LMS'},
                 'mask': {ch: rec['mask'][ch] for ch in 'LMS'},
                 'pattern': ''.join(ch for ch in 'LMS' if rec['jit_fb'][ch]),
                 'z0': {ch: rec['v2_z0'][ch] for ch in 'LMS'},
                 'z_jit': {ch: rec['jit_z'][ch] for ch in 'LMS'}})
# add c values from model debug
for r in rows:
    d = {}; E2.rgb16_to_ipt(r['rgb16'], debug=d)
    r['c'] = {ch: d[ch]['c'] for ch in 'LMS'}
print('\nkey cases:')
for r in rows:
    if r['kind'].startswith('boundary'):
        print('x=%2d %-24s %-16s c=(%.5g,%.5g,%.5g) u=(%.6g,%.6g,%.6g) frac=(%.6g,%.6g,%.6g) fb=%s mask=(%d,%d,%d)' % (
            r['x'], r['kind'], str(r['rgb16']),
            r['c']['L'], r['c']['M'], r['c']['S'],
            r['u_jit']['L'], r['u_jit']['M'], r['u_jit']['S'],
            r['frac_jit']['L'], r['frac_jit']['M'], r['frac_jit']['S'],
            r['pattern'], r['mask']['L'], r['mask']['M'], r['mask']['S']))
json.dump({'old_z_mismatches': oldz_bad, 'old_z_examples': oldz_examples, 'key_cases': rows},
          open('data/summary.json', 'w'), indent=1)
