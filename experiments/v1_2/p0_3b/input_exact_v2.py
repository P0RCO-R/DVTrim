#!/usr/bin/env python3
"""Exact float32 model (v2) of cm_offline kernel A (RGB16 -> pre-tone source-PQ IPT).

v2 changes vs P0-3a input_exact.py (both derived from the kernel-A JIT code and
its live constant pool at 0x7ffff7785000):

  1. fast_ln: the P0-3a polynomial was actually the *kernel-B* polynomial
     (constants 0x7ffff7785080..0x7ffff77850a8).  Kernel A (0x736 scalar path
     for S, 0x968 2-lane path for L/M) uses a different 8th-order minimax
     polynomial with constants 0x7ffff7785034..0x7ffff7785044 and
     0x7ffff7785180/0x7ffff7785188:
        ln = E*ln2 + t - 0.5 t^2 + (1/3) t^3 - 0.249912113 t^4
                    + 0.149719939 t^5 - 0.16862005 t^6
                    + 0.0511197634 t^7 - 0.117939234 t^8
     with the exact FMA/evaluation order decoded from the JIT.
  2. fallback condition: JIT falls back to z0 when
        frac(u) <= 1e-4  OR  frac(u) >= 0.9999
     (not when idx < 0), for S, L and M alike.  c>0 near-integer u cases
     therefore also fall back.

Everything else (LUT0/LUT1/LUT2, matrices, M non-fusion, IPT pre-scaled by
1/930.909, LUT2 inversion) is unchanged and independently confirmed by
P0-3a / P0-3a-review.
"""
from __future__ import annotations
import os, json
import numpy as np

F32 = np.float32
_HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(_HERE, "data")

LUT0 = np.load(os.path.join(DATA, "lut0.npy")).astype(np.float32)   # 932  PQ EOTF
LUT1 = np.load(os.path.join(DATA, "lut1.npy")).astype(np.float32)   # 944  930.909*OETF
LUT2 = np.load(os.path.join(DATA, "lut2.npy")).astype(np.float32)   # 1025 PQ EOTF (extended)

_m = json.load(open(os.path.join(DATA, "mats_f32.json")))
RGB2XYZ = _m["rgb2xyz"]   # column-major: [X_R,Y_R,Z_R, X_G,Y_G,Z_G, X_B,Y_B,Z_B]
XYZ2LMS = _m["xyz2lms"]   # column-major: [L_X,M_X,S_X, L_Y,M_Y,S_Y, L_Z,M_Z,S_Z]
IPT     = _m["ipt"]       # row-major:     [0.4,0.4,0.2, 4.455,-4.851,0.396, 0.8056,0.3572,-1.1628]

SCALE930 = F32(930.909058)          # 1024/1.1
INV65535 = F32(1.0 / 65535.0)
S_IPT = F32(0.00107421877)          # 1/930.909
LN2 = F32(0.693147182)
LOG2E = F32(1.44269502)
FLOOR_V = F32(7.3095589e-07)        # c1^m2 : PQ_OETF(0)

# Kernel-A fast_ln constants (live pool 0x7ffff7785034..0x44 and 0x5180/0x5188)
LN_C5 = F32(0.0511197634)     # 0x5038
LN_C4 = F32(0.149719939)      # 0x5034
LN_C8 = F32(0.117939234)      # 0x503c
LN_C6 = F32(-0.16862005)      # 0x5040
LN_C_DEAD = F32(0.199806675)  # 0x5044 (broadcast into xmm8; t^5 coefficient)
LN_C4B = F32(-0.249912113)    # 0x5180
LN_C3 = F32(0.333334357)      # 0x5184
LN_C2 = F32(-0.500001073)     # 0x5188
LN_C1 = F32(1.0)              # 0x518c

# fallback thresholds (live pool 0x505c / 0x5060)
FB_LO = F32(1e-4)
FB_HI = F32(0.9999)

# pre-scaled IPT matrix entries (JIT: vmulss s * entry at kernel start)
_M0, _M1, _M2 = F32(S_IPT * IPT[0]), F32(S_IPT * IPT[1]), F32(S_IPT * IPT[2])
_M3, _M4, _M5 = F32(S_IPT * IPT[3]), F32(S_IPT * IPT[4]), F32(S_IPT * IPT[5])
_M6, _M7, _M8 = F32(S_IPT * IPT[6]), F32(S_IPT * IPT[7]), F32(S_IPT * IPT[8])


