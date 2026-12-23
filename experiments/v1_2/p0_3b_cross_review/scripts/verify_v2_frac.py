#!/usr/bin/env python3
"""Verify input_exact_v2's fast_ln u (frac) equals the JIT-captured frac for all
65536 neutral codes x 3 channels (196608 values) -> bit exact."""
import json, sys, numpy as np
ROOT = __file__.rsplit('/',2)[0]
sys.path.insert(0, '/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as V2
F = V2.F32

def main():
    ff = np.load(ROOT+'/data/scan_frac.npy'); df = {}
    for r in ff: df.setdefault(int(r[0]), r[1:4])
    bad = 0; n = 0; mx = 0.0
    for code in range(65536):
        r = F(F(code) * V2.INV65535); R = V2._decode_pq(r)
        Z = V2.fma(F(V2.RGB2XYZ[8]), R, F(F(V2.RGB2XYZ[5]) * R))
        X = V2.fma(F(V2.RGB2XYZ[6]), R, V2.fma(F(V2.RGB2XYZ[0]), R, F(F(V2.RGB2XYZ[3]) * R)))
        Y = V2.fma(F(V2.RGB2XYZ[7]), R, V2.fma(F(V2.RGB2XYZ[4]), R, F(F(V2.RGB2XYZ[1]) * R)))
        L = V2.fma(F(V2.XYZ2LMS[3]), Y, V2.fma(F(V2.XYZ2LMS[0]), X, F(F(V2.XYZ2LMS[6]) * Z)))
        M = V2.fma(F(V2.XYZ2LMS[4]), Y, F(F(F(V2.XYZ2LMS[1]) * X) + F(F(V2.XYZ2LMS[7]) * Z)))
        S = F(F(V2.XYZ2LMS[8]) * Z)
        for nm, c, idx in [('L', L, 0), ('M', M, 2), ('S', S, 1)]:
            cc = F(min(max(float(c), 0.0), 10000.0)); cc = F(abs(cc))
            x = V2.fma(F(8.0), cc, F(1.0))
            u = F(V2.fast_ln(x) * F(83.4796219))
            fr = float(F(u - F(int(np.trunc(u)))))
            d = abs(fr - float(df[code][idx])); mx = max(mx, d); n += 1
            if d != 0: bad += 1
    print(json.dumps({'v2_frac_vs_jit_mismatches': bad, 'total': n, 'max_abs_diff': mx}))
    json.dump({'v2_frac_vs_jit_mismatches': bad, 'total': n, 'max_abs_diff': mx},
              open(ROOT+'/data/verify_v2_frac.json', 'w'), indent=1)

if __name__ == '__main__':
    main()
