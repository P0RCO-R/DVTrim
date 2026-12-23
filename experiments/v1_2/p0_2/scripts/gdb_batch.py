#!/usr/bin/env python3
"""Batch CM29Params capture for P0-2."""
import concurrent.futures
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gdb_capture import capture

ROOT = '/mnt/data/DV'
WORK = 'work/v1_2/p0_2_mapping'

JOBS = []
for case in ['neutral', 'lift', 'full', 'asym', 'other', 'wide']:
    JOBS.append((case, 'orig', '%s/xml/orig/%s.xml' % (WORK, case), '--disable-validation'))
for case in ['neutral', 'lift', 'full', 'asym', 'other', 'wide']:
    JOBS.append((case, 'reffull', '%s/xml/ref/%s_v510full.xml' % (WORK, case), '--disable-validation'))
JOBS += [
    ('other', 'refsix', '%s/xml/ref/other_v510l1six.xml' % WORK, '--disable-validation'),
    ('neutral', 'refsix', '%s/xml/ref/neutral_v510l1six.xml' % WORK, '--disable-validation'),
    ('lift', 'reftwo', '%s/xml/ref/lift_v510l2six.xml' % WORK, '--disable-validation'),
    ('full', 'reftwo', '%s/xml/ref/full_v510l2six.xml' % WORK, '--disable-validation'),
    ('asym', 'reftwo', '%s/xml/ref/asym_v510l2six.xml' % WORK, '--disable-validation'),
    ('neutral', 'refold', '%s/xml/ref/neutral_v205full.xml' % WORK, ''),
    ('neutral', 'refmd', '%s/xml/refmd/neutral_v510full.xml' % WORK, '--disable-validation'),
    ('wide', 'refmd', '%s/xml/refmd/wide_v510full.xml' % WORK, '--disable-validation'),
    ('other', 'refmd', '%s/xml/refmd/other_v510full.xml' % WORK, '--disable-validation'),
]


def run(j):
    case, tag, xml, flags = j
    out = '%s/out/gdb/%s%s.tif' % (WORK, case, tag)
    try:
        vals, log, rc = capture(xml, out, flags)
    except Exception as e:
        vals, log, rc = None, '', -1
        print('ERR', case, tag, e, flush=True)
    return case, tag, vals, log, rc


def main():
    os.makedirs(os.path.join(ROOT, WORK, 'out', 'gdb'), exist_ok=True)
    res = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        for case, tag, vals, log, rc in ex.map(run, JOBS):
            res.setdefault(case, {})[tag] = vals
            print(case, tag, rc, 'ok' if vals else 'FAIL', flush=True)
    json.dump(res, open(os.path.join(ROOT, WORK, 'params_gdb.json'), 'w'), indent=1)


if __name__ == '__main__':
    main()
