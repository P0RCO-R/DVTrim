#!/usr/bin/env python3
"""P0-1b: consolidate main + supplementary runs and comparisons into results_boundary.json."""
import hashlib
import json
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'scripts'))
from tiffio import read_rgb16

OUT = os.path.join(HERE, 'out')
_cache = {}


def load(name):
    if name not in _cache:
        p = os.path.join(OUT, name + '.tif')
        if not os.path.exists(p):
            return None
        _cache[name] = read_rgb16(p).astype(np.int32)
    return _cache[name]


def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def diff(a, b):
    A, B = load(a), load(b)
    if A is None or B is None:
        return {'a': a, 'b': b, 'available': False,
                'missing': [x for x, v in ((a, A), (b, B)) if v is None]}
    d = np.abs(A - B)
    return {'a': a, 'b': b, 'available': True,
            'bit_identical': bool((d == 0).all()),
            'max_diff': int(d.max()),
            'mean_diff': round(float(d.mean()), 6),
            'nonzero_pixels': int((d.max(axis=2) > 0).sum())}


# (case, [refs])
SINGLE_CMP = [
    ('lima', ['alpha', 'bravo', 'foxtrot']),
    ('mike', ['alpha', 'bravo']),
    ('november', ['alpha', 'bravo', 'foxtrot']),
    ('oscar', ['alpha', 'bravo', 'echo']),
    ('papa', ['alpha', 'bravo']),
    ('quebec', ['alpha', 'bravo']),
    ('romeo', ['alpha', 'bravo']),
    ('sierra', ['alpha', 'bravo']),
]
SEQ_CMP = {
    'seqA': {0: ['bravo', 'alpha'], 1: ['alpha', 'bravo', 'foxtrot'], 2: ['alpha', 'bravo']},
    'seqB': {0: ['bravo', 'alpha'], 1: ['alpha', 'bravo'], 2: ['alpha', 'bravo']},
    'seqC': {0: ['bravo', 'alpha'], 1: ['alpha', 'bravo'], 2: ['alpha', 'bravo']},
    'seqD': {0: ['bravo', 'alpha'], 1: ['bravo', 'alpha'], 2: ['bravo', 'alpha']},
    'seqE': {0: ['alpha', 'bravo'], 1: ['alpha', 'bravo'], 2: ['alpha', 'bravo']},
}
SUPP_CMP = {
    'suppRef02': ['alpha', 'bravo'],
    'suppX': ['alpha', 'bravo', 'suppRef02'],
    'suppY': ['alpha', 'bravo'],
    'suppZ': ['alpha', 'bravo'],
    'suppT49': ['alpha', 'bravo'],
    'suppL2T49': ['alpha', 'bravo'],
    'suppFone': ['alpha', 'bravo'],
    'suppFtwo': ['alpha', 'bravo'],
    'suppG': ['alpha', 'bravo'],
    'suppH': ['alpha', 'bravo'],
    'suppI': ['alpha', 'bravo', 'suppRef02'],
    'papa_noval': ['alpha', 'bravo', 'papa'],
}
EXTRA = [
    ('seqA_001', 'seqC_001'), ('seqB_001', 'seqC_001'), ('seqB_002', 'seqC_002'),
    ('seqE_001', 'seqC_001'),
    ('seqA_001', 'seqD_001'), ('seqB_001', 'seqD_001'), ('seqB_002', 'seqD_002'),
    ('seqE_001', 'seqD_001'),
    ('seqA_002', 'seqC_002'), ('seqE_002', 'seqC_002'),
    ('seqA_000', 'seqC_000'), ('seqB_000', 'seqC_000'),
    ('seqE_000', 'alpha'), ('seqE_000', 'mike'),
    ('lima', 'mike'), ('november', 'suppT49'),
]
# cases whose cm_offline output was written under a digit-substituted name
ACTUAL_OUT = {
    'suppRef02': 'work/v1_2/p0_1_l2l8/out/suppRef00.tif',
    'suppT49': 'work/v1_2/p0_1_l2l8/out/suppT00.tif',
    'suppL2T49': 'work/v1_2/p0_1_l2l8/out/suppL2T00.tif',
}


def load_runs():
    runs = []
    for fn in ('results_boundary_raw.json', 'results_supp_raw.json',
               'results_supp2_raw.json', 'results_supp3_raw.json',
               'results_supp4_raw.json'):
        p = os.path.join(HERE, fn)
        if os.path.exists(p):
            runs.extend(json.load(open(p)))
    return runs


