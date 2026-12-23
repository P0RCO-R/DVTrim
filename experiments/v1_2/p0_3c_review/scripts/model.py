#!/usr/bin/env python3
"""Review models: exact tone chain (with intermediates), old/ablated variants, e2e helpers."""
import sys, numpy as np
from pathlib import Path
ROOT = Path('/mnt/data/DV')
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'cm_offline_reverse/python'))
sys.path.insert(0, str(ROOT / 'work/v1_2/p0_3c_tone'))
sys.path.insert(0, str(HERE))
import tone_exact as te
import cm_offline_tone_exact as cte
from cm_offline_ref import parse_xml, render_rgb16
from cm29_params import CM29Params
from cm29_lut import load_lut, sample_lut
from cm_offline_input_exact import rgb16_to_ipt
F = np.float32

assert open(ROOT/'work/v1_2/p0_3c_tone/tone_exact.py').read() == \
       open(ROOT/'cm_offline_reverse/python/cm_offline_tone_exact.py').read()

def get_params(xml):
    l1, trim, smin, smax, tmin, tmax = parse_xml(str(xml))
    return CM29Params.from_l1_l2(l1, source_min_nits=smin, source_max_nits=smax,
                                 target_min_nits=tmin, target_max_nits=tmax, trim=trim)

def chain(ipt, p, variant='exact', clamp=False):
    """Return dict of tone-chain intermediates for ipt (N,3) or (3,) float32.

    variant:
      exact        - JIT fast-math chain (tone_exact.py)
      no_finalpow  - skip final fast_pow(y,power) (If = y)
      double_x     - x = I_adj**sor in float64 then float32
      double_cbrt  - cbrt in float64 then float32
      double_rat   - rational in float64 then float32
      double_final - final If = y**power in float64 then float32 (power==1 -> y)
      old_main     - all of the above double steps + skip final pow when power==1
      old_tone     - work/reverse_tone/cm_offline_tone.py tone_map (If only)
    """
    a = np.asarray(ipt, dtype=np.float32)
    I = a[..., 0]; P = a[..., 1]; T = a[..., 2]
    rad = np.sqrt(te._fma(T, T, (P * P).astype(np.float32))).astype(np.float32)
    I_adj = te._fma(F(p.chroma_weight), rad, I)
    # kernel-B tone base-curve input clamp: clamp(I_adj, 0, 1) (JIT 0x8aad..0x8ab1
    # and 0x778a9a6..0x778a9b0, constants exactly 1.0 / 0.0).  The chroma gain
    # below still uses the UNCLAMPED I_adj (stored at [rsp+0xe0] before the clamp).
    tone_in = np.clip(I_adj, F(0.0), F(1.0)).astype(np.float32) if clamp else I_adj
    if variant in ('old_main',):
        I_adj64 = I.astype(np.float64) + float(p.chroma_weight) * np.sqrt((P.astype(np.float64)**2 + T.astype(np.float64)**2))
        I_adj = I_adj64.astype(np.float32)
    lnI = te.fast_ln(tone_in)
    if variant in ('double_x', 'old_main'):
        x = np.power(np.maximum(tone_in.astype(np.float64), 0.0), float(p.sor)).astype(np.float32)
        x = np.where(tone_in > 0, x, F(0.0)).astype(np.float32)
    else:
        x = te.fast_pow(tone_in, F(p.sor))
    num = te._fma(F(p.c2), x, F(p.c1)); den = te._fma(x, F(p.c3), F(1.0))
    if variant in ('double_rat', 'old_main'):
        rat = ((float(p.c1) + float(p.c2) * x.astype(np.float64)) /
               (1.0 + float(p.c3) * x.astype(np.float64))).astype(np.float32)
    else:
        rat = (num / den).astype(np.float32)
    rat = np.maximum(rat, F(0.0)).astype(np.float32)
    lnr = te.fast_ln(rat)
    if variant in ('double_cbrt', 'old_main'):
        cbrt = np.cbrt(np.maximum(rat.astype(np.float64), 0.0)).astype(np.float32)
        cbrt = np.where(rat > 0, cbrt, F(0.0)).astype(np.float32)
    else:
        cbrt = te.fast_cbrt(rat)
    z = cbrt
    y_raw = te._fma(z, F(p.slope), F(p.offset))
    y = np.maximum(y_raw, F(0.0)).astype(np.float32)
    lny = te.fast_ln(y)
    if variant == 'no_finalpow':
        If = y
    elif variant in ('double_final', 'old_main'):
        If = np.where(y > 0, np.power(np.maximum(y.astype(np.float64), 0.0), float(p.power)), 0.0).astype(np.float32)
        if float(p.power) == 1.0:
            If = y
    elif variant == 'old_tone':
        sys.path.insert(0, str(ROOT / 'work/reverse_tone'))
        from cm_offline_tone import tone_map as ct_tone_map
        If = np.array([ct_tone_map(float(I[i]), float(P[i]), float(T[i]), p)[0]
                       for i in range(I.size)], dtype=np.float32)
    else:
        If = te.fast_pow(y, F(p.power))
    # P/T pack (JIT order)
    half = F(0.5)
    num_s = te._fma((half * I_adj).astype(np.float32), If, If)
    den_s = te._fma((half * If).astype(np.float32), I_adj, I_adj)
    den_s = np.maximum(den_s, te.CHROMA_EPS).astype(np.float32)
    s = (num_s / den_s).astype(np.float32)
    s = (np.minimum(np.maximum(s, F(0.5)), F(2.0)) * F(p.edge_weight)).astype(np.float32)
    Pg = (s * P).astype(np.float32); Tg = (s * T).astype(np.float32)
    m = np.maximum(np.abs(Pg), np.abs(Tg)).astype(np.float32)
    scale = np.where(m <= te.TARGET_MAX_DEFAULT, te.PT_SCALE,
                     (F(32.0) / np.maximum(m, te.CHROMA_EPS)).astype(np.float32))
    Ps = np.minimum(np.maximum((Pg * scale).astype(np.float32), F(-32.0)), F(32.0)).astype(np.float32)
    Ts = np.minimum(np.maximum((Tg * scale).astype(np.float32), F(-32.0)), F(32.0)).astype(np.float32)
    return {'I_adj': I_adj, 'fast_ln': lnI, 'x': x, 'rational': rat, 'ln_rat': lnr,
            'cbrt': cbrt, 'z': z, 'y_raw': y_raw, 'y_clamped': y, 'ln_y': lny,
            'If': If, 'P_gain': Pg, 'T_gain': Tg, 'scale': scale,
            'P_scaled': Ps, 'T_scaled': Ts}

