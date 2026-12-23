#!/usr/bin/env python3
"""Run cm_offline on the review XML matrix and record key log lines + sha256."""
import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cases

ROOT = '/mnt/data/DV'
REV = 'work/v1_2/p0_2_review'
BIN = os.path.join(ROOT, 'extracted/cm_offline')
INPUT = 'work/reverse_meta/meta/assets/small.tif'
SRC = 'rgb bt2020 pq u16 full 64x64 24fps'
DST = 'rgb bt709 gamma_bt1886 u16 full 64x64 24fps'


def run(job):
    case, tag, xml, flags = job
    out = '%s/out/%s/%s.tif' % (REV, case, tag)
    os.makedirs(os.path.join(ROOT, REV, 'out', case), exist_ok=True)
    log = '%s/logs/cm_%s_%s.log' % (REV, case, tag)
    cmd = [BIN, '-m', REV + '/' + xml, INPUT, out,
           '--source-format', SRC, '--output-format', DST,
           '--targ', '1', '--disable-gpu'] + flags.split()
    with open(log, 'w') as f:
        r = subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
    txt = open(log, errors='replace').read()
    keys = {}
    for k, pat in [
        ('target', r'Target: 1 .*'),
        ('cm', r'Content Mapping Algorithm: .*'),
        ('wrote', r'FrameWriter: Wrote frame 0'),
        ('errors', r'^.*(ERROR|FAIL).*$'),
        ('validation', r'^.*(Validation|validation|Level11|Level9).*$'),
    ]:
        m = re.findall(pat, txt, re.M)
        keys[k] = m[:6]
    sha = hashlib.sha256(open(os.path.join(ROOT, out), 'rb').read()).hexdigest() \
        if os.path.exists(os.path.join(ROOT, out)) else None
    return case, tag, dict(rc=r.returncode, cmd=cmd, sha256=sha, out=out,
                           log=log, keys=keys, flags=flags)


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    jobs = [j for j in cases.RUNS if only is None or j[1] == only]
    res = {}
    p = os.path.join(ROOT, REV, 'results_cm.json')
    if os.path.exists(p):
        res = json.load(open(p))
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        for case, tag, info in ex.map(run, jobs):
            res.setdefault(case, {})[tag] = info
            print(case, tag, info['rc'], 'sha', (info['sha256'] or '')[:12],
                  'cm', bool(info['keys']['cm']), flush=True)
    json.dump(res, open(p, 'w'), indent=1)


if __name__ == '__main__':
    main()
