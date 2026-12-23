#!/usr/bin/env python3
"""P0-1b: cm_offline CM2.9 target 1 boundary experiments (lima-tango, seqA-seqE).

Only writes under work/v1_2/p0_1_l2l8/. No git, no source edits.
All cases use the validated flags F1:
  --targ 1 --disable-gpu --disable-validation
and source/output formats:
  "rgb bt2020 pq u16 full 64x64 24fps" -> "rgb bt709 gamma_bt1886 u16 full 64x64 24fps"
"""
import hashlib
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = '/mnt/data/DV'
WORK = os.path.join(ROOT, 'work/v1_2/p0_1_l2l8')
CM = os.path.join(ROOT, 'extracted/cm_offline')
SRC_FMT = 'rgb bt2020 pq u16 full 64x64 24fps'
OUT_FMT = 'rgb bt709 gamma_bt1886 u16 full 64x64 24fps'
FLAGS = ['--targ', '1', '--disable-gpu', '--disable-validation']

SINGLE = ['lima', 'mike', 'november', 'oscar', 'papa', 'quebec', 'romeo', 'sierra', 'tango']
SEQ = ['seqA', 'seqB', 'seqC', 'seqD', 'seqE']
XMLMAP = {c: ('work/v1_2/p0_1_l2l8/xml/v205_l8_ref.xml' if c == 'tango'
              else 'work/v1_2/p0_1_l2l8/xml/%s.xml' % c) for c in SINGLE + SEQ}
TIMEOUT = 180


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def parse_log(log):
    keys = []
    for line in open(log, errors='replace'):
        if any(k in line for k in ('Content Mapping Algorithm:', 'Target:',
                                   'Metadata Validation', 'ERROR', 'FAIL',
                                   'Wrote frame', 'Finished writing frames',
                                   'Apply Content Mapping', 'DynamicDolbyVision')):
            keys.append(line.rstrip('\n'))
    return keys


def run(case):
    seq = case in SEQ
    xml = XMLMAP[case]
    if seq:
        inp = 'work/v1_2/p0_1_l2l8/input/seq/frame_###.tif'
        out = 'work/v1_2/p0_1_l2l8/out/%s_###.tif' % case
        out_glob = [os.path.join(WORK, 'out', '%s_%03d.tif' % (case, i)) for i in range(3)]
    else:
        inp = 'work/v1_2/p0_1_l2l8/input/small.tif'
        out = 'work/v1_2/p0_1_l2l8/out/%s.tif' % case
        out_glob = [os.path.join(WORK, 'out', '%s.tif' % case)]
    log = os.path.join(WORK, 'logs', case + '.log')
    for p in out_glob:
        if os.path.exists(p):
            os.remove(p)
    cmd = [CM, '-m', xml, inp, out,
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
    for p in out_glob:
        if os.path.exists(p):
            files.append({'path': os.path.relpath(p, ROOT),
                          'size': os.path.getsize(p),
                          'sha256': sha256(p)})
    return {
        'case': case,
        'kind': 'sequence' if seq else 'single',
        'xml': xml,
        'xml_sha256': sha256(os.path.join(ROOT, xml)),
        'input': inp,
        'input_sha256': sha256(os.path.join(ROOT, inp.replace('###', '000'))),
        'output': out,
        'cmd': cmd,
        'src_format': SRC_FMT,
        'out_format': OUT_FMT,
        'flags': FLAGS,
        'exit_code': rc,
        'timed_out': timed_out,
        'elapsed_s': dt,
        'output_files': files,
        'log': 'logs/%s.log' % case,
        'log_key_lines': parse_log(log),
    }


def main():
    cases = SINGLE + SEQ
    results = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for r in ex.map(run, cases):
            print('%-9s rc=%s files=%d %.1fs' % (
                r['case'], r['exit_code'], len(r['output_files']), r['elapsed_s']), flush=True)
            results.append(r)
    results.sort(key=lambda x: cases.index(x['case']))
    with open(os.path.join(WORK, 'results_boundary_raw.json'), 'w') as f:
        json.dump(results, f, indent=2)
    print('wrote results_boundary_raw.json (%d cases)' % len(results))


if __name__ == '__main__':
    main()
