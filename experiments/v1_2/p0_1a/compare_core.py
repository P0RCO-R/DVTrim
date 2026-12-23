#!/usr/bin/env python3
"""Compare P0-1a cm_offline outputs (per-sample uint16 arrays + sha256).

Writes results_core.json.
"""
import hashlib
import json
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'scripts'))
import tiffio  # noqa: E402

RAW = os.path.join(HERE, 'results_core_raw.json')
OUT = os.path.join(HERE, 'results_core.json')
CASES = ['alpha', 'bravo', 'charlie', 'delta', 'echo', 'foxtrot', 'golf',
         'hotel', 'india', 'juliet', 'kilo']

# (left, right, question)
PAIRS = [
    ('alpha', 'bravo', 'L2 lift=0.4 changes output vs neutral (baseline sanity)'),
    ('delta', 'alpha', 'L2 present: L8 lift=0.4 ignored?'),
    ('echo', 'bravo', 'L2 present: L8 lift=0.2 ignored?'),
    ('foxtrot', 'bravo', 'no L2: L8 lift=0.4 fallback == L2 lift=0.4?'),
    ('foxtrot', 'alpha', 'no L2: L8 lift=0.4 actually changes output?'),
    ('golf', 'charlie', 'no L2: L8 full fallback == L2 full?'),
    ('golf', 'alpha', 'no L2: L8 full actually changes output?'),
    ('hotel', 'alpha', 'no L2: L8 mid/clip (L8Trim=0) ignored?'),
    ('india', 'alpha', 'no L2: L8 vectors (L8Trim=0) ignored?'),
    ('juliet', 'alpha', 'no L2: L8 mid/clip/vectors (L8Trim=0) ignored?'),
    ('kilo', 'alpha', 'no L2/no L8: neutral output vs L2-neutral?'),
    ('hotel', 'foxtrot', 'mid/clip case vs L8 lift (context only)'),
    ('india', 'foxtrot', 'vectors case vs L8 lift (context only)'),
    ('juliet', 'foxtrot', 'mid/clip/vec case vs L8 lift (context only)'),
    ('kilo', 'input', 'no L2/no L8 output vs source input (is base CM applied?)'),
    ('alpha', 'input', 'L2-neutral output vs source input (is base CM applied?)'),
]

LOG_PATTERNS = [
    ('cm_version', r'^cm_offline \S+ \((\w+)\)'),
    ('metadata_ingested', r'Metadata ingested from (.*)$'),
    ('target', r'Target: (.*)$'),
    ('validation', r'Metadata Validation has been disabled.*$'),
    ('validation_errors', r'FAIL cm_offline/validate: (.*)$'),
    ('content_mapping_algorithm', r'Content Mapping Algorithm: (.*)$'),
    ('wrote_frame', r'Wrote frame \d+'),
    ('finished_writing', r'Finished writing frames to (.*)$'),
    ('time', r'^Time: (.*)$'),
]


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def load(path):
    a = tiffio.read_rgb16(path)
    return a


def compare(a, b):
    a = a.astype(np.int32)
    b = b.astype(np.int32)
    d = np.abs(a - b)
    n = d.size
    return {
        'bit_identical': bool(np.array_equal(a, b)),
        'max_abs_diff': int(d.max()),
        'mean_abs_diff': round(float(d.mean()), 6),
        'changed_samples': int((d > 0).sum()),
        'total_samples': int(n),
    }


def parse_log(path):
    txt = open(path, encoding='utf-8', errors='replace').read()
    lines = txt.splitlines()
    res = {}
    for key, pat in LOG_PATTERNS:
        m = re.search(pat, txt, re.M)
        res[key] = (m.group(1).strip() if m.lastindex else m.group(0).strip()) if m else None
    res['fail_count'] = len(re.findall(r'\bFAIL\b', txt))
    res['error_count'] = len(re.findall(r'\bERROR\b', txt))
    res['warn_lines'] = sorted({re.sub(r'^.*?WARN ', '', l) for l in lines if ' WARN ' in l})
    res['cmd_line'] = lines[0][2:] if lines and lines[0].startswith('# cmd') else None
    return res


