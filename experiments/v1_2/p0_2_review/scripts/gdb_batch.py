#!/usr/bin/env python3
"""Batch GDB capture of CM29Params for the review XML matrix."""
import concurrent.futures
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cases
from gdb_capture import capture

ROOT = '/mnt/data/DV'
REV = 'work/v1_2/p0_2_review'


def parse_l1(path):
    txt = open(path).read()
    m = re.search(r'<ImageCharacter>([^<]+)</ImageCharacter>', txt)
    vals = [float(x) for x in re.split(r'[,\s]+', m.group(1).strip()) if x]
    return vals[0], vals[2]


def run(job):
    case, tag, xml, flags = job
    l1min, l1max = parse_l1(os.path.join(ROOT, REV, xml))
    out = '%s/gdb/%s%s.tif' % (REV, case, tag)
    try:
        v, hits, log, rc, why = capture(REV + '/' + xml, out, flags, l1min, l1max)
    except Exception as e:
        v, hits, log, rc, why = None, [], '', -1, 'exception: %r' % (e,)
    return case, tag, dict(params=v, hits=hits, rc=rc, why=why, log=log,
                           l1_expected=[l1min, l1max])


def main():
    res = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        for case, tag, info in ex.map(run, cases.GDB_JOBS):
            res.setdefault(case, {})[tag] = info
            print(case, tag, info['rc'], 'hits', len(info['hits']),
                  'ok' if info['params'] else 'FAIL', info['why'], flush=True)
    json.dump(res, open(os.path.join(ROOT, REV, 'results_gdb.json'), 'w'), indent=1)


if __name__ == '__main__':
    main()
