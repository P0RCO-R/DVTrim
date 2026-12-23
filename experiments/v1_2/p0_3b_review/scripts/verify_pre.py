#!/usr/bin/env python3
"""Compare input_exact_v2 / old input_exact pre-tone IPT with the fresh GDB capture."""
import json, sys, importlib.util
import numpy as np
sys.path.insert(0, '/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as E2
spec = importlib.util.spec_from_file_location('E1', '/mnt/data/DV/work/v1_2/p0_3a_input/input_exact.py')
E1 = importlib.util.module_from_spec(spec); spec.loader.exec_module(E1)

cases = json.load(open('inputs/review_cases.json'))['cases']
cap = np.load('data/cap_a/a_full_planes.npy')[:, :64].astype(np.float64)  # (3,64)
rows = []
for x, c in enumerate(cases):
    m2 = E2.rgb16_to_ipt(c['rgb16'])
    m1 = E1.rgb16_to_ipt(c['rgb16'])
    d2 = np.abs(np.array([float(v) for v in m2]) - cap[:, x])
    d1 = np.abs(np.array([float(v) for v in m1]) - cap[:, x])
    rows.append({'x': x, 'kind': c['kind'], 'rgb16': c['rgb16'],
                 'cap': [float(v) for v in cap[:, x]],
                 'v2': [float(v) for v in m2], 'old': [float(v) for v in m1],
                 'maxabs_v2': float(d2.max()), 'maxabs_old': float(d1.max()),
                 'bitdiff_v2': int(sum(np.float32(m2[k]).view(np.uint32) != np.float32(cap[k, x]).view(np.uint32) for k in range(3))),
                 'bitdiff_old': int(sum(np.float32(m1[k]).view(np.uint32) != np.float32(cap[k, x]).view(np.uint32) for k in range(3))),
                 'fallback_pattern': c['fallback_pattern']})
v2max = max(r['maxabs_v2'] for r in rows); oldmax = max(r['maxabs_old'] for r in rows)
v2nz = sum(1 for r in rows if r['maxabs_v2'] > 0); oldnz = sum(1 for r in rows if r['maxabs_old'] > 0)
v2bit = sum(r['bitdiff_v2'] for r in rows); oldbit = sum(r['bitdiff_old'] for r in rows)
print('v2 : max|d|=%.6g nonzero_cases=%d/64 bit_diffs=%d/192' % (v2max, v2nz, v2bit))
print('old: max|d|=%.6g nonzero_cases=%d/64 bit_diffs=%d/192' % (oldmax, oldnz, oldbit))
if v2nz:
    for r in rows:
        if r['maxabs_v2'] > 0: print('  v2 diff x=%d %s %s d=%s' % (r['x'], r['rgb16'], r['kind'], [float(np.float32(r['v2'][k])-np.float32(r['cap'][k])) for k in range(3)]))
print('--- old model nonzero cases (max|d|) ---')
for r in sorted(rows, key=lambda r: -r['maxabs_old'])[:15]:
    if r['maxabs_old'] > 0:
        print('  x=%2d %-22s %-16s old max|d|=%.6g  v2 max|d|=%.6g  fb=%s' % (r['x'], str(r['rgb16']), r['kind'], r['maxabs_old'], r['maxabs_v2'], r['fallback_pattern']))
# LUT / matrix cross-check against live capture
lutnames = [('lut0', 932), ('lut1', 944), ('lut2', 1025)]
lutres = {}
for n, N in lutnames:
    a = np.load('/mnt/data/DV/work/v1_2/p0_3b_input/data/%s.npy' % n); b = np.load('data/cap_a/%s.npy' % n)
    lutres[n] = {'equal_prefix': bool(np.array_equal(a, b[:N])), 'n': N}
    print(n, 'prefix equal', lutres[n]['equal_prefix'])
m = json.load(open('/mnt/data/DV/work/v1_2/p0_3b_input/data/mats_f32.json')); mc = json.load(open('data/cap_a/mats.json'))
matres = {}
for k in ['rgb2xyz', 'xyz2lms', 'ipt']:
    ok = [float(np.float32(v)) for v in mc[k]] == [float(np.float32(v)) for v in m[k]]
    matres[k] = ok
    print(k, 'equal', ok)
out = {'n': 64, 'v2': {'maxabs': v2max, 'nonzero_cases': v2nz, 'bit_diffs': v2bit},
       'old': {'maxabs': oldmax, 'nonzero_cases': oldnz, 'bit_diffs': oldbit},
       'lut': lutres, 'mats': matres, 'cases': rows}
json.dump(out, open('data/verify_pre.json', 'w'), indent=1)
