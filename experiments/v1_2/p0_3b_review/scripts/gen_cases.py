#!/usr/bin/env python3
"""Independent new RGB16 test set for P0-3b review: 32 regular + 32 boundary cases.

Boundary selection uses input_exact_v2 only to *locate* candidate codes; the
JIT capture (GDB) is the ground truth.  All cases are new relative to the
P0-3b new64 except a few deliberate anchors (black, x=38, 2531, 1098).
"""
import json, struct, hashlib, sys
import numpy as np
sys.path.insert(0, '/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as E

def info(rgb):
    d = {}
    E.rgb16_to_ipt(rgb, debug=d)
    return d

def fbpat(rgb):
    d = info(rgb)
    return ''.join(ch for ch in 'LMS' if d[ch]['fallback_frac'])

CASES = []
def add(kind, rgb, note=''):
    CASES.append({'kind': kind, 'rgb16': [int(v) for v in rgb], 'note': note})

# ---------------- regular 32 ----------------
for c in [1000, 5000, 10000, 20000, 30000, 40000, 50000, 60000, 65535]:
    add('regular_neutral', (c, c, c), 'neutral ramp')
for c in [1, 4, 16, 64]:
    add('regular_nearblack', (c, c, c), 'near black neutral')
for rgb in [(65535,0,0),(0,65535,0),(0,0,65535),(65535,65535,0),(0,65535,65535),(65535,0,65535)]:
    add('regular_primary', rgb, 'primaries/secondaries')
for rgb in [(60000,3000,1000),(1000,60000,3000),(3000,1000,60000),
            (50000,50000,1000),(50000,1000,50000),(1000,50000,50000)]:
    add('regular_highsat', rgb, 'high saturation')
for rgb in [(45000,12000,30000),(32768,32768,32768),(12345,23456,34567),(4000,8000,12000)]:
    add('regular_structured', rgb, 'structured')
rng = np.random.default_rng(20261225)
while len([c for c in CASES if c['kind'] == 'regular_random']) < 3:
    rgb = tuple(int(v) for v in rng.integers(0, 65536, size=3))
    add('regular_random', rgb, 'random uniform (seed 20261225)')

# ---------------- boundary 32 ----------------
# 1) c=0 (all channels) and pure blue (L very small, c>0)
add('boundary_black', (0,0,0), 'c=0 all channels')
for b in [500, 30000]:
    add('boundary_pureblue_Lsmall', (0,0,b), 'pure blue: L very small, c>0 (single-channel c=0 unreachable)')
# 2) neutral high-side fallback / threshold-out
for c in [1098, 63347]:
    add('boundary_neutral_hi_in', (c,c,c), 'frac >= 0.9999 -> fallback (c>0)')
add('boundary_neutral_hi_out', (42785,42785,42785), 'frac = 0.9998779 < 0.9999 -> no fallback')
add('boundary_neutral_nearint_out', (2531,2531,2531), 'frac = 0.999397 -> no fallback')
# 3) R-vary (G=B=30000): M channel threshold cases
for k, kind, note in [
    (7887, 'boundary_Rvar_M_hi_in',  'M frac=0.99993896 -> fallback'),
    (7886, 'boundary_Rvar_M_hi_out', 'M frac=0.99984741 -> no fallback'),
    (7889, 'boundary_Rvar_M_lo_in',  'M frac=3.05e-5 -> fallback'),
    (7890, 'boundary_Rvar_M_lo_in',  'M frac=9.16e-5 -> fallback'),
    (7891, 'boundary_Rvar_M_lo_out', 'M frac=1.22e-4 -> no fallback'),
    (59135,'boundary_Rvar_L_exactint', 'L u=799.0 exactly (c>0) -> fallback'),
    (60301,'boundary_Rvar_M_exactint', 'M u=733.0 exactly (c>0) -> fallback'),
]:
    add(kind, (k,30000,30000), note)
# 4) G-vary (R=B=30000): L channel threshold cases
for k, kind, note in [
    (4593, 'boundary_Gvar_L_exactint', 'L u=452.0 exactly (c>0) -> fallback'),
    (4594, 'boundary_Gvar_L_lo_in',    'L frac=6.10e-5 -> fallback'),
    (4595, 'boundary_Gvar_L_lo_out',   'L frac=1.83e-4 -> no fallback'),
    (4592, 'boundary_Gvar_L_hi_out',   'L frac=0.99984741 -> no fallback'),
]:
    add(kind, (30000,k,30000), note)
# 5) B-vary (R=G=30000): M/S channel threshold cases
for k, kind, note in [
    (13420, 'boundary_Bvar_M_hi_in',  'M frac=0.99990845 -> fallback'),
    (13419, 'boundary_Bvar_M_hi_out', 'M frac=0.99981689 -> no fallback'),
    (13422, 'boundary_Bvar_M_lo_in',  'M frac=3.05e-5 -> fallback'),
    (13423, 'boundary_Bvar_M_lo_out', 'M frac=1.53e-4 -> no fallback'),
    (19724, 'boundary_Bvar_S_lo_in',  'S frac=9.16e-5 -> fallback'),
]:
    add(kind, (30000,30000,k), note)

# 6) single-channel fallback patterns: L-only / M-only / S-only (random search)
rng2 = np.random.default_rng(20261226)
want = {'L': 3, 'M': 3, 'S': 3}
got = {k: [] for k in want}
tries = 0
while any(len(got[k]) < want[k] for k in want) and tries < 600000:
    rgb = tuple(int(v) for v in rng2.integers(0, 65536, size=3)); tries += 1
    p = fbpat(rgb)
    if p in got and len(got[p]) < want[p]:
        got[p].append(rgb)
print('single-channel search tries', tries, {k: len(v) for k, v in got.items()})
for p in 'LMS':
    for rgb in got[p]:
        add('boundary_single_%s' % p, rgb, 'only %s falls back (c>0, random)' % p)

assert len(CASES) == 64, len(CASES)

# ---------------- write 64x64 RGB16 TIFF (column x = case x, row 0) ----------------
img = np.zeros((64, 64, 3), dtype=np.uint16)
for x, c in enumerate(CASES):
    img[:, x, :] = c['rgb16']

def write_tif(path, img):
    h, w, c = img.shape
    data = img.astype('<u2').tobytes(); off = 8; ifd_off = off + len(data); n = 12
    ifd_end = ifd_off + 2 + n*12 + 4; bps_off = ifd_end; sf_off = ifd_end + 6
    tags = [(256,3,1,w),(257,3,1,h),(258,3,3,bps_off),(259,3,1,1),(262,3,1,2),(266,3,1,1),
            (273,4,1,off),(274,3,1,1),(277,3,1,3),(279,4,1,len(data)),(284,3,1,1),(339,3,3,sf_off)]
    out = bytearray(b'II*\x00' + struct.pack('<I', ifd_off)); out += data
    out += struct.pack('<H', n)
    for tag, typ, cnt, val in tags:
        out += struct.pack('<HHII', tag, typ, cnt, val)
    out += struct.pack('<I', 0); out += struct.pack('<3H', 16, 16, 16); out += struct.pack('<3H', 1, 1, 1)
    open(path, 'wb').write(out)

write_tif('inputs/review_cases.tif', img)
sha = hashlib.sha256(open('inputs/review_cases.tif', 'rb').read()).hexdigest()

meta = []
for x, c in enumerate(CASES):
    d = info(c['rgb16'])
    ch = {}
    for k in 'LMS':
        ch[k] = {'x': d[k]['x'], 'u': d[k]['u'], 'frac': d[k]['frac'],
                 'fallback_frac': d[k]['fallback_frac'], 'z0': d[k]['z0'],
                 'idx': d[k]['idx'], 'z': d[k]['z']}
    meta.append({'x': x, 'kind': c['kind'], 'rgb16': c['rgb16'], 'note': c['note'],
                 'channels': ch,
                 'fallback_pattern': ''.join(k for k in 'LMS' if d[k]['fallback_frac'])})
json.dump({'tiff': 'inputs/review_cases.tif', 'sha256': sha, 'n': len(CASES), 'cases': meta},
          open('inputs/review_cases.json', 'w'), indent=1)
from collections import Counter
print('wrote inputs/review_cases.tif sha256', sha, 'n', len(CASES))
print('kinds', dict(Counter(m['kind'] for m in meta)))
print('fallback patterns', dict(Counter(m['fallback_pattern'] for m in meta)))
