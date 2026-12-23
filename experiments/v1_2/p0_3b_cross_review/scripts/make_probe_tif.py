#!/usr/bin/env python3
"""Build a 64x64 RGB16 TIFF probe (one column per case, all rows equal) for the
LUT1->LUT2 inverse-fallback boundary study.

We target neutral (R=G=B) codes because for neutral input L=M=S exactly in the
float32 kernel, so the three channels share the same u. To also probe the
per-channel branch we add a handful of (R,G,B) mixes whose one channel is at the
boundary.
"""
import os, struct, hashlib, json
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

def write_tif(path, img):
    h, w, c = img.shape
    assert c == 3 and img.dtype == np.uint16
    data = img.astype('<u2').tobytes(); off = 8
    ifd_off = off + len(data); n = 12
    ifd_end = ifd_off + 2 + n * 12 + 4
    bps_off = ifd_end; sf_off = ifd_end + 6
    tags = [(256,3,1,w),(257,3,1,h),(258,3,3,bps_off),(259,3,1,1),(262,3,1,2),
            (266,3,1,1),(273,4,1,off),(274,3,1,1),(277,3,1,3),(279,4,1,len(data)),
            (284,3,1,1),(339,3,3,sf_off)]
    out = bytearray(b'II*\x00' + struct.pack('<I', ifd_off)) + data
    out += struct.pack('<H', n)
    for tag, typ, cnt, val in tags:
        out += struct.pack('<HHII', tag, typ, cnt, val)
    out += struct.pack('<I', 0) + struct.pack('<3H', 16, 16, 16) + struct.pack('<3H', 1, 1, 1)
    open(path, 'wb').write(out)

# Boundary codes near 1e-4 (low) and 0.9999 (high), plus their +-1/+2 neighbours:
# From find_probe_codes.py (with model fast_ln pipeline):
#   low side nearest: 53702 (frac 6.1e-5), 15290 (9.16e-5), 59321/37139 (1.22e-4), 57626 (1.83e-4)
#   high side nearest: 19214 (0.999908), 1098 (0.999923), 20091 (0.999847), 57541 (0.999756)
# Around each, take code-1, code, code+1 (both directions of the discrete step).
CODES = []
for c0 in [53702, 15290, 59321, 37139, 57626, 19214, 1098, 20091, 57541, 19276, 0]:
    for d in (-1, 0, 1):
        v = c0 + d
        if 0 <= v <= 65535:
            CODES.append((v, 'neutral'))
# Deduplicate
seen=set(); codes=[]
for v,k in CODES:
    if v not in seen:
        seen.add(v); codes.append((v,k))
# Mixes: take a boundary-neutral code and perturb another channel so that the
# boundary channel is a G/B mix and still hits the same boundary.
# We simply assemble (R,G,B) with one component = boundary code and the others fixed
# at 30000 to exercise per-channel lanes; u per channel then differs.
mix_specs = [
    (19214, 30000, 30000), (1098, 30000, 30000), (53702, 30000, 30000),
    (30000, 19214, 30000), (30000, 1098, 30000), (30000, 53702, 30000),
    (30000, 30000, 19214), (30000, 30000, 1098), (30000, 30000, 53702),
    (15290, 15290, 30000), (15290, 30000, 15290), (30000, 15290, 15290),
    (19214, 19214, 30000), (19214, 30000, 19214), (30000, 19214, 19214),
]
cases = [{'kind': 'neutral_boundary', 'code': v, 'rgb16': [v, v, v]} for v, _ in codes]
for t in mix_specs:
    cases.append({'kind': 'mix_boundary', 'rgb16': list(t)})
# Pad to 64 with a couple of non-boundary neutral controls
for v in [30000, 6000, 300, 15291, 19215, 53703, 1097, 19213]:
    if len(cases) >= 64: break
    cases.append({'kind': 'control', 'rgb16': [v, v, v]})
while len(cases) < 64:
    cases.append({'kind': 'control', 'rgb16': [4096, 4096, 4096]})
cases = cases[:64]

img = np.zeros((64, 64, 3), dtype=np.uint16)
for x, c in enumerate(cases):
    img[:, x, :] = c['rgb16']
path = os.path.join(ROOT, 'data', 'fallback_probe.tif')
write_tif(path, img)
sha = hashlib.sha256(open(path, 'rb').read()).hexdigest()
json.dump({'tiff': path, 'sha256': sha, 'shape': [64, 64, 3], 'cases': cases},
          open(os.path.join(ROOT, 'data', 'fallback_probe.json'), 'w'), indent=1)
print('wrote', path, 'sha256', sha, 'n_cases', len(cases))
