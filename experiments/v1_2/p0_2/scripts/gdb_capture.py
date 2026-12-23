#!/usr/bin/env python3
"""Capture CM29Params (32 float32) via gdb for a cm_offline run."""
import json
import os
import re
import subprocess
import sys

ROOT = '/mnt/data/DV'
WORK = 'work/v1_2/p0_2_mapping'
TEMPLATE = os.path.join(ROOT, WORK, 'scripts', 'gdb_dump.gdb')
BIN = os.path.join(ROOT, 'extracted/cm_offline')


def capture(xml, out, flags='', timeout=240):
    tpl = open(TEMPLATE).read()
    s = tpl.replace('__XML__', xml).replace('__INPUT__', WORK + '/input_small.tif')
    s = s.replace('__OUT__', out).replace('__FLAGS__', flags)
    tmp = os.path.join(ROOT, out + '.gdb')
    open(tmp, 'w').write(s)
    log = out + '.gdb.log'
    with open(log, 'w') as f:
        r = subprocess.run(['gdb', '-batch', '-x', tmp, BIN], cwd=ROOT,
                           stdout=f, stderr=subprocess.STDOUT, timeout=timeout)
    txt = open(log, errors='replace').read()
    m = re.findall(r'^PARAMS (\[.*\])$', txt, re.M)
    if not m:
        return None, log, r.returncode
    vals = json.loads(m[0])
    return vals, log, r.returncode


if __name__ == '__main__':
    case, tag, xml, flags = sys.argv[1:5]
    out = '%s/out/gdb/%s%s.tif' % (WORK, case, tag)
    os.makedirs(os.path.join(ROOT, WORK, 'out', 'gdb'), exist_ok=True)
    vals, log, rc = capture(xml, out, flags)
    print(case, tag, rc, vals)
