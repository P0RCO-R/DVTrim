#!/usr/bin/env python3
"""Capture CM29Params (32 float32) from a cm_offline run via GDB.

The GDB method (watchpoint on the 100-nit gamut LUT, break at the JIT'd CM
entry, scan memory for PQ(0.005)+PQ(100)) is the same method used by P0-2;
the run, XML and output are new for this review.

Target-1 CM29Params is selected among the hits by matching
  idx3/idx4 == PQ(0.005)/PQ(100)  and  idx5/idx7 == expected L1 min/max.
The second hit observed by P0-2 (a different CM40-related struct) is discarded.
"""
import json
import math
import os
import re
import struct
import subprocess

ROOT = '/mnt/data/DV'
REV = 'work/v1_2/p0_2_review'
BIN = os.path.join(ROOT, 'extracted/cm_offline')
TEMPLATE = os.path.join(ROOT, REV, 'scripts', 'gdb_dump.gdb')
INPUT = 'work/reverse_meta/meta/assets/small.tif'

m1 = 2610 / 16384
m2 = 2523 / 32
c1 = 3424 / 4096
c2 = 2413 / 4096 * 32
c3 = 2392 / 4096 * 32


def pq(nits):
    Y = nits / 10000.0
    return ((c1 + c2 * Y ** m1) / (1 + c3 * Y ** m1)) ** m2


TPQ0 = pq(0.005)
TPQ1 = pq(100.0)


def capture(xml, out, flags='', l1min=None, l1max=None, timeout=300):
    tpl = open(TEMPLATE).read()
    s = tpl.replace('__XML__', xml).replace('__INPUT__', INPUT)
    s = s.replace('__OUT__', out).replace('__FLAGS__', flags)
    tmp = os.path.join(ROOT, REV, 'logs', 'gdb', out.rsplit('/', 1)[-1] + '.gdb')
    os.makedirs(os.path.dirname(tmp), exist_ok=True)
    open(tmp, 'w').write(s)
    log = tmp[:-4] + '.log'
    with open(log, 'w') as f:
        r = subprocess.run(['gdb', '-batch', '-x', tmp, BIN], cwd=ROOT,
                           stdout=f, stderr=subprocess.STDOUT, timeout=timeout)
    txt = open(log, errors='replace').read()
    hits = [json.loads(m) for m in re.findall(r'^PARAMS (\[.*\])$', txt, re.M)]
    picked = None
    why = ''
    for v in hits:
        if len(v) < 32:
            continue
        if abs(v[3] - TPQ0) > 2e-6 or abs(v[4] - TPQ1) > 2e-6:
            continue
        if l1min is not None and abs(v[5] - l1min) > 5e-5:
            continue
        if l1max is not None and abs(v[7] - l1max) > 5e-5:
            continue
        picked = v
        break
    if picked is None:
        why = 'no target-1 hit matched (hits=%d)' % len(hits)
        # fall back: first hit whose target endpoints match
        for v in hits:
            if len(v) >= 32 and abs(v[3] - TPQ0) <= 2e-6 and abs(v[4] - TPQ1) <= 2e-6:
                picked = v
                why += '; fallback to first target-endpoint hit'
                break
    return picked, hits, log, r.returncode, why


if __name__ == '__main__':
    import sys
    xml, out = sys.argv[1], sys.argv[2]
    flags = sys.argv[3] if len(sys.argv) > 3 else ''
    v, hits, log, rc, why = capture(xml, out, flags)
    print('rc', rc, 'hits', len(hits), 'picked', bool(v), why)
    if v:
        print([round(x, 8) for x in v[:11]])
