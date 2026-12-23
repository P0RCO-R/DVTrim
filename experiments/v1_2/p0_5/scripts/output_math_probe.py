#!/usr/bin/env python3
"""P0-5 output-stage arithmetic probe (pure numpy, no production code).

Implements the *documented* 1.1.0 step 12-13 and chroma filters (transcribed
from src/cm29_color.cpp and src/cm29_frame.cpp) on RGB16 input and reports
which steps depend on the chosen RGB16 normalization order.  Results are
illustrative of the sensitivity, not a production oracle.
"""
import numpy as np

F32 = np.float32
# Fixed rgb_to_yuv / output scalars (big-endian float hex from
# scripts/gen_cm29_fixed.py FIXED_MATRICES_DATA / FIXED_SCALARS_DATA).
M = np.array([
    [F32(0.1820838451385498), F32(0.6124024987220764), F32(0.06181864067912102)],
    [F32(-0.10036616772413254), F32(-0.3375614881515503), F32(0.4379276633262634)],
    [F32(0.4379276633262634), F32(-0.39777451753616333), F32(-0.0401531346142292)],
], dtype=F32)
Y_OFF, U_OFF, V_OFF = F32(64.0), F32(512.0), F32(512.0)


def quantize(x):
    # 1.1.0 quantize(): trunc(x+0.5f), unsigned saturate
    return np.clip(np.trunc(x.astype(F32) + F32(0.5)), 0, 1023).astype(np.int32)


def rgb_to_yuv_444(rgb16, mode):
    """rgb16: (N,3) uint16 -> (N,3) int32 10-bit (Y,U,V), 1.1.0 exact order."""
    r = rgb16.astype(F32)
    if mode == 'mul_1023_over_65535':
        r = r * F32(1023.0 / 65535.0)
    elif mode == 'mul_inv_then_1023':
        r = (r * F32(1.0 / 65535.0)) * F32(1023.0)
    elif mode == 'div_then_mul_1023':
        r = (r / F32(65535.0)) * F32(1023.0)
    elif mode == 'f64_then_f32':
        r = (rgb16.astype(np.float64) / 65535.0 * 1023.0).astype(F32)
    elif mode == 'none_0_1':
        # caller passes 0..1 float then multiply by 1023 like 1.1.0 step 12
        r = (rgb16.astype(F32) / F32(65535.0)) * F32(1023.0)
    else:
        raise ValueError(mode)
    y = (r[:, 0] * M[0, 0] + r[:, 1] * M[0, 1] + r[:, 2] * M[0, 2] + Y_OFF).astype(F32)
    u = (r[:, 0] * M[1, 0] + r[:, 1] * M[1, 1] + r[:, 2] * M[1, 2] + U_OFF).astype(F32)
    v = (r[:, 0] * M[2, 0] + r[:, 1] * M[2, 1] + r[:, 2] * M[2, 2] + V_OFF).astype(F32)
    y = np.clip(y, F32(0), F32(1023))
    u = np.clip(u, F32(0), F32(1023))
    v = np.clip(v, F32(0), F32(1023))
    return np.stack([quantize(y), quantize(u), quantize(v)], axis=1)


def main():
    rng = np.random.default_rng(20261223)
    rgb = rng.integers(0, 65536, size=(200000, 3), dtype=np.uint16)
    base = rgb_to_yuv_444(rgb, 'mul_1023_over_65535')
    print('N =', rgb.shape[0])
    for mode in ('mul_inv_then_1023', 'div_then_mul_1023', 'f64_then_f32'):
        other = rgb_to_yuv_444(rgb, mode)
        d = np.abs(base - other)
        print('%-18s vs mul_1023_over_65535: max=%d differing=%d/%d' %
              (mode, int(d.max()), int(np.count_nonzero(d)), d.size))
    # full-scale parity
    for code in (0, 1, 4095, 4096, 65534, 65535):
        out = rgb_to_yuv_444(np.array([[code, code, code]], dtype=np.uint16),
                             'mul_1023_over_65535')
        print('neutral code %5d -> (Y,U,V)10 = %s' % (code, out[0].tolist()))


if __name__ == '__main__':
    main()
