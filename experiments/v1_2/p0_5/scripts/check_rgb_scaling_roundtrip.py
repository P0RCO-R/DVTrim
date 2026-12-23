#!/usr/bin/env python3
"""P0-5 probe: candidate RGB16 -> [0,1] float formulas and the *1023 path.

All arithmetic is numpy binary32; this is not a production oracle (no FMA).
Shows which choices are observably different on a defined probe set.
"""
import numpy as np

rng = np.random.default_rng(20261223)
rgb = rng.integers(0, 65536, size=1000000, dtype=np.uint16).astype(np.float32)


def q10(x):
    x = np.maximum(np.minimum(x, np.float32(1023.0)), np.float32(0.0))
    return np.trunc(x.astype(np.float32) + np.float32(0.5)).astype(np.int32)


# 1.1.0 step 12 when entering with a float Rv in [0,1]:
#   Rv = fma(Rv, out_scale=1023, out_off=0)  -> now 0..1023
#   y = Rv * M + out offsets; clamp; +0.5 trunc.
# For candidate low-precision step 12 we only compare the pre-matrix feature
# "Rv*1023" for the two most plausible RGB16 normalizations.
a = (rgb * np.float32(1023.0 / 65535.0))                     # single mul by 1023/65535
b = (rgb * np.float32(1.0 / 65535.0)) * np.float32(1023.0)   # norm to 0..1 then *1023
c = (rgb / np.float32(65535.0)) * np.float32(1023.0)
d = (rgb.astype(np.float64) / 65535.0 * 1023.0).astype(np.float32)
for name, v in [('mul(1023/65535)', a), ('mul(1/65535) then mul 1023', b),
                ('div 65535 then mul 1023', c), ('float64 then cast', d)]:
    print('%-28s unique=%d min=%g max=%g' % (name, len(np.unique(v)), float(v.min()), float(v.max())))
print('max|a-b| =', float(np.max(np.abs(a - b))), ' count(a!=b)=', int(np.count_nonzero(a != b)))
print('max|a-c| =', float(np.max(np.abs(a - c))), ' count(a!=c)=', int(np.count_nonzero(a != c)))
print('max|a-d| =', float(np.max(np.abs(a - d))), ' count(a!=d)=', int(np.count_nonzero(a != d)))
# Show an example where a 10-bit quantized Y differs after adding a fixed
# constant with 0.5 rounding boundary: use y = Rv + 64 for a few values.