def main():
    runs = load_runs()
    by_case = {r['case']: r for r in runs}

    # normalise output info
    for r in runs:
        case = r['case']
        r.setdefault('kind', 'supp')
        if 'xml_sha256' not in r:
            r['xml_sha256'] = sha256(os.path.join('/mnt/data/DV', r['xml']))
        outs = []
        if 'output_files' in r:
            outs = r['output_files']
        else:
            ROOT = '/mnt/data/DV'
            op = os.path.join(ROOT, ACTUAL_OUT.get(case, r['output']))
            if os.path.exists(op):
                outs = [{'path': os.path.relpath(op, ROOT),
                         'size': os.path.getsize(op), 'sha256': sha256(op)}]
        r['output_files_normalised'] = outs

    # tango failure detail
    tango = by_case.get('tango')
    tango_detail = None
    if tango:
        log = os.path.join(HERE, 'logs', 'tango.log')
        errs = [l.rstrip() for l in open(log, errors='replace')
                if ('FAIL' in l or 'aborted' in l or 'unknown level' in l)]
        tango_detail = {'exit_code': tango['exit_code'],
                        'output_exists': bool(tango.get('output_files')),
                        'error_lines': errs,
                        'parse_error_first_line': next((l for l in errs if 'unknown level' in l), None)}

    result = {
        'phase': 'P0-1b',
        'tool': 'cm_offline 6.0.0-alpha1 (3f9c4cea89ff043b8f4385ea7031c6bf645bc8da)',
        'target': 1,
        'target_name': '100-nit, BT.709, BT.1886, Full (HOME)',
        'flags_F1': ['--targ', '1', '--disable-gpu', '--disable-validation'],
        'source_format': 'rgb bt2020 pq u16 full 64x64 24fps',
        'output_format': 'rgb bt709 gamma_bt1886 u16 full 64x64 24fps',
        'input_single': 'work/v1_2/p0_1_l2l8/input/small.tif',
        'input_sequence': 'work/v1_2/p0_1_l2l8/input/seq/frame_###.tif',
        'input_note': 'input/small.tif and input/seq/frame_000..002.tif are byte-identical '
                      '(sha256 5d252c9cd3894d937941626bca95db0c81a1267c53fb457d138991ef69ab8afd) '
                      'and identical to /mnt/data/DV/work/reverse_meta/meta/assets/seq/frame_000..002.tif; '
                      'the work-dir copies were used as the input path.',
        'tango_xml_note': 'cases.json maps tango -> xml/v205_l8_ref.xml (no xml/tango.xml exists).',
        'references': {n: {'path': 'out/%s.tif' % n,
                           'sha256': sha256(os.path.join(OUT, n + '.tif'))}
                       for n in ('alpha', 'bravo', 'foxtrot', 'echo')},
        'runs': runs,
        'comparisons': {
            'single_frame': {c: [diff(c, r) for r in refs] for c, refs in SINGLE_CMP},
            'sequence': {c: {str(i): [diff('%s_%03d' % (c, i), r) for r in refs]
                             for i, refs in fr.items()} for c, fr in SEQ_CMP.items()},
            'supplementary': {c: [diff(c, r) for r in refs] for c, refs in SUPP_CMP.items()},
            'extra_cross_checks': [diff(a, b) for a, b in EXTRA],
        },
        'tango_parse_failure': tango_detail,
        'output_anomaly': 'cm_offline substitutes numeric runs in the output path as frame-number '
                          'templates: out/suppRef02.tif -> out/suppRef00.tif, out/suppT49.tif -> '
                          'out/suppT00.tif, out/suppL2T49.tif -> out/suppL2T00.tif (frame 0). '
                          'The canonical copies out/suppRef02.tif etc. are byte copies of those.',
    }
    with open(os.path.join(HERE, 'results_boundary.json'), 'w') as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    # summary
    print('=== runs ===')
    for r in runs:
        print('%-11s kind=%-8s rc=%s outs=%d' % (r['case'], r.get('kind', 'supp'), r['exit_code'], len(r['output_files_normalised'])))
    print('=== single ===')
    for c, cs in result['comparisons']['single_frame'].items():
        print(c, [(x['b'], x['bit_identical'], x['max_diff']) for x in cs])
    print('=== seq ===')
    for c, frs in result['comparisons']['sequence'].items():
        for i, cs in frs.items():
            print(c, 'f'+i, [(x['b'], x['bit_identical'], x['max_diff']) for x in cs])
    print('=== supp ===')
    for c, cs in result['comparisons']['supplementary'].items():
        print(c, [(x['b'], x['bit_identical'], x['max_diff']) for x in cs])
    print('=== extra ===')
    for x in result['comparisons']['extra_cross_checks']:
        print(x['a'], 'vs', x['b'], x['bit_identical'], x['max_diff'])
    print('tango:', tango_detail['parse_error_first_line'] if tango_detail else None)
    print('wrote results_boundary.json')


if __name__ == '__main__':
    main()
