#!/usr/bin/env python3
"""Compare every review output against the review's own references and
build results_review.json.

No P0-1b outputs are used as references; the three references
(refNeutral/refLiftFour/refLiftTwo) were produced by run_review.py.
"""
import hashlib
import json
import os
import re
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = '/mnt/data/DV/work/v1_2/p0_1b_review'
CM = '/mnt/data/DV/extracted/cm_offline'
sys.path.insert(0, HERE)
from cases_review import CASES, CASES_BY_NAME  # noqa: E402
from tiffread_review import read_rgb16  # noqa: E402

REF_NAMES = ['refNeutral', 'refLiftFour', 'refLiftTwo']

CLAIMS = {
    'claim1': ['tidTwentyEightLift', 'tidFortyNineLift',
               'twentyEightNeutralFortyNineLift', 'twentyEightLiftFortyNineNeutral',
               'tidOneLiftTwentyEightNeutral', 'tidOneNeutralTwentyEightLift',
               'fortyNineNeutralTwentyEightLift', 'fortyNineLiftTwentyEightNeutral',
               'lEightTidOne', 'lEightTidTwentyEight', 'lEightTidFortyNine'],
    'claim2': ['shotLTwoFrameLEight', 'shotNeutralFrameLift', 'shotLiftFrameNeutral',
               'seqMixOne', 'seqMixTwo', 'seqMixThree', 'seqShotLTwo'],
    'claim3': ['tidTwentyEightLift', 'tidFortyNineLift', 'lEightTidTwentyEight',
               'lEightTidFortyNine', 'noLTwoNoLEight'],
    'claim4': ['dupLiftNeutralShot', 'dupNeutralLiftShot',
               'dupLiftNeutralFrame', 'dupNeutralLiftFrame'],
    'claim5': ['legacyLEight', 'legacyControl'],
    'claim6': ['twentyEightLiftLEightOneTwo', 'twentyEightNeutralLEightOneFour',
               'tidOneNeutralLEightTwentyEight', 'shotLTwoFrameLEight',
               'fortyNineNeutralLEightOneFour', 'fortyNineLiftLEightOneTwo'],
}


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def cmp_arrays(a, b):
    d = np.abs(a.astype(np.int32) - b.astype(np.int32))
    return {'max_abs_diff': int(d.max()),
            'mean_abs_diff': round(float(d.mean()), 4),
            'n_diff_samples': int((d != 0).sum()),
            'n_total_samples': int(d.size),
            'bit_identical': bool((d == 0).all())}


def log_summary(path):
    lines = open(path, errors='replace').read().splitlines()
    errs, fails = [], []
    for l in lines:
        if re.search(r'\bERROR\b', l):
            errs.append(l)
        if re.search(r'\bFAIL\b', l) or l.startswith('cm_offline: aborted'):
            fails.append(l)
    return {
        'cm29': any('Content Mapping Algorithm: CM 2.9' in l for l in lines),
        'apply_cm22': any('Apply Content Mapping 2.2' in l for l in lines),
        'target1': any('Target: 1 (100-nit, BT.709, BT.1886, Full (HOME))' in l for l in lines),
        'wrote_frame_count': sum(1 for l in lines if 'Wrote frame' in l),
        'error_lines': errs,
        'fail_lines': fails,
        'unknown_level8': any('unknown level 8' in l for l in lines),
        'aborted': any('cm_offline: aborted' in l for l in lines),
    }


