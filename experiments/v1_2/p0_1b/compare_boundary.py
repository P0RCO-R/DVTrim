#!/usr/bin/env python3
"""P0-1b: compare cm_offline boundary outputs against P0-1a references."""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'scripts'))
from tiffio import read_rgb16

OUT = os.path.join(HERE, 'out')
_cache = {}


def load(name):
    """name: case or case_NNN (no extension) in out/."""
    if name not in _cache:
        p = os.path.join(OUT, name + '.tif')
        if not os.path.exists(p):
            return None
        _cache[name] = read_rgb16(p).astype(np.int32)
    return _cache[name]


def diff(a, b):
    A, B = load(a), load(b)
    if A is None or B is None:
        return {'a': a, 'b': b, 'available': False,
                'missing': [x for x, v in ((a, A), (b, B)) if v is None]}
    d = np.abs(A - B)
    return {
        'a': a, 'b': b, 'available': True,
        'bit_identical': bool((d == 0).all()),
        'max_diff': int(d.max()),
        'mean_diff': round(float(d.mean()), 6),
        'nonzero_pixels': int((d.max(axis=2) > 0).sum()),
        'shape_a': list(A.shape), 'shape_b': list(B.shape),
    }


SINGLE_CMP = {
    'lima': ['alpha', 'bravo', 'foxtrot'],
    'mike': ['alpha', 'bravo'],
    'november': ['alpha', 'bravo', 'foxtrot'],
    'oscar': ['alpha', 'bravo', 'echo'],
    'papa': ['alpha', 'bravo'],
    'quebec': ['alpha', 'bravo'],
    'romeo': ['alpha', 'bravo'],
    'sierra': ['alpha', 'bravo'],
}

SEQ_CMP = {
    'seqA': {0: ['bravo', 'alpha'], 1: ['alpha', 'bravo', 'foxtrot'], 2: ['alpha', 'bravo']},
    'seqB': {0: ['bravo', 'alpha'], 1: ['alpha', 'bravo'], 2: ['alpha', 'bravo']},
    'seqC': {0: ['bravo', 'alpha'], 1: ['alpha', 'bravo'], 2: ['alpha', 'bravo']},
    'seqD': {0: ['bravo', 'alpha'], 1: ['bravo', 'alpha'], 2: ['bravo', 'alpha']},
    'seqE': {0: ['alpha', 'bravo'], 1: ['alpha', 'bravo'], 2: ['alpha', 'bravo']},
}

# Extra cross-frame / cross-case checks that sharpen the conclusions.
EXTRA = [
    ('seqA_001', 'seqC_001'),  # frame1 with L8 under global-L2-present vs L2-absent
    ('seqB_001', 'seqC_001'),
    ('seqB_002', 'seqC_002'),
    ('seqE_001', 'seqC_001'),
    ('seqA_001', 'seqD_001'),  # L8 frame when some other frame has L2 vs L8-only film
    ('seqB_001', 'seqD_001'),
    ('seqB_002', 'seqD_002'),
    ('seqE_001', 'seqD_001'),
    ('seqA_002', 'seqC_002'),
    ('seqE_002', 'seqC_002'),
    ('seqA_000', 'seqC_000'),
    ('seqB_000', 'seqC_000'),
    ('seqE_000', 'alpha'),
    ('seqE_000', 'mike'),
]


def main():
    raw = json.load(open(os.path.join(HERE, 'results_boundary_raw.json')))
    runs = {r['case']: r for r in raw}

    single_cmp = {}
    for case, refs in SINGLE_CMP.items():
        if case not in runs:
            continue
        single_cmp[case] = [diff(case, ref) for ref in refs]
    if 'tango' in runs:
        single_cmp['tango'] = [diff('tango', 'alpha')]

    seq_cmp = {}
    for case, frames in SEQ_CMP.items():
        if case not in runs:
            continue
        seq_cmp[case] = {}
        for i, refs in frames.items():
            out_name = '%s_%03d' % (case, i)
            seq_cmp[case][str(i)] = [diff(out_name, ref) for ref in refs]

    extra = []
    for a, b in EXTRA:
        extra.append(diff(a, b))

    # Output dimension / frame-count check
    dims = {}
    for case, r in runs.items():
        for f in r['output_files']:
            nm = os.path.basename(f['path'])[:-4]
            arr = load(nm)
            dims[nm] = None if arr is None else list(arr.shape)

    result = {
        'phase': 'P0-1b',
        'tool': 'cm_offline 6.0.0-alpha1 (3f9c4cea89ff043b8f4385ea7031c6bf645bc8da)',
        'target': 1,
        'flags': runs['lima']['flags'],
        'source_format': runs['lima']['src_format'],
        'output_format': runs['lima']['out_format'],
        'runs': raw,
        'single_frame_comparisons': single_cmp,
        'sequence_frame_comparisons': seq_cmp,
        'extra_cross_checks': extra,
        'output_shapes': dims,
    }
    with open(os.path.join(HERE, 'results_boundary.json'), 'w') as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    # ---- compact text summary ----
    print('== single-frame comparisons ==')
    for case in ['lima', 'mike', 'november', 'oscar', 'papa', 'quebec', 'romeo', 'sierra', 'tango']:
        r = runs.get(case)
        if r is None:
            continue
        print('%s: rc=%s files=%d' % (case, r['exit_code'], len(r['output_files'])))
        for c in single_cmp.get(case, []):
            if not c['available']:
                print('   vs %-8s MISSING %s' % (c['b'], c['missing']))
            else:
                print('   vs %-8s bit_identical=%s max=%d mean=%.4f nonzero_px=%d' % (
                    c['b'], c['bit_identical'], c['max_diff'], c['mean_diff'], c['nonzero_pixels']))
    print('== sequence frame comparisons ==')
    for case in ['seqA', 'seqB', 'seqC', 'seqD', 'seqE']:
        r = runs.get(case)
        if r is None:
            continue
        print('%s: rc=%s files=%d' % (case, r['exit_code'], len(r['output_files'])))
        for i in range(3):
            for c in seq_cmp.get(case, {}).get(str(i), []):
                if not c['available']:
                    print('   f%d vs %-8s MISSING %s' % (i, c['b'], c['missing']))
                else:
                    print('   f%d vs %-8s bit_identical=%s max=%d mean=%.4f' % (
                        i, c['b'], c['bit_identical'], c['max_diff'], c['mean_diff']))
    print('== extra cross checks ==')
    for c in extra:
        if c['available']:
            print('   %s vs %s: bit_identical=%s max=%d' % (c['a'], c['b'], c['bit_identical'], c['max_diff']))
        else:
            print('   %s vs %s: MISSING %s' % (c['a'], c['b'], c['missing']))
    print('wrote results_boundary.json')


if __name__ == '__main__':
    main()
