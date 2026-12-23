#!/usr/bin/env python3
"""Run dovi_tool generate (XML -> RPU) and export (RPU -> JSON) for the review cases."""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cases

ROOT = os.path.dirname(HERE)
DOVI = '/home/shad/.local/bin/dovi_tool'

res = {}
for name in cases.CASES:
    xml = os.path.join(ROOT, 'xml', 'orig', name + '.xml')
    rpu = os.path.join(ROOT, 'rpu', name + '.rpu')
    js = os.path.join(ROOT, 'json', name + '.json')
    log = os.path.join(ROOT, 'logs', 'gen_%s.log' % name)
    with open(log, 'w') as f:
        g = subprocess.run([DOVI, 'generate', '-x', xml, '-o', rpu],
                           stdout=f, stderr=subprocess.STDOUT)
        e = subprocess.run([DOVI, 'export', '-d', 'all=' + js, rpu],
                           stdout=f, stderr=subprocess.STDOUT)
    res[name] = dict(gen_rc=g.returncode, exp_rc=e.returncode,
                     rpu_sha=None, json=js)
    if os.path.exists(rpu):
        import hashlib
        res[name]['rpu_sha'] = hashlib.sha256(open(rpu, 'rb').read()).hexdigest()
    print(name, 'gen', g.returncode, 'export', e.returncode, flush=True)

json.dump(res, open(os.path.join(ROOT, 'results_gen.json'), 'w'), indent=1)