def fma(a, b, c):
    """float32 FMA (a*b + c, one rounding).  float64 holds the exact product."""
    return F32(np.float64(a) * np.float64(b) + np.float64(c))


# --------------------------------------------------------------------------
# fast natural log -- kernel A JIT (scalar S path 0x736..0x7f9; identical
# per-lane sequence in the 2-lane L/M path 0x968..0xac8)
# --------------------------------------------------------------------------
def fast_ln(x):
    x = F32(x)
    bits = int(np.float32(x).view(np.uint32))
    mant = bits & 0x7FFFFF
    edx = (mant >> 22) ^ 0x7F
    E = (bits >> 23) - edx
    y = np.uint32((edx << 23) | mant).view(np.float32)   # vmovd + vaddss
    t = F32(y + F32(-1.0))                               # y - 1, one rounding
    t2 = F32(t * t)
    P = fma(LN_C5, t2, LN_C4)                            # 0.0511197634*t2 + 0.149719939
    Pt2 = F32(P * t2)                                    # vmulps
    # even lane: xmm7 - [0.117939234*t2, Pt2]
    c117t2 = F32(LN_C8 * t2)
    a0 = F32(LN_C6 - c117t2)                             # vsubps
    b0 = fma(a0, t2, LN_C4B)                             # *t2 + (-0.249912113)
    c0 = fma(b0, t2, LN_C2)                              # *t2 + (-0.500001073)
    # odd lane: xmm10 = xmm16 + xmm8; xmm8 is a *broadcast* of 0.199806675,
    # so the odd lane is (P*t2 + 0.199806675)*t2 + 1/3.
    d1 = F32(Pt2 + LN_C_DEAD)
    b1 = fma(d1, t2, LN_C3)                              # *t2 + 0.333334357
    c1 = fma(b1, t2, LN_C1)                              # *t2 + 1.0
    even = F32(c0 * t2)                                  # vmulps
    odd = F32(c1 * t)                                    # vmulps
    # vfmadd132ss E*ln2 + even, then vaddss odd
    return F32(fma(F32(E), LN2, even) + odd)


def _decode_pq(v):
    """PQ code v in [0,1] -> linear nits, LUT0 linear interpolation."""
    v = F32(v)
    idx = F32(v * SCALE930)
    if v > F32(1.1):
        idx = F32(1024.0)
    if v <= FLOOR_V:
        idx = F32(0.0)
    i = int(np.trunc(idx))
    frac = F32(idx - F32(i))
    i = max(0, min(i, 1023))
    return fma(F32(LUT0[i + 1] - LUT0[i]), frac, LUT0[i])


