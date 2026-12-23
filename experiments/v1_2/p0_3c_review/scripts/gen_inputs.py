#!/usr/bin/env python3
"""Generate new review inputs (ramp, colors, constants) and new L2 XMLs.

All outputs are under work/v1_2/p0_3c_review/inputs/.  No repo files touched.
"""
import struct, json, hashlib, shutil
from pathlib import Path
import numpy as np

ROOT = Path('/mnt/data/DV')
HERE = Path(__file__).resolve().parents[1]
INP = HERE / 'inputs'
INP.mkdir(parents=True, exist_ok=True)

def write_tiff16(path, a):
    a = np.asarray(a, dtype='<u2'); h, w, _ = a.shape; raw = a.tobytes(); ifd_off = 8 + len(raw)
    entries = []
    def e(tag, typ, cnt, val): entries.append(struct.pack('<HHII', tag, typ, cnt, val))
    e(256, 3, 1, w); e(257, 3, 1, h); e(258, 3, 3, 0); e(259, 3, 1, 1); e(262, 3, 1, 2)
    e(273, 4, 1, 8); e(277, 3, 1, 3); e(279, 4, 1, len(raw)); e(284, 3, 1, 1)
    bps_off = ifd_off + 2 + len(entries) * 12 + 4
    entries[2] = struct.pack('<HHII', 258, 3, 3, bps_off)
    ifd = struct.pack('<H', len(entries)) + b''.join(entries) + struct.pack('<I', 0)
    Path(path).write_bytes(b'II*\x00' + struct.pack('<I', ifd_off) + raw + ifd + struct.pack('<3H', 16, 16, 16))

def sha256(p):
    h = hashlib.sha256(); h.update(Path(p).read_bytes()); return h.hexdigest()

W, H = 1920, 1080
# ---- new ramp: row -> code mapping different from P0-3c's 60*r ----
anchors = {45: 2700, 506: 30360, 543: 32580, 584: 35040, 663: 39780, 685: 41100, 802: 48120}
codes = np.array([(r * 173 + 7919) & 0xFFFF for r in range(H)], dtype=np.int64)
for r, c in anchors.items():
    codes[r] = c
# neighbour rows around anchors: code +-1 (boundary coverage)
for r in list(anchors):
    for dr in (-1, 1):
        rr = r + dr
        if 0 <= rr < H and rr not in anchors:
            codes[rr] = anchors[r] + dr
# extreme / power-of-two boundary rows (kept away from anchors)
edge = {0: 0, 1: 1, 2: 65535, 3: 65534, 4: 4095, 5: 4096, 6: 8191, 7: 8192,
        1074: 16383, 1075: 16384, 1076: 32767, 1077: 32768, 1078: 65533, 1079: 65532}
for r, c in edge.items():
    if r not in anchors:
        codes[r] = c
ramp = np.zeros((H, W, 3), dtype='<u2')
for r in range(H):
    ramp[r, :, :] = codes[r]
write_tiff16(INP / 'rampnew.tif', ramp)
json.dump({'description': 'new 1080-row ramp; base code(r)=(r*173+7919)&0xffff; anchors and boundary overrides',
           'anchors': {str(k): int(v) for k, v in anchors.items()},
           'edge_rows': {str(k): int(v) for k, v in edge.items()},
           'codes': [int(x) for x in codes]}, open(INP / 'rampnew_map.json', 'w'), indent=1)

# ---- 16 new colours (rows 0..15; rest neutral 30000) ----
colors = [(65535, 0, 0), (0, 65535, 0), (0, 0, 65535), (65535, 65535, 0),
          (0, 65535, 65535), (65535, 0, 65535), (65535, 65535, 65535), (0, 0, 0),
          (65535, 32768, 0), (12345, 54321, 6789), (1000, 60000, 30000),
          (60000, 1000, 60000), (30000, 30000, 60000), (60000, 30000, 30000),
          (20000, 45000, 10000), (65535, 100, 100)]
col = np.full((H, W, 3), 30000, dtype='<u2')
for i, c in enumerate(colors):
    col[i, :, :] = c
write_tiff16(INP / 'colorsnew.tif', col)
json.dump({'description': '16 new colour rows at rows 0..15, rest 30000', 'colors': colors},
          open(INP / 'colorsnew_map.json', 'w'), indent=1)

# ---- constant images for GDB (pure-letter names) ----
# pure-letter names: cm_offline parses any trailing digit string in the
# input/output path as a frame-number template.
consts = {
    'caa': (2700, 2700, 2700), 'cbb': (30360, 30360, 30360),
    'ccc': (32580, 32580, 32580), 'cdd': (35040, 35040, 35040),
    'cee': (39780, 39780, 39780), 'cff': (41100, 41100, 41100),
    'cgg': (48120, 48120, 48120),
    'chh': (1000, 1000, 1000), 'cii': (12345, 12345, 12345),
    'cjj': (60000, 60000, 60000),
    'ckk': (40000, 10000, 10000), 'cll': (65535, 32768, 0),
    'cmm': (1000, 60000, 30000),
    'cnn': (65535, 65535, 0), 'coo': (0, 65535, 65535),
}
for name, c in consts.items():
    a = np.empty((H, W, 3), dtype='<u2'); a[:, :, :] = c
    write_tiff16(INP / (name + '.tif'), a)

# ---- new L2 XMLs: copy neutral and replace the target-1 Trim ----
neutral = (ROOT / 'work/cmtest/neutral_cm29_v205.xml').read_text()
def make_xml(name, trim):
    s = neutral.replace('<Trim>0,0,0,0,0,0,0,0,0</Trim>',
                        '<Trim>' + ','.join(str(x) for x in trim) + '</Trim>', 1)
    assert s != neutral
    (INP / (name + '.xml')).write_text(s)
make_xml('newliftgamma025', [0, 0, 0, 0.25, 0, 0.25, 0, 0, 0])
make_xml('newgain025', [0, 0, 0, 0, 0.25, 0, 0, 0, 0])
make_xml('newgamma025', [0, 0, 0, 0, 0, 0.25, 0, 0, 0])

man = {'inputs': {}}
for p in sorted(INP.glob('*')):
    if p.is_file() and p.name not in ('manifest.json',):
        man['inputs'][p.name] = {'sha256': sha256(p), 'size': p.stat().st_size}
json.dump(man, open(INP / 'manifest.json', 'w'), indent=1)
print('generated', len(man['inputs']), 'input files')
for k in ('rampnew.tif', 'colorsnew.tif', 'newliftgamma025.xml', 'newgain025.xml', 'newgamma025.xml'):
    print(k, man['inputs'][k]['sha256'][:16], man['inputs'][k]['size'])
