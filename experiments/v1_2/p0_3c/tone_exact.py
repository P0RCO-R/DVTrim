"""Exact kernel-B tone map for cm_offline CM 2.9 (target 1), P0-3c.

Derived from the JIT disassembly (funcB) and GDB live captures.  The kernel-B
fast math differs from the earlier P0-3a model in the t^8 coefficient sign of
the log polynomial and, critically, applies fast_pow even when the L2 power is
1.0.  All operations below are float32 with the JIT's FMA order.

Kernel B tone map (addresses in the 0x7ffff7787000 JIT module):
  I_adj = fma(chromaWeight, sqrt(P^2+T^2), I)
  x     = fast_pow(I_adj, sor)
  rat   = fma(c2,x,c1) / fma(c3,x,1.0)
  z     = fast_cbrt(rat)
  y     = max(fma(z,slope,offset), 0)
  If    = fast_pow(y, power)        # always, even when power == 1
  scale = clamp(If*(1+0.5*I_adj) / max(I_adj*(1+0.5*If), eps), 0.5, 2)*edgeWeight
  P,T  *= scale
  P,T  *= 62.983181 if max(|P|,|T|) <= targetMax else 32/max(|P|,|T|)
  P,T   = clamp(P,T,-32,32)

fast_ln: range reduction to y in [0.75,1.5); t=y-1;
  P1 = 1 + 0.333334356 t^2 + 0.199806675 t^4 + 0.149719939 t^6 + 0.0511197634 t^8
  P2 = -0.500001073 - 0.249912113 t^2 - 0.16862005 t^4 - 0.117939234 t^6
  ln = E*ln2 + t*P1 + t^2*P2
fast_exp: n=floor(y*log2e), r=y-n*ln2,
  P_even = 1 + 0.499998987 r^2 + 0.0416018814 r^4 + 0.00119156833 r^6
  P_odd  = 1 + 0.166679844 r^2 + 0.0084898863 r^4 + 0.000319659332 r^6
  exp = 2^n * (P_even + r*P_odd)
fast_cbrt: n=floor(ln*0.48089835), r=fma(1/3, ln, -(n*ln2)).
"""
from __future__ import annotations
import numpy as np

F32 = np.float32

# kernel-B fast-math constants (JIT pool 0x7ffff7785000)
LN2 = F32(0.6931471824645996)
LOG2E = F32(1.4426950216293335)
INV3 = F32(0.3333333432674408)
INV3LN2 = F32(0.48089835047721863)
LN_C1 = F32(0.051119763404130936)
LN_C3 = F32(0.1497199386358261)
LN_C5 = F32(0.19980667531490326)
LN_C7 = F32(0.333334356546402)
LN_C8 = F32(0.11793923377990723)
LN_C6 = F32(0.1686200499534607)
LN_C4 = F32(-0.2499121129512787)
LN_C2 = F32(-0.500001072883606)
EXP_E1 = F32(0.0011915683280676603)
EXP_E2 = F32(0.04160188138484955)
EXP_E3 = F32(0.4999989867210388)
EXP_O1 = F32(0.000319659331580624)
EXP_O2 = F32(0.008489886298775673)
EXP_O3 = F32(0.16667984426021576)
PT_SCALE = F32(62.983181)
CHROMA_EPS = F32(0.00024420025874860585)
TARGET_MAX_DEFAULT = F32(0.5080721378326416)
# target-1 LUT I domain (from the embedded LUT header; also the JIT I clamp)
LUT_I_MIN = F32(0.015076143681142613)
LUT_I_MAX = F32(0.5080721457564012)


def _fma(a, b, c):
    """float32 FMA: a*b+c with one rounding (float64 is exact for f32 inputs)."""
    return (np.asarray(a, dtype=np.float64) * np.asarray(b, dtype=np.float64)
            + np.asarray(c, dtype=np.float64)).astype(np.float32)


def _f32(x):
    return np.asarray(x, dtype=np.float32)


def fast_ln(x):
    x = _f32(x)
    bits = x.view(np.int32)
    mant = bits & np.int32(0x7FFFFF)
    edx = (mant >> 22) ^ np.int32(0x7F)
    E = (bits >> 23) - edx
    y = ((edx << 23) | mant).view(np.float32)
    t = (y - F32(1.0)).astype(np.float32)
    t2 = (t * t).astype(np.float32)
    P = _fma(LN_C1, t2, LN_C3)
    P = _fma(P, t2, LN_C5)
    P = _fma(P, t2, LN_C7)
    P = _fma(P, t2, F32(1.0))
    Q = _fma(LN_C8, t2, LN_C6)             # 0.117939*t2 - (-0.168620)
    Q = _fma(-Q, t2, LN_C4)                # vfnmadd213: -(Q*t2) + (-0.249912)
    Q = _fma(Q, t2, LN_C2)
    return _fma(t, P, _fma(t2, Q, (E.astype(np.float32) * LN2).astype(np.float32)))


