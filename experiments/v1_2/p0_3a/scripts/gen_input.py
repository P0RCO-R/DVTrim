#!/usr/bin/env python3
"""Generate the 64x64 RGB16 test image for P0-3a kernel-A (pre-tone IPT) audit.

Every row is identical; column x holds case x.  This lets us read all 64
cases from row 0 of kernel A's output buffer at B entry (rsi=0).
"""
import hashlib, json, struct
import numpy as np

CASES = []
def add(kind, rgb):
    CASES.append({"kind": kind, "rgb16": list(map(int, rgb))})

# neutral ramp
for c in [0, 100, 1000, 6000, 10000, 20000, 30000, 40000, 50000, 60000, 65535]:
    add("neutral_ramp", (c, c, c))
# near black (neutral)
for c in [1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024]:
    add("near_black", (c, c, c))
# colour / high-saturation patches
for rgb in [(30000,10000,5000), (20000,15000,25000), (40000,10000,10000),
            (10000,40000,10000), (10000,10000,40000), (40000,40000,10000),
            (10000,40000,40000), (40000,10000,40000), (20000,30000,40000),
            (40000,30000,20000), (30000,20000,40000), (50000,50000,50000),
            (40000,35000,30000), (30000,35000,40000), (45000,25000,15000),
            (25000,45000,15000)]:
    add("color", rgb)
# extremes
for rgb in [(65535,0,0), (0,65535,0), (0,0,65535), (65535,65535,0),
            (0,65535,65535), (65535,0,65535), (65535,65535,65535),
            (12345,54321,22222)]:
    add("extreme", rgb)
# deterministic random colours
rng = np.random.default_rng(1234)
for _ in range(18):
    add("random", tuple(int(v) for v in rng.integers(0, 65536, size=3)))

assert len(CASES) == 64, len(CASES)

def write_tif(path, img):
    h, w, c = img.shape
    assert c == 3 and img.dtype == np.uint16
    data = img.astype('<u2').tobytes()
    off = 8
    ifd_off = off + len(data)
    n = 12
    ifd_end = ifd_off + 2 + n * 12 + 4
    bps_off = ifd_end
    sf_off = ifd_end + 6
    tags = [(256,3,1,w),(257,3,1,h),(258,3,3,bps_off),(259,3,1,1),(262,3,1,2),
            (266,3,1,1),(273,4,1,off),(274,3,1,1),(277,3,1,3),(279,4,1,len(data)),
            (284,3,1,1),(339,3,3,sf_off)]
    out = bytearray(b'II*\x00' + struct.pack('<I', ifd_off))
    out += data
    out += struct.pack('<H', n)
    for tag, typ, cnt, val in tags:
        out += struct.pack('<HHII', tag, typ, cnt, val)
    out += struct.pack('<I', 0)
    out += struct.pack('<3H', 16, 16, 16)
    out += struct.pack('<3H', 1, 1, 1)
    open(path, 'wb').write(out)

img = np.zeros((64, 64, 3), dtype=np.uint16)
for x, c in enumerate(CASES):
    img[:, x, :] = c["rgb16"]
write_tif('inputs/cases.tif', img)
h = hashlib.sha256(open('inputs/cases.tif','rb').read()).hexdigest()
json.dump({"tiff": "inputs/cases.tif", "sha256": h,
           "shape": [64,64,3], "cases": CASES}, open('inputs/cases.json','w'), indent=1)
print("wrote inputs/cases.tif sha256", h, "cases", len(CASES))
