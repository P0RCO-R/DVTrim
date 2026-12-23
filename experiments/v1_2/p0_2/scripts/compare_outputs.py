#!/usr/bin/env python3
"""Compare cm_offline RGB16 outputs for P0-2."""
import hashlib
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tiffio import read_rgb16

ROOT = '/mnt/data/DV'
WORK = 'work/v1_2/p0_2_mapping'
CASES = ['neutral', 'lift', 'full', 'asym', 'other', 'wide']
TAGS = ['orig', 'reffull', 'refsix', 'reftwo', 'refold', 'refmd']
PAIRS = [
    ('orig', 'reffull'),
    ('orig', 'refsix'),
    ('orig', 'reftwo'),
    ('orig', 'refold'),
    ('orig', 'refmd'),
    ('reffull', 'refsix'),
    ('reffull', 'reftwo'),
    ('reffull', 'refold'),
    ('reffull', 'refmd'),
]


def sha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


def main():
    res = {}
    for case in CASES:
        arrs = {}
        shas = {}
        for t in TAGS:
            p = os.path.join(ROOT, WORK, 'out', case, t + '.tif')
            if not os.path.exists(p):
                continue
            arrs[t] = read_rgb16(p).astype(np.int32)
            shas[t] = sha(p)
        c = dict(shas=shas, pairs={})
        for a, b in PAIRS:
            if a not in arrs or b not in arrs:
                continue
            d = np.abs(arrs[a] - arrs[b])
            c['pairs']['%s_vs_%s' % (a, b)] = dict(
                max=int(d.max()), mean=float(d.mean()),
                ndiff=int((d != 0).sum()), total=int(d.size),
                pct=float((d != 0).mean() * 100),
                identical=bool((d == 0).all()),
            )
        res[case] = c
    json.dump(res, open(os.path.join(ROOT, WORK, 'results_compare.json'), 'w'), indent=1)
    for case in CASES:
        print('==', case)
        for k, v in res[case]['pairs'].items():
            print('  %-22s max=%-3d mean=%.6f ndiff=%-6d pct=%.4f%% %s' % (
                k, v['max'], v['mean'], v['ndiff'], v['pct'],
                'IDENTICAL' if v['identical'] else ''))


if __name__ == '__main__':
    main()
