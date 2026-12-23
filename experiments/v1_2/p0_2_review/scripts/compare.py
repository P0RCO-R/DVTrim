#!/usr/bin/env python3
"""Compare cm_offline RGB16 outputs for the review cases."""
import hashlib
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cases
from tiffio import read_rgb16

ROOT = '/mnt/data/DV'
REV = 'work/v1_2/p0_2_review'

PAIRS = [
    ('orig', 'full'),
    ('orig', 'lsix'),
    ('orig', 'tsix'),
    ('orig', 'old'),
    ('orig', 'md'),
    ('md', 'full'),
    ('full', 'old'),
    ('full', 'lsix'),
    ('full', 'tsix'),
]


def sha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


def main():
    res = {}
    for case in cases.CASES:
        d = os.path.join(ROOT, REV, 'out', case)
        arrs = {}
        shas = {}
        for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if not fn.endswith('.tif'):
                continue
            t = fn[:-4]
            arrs[t] = read_rgb16(os.path.join(d, fn)).astype(np.int32)
            shas[t] = sha(os.path.join(d, fn))
        c = dict(shas=shas, pairs={})
        for a, b in PAIRS:
            if a not in arrs or b not in arrs:
                continue
            diff = np.abs(arrs[a] - arrs[b])
            c['pairs']['%s_vs_%s' % (a, b)] = dict(
                max=int(diff.max()), mean=float(diff.mean()),
                ndiff=int((diff != 0).sum()), total=int(diff.size),
                pct=float((diff != 0).mean() * 100),
                identical=bool((diff == 0).all()),
            )
        res[case] = c
    json.dump(res, open(os.path.join(ROOT, REV, 'results_compare.json'), 'w'), indent=1)
    for case in cases.CASES:
        print('==', case)
        for k, v in res[case]['pairs'].items():
            print('  %-26s max=%-4d mean=%.5f ndiff=%-6d pct=%.3f%% %s' % (
                k, v['max'], v['mean'], v['ndiff'], v['pct'],
                'IDENTICAL' if v['identical'] else ''))


if __name__ == '__main__':
    main()