def nonlinearity(c, debug=None):
    """LMS nits -> z = 930.909*PQ_OETF(clamp(c,0,10000)) (float32).

    Kernel A JIT: u = 83.4796219 * fast_ln(1 + 8c); j0 = trunc(u);
    frac = u - j0; z0 = LUT1[j0] + frac*(LUT1[j0+1]-LUT1[j0]);
    j = trunc(z0); LUT2 gives lo/hi and idx = j + {-1,0,+1};
    z = idx + (c-lo)/(hi-lo) (frac=0 if den==0 or idx==1024), clamped 0..1024;
    if frac(u) <= 1e-4 or frac(u) >= 0.9999 (or idx out of 0..1024): z = z0.
    """
    c = F32(c)
    c = F32(min(max(float(c), 0.0), 10000.0))
    c = F32(abs(c))
    x = fma(F32(8.0), c, F32(1.0))
    u = F32(fast_ln(x) * F32(83.4796219))
    j0 = int(np.trunc(u))
    # JIT: frac = u - trunc(u) if trunc(u) < 1024 else 0 (always true here)
    fr = F32(u - F32(j0)) if j0 < 1024 else F32(0.0)
    # LUT1 bracket; JIT clamps the index to <=1023/1024 (u <= 942.47 so j0<=942)
    jj = max(0, min(j0, 1023))
    z0 = fma(F32(LUT1[jj + 1] - LUT1[jj]), fr, LUT1[jj])

    j = int(np.trunc(z0))
    L2 = lambda k: F32(LUT2[max(0, min(k, 1024))])
    a = L2(j)
    b = L2(j + 1)
    if c <= a:
        idx = j - 1
        lo, hi = L2(j - 1), a
    elif c > b:
        idx = j + 1
        lo, hi = b, L2(j + 2)
    else:
        idx = j
        lo, hi = a, b

    if debug is not None:
        debug.update(dict(c=float(c), x=float(x), u=float(u), j0=j0, frac=float(fr),
                          z0=float(z0), j=j, idx=idx, lo=float(lo), hi=float(hi),
                          fallback_frac=bool(fr <= FB_LO or fr >= FB_HI)))

    # JIT fallback: exactly frac(u) <= 1e-4 OR frac(u) >= 0.9999.
    # (There is no separate idx<0 / idx>=1024 fallback in the JIT; the only
    # reachable idx<0 case is c==0, which already has frac(u)==0.)
    if (fr <= FB_LO) or (fr >= FB_HI):
        z = z0
    else:
        den = F32(hi - lo)
        frac = F32(F32(c - lo) / den) if den != 0.0 else F32(0.0)
        if idx == 1024:
            frac = F32(0.0)
        z = F32(F32(idx) + frac)
        z = F32(min(max(float(z), 0.0), 1024.0))
    if debug is not None:
        debug['z'] = float(z)
    return z


def rgb16_to_ipt(rgb16, debug=None):
    """Kernel A: (R,G,B) uint16 -> (I,P,T) pre-tone source-PQ IPT (float32)."""
    r, g, b = (F32(F32(int(v)) * INV65535) for v in rgb16)
    R, G, B = _decode_pq(r), _decode_pq(g), _decode_pq(b)

    # RGB -> XYZ (BT.2020), JIT FMA order; matrices column-major.
    Z = fma(F32(RGB2XYZ[8]), B, F32(F32(RGB2XYZ[5]) * G))
    X = fma(F32(RGB2XYZ[6]), B, fma(F32(RGB2XYZ[0]), R, F32(F32(RGB2XYZ[3]) * G)))
    Y = fma(F32(RGB2XYZ[7]), B, fma(F32(RGB2XYZ[4]), G, F32(F32(RGB2XYZ[1]) * R)))

    # XYZ -> LMS (Dolby), JIT FMA order.
    L = fma(F32(XYZ2LMS[3]), Y, fma(F32(XYZ2LMS[0]), X, F32(F32(XYZ2LMS[6]) * Z)))
    # JIT M is NOT fused: M = fma(Y, M_Y, (X*M_X) + (Z*M_Z))
    M = fma(F32(XYZ2LMS[4]), Y, F32(F32(F32(XYZ2LMS[1]) * X) + F32(F32(XYZ2LMS[7]) * Z)))
    S = F32(F32(XYZ2LMS[8]) * Z)

    dbg = debug if debug is not None else {}
    Lp = nonlinearity(L, dbg.setdefault("L", {}))
    Mp = nonlinearity(M, dbg.setdefault("M", {}))
    Sp = nonlinearity(S, dbg.setdefault("S", {}))

    # IPT matrix, pre-scaled by s; JIT accumulation order is S, then L, then M.
    P = fma(_M4, Mp, fma(_M3, Lp, F32(_M5 * Sp)))
    T = fma(_M7, Mp, fma(_M6, Lp, F32(_M8 * Sp)))
    I = fma(_M1, Mp, fma(_M0, Lp, F32(_M2 * Sp)))
    return F32(I), F32(P), F32(T)


if __name__ == "__main__":
    import sys
    here = _HERE
    cases = json.load(open(os.path.join(here, "inputs", "cases.json")))["cases"]
    A = np.load(os.path.join(here, "data", "a_row0_planes.npy"))
    worst = 0.0
    for x, c in enumerate(cases):
        m = rgb16_to_ipt(c["rgb16"])
        d = max(abs(float(A[k, x] - m[k])) for k in range(3))
        worst = max(worst, d)
        if d > 0:
            print(x, c["rgb16"], d)
    print("max |captured - model| over 64 cases:", worst)
