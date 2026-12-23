#!/usr/bin/env python3
"""Exact float32 model of cm_offline kernel A (RGB16 -> pre-tone source-PQ IPT).

Derived from the JIT disassembly (funcA.intel.dis), the JIT parameter
matrices captured by GDB (data/mats.json) and dynamic register traces
(data/trace_nl.json, data/trace_corr.json).  See REPORT_p0_3a.md.

Kernel A does, per pixel:
    RGB16 -> v=code/65535 -> PQ EOTF (LUT0 linear interp) -> R,G,B nits
    -> BT.2020 RGB->XYZ -> Dolby XYZ->LMS (exact float32 matrix constants)
    -> 930.909*PQ_OETF(LMS)  [LUT1 gives the integer bracket; LUT2 is the
       PQ-EOTF table used to invert the bracket:  z = j + (c-L2[j])/(L2[j+1]-L2[j]) ]
    -> standard IPT matrix, entries pre-multiplied by s = 1/930.909

The LUT2 table is the PQ EOTF (nits) sampled at i/930.909, i = 0..1024; it is
*not* auxiliary: it is the inverse used to refine the LUT1 result to ~0.001.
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

# exact float32 matrices from the JIT param struct (data/mats.json), stored
# column-major in memory; these are the exact float32 values used by the JIT.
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

# pre-scaled IPT matrix entries (JIT: vmulss s * entry at kernel start)
_M0, _M1, _M2 = F32(S_IPT * IPT[0]), F32(S_IPT * IPT[1]), F32(S_IPT * IPT[2])
_M3, _M4, _M5 = F32(S_IPT * IPT[3]), F32(S_IPT * IPT[4]), F32(S_IPT * IPT[5])
_M6, _M7, _M8 = F32(S_IPT * IPT[6]), F32(S_IPT * IPT[7]), F32(S_IPT * IPT[8])


def fma(a, b, c):
    """float32 FMA (a*b + c, one rounding).  float64 holds the exact product."""
    return F32(np.float64(a) * np.float64(b) + np.float64(c))


# --------------------------------------------------------------------------
# fast natural log (JIT polynomial, see funcA 0x7736..0x7764 and tone report)
# --------------------------------------------------------------------------
def fast_ln(x):
    x = F32(x)
    bits = np.uint32(np.float32(x).view(np.uint32))
    mant = int(bits & np.uint32(0x7FFFFF))
    top = mant >> 22
    edx = top ^ 0x7F
    E = (int(bits) >> 23) - edx
    y = np.uint32((edx << 23) | mant).view(np.float32)
    t = F32(y - F32(1.0))
    t2 = F32(t * t)
    P1 = fma(F32(0.0511197634), t2, F32(0.149719939))
    P1 = fma(P1, t2, F32(0.199806675))
    P1 = fma(P1, t2, F32(0.333334357))
    P1 = fma(P1, t2, F32(1.0))
    P2 = fma(F32(0.117939234), t2, F32(-0.16862005))
    P2 = fma(P2, t2, F32(-0.249912113))
    P2 = fma(P2, t2, F32(-0.500001073))
    return F32(F32(F32(E) * LN2) + F32(t * P1) + F32(t2 * P2))


def _decode_pq(v):
    """PQ code v in [0,1] -> linear nits, LUT0 linear interpolation (JIT 0x7505..)."""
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


def nonlinearity(c):
    """LMS nits -> z = 930.909*PQ_OETF(clamp(c,0,10000)) (float32).

    LUT1 (930.909*PQ_OETF sampled on ln(1+8c)) gives z0; j=int(z0).
    LUT2 (PQ EOTF sampled at i/930.909) is used to invert the bracket:
        z = idx + (c - L2[idx]) / (L2[idx+1] - L2[idx])
    with idx = j-1 / j / j+1 chosen by comparing c with L2[j], L2[j+1].
    If the bracket index is out of range (only c==0 here), z = z0.
    """
    c = F32(c)
    c = F32(min(max(float(c), 0.0), 10000.0))
    c = F32(abs(c))
    x = fma(F32(8.0), c, F32(1.0))
    u = F32(fast_ln(x) * F32(83.4796219))
    j0 = int(np.trunc(u))
    fr = F32(u - F32(j0))
    j0 = max(0, min(j0, 942))          # LUT1 valid 0..943 (i+1 <= 943)
    z0 = fma(F32(LUT1[j0 + 1] - LUT1[j0]), fr, LUT1[j0])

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

    if idx < 0 or idx >= 1024:
        z = z0
    else:
        den = F32(hi - lo)
        frac = F32(F32(c - lo) / den) if den != 0.0 else F32(0.0)
        z = F32(F32(idx) + frac)
        z = F32(min(max(float(z), 0.0), 1024.0))
    return z


def rgb16_to_ipt(rgb16):
    """Kernel A: (R,G,B) uint16 -> (I,P,T) pre-tone source-PQ IPT (float32)."""
    r, g, b = (F32(F32(int(v)) * INV65535) for v in rgb16)
    R, G, B = _decode_pq(r), _decode_pq(g), _decode_pq(b)

    # RGB -> XYZ (BT.2020), JIT FMA order; matrices column-major.
    # X = fma(0.168881, B, fma(0.636958, R, 0.144617*G))
    # Y = fma(0.0593017, B, fma(0.677998, G, 0.2627002*R))
    # Z = fma(1.060985, B, 0.0280727*G)
    Z = fma(F32(RGB2XYZ[8]), B, F32(F32(RGB2XYZ[5]) * G))
    X = fma(F32(RGB2XYZ[6]), B, fma(F32(RGB2XYZ[0]), R, F32(F32(RGB2XYZ[3]) * G)))
    Y = fma(F32(RGB2XYZ[7]), B, fma(F32(RGB2XYZ[4]), G, F32(F32(RGB2XYZ[1]) * R)))

    # XYZ -> LMS (Dolby), JIT FMA order.
    L = fma(F32(XYZ2LMS[3]), Y, fma(F32(XYZ2LMS[0]), X, F32(F32(XYZ2LMS[6]) * Z)))
    # JIT M is NOT fused: M = fma(Y, M_Y, (X*M_X) + (Z*M_Z)) with both products rounded
    M = fma(F32(XYZ2LMS[4]), Y, F32(F32(F32(XYZ2LMS[1]) * X) + F32(F32(XYZ2LMS[7]) * Z)))
    S = F32(F32(XYZ2LMS[8]) * Z)

    Lp, Mp, Sp = nonlinearity(L), nonlinearity(M), nonlinearity(S)

    # IPT matrix, pre-scaled by s; JIT accumulation order is S, then L, then M.
    P = fma(_M4, Mp, fma(_M3, Lp, F32(_M5 * Sp)))
    T = fma(_M7, Mp, fma(_M6, Lp, F32(_M8 * Sp)))
    I = fma(_M1, Mp, fma(_M0, Lp, F32(_M2 * Sp)))
    return F32(I), F32(P), F32(T)


if __name__ == "__main__":
    import sys
    # quick check against the captured row-0 IPT
    cases = json.load(open(os.path.join(_HERE, "inputs", "cases.json")))["cases"]
    A = np.load(os.path.join(_HERE, "data", "a_row0_planes.npy"))
    worst = 0.0
    for x, c in enumerate(cases):
        m = rgb16_to_ipt(c["rgb16"])
        d = max(abs(float(A[k, x] - m[k])) for k in range(3))
        worst = max(worst, d)
        if d > 1e-7:
            print(x, c["rgb16"], [float(v) for v in m], [float(v) for v in A[:, x]], d)
    print("max |captured - model| over 64 cases:", worst)