def pack_render(If, ipt, p, lut, dom):
    """Exact P/T packing from If + LUT sampling -> (N,3) uint16."""
    a = np.asarray(ipt, dtype=np.float32)
    I = a[..., 0]; P = a[..., 1]; T = a[..., 2]
    rad = np.sqrt(te._fma(T, T, (P * P).astype(np.float32))).astype(np.float32)
    I_adj = te._fma(F(p.chroma_weight), rad, I)
    half = F(0.5)
    num_s = te._fma((half * I_adj).astype(np.float32), If, If)
    den_s = te._fma((half * If).astype(np.float32), I_adj, I_adj)
    den_s = np.maximum(den_s, te.CHROMA_EPS).astype(np.float32)
    s = (num_s / den_s).astype(np.float32)
    s = (np.minimum(np.maximum(s, F(0.5)), F(2.0)) * F(p.edge_weight)).astype(np.float32)
    Pg = (s * P).astype(np.float32); Tg = (s * T).astype(np.float32)
    m = np.maximum(np.abs(Pg), np.abs(Tg)).astype(np.float32)
    scale = np.where(m <= te.TARGET_MAX_DEFAULT, te.PT_SCALE,
                     (F(32.0) / np.maximum(m, te.CHROMA_EPS)).astype(np.float32))
    Ps = np.minimum(np.maximum((Pg * scale).astype(np.float32), F(-32.0)), F(32.0)).astype(np.float32)
    Ts = np.minimum(np.maximum((Tg * scale).astype(np.float32), F(-32.0)), F(32.0)).astype(np.float32)
    Il = np.clip(If, F(dom[0]), F(dom[1])).astype(np.float32)
    out = np.empty((Il.size, 3), dtype=np.uint16)
    for i in range(Il.size):
        out[i] = sample_lut(lut, float(Il[i]), float(Ps[i]), float(Ts[i]))
    return out, I_adj, Ps, Ts
