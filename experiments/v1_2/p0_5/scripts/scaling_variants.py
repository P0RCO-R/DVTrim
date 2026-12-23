#!/usr/bin/env python3
"""Compare plausible RGB16 -> float (0..1023) normalizations for the 1.1.0 output matrix.

These are candidate arithmetic definitions; none is asserted to be the 1.2.0 spec.
"""
import struct
import numpy as np

M = np.array(struct.unpack('<9f', bytes.fromhex(
    '30743a3e69c61c3f8b357d3dc78ccdbddcd4acbe0e38e03e0e38e03e1aa9cbbe9d7724bd')), dtype=np.float32).reshape(3, 3)
OFF = np.array([64.0, 512.0, 512.0], dtype=np.float32)
rng = np.random.default_rng(20261223)
n = 1000000
rgb = rng.integers(0, 65536, size=(n, 3), dtype=np.uint16).astype(np.float32)


def q(x):
    return np.clip(np.trunc(x.astype(np.float32) + np.float32(0.5)), 0, 1023).astype(np.int32)


def run(scale_mode):
    if scale_mode == 'mul_f32_const':
        f = rgb * np.float32(1023.0 / 65535.0)
    elif scale_mode == 'div_then_mul_f32':
        f = (rgb / np.float32(65535.0)) * np.float32(1023.0)
    elif scale_mode == 'div_f64_then_cast':
        f = (rgb.astype(np.float64) / 65535.0 * 1023.0).astype(np.float32)
    elif scale_mode == 'mul_then_div_f32':
        f = (rgb * np.float32(1023.0)) / np.float32(65535.0)
    y = f[:, 0:1] * M[0, 0] + f[:, 1:2] * M[0, 1] + f[:, 2:3] * M[0, 2] + OFF[0]
    u = f[:, 0:1] * M[1, 0] + f[:, 1:2] * M[1, 1] + f[:, 2:3] * M[1, 2] + OFF[1]
    v = f[:, 0:1] * M[2, 0] + f[:, 1:2] * M[2, 1] + f[:, 2:3] * M[2, 2] + OFF[2]
    return np.stack([q(y), q(u), q(v)], axis=1)

# numpy float32 ops above are not FMA; this is only an order-of-magnitude probe.
base = run('mul_f32_const')
print('n =', n)
for mode in ('div_then_mul_f32', 'div_f64_then_cast', 'mul_then_div_f32'):
    other = run(mode)
    d = np.abs(base - other)
    print('vs mul_f32_const, %-18s max=%d differing=%d/%d' % (mode, int(d.max()), int(np.count_nonzero(d)), d.size))

# Also show how a 16-bit RGB quantization differs from a hypothetical continuous value:
# take an f64 ramp 0..1 -> q16 -> back; measure the induced 10-bit boundary flips.
ramp = np.arange(65536, dtype=np.float64) / 65535.0
f_cont = ramp.astype(np.float32) * np.float32(1023.0)
f_quant = (np.round(ramp * 65535.0).astype(np.float32) / np.float32(65535.0)) * np.float32(1023.0)
print('16-bit input quantization vs continuous: max 10-bit pre-round diff =',
      float(np.max(np.abs(f_cont - f_quant))), 'code-equivalent')
