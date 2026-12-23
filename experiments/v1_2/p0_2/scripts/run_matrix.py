#!/usr/bin/env python3
"""Run the P0-2 cm_offline matrix (original XML + RPU-rebuilt reference XMLs)."""
import concurrent.futures
import hashlib
import json
import os
import subprocess
import sys
import time

ROOT = '/mnt/data/DV'
WORK = 'work/v1_2/p0_2_mapping'
CM = os.path.join(ROOT, 'extracted/cm_offline')
SRC = 'rgb bt2020 pq u16 full 64x64 24fps'
DST = 'rgb bt709 gamma_bt1886 u16 full 64x64 24fps'
CASES = ['neutral', 'lift', 'full', 'asym', 'other', 'wide']

# tag -> (xml subdir, basename, flags)
VARIANTS = {
    'orig':    ('orig', '', '--disable-validation'),
    'reffull': ('ref',  'v510full', '--disable-validation'),
    'refsix':  ('ref',  'v510l1six', '--disable-validation'),
    'reftwo':  ('ref',  'v510l2six', '--disable-validation'),
    'refold':  ('ref',  'v205full', ''),
    'refmd':   ('refmd', 'v510full', '--disable-validation'),
}


def job(case, tag):
    sub, base, flags = VARIANTS[tag]
    xml = ('%s/xml/%s/%s.xml' % (WORK, sub, case)) if not base else ('%s/xml/%s/%s_%s.xml' % (WORK, sub, case, base))
    out = '%s/out/%s/%s.tif' % (WORK, case, tag)
    log = '%s/logs/%s_%s.log' % (WORK, case, tag)
    cmd = [CM, '-m', xml, '%s/input_small.tif' % WORK, out,
           '--source-format', SRC, '--output-format', DST,
           '--targ', '1', '--disable-gpu']
    if flags:
        cmd.append(flags)
    return case, tag, cmd, out, log


def run(item):
    case, tag, cmd, out, log = item
    t0 = time.time()
    with open(os.path.join(ROOT, log), 'w') as f:
        r = subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
    return case, tag, r.returncode, round(time.time() - t0, 1)


def main():
    tags = sys.argv[1:] or list(VARIANTS)
    items = []
    for case in CASES:
        os.makedirs(os.path.join(ROOT, WORK, 'out', case), exist_ok=True)
        for tag in tags:
            items.append(job(case, tag))
    res = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        for r in ex.map(run, items):
            res.append(r)
            print(r, flush=True)
    json.dump(res, open(os.path.join(ROOT, WORK, 'logs', 'run_matrix.json'), 'w'), indent=1)


if __name__ == '__main__':
    main()
