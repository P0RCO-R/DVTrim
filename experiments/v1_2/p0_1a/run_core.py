#!/usr/bin/env python3
"""P0-1a: run cm_offline CM2.9 target-1 for the 11 core L2/L8 fallback cases.

Only writes under work/v1_2/p0_1_l2l8/. No git, no source edits.
Invocation mirrors the previously validated alpha run (see logs/alpha*.log):
  cm_offline -m xml/<case>.xml input/small.tif out/<case>.tif \
      --source-format "rgb bt2020 pq u16 full 64x64 24fps" \
      --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" \
      --targ 1 --disable-gpu --disable-validation
"""
import hashlib
import json
import os
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = '/mnt/data/DV'
WORK = os.path.join(ROOT, 'work/v1_2/p0_1_l2l8')
CM = os.path.join(ROOT, 'extracted/cm_offline')
INPUT = 'work/v1_2/p0_1_l2l8/input/small.tif'
SRC_FMT = 'rgb bt2020 pq u16 full 64x64 24fps'
OUT_FMT = 'rgb bt709 gamma_bt1886 u16 full 64x64 24fps'
FLAGS = ['--targ', '1', '--disable-gpu', '--disable-validation']
CASES = ['alpha', 'bravo', 'charlie', 'delta', 'echo', 'foxtrot', 'golf',
         'hotel', 'india', 'juliet', 'kilo']


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def run(case):
    xml = 'work/v1_2/p0_1_l2l8/xml/%s.xml' % case
    out = 'work/v1_2/p0_1_l2l8/out/%s.tif' % case
    log = os.path.join(WORK, 'logs', case + '.log')
    cmd = [CM, '-m', xml, INPUT, out,
           '--source-format', SRC_FMT, '--output-format', OUT_FMT] + FLAGS
    if os.path.exists(os.path.join(ROOT, out)):
        os.remove(os.path.join(ROOT, out))
    t0 = time.time()
    with open(log, 'w') as f:
        f.write('# cmd (cwd=%s): %s\n' % (ROOT, ' '.join(cmd)))
        r = subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
    dt = round(time.time() - t0, 2)
    op = os.path.join(ROOT, out)
    return {
        'case': case,
        'xml': xml,
        'xml_sha256': sha256(os.path.join(ROOT, xml)),
        'input': INPUT,
        'input_sha256': sha256(os.path.join(ROOT, INPUT)),
        'output': out,
        'cmd': cmd,
        'src_format': SRC_FMT,
        'out_format': OUT_FMT,
        'flags': FLAGS,
        'exit_code': r.returncode,
        'elapsed_s': dt,
        'output_exists': os.path.exists(op),
        'output_size': os.path.getsize(op) if os.path.exists(op) else None,
        'output_sha256': sha256(op) if os.path.exists(op) else None,
        'log': 'logs/%s.log' % case,
    }


def main():
    os.makedirs(os.path.join(WORK, 'out'), exist_ok=True)
    os.makedirs(os.path.join(WORK, 'logs'), exist_ok=True)
    # clean stale check artifacts from flag validation
    for p in ('out/alpha_check.tif', 'logs/alpha_check.log'):
        fp = os.path.join(WORK, p)
        if os.path.exists(fp):
            os.remove(fp)
    results = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for r in ex.map(run, CASES):
            print('%-8s rc=%s out=%s %.1fs' % (
                r['case'], r['exit_code'], r['output_exists'], r['elapsed_s']), flush=True)
            results.append(r)
    results.sort(key=lambda x: CASES.index(x['case']))
    with open(os.path.join(WORK, 'results_core_raw.json'), 'w') as f:
        json.dump(results, f, indent=2)
    print('wrote results_core_raw.json (%d cases)' % len(results))


if __name__ == '__main__':
    main()
