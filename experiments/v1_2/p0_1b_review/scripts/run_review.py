#!/usr/bin/env python3
"""Run cm_offline for every review case and record raw results.

Only writes under work/v1_2/p0_1b_review/. Uses the official cm_offline
(no DEE/dee_dv_renderer/dvcmrenderer). Flags F1:
  --targ 1 --disable-gpu --disable-validation
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = '/mnt/data/DV/work/v1_2/p0_1b_review'
CM = '/mnt/data/DV/extracted/cm_offline'
SRC_FMT = 'rgb bt2020 pq u16 full 64x64 24fps'
OUT_FMT = 'rgb bt709 gamma_bt1886 u16 full 64x64 24fps'
FLAGS = ['--targ', '1', '--disable-gpu', '--disable-validation']
TIMEOUT = 240
KEY = ('Content Mapping Algorithm:', 'Target:', 'ERROR', 'FAIL',
       'Wrote frame', 'Finished writing frames', 'Apply Content Mapping',
       'DynamicDolbyVision', 'Metadata Validation', 'unknown level',
       'aborted', 'unable to parse', 'not supported', 'Warning', 'WARNING',
       'Error')

sys.path.insert(0, HERE)
from cases_review import CASES  # noqa: E402


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def key_lines(log):
    out = []
    for line in open(log, errors='replace'):
        if any(k in line for k in KEY):
            out.append(line.rstrip('\n'))
    # de-duplicate repeated identical lines, keep order
    seen = set()
    res = []
    for l in out:
        if l not in seen:
            seen.add(l)
            res.append(l)
    return res


def run_case(c):
    case = c['case']
    assert not re.search(r'\d', case), 'output name must not contain digits: %s' % case
    n = c['n']
    if n > 1:
        inp = 'input/seq/frame_###.tif'
        out = 'out/%s_###.tif' % case
        expected = [os.path.join(ROOT, 'out', '%s_%03d.tif' % (case, i)) for i in range(n)]
    else:
        inp = 'input/small.tif'
        out = 'out/%s.tif' % case
        expected = [os.path.join(ROOT, 'out', '%s.tif' % case)]
    # clean stale outputs (including any digit-mangled variants)
    for p in expected:
        if os.path.exists(p):
            os.remove(p)
    log = os.path.join(ROOT, 'logs', case + '.log')
    cmd = [CM, '-m', 'xml/%s.xml' % case, inp, out,
           '--source-format', SRC_FMT, '--output-format', OUT_FMT] + FLAGS
    t0 = time.time()
    timed_out = False
    with open(log, 'w') as f:
        f.write('# cmd (cwd=%s): %s\n' % (ROOT, ' '.join(cmd)))
        try:
            r = subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT,
                               timeout=TIMEOUT)
            rc = r.returncode
        except subprocess.TimeoutExpired:
            rc = None
            timed_out = True
            f.write('\n# TIMEOUT after %ss\n' % TIMEOUT)
    dt = round(time.time() - t0, 2)
    files = []
    for p in expected:
        if os.path.exists(p):
            files.append({'path': os.path.relpath(p, ROOT),
                          'sha256': sha256(p), 'size': os.path.getsize(p)})
    # detect unexpected files for this case prefix
    unexpected = []
    for fn in sorted(os.listdir(os.path.join(ROOT, 'out'))):
        if fn.startswith(case) and fn.endswith('.tif'):
            rel = 'out/' + fn
            if rel not in [x['path'] for x in files]:
                unexpected.append(rel)
    return {'case': case, 'n': n, 'claim': c['claim'], 'note': c['note'],
            'kind': c['kind'], 'cmd': cmd, 'cwd': ROOT, 'rc': rc,
            'timed_out': timed_out, 'seconds': dt,
            'log': os.path.relpath(log, ROOT),
            'key_log_lines': key_lines(log),
            'outputs': files, 'unexpected_outputs': unexpected,
            'expected_output_count': len(expected)}


def main():
    only = set(sys.argv[1:])
    selected = [c for c in CASES if not only or c['case'] in only]
    if only:
        missing = only - {c['case'] for c in selected}
        assert not missing, 'unknown cases: %s' % sorted(missing)
    results = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for r in ex.map(run_case, selected):
            results.append(r)
    rawpath = os.path.join(ROOT, 'results_run_raw.json')
    merged = {}
    if only and os.path.exists(rawpath):
        merged = {r['case']: r for r in json.load(open(rawpath))}
    merged.update({r['case']: r for r in results})
    order = [c['case'] for c in CASES]
    out = [merged[n] for n in order if n in merged]
    with open(rawpath, 'w') as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    # compact console summary
    for r in results:
        ok = 'rc=%s out=%d/%d' % (r['rc'], len(r['outputs']), r['expected_output_count'])
        print('%-32s %s  %5.2fs  %s' % (r['case'], ok, r['seconds'],
                                        ' ; '.join(r['key_log_lines'][:2])[:110]))


if __name__ == '__main__':
    main()