def main():
    runs = {r['case']: r for r in json.load(open(os.path.join(ROOT, 'results_run_raw.json')))}
    manifest = {m['case']: m for m in json.load(open(os.path.join(ROOT, 'xml_manifest.json')))}

    # ---- reference outputs ----
    refs = {}
    for name in REF_NAMES:
        p = os.path.join(ROOT, 'out', name + '.tif')
        refs[name] = {'path': 'out/%s.tif' % name, 'sha256': sha256(p),
                      'shape': list(read_rgb16(p).shape)}
    ref_arr = {n: read_rgb16(os.path.join(ROOT, 'out', n + '.tif')) for n in REF_NAMES}
    ref_pairwise = {}
    for i, a in enumerate(REF_NAMES):
        for b in REF_NAMES[i + 1:]:
            ref_pairwise['%s_vs_%s' % (a, b)] = cmp_arrays(ref_arr[a], ref_arr[b])

    # ---- per-case comparison ----
    case_results = []
    for c in CASES:
        case = c['case']
        r = runs[case]
        out = {'case': case, 'claim': c['claim'], 'note': c['note'],
               'kind': c['kind'], 'exploratory': c['exploratory'],
               'expect': c['expect'], 'xml_sha256': manifest[case]['sha256'],
               'cmd': r['cmd'], 'cwd': r['cwd'], 'rc': r['rc'],
               'seconds': r['seconds'], 'log': r['log'],
               'outputs': r['outputs'], 'unexpected_outputs': r['unexpected_outputs'],
               'key_log_lines': r.get('key_log_lines', []),
               'log_check': log_summary(os.path.join(ROOT, r['log'])),
               'frame_comparisons': []}
        if c['expect'] == 'parse_fail':
            lc = out['log_check']
            ok = (r['rc'] != 0 and len(r['outputs']) == 0 and lc['unknown_level8']
                  and lc['aborted'])
            out['verdict'] = 'PASS' if ok else 'FAIL'
            out['verdict_reason'] = ('rc=%s, outputs=%d, unknown_level8=%s, aborted=%s'
                                     % (r['rc'], len(r['outputs']),
                                        lc['unknown_level8'], lc['aborted']))
        else:
            n = c['n']
            ok_frames = True
            for i in range(n):
                outp = os.path.join(ROOT, 'out', '%s_%03d.tif' % (case, i)) if n > 1 \
                    else os.path.join(ROOT, 'out', case + '.tif')
                if not os.path.exists(outp):
                    out['frame_comparisons'].append({'frame': i, 'error': 'missing output'})
                    ok_frames = False
                    continue
                arr = read_rgb16(outp)
                comps = {}
                for rn in REF_NAMES:
                    comps[rn] = cmp_arrays(arr, ref_arr[rn])
                    comps[rn]['ref_sha256'] = refs[rn]['sha256']
                matched = [rn for rn in REF_NAMES if comps[rn]['bit_identical']]
                exp = c['expect'][i] if c['expect'] is not None else None
                if exp is not None:
                    frame_ok = all(comps[rn]['bit_identical'] for rn in exp)
                    # also record whether any other reference matched
                    other = [rn for rn in matched if rn not in exp]
                    ok_frames = ok_frames and frame_ok
                else:
                    frame_ok = None
                    other = []
                out['frame_comparisons'].append({
                    'frame': i, 'output': os.path.relpath(outp, ROOT),
                    'output_sha256': sha256(outp), 'shape': list(arr.shape),
                    'expected_refs': exp, 'matched_refs': matched,
                    'unexpected_matched_refs': other,
                    'frame_ok': frame_ok, 'comparisons': comps})
            if c['exploratory']:
                out['verdict'] = 'OBSERVED'
            else:
                out['verdict'] = 'PASS' if ok_frames else 'FAIL'
        case_results.append(out)

    by_case = {x['case']: x for x in case_results}

    # ---- claim verdicts ----
    claims_out = {}
    for cid, names in CLAIMS.items():
        sub = [by_case[n] for n in names]
        verdicts = [s['verdict'] for s in sub]
        if any(v == 'FAIL' for v in verdicts):
            v = 'refuted'
        elif all(v == 'PASS' for v in verdicts):
            v = 'confirmed'
        else:
            v = 'inconclusive'
        claims_out[cid] = {
            'verdict': v,
            'cases': names,
            'case_verdicts': {n: by_case[n]['verdict'] for n in names},
            'evidence': {n: [{'frame': fc['frame'],
                              'matched_refs': fc.get('matched_refs'),
                              'max_abs_diff_vs_expected': [
                                  fc['comparisons'][rn]['max_abs_diff']
                                  for rn in (fc.get('expected_refs') or [])],
                              'output_sha256': fc.get('output_sha256')}
                             for fc in by_case[n]['frame_comparisons']]
                         for n in names},
        }

    # ---- environment ----
    try:
        ver = subprocess.run([CM, '--version'], capture_output=True, text=True,
                             timeout=20).stdout.splitlines()[0]
    except Exception as e:  # pragma: no cover
        ver = 'unavailable: %s' % e
    inputs = {}
    for rel in ['input/small.tif', 'input/seq/frame_000.tif',
                'input/seq/frame_001.tif', 'input/seq/frame_002.tif']:
        p = os.path.join(ROOT, rel)
        inputs[rel] = sha256(p)

    result = {
        'review': 'P0-1b independent review',
        'date': '2026-12-23',
        'tool': {'path': CM, 'version': ver},
        'flags': ['--targ', '1', '--disable-gpu', '--disable-validation'],
        'source_format': 'rgb bt2020 pq u16 full 64x64 24fps',
        'output_format': 'rgb bt709 gamma_bt1886 u16 full 64x64 24fps',
        'inputs': inputs,
        'references': refs,
        'reference_pairwise': ref_pairwise,
        'claim_verdicts': claims_out,
        'cases': case_results,
    }
    with open(os.path.join(ROOT, 'results_review.json'), 'w') as f:
        json.dump(result, f, indent=1, ensure_ascii=False)

    # console summary
    print('references:')
    for n in REF_NAMES:
        print(' ', n, refs[n]['sha256'][:16])
    for k, v in ref_pairwise.items():
        print('  %s: max=%s diff_samples=%s' % (k, v['max_abs_diff'], v['n_diff_samples']))
    print('\ncases:')
    for x in case_results:
        fc = x['frame_comparisons']
        if fc and 'matched_refs' in fc[0]:
            desc = ' | '.join('f%s:%s' % (f['frame'], ','.join(f['matched_refs']) or '-')
                              for f in fc)
        else:
            desc = x.get('verdict_reason', '')
        print('%-32s %-9s %s' % (x['case'], x['verdict'], desc))
    print('\nclaims:')
    for k, v in claims_out.items():
        print(' ', k, '->', v['verdict'], v['case_verdicts'])


if __name__ == '__main__':
    main()
