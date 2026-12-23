#!/usr/bin/env python3
"""Independent cross-check of P0-3b input_exact_v2.py against THIS study's
fresh probe capture (64x64) and the full 65536-neutral-code z capture.

- probe: v2 full rgb16_to_ipt vs captured A planes [I,P,T] -> must be 0.
- probe: v2 debug['X']['fallback_frac'] vs observed (z==z0) set -> must be 0 mismatches.
- scan:  v2 nonlinearity(L/M/S) vs captured z at 0x11e3 -> must be 0 mismatches.
"""
import json, sys, numpy as np
ROOT = __file__.rsplit('/',2)[0]
sys.path.insert(0, '/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as V2

def main():
    out = {}
    pr = json.load(open(ROOT+'/data/fallback_probe.json'))['cases']
    A = np.load(ROOT+'/data/probe_a_row0_planes.npy')   # [3,64] I,P,T
    mx = 0.0; bad = 0
    for i, c in enumerate(pr):
        m = V2.rgb16_to_ipt(c['rgb16'])
        d = max(abs(float(A[k, i]) - float(m[k])) for k in range(3))
        mx = max(mx, d); bad += (d != 0)
    out['probe_v2_rgb16_to_ipt_max_abs_diff'] = mx
    out['probe_v2_nonzero_cases'] = int(bad)

    # fallback flag comparison
    pa = json.load(open(ROOT+'/data/probe_analysis.json'))['rows']
    obs = {(r['x'], r['ch']): bool(r['observed_fallback']) for r in pa}
    mis = 0; n = 0
    for i, c in enumerate(pr):
        dbg = {}
        V2.rgb16_to_ipt(c['rgb16'], dbg)
        for ch in ['L', 'M', 'S']:
            n += 1
            if bool(dbg[ch]['fallback_frac']) != obs[(i, ch)]:
                mis += 1
    out['probe_v2_fallback_flag_mismatches'] = mis
    out['probe_v2_fallback_flag_total'] = n

    # scan z-level: v2 nonlinearity vs captured z (all 65536 neutral codes x 3)
    zz = np.load(ROOT+'/data/scan_z.npy'); dz = {}
    for r in zz: dz.setdefault(int(r[0]), r[1:4])
    F = V2.F32
    badz = 0; nz = 0
    for code in range(65536):
        r = F(F(code) * V2.INV65535); R = V2._decode_pq(r)
        Z = V2.fma(F(V2.RGB2XYZ[8]), R, F(F(V2.RGB2XYZ[5]) * R))
        X = V2.fma(F(V2.RGB2XYZ[6]), R, V2.fma(F(V2.RGB2XYZ[0]), R, F(F(V2.RGB2XYZ[3]) * R)))
        Y = V2.fma(F(V2.RGB2XYZ[7]), R, V2.fma(F(V2.RGB2XYZ[4]), R, F(F(V2.RGB2XYZ[1]) * R)))
        L = V2.fma(F(V2.XYZ2LMS[3]), Y, V2.fma(F(V2.XYZ2LMS[0]), X, F(F(V2.XYZ2LMS[6]) * Z)))
        M = V2.fma(F(V2.XYZ2LMS[4]), Y, F(F(F(V2.XYZ2LMS[1]) * X) + F(F(V2.XYZ2LMS[7]) * Z)))
        S = F(F(V2.XYZ2LMS[8]) * Z)
        vals = [('M', V2.nonlinearity(M), 2), ('L', V2.nonlinearity(L), 1), ('S', V2.nonlinearity(S), 0)]
        for nm, z, k in vals:
            nz += 1
            if float(z) != float(dz[code][k]):
                badz += 1
    out['scan_v2_z_mismatches'] = badz
    out['scan_v2_z_total'] = nz
    json.dump(out, open(ROOT+'/data/verify_v2.json','w'), indent=1)
    print(json.dumps(out, indent=1))

if __name__ == '__main__':
    main()