def xml_fields(path):
    """Extract the fields that define each case from the XML."""
    s = open(path, encoding='utf-8').read()

    def all_of(tag):
        return re.findall(r'<%s>(.*?)</%s>' % (tag, tag), s, re.S)

    return {
        'version': all_of('Version'),
        'cmversion': all_of('CMVersion'),
        'level2_count': s.count('<Level2 '),
        'level8_count': s.count('<Level8 '),
        'level2_tid': all_of('TID'),
        'l2_trim': all_of('Trim'),
        'l8_trim': all_of('L8Trim'),
        'l8_mid': all_of('MidContrastBias'),
        'l8_clip': all_of('HighlightClipping'),
        'l8_sat': all_of('SaturationVectorField'),
        'l8_hue': all_of('HueVectorField'),
    }


def main():
    raw = json.load(open(RAW))
    runs = {r['case']: r for r in raw}
    arrays = {c: load(os.path.join(HERE, 'out', c + '.tif')) for c in CASES}
    input_arr = load(os.path.join(HERE, 'input', 'small.tif'))
    arrays['input'] = input_arr

    for c in CASES:
        a = arrays[c]
        assert a.shape == (64, 64, 3) and a.dtype == np.uint16, (c, a.shape, a.dtype)
        runs[c]['output_shape'] = list(a.shape)
        runs[c]['output_dtype'] = str(a.dtype)
        runs[c]['output_sha256'] = sha256(os.path.join(HERE, 'out', c + '.tif'))
        runs[c]['log_summary'] = parse_log(os.path.join(HERE, 'logs', c + '.log'))
        runs[c]['xml_fields'] = xml_fields(os.path.join('/mnt/data/DV', runs[c]['xml']))

    pairs = []
    for l, r, q in PAIRS:
        cmp = compare(arrays[l], arrays[r])
        cmp.update({'left': l, 'right': r, 'question': q})
        pairs.append(cmp)
        print('%-8s vs %-8s identical=%-5s max=%-5d mean=%-9.4f changed=%d/%d  | %s' % (
            l, r, cmp['bit_identical'], cmp['max_abs_diff'], cmp['mean_abs_diff'],
            cmp['changed_samples'], cmp['total_samples'], q))

    # Supplementary: 4 cases re-run WITHOUT --disable-validation, to check whether
    # metadata validation objects to L2/L8 payloads and whether it changes output.
    supp = []
    for c in ('kilo', 'juliet', 'foxtrot', 'delta'):
        nv = os.path.join(HERE, 'out', 'noval_%s.tif' % c)
        nvlog = os.path.join(HERE, 'logs', 'noval_%s.log' % c)
        if not os.path.exists(nv):
            continue
        entry = {
            'case': c,
            'flags': ['--targ 1', '--disable-gpu'],  # validation left enabled
            'output_sha256': sha256(nv),
            'same_as_main_run': sha256(nv) == runs[c]['output_sha256'],
            'log': 'logs/noval_%s.log' % c,
        }
        if os.path.exists(nvlog):
            txt = open(nvlog, encoding='utf-8', errors='replace').read()
            entry['validate_fail_lines'] = re.findall(r'FAIL cm_offline/validate: (.*)$', txt, re.M)
            entry['validate_warn'] = re.findall(r'WARN cm_offline/ImageProcessing: (Metadata validation.*)$', txt, re.M)
            entry['content_mapping_algorithm'] = (re.search(r'Content Mapping Algorithm: (.*)$', txt, re.M) or [None, None])[1]
        supp.append(entry)
        print('supp %-8s validation_on same_as_main=%s fails=%s' % (
            c, entry['same_as_main_run'], entry.get('validate_fail_lines')))

    result = {
        'phase': 'P0-1a',
        'tool': 'cm_offline 6.0.0-alpha1 (official Dolby tool, extracted/cm_offline)',
        'target': 1,
        'target_name': '100-nit, BT.709, BT.1886, Full (HOME)',
        'input': 'input/small.tif',
        'input_sha256': sha256(os.path.join(HERE, 'input', 'small.tif')),
        'flags': ['--targ 1', '--disable-gpu', '--disable-validation'],
        'source_format': 'rgb bt2020 pq u16 full 64x64 24fps',
        'output_format': 'rgb bt709 gamma_bt1886 u16 full 64x64 24fps',
        'runs': [runs[c] for c in CASES],
        'pairs': pairs,
        'supplementary_validation_on': supp,
    }
    with open(OUT, 'w') as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print('wrote', OUT)


if __name__ == '__main__':
    main()