def _exp_poly(r):
    r = _f32(r)
    r2 = (r * r).astype(np.float32)
    pe = _fma(EXP_E1, r2, EXP_E2)
    pe = _fma(pe, r2, EXP_E3)
    pe = _fma(pe, r2, F32(1.0))
    po = _fma(EXP_O1, r2, EXP_O2)
    po = _fma(po, r2, EXP_O3)
    po = _fma(po, r2, F32(1.0))
    return _fma(r, po, pe)


def _two_n(n):
    ni = np.asarray(n, dtype=np.float32).astype(np.int32)
    return ((ni << 23) + np.int32(0x3F800000)).view(np.float32)


def fast_pow(x, p):
    """x**p as kernel B: exp(p*ln(x)); 0 for x<=0."""
    x = _f32(x)
    p = _f32(p)
    ln = fast_ln(x)
    y = (p * ln).astype(np.float32)
    n = np.floor((y * LOG2E).astype(np.float32)).astype(np.float32)
    r = _fma(-n, LN2, y)
    e = _exp_poly(r)
    res = (e * _two_n(n)).astype(np.float32)
    return np.where(x > F32(0.0), res, F32(0.0)).astype(np.float32)


def fast_cbrt(x):
    """cbrt(x) as kernel B: exp(ln(x)/3), r=fma(1/3,ln,-(n*ln2))."""
    x = _f32(x)
    ln = fast_ln(x)
    n = np.floor((ln * INV3LN2).astype(np.float32)).astype(np.float32)
    r = _fma(INV3, ln, -(n * LN2).astype(np.float32))
    e = _exp_poly(r)
    res = (e * _two_n(n)).astype(np.float32)
    return np.where(x > F32(0.0), res, F32(0.0)).astype(np.float32)


def tone_ipt(ipt, p, lut_i_min=None, lut_i_max=None):
    """Tone-map pre-tone IPT -> (I_lut, P_scaled, T_scaled), float32 arrays."""
    a = np.asarray(ipt, dtype=np.float32)
    I = a[..., 0]; P = a[..., 1]; T = a[..., 2]
    # I_adj = fma(chromaWeight, sqrt(P^2+T^2), I); radial uses fma(T,T,P*P)
    rad = np.sqrt(_fma(T, T, (P * P).astype(np.float32))).astype(np.float32)
    I_adj = _fma(F32(p.chroma_weight), rad, I)

    x = fast_pow(I_adj, F32(p.sor))
    num = _fma(F32(p.c2), x, F32(p.c1))
    den = _fma(x, F32(p.c3), F32(1.0))
    rat = (num / den).astype(np.float32)
    rat = np.maximum(rat, F32(0.0)).astype(np.float32)
    z = fast_cbrt(rat)
    y = _fma(z, F32(p.slope), F32(p.offset))
    y = np.maximum(y, F32(0.0)).astype(np.float32)
    If = fast_pow(y, F32(p.power))

    # chroma gain (JIT 0x91f7..0x926a)
    half = F32(0.5)
    num_s = _fma((half * I_adj).astype(np.float32), If, If)
    den_s = _fma((half * If).astype(np.float32), I_adj, I_adj)
    den_s = np.maximum(den_s, CHROMA_EPS).astype(np.float32)
    s = (num_s / den_s).astype(np.float32)
    s = np.minimum(np.maximum(s, F32(0.5)), F32(2.0)).astype(np.float32)
    s = (s * F32(p.edge_weight)).astype(np.float32)
    Pg = (s * P).astype(np.float32)
    Tg = (s * T).astype(np.float32)
    m = np.maximum(np.abs(Pg), np.abs(Tg)).astype(np.float32)
    tmax = TARGET_MAX_DEFAULT
    scale = np.where(m <= tmax, PT_SCALE, (F32(32.0) / np.maximum(m, CHROMA_EPS)).astype(np.float32))
    Ps = np.minimum(np.maximum((Pg * scale).astype(np.float32), F32(-32.0)), F32(32.0)).astype(np.float32)
    Ts = np.minimum(np.maximum((Tg * scale).astype(np.float32), F32(-32.0)), F32(32.0)).astype(np.float32)

    lo = LUT_I_MIN if lut_i_min is None else F32(lut_i_min)
    hi = LUT_I_MAX if lut_i_max is None else F32(lut_i_max)
    Il = np.clip(If, lo, hi).astype(np.float32)
    return Il, Ps, Ts


def tone_scalar(ipt, p, lut_i_min=None, lut_i_max=None):
    """Scalar convenience wrapper; returns (float,float,float)."""
    I, P, T = tone_ipt(np.asarray(ipt, dtype=np.float32).reshape(1, 3), p, lut_i_min, lut_i_max)
    return float(I[0]), float(P[0]), float(T[0])
