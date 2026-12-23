#!/usr/bin/env python3
"""Direct cm_offline L1 probes (no dovi_tool): identify the sourceMid rule.

Each probe is a v5.1.0+L254 2 2 minimal XML with neutral L2 and MD 0.0001/1000.
Only L1 is varied. GDB captures CM29Params; idx5/6/7 are compared to L1 min/avg/max.
"""
import concurrent.futures
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cases
import xmlbuild
from gdb_capture import capture

ROOT = '/mnt/data/DV'
REV = 'work/v1_2/p0_2_review'


def one(item):
    name, (smin, savg, smax) = item
    rel = 'probe_l1/%s.xml' % name
    os.makedirs(os.path.join(ROOT, REV, 'probe_l1'), exist_ok=True)
    text = xmlbuild.v510([smin, savg, smax], ['0'] * 9, (0.0001, 1000.0), minimal=True)
    open(os.path.join(ROOT, REV, rel), 'w').write(text)
    out = '%s/gdb/%s.tif' % (REV, name)
    try:
        v, hits, log, rc, why = capture(REV + '/' + rel, out, '--disable-validation',
                                        float(smin), float(smax))
    except Exception as e:
        v, hits, log, rc, why = None, [], '', -1, 'exception: %r' % (e,)
    return name, dict(l1=[smin, savg, smax], params=v, hits=hits, rc=rc,
                      why=why, log=log)


def main():
    res = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        for name, info in ex.map(one, cases.L1_PROBES.items()):
            res[name] = info
            print(name, info['l1'], '->', 'ok' if info['params'] else 'FAIL',
                  info['why'], flush=True)
    json.dump(res, open(os.path.join(ROOT, REV, 'results_probe_l1.json'), 'w'), indent=1)


if __name__ == '__main__':
    main()
