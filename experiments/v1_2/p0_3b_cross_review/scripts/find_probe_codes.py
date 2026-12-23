#!/usr/bin/env python3
"""Find RGB16 neutral codes whose JIT-equivalent u=fast_ln(8c+1)*83.4796219
lands at/near the claimed fallback thresholds 1e-4 and 0.9999.

Independent of the audit model: re-derives the float32 pipeline constants
from the live constant dump and LUT/f32 tables in cm_input_kernel_audit snapshot.
We only need NEUTRAL codes (R=G=B -> L=M=S exactly) so per-channel checks collapse.
"""
import os, sys, json, struct
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                     # cm_lut_inverse_fallback
AUD = os.path.join(os.path.dirname(ROOT), 'cm_input_kernel_audit')
SNAP = os.path.join(AUD, 'snapshot_p0_3a_final')
F = np.float32

LUT0 = np.load(os.path.join(SNAP, 'data', 'lut0.npy')).astype(F)
LUT1 = np.load(os.path.join(SNAP, 'data', 'lut1.npy')).astype(F)
_m = json.load(open(os.path.join(SNAP, 'data', 'mats_f32.json')))
RGB2XYZ = _m['rgb2xyz']; XYZ2LMS = _m['xyz2lms']

INV65535 = F(1.0/65535.0)
SCALE930 = F(930.909058)
S_IPT = F(0.0010742187732830644)
LN2 = F(0.693147182)
FLOOR_V = F(7.3095589e-07)


def fma(a, b, c):
    return F(np.float64(a) * np.float64(b) + np.float64(c))


def fast_ln(x):
    # exact reproduction of JIT 0x7736..0x7764 (bit-manip + degree-9 poly)
    x = F(x)
    bits = int(np.array(x).view(np.uint32))
    mant = bits & 0x7FFFFF
    top = mant >> 22
    edx = top ^ 0x7F
    E = (bits >> 23) - edx
    y = np.array(np.uint32((edx << 23) | mant), dtype=np.uint32).view(F)
    t = F(y - F(1.0)); t2 = F(t*t)
    P1 = fma(F(0.0511197634), t2, F(0.149719939))
    P1 = fma(P1, t2, F(0.199806675))
    P1 = fma(P1, t2, F(0.333334357))
    P1 = fma(P1, t2, F(1.0))
    P2 = fma(F(0.117939234), t2, F(-0.16862005))
    P2 = fma(P2, t2, F(-0.249912113))
    P2 = fma(P2, t2, F(-0.500001073))
    return F(F(F(E) * LN2) + F(t * P1) + F(t2 * P2))


def decode_pq(v):
    v = F(v)
    idx = F(v * SCALE930)
    if v > F(1.1): idx = F(1024.0)
    if v <= FLOOR_V: idx = F(0.0)
    i = int(np.trunc(idx)); fr = F(idx - F(i)); i = max(0, min(i, 1023))
    return fma(F(LUT0[i+1] - LUT0[i]), fr, LUT0[i])


def neutral_lms(code):
    """RGB16 neutral -> L=M=S (validated against capture in prior audit for 1098 etc.)."""
    r = F(F(code) * INV65535)
    R = decode_pq(r)
    Z = fma(F(RGB2XYZ[8]), R, F(F(RGB2XYZ[5]) * R))
    X = fma(F(RGB2XYZ[6]), R, fma(F(RGB2XYZ[0]), R, F(F(RGB2XYZ[3]) * R)))
    Y = fma(F(RGB2XYZ[7]), R, fma(F(RGB2XYZ[4]), R, F(F(RGB2XYZ[1]) * R)))
    L = fma(F(XYZ2LMS[3]), Y, fma(F(XYZ2LMS[0]), X, F(F(XYZ2LMS[6]) * Z)))
    M = fma(F(XYZ2LMS[4]), Y, F(F(F(XYZ2LMS[1]) * X) + F(F(XYZ2LMS[7]) * Z)))
    S = F(F(XYZ2LMS[8]) * Z)
    return L, M, S


def u_of(c):
    c = F(min(max(float(F(c)), 0.0), 10000.0)); c = F(abs(c))
    x = fma(F(8.0), c, F(1.0))
    return F(fast_ln(x) * F(83.4796219)), x


if __name__ == '__main__':
    LO = F(1e-4); HI = F(0.9999)
    out = []
    frs = []
    for v in range(65536):
        L, M, S = neutral_lms(v)
        if not (L == M == S):
            out.append({'code': v, 'note': 'LANES_DIFFER'})
            continue
        u, x = u_of(L)
        fr = float(F(u - F(np.trunc(u))))
        frs.append((v, float(u), fr))
    frs = np.array(frs)
    fr = frs[:, 2]
    # distance to each threshold in ULPs of the frac float32 value
    def ulpdiff(a, b):
        ia = np.float32(a).view(np.uint32).astype(np.int64)
        ib = np.float32(b).view(np.uint32).astype(np.int64)
        return np.abs(ia - ib)
    d_lo = np.abs(fr.astype(np.float32) - LO)
    d_hi = np.abs(fr.astype(np.float32) - HI)
    order_lo = np.argsort(d_lo)[:20]
    order_hi = np.argsort(d_hi)[:20]
    print('nearest to 1e-4:')
    for i in order_lo:
        print('%6d u=%.10f frac=%.10f dist=%.3g' % (frs[i,0], frs[i,1], fr[i], d_lo[i]))
    print('nearest to 0.9999:')
    for i in order_hi:
        print('%6d u=%.10f frac=%.10f dist=%.3g' % (frs[i,0], frs[i,1], fr[i], d_hi[i]))
    # exact hits / immediate neighbor ulps
    print('exact equals 1e-4:', np.sum(fr.astype(np.float32) == LO), ' 0.9999:', np.sum(fr.astype(np.float32) == HI))
    # Also report the "first code" where frac crosses 1e-4 and 0.9999 (transition codes)
    # low transition: frac small, near 1e-4
    sel = np.where((fr > 0) & (fr < 5e-4))[0]
    print('codes with 0<frac<5e-4:', [(int(frs[i,0]), float(frs[i,1]), float(fr[i])) for i in sel])
    sel = np.where(fr > 1 - 5e-4)[0]
    print('codes with frac>1-5e-4:', [(int(frs[i,0]), float(frs[i,1]), float(fr[i])) for i in sel])
    np.save(os.path.join(ROOT, 'data', 'neutral_u_frac_all.npy'), frs)
    json.dump({'nearest_lo': [{'code': int(frs[i,0]), 'u': float(frs[i,1]), 'frac': float(fr[i])} for i in order_lo[:20]],
               'nearest_hi': [{'code': int(frs[i,0]), 'u': float(frs[i,1]), 'frac': float(fr[i])} for i in order_hi[:20]],
               'frac_lt_1e-4_codes': [int(frs[i,0]) for i in np.where(fr <= 1e-4)[0]],
               'frac_gt_0.9999_codes': [int(frs[i,0]) for i in np.where(fr >= 0.9999)[0]]},
              open(os.path.join(ROOT, 'data', 'probe_codes.json'), 'w'), indent=1)
