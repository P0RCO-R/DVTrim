#!/usr/bin/env python3
"""Run cm_offline on reconstructed reference XMLs for the P0-6 experiment.

Only writes under work/v1_2/p0_6_refxml/.  Always sets CUDA_VISIBLE_DEVICES=""
for the child process and uses --disable-gpu; logs record the 'GPU: none' line.

cm_offline rewrites the last digit run of the OUTPUT filename with the frame
number, so every output basename here is letters-only (alias), derived from
the case index.  Runs use cwd=WORK and relative paths so no path digit can be
in the output template either.
"""
import concurrent.futures
import hashlib
import json
import os
import subprocess
import sys
import time

ROOT = '/mnt/data/DV'
WORK = '/mnt/data/DV/work/v1_2/p0_6_refxml'
CM = '/mnt/data/DV/extracted/cm_offline'
INPUT1 = '/mnt/data/DV/work/v1_2/p0_1b_review/input/small.tif'
SEQD = '/mnt/data/DV/work/v1_2/p0_1b_review/input/seq/frame_###.tif'
SRC_FMT = 'rgb bt2020 pq u16 full 64x64 24fps'
OUT_FMT = 'rgb bt709 gamma_bt1886 u16 full 64x64 24fps'
FLAGS = ['--targ', '1', '--disable-gpu', '--disable-validation']


def alias(i):
    """All-letters alias for case index i (0 -> aa, 1 -> ab, ...)."""
    s = ''
    n = i
    while True:
        s = chr(ord('a') + n % 26) + s
        n //= 26
        if n == 0:
            break
    return 'k' + s  # 'k' prefix so alias never collides with a bare letter word


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def run_one(name, al, xml_rel, nframes, timeout=600):
    if nframes > 1:
        inp = SEQD
        out_rel = 'out/%s_###.tif' % al
    else:
        inp = INPUT1
        out_rel = 'out/%s.tif' % al
    log_rel = 'logs/%s.log' % al
    cmd = [CM, '-m', xml_rel, inp, out_rel, '--source-format', SRC_FMT,
           '--output-format', OUT_FMT] + FLAGS
    if nframes > 1:
        cmd += ['-f', '0..%d' % (nframes - 1)]
    env = dict(os.environ)
    env['CUDA_VISIBLE_DEVICES'] = ''
    t0 = time.time()
    log = os.path.join(WORK, log_rel)
    with open(log, 'w') as f:
        f.write('# cmd (cwd=%s): %s\n# CUDA_VISIBLE_DEVICES=""\n' % (WORK, ' '.join(cmd)))
        try:
            r = subprocess.run(cmd, cwd=WORK, stdout=f, stderr=subprocess.STDOUT,
                               timeout=timeout, env=env)
            rc = r.returncode
        except subprocess.TimeoutExpired:
            rc = None
            f.write('\n# TIMEOUT\n')
    dt = round(time.time() - t0, 2)
    outs = []
    for i in range(nframes):
        p = (os.path.join(WORK, 'out', '%s_%03d.tif' % (al, i)) if nframes > 1
             else os.path.join(WORK, 'out', al + '.tif'))
        if os.path.exists(p):
            outs.append(dict(path=os.path.relpath(p, WORK), sha256=sha256(p),
                             size=os.path.getsize(p)))
    txt = open(log, errors='replace').read()
    keys = [l.strip() for l in txt.splitlines()
            if any(k in l for k in ('GPU:', 'Content Mapping Algorithm', 'Target:',
                                    'Level8 trims', 'Wrote frame', 'ERROR', 'FAIL',
                                    'FATAL', 'target ID'))]
    return dict(name=name, alias=al, xml=xml_rel, nframes=nframes,
                rc=rc, seconds=dt, cmd=cmd, cwd=WORK, log=log_rel,
                outputs=outs, key_lines=keys[:40])


def main():
    manifest = json.load(open(os.path.join(WORK, 'results', 'recon_manifest.json')))
    entries = manifest['generated'] + manifest['p02']
    only = set(sys.argv[1:])
    jobs = []
    alias_map = {}
    for i, e in enumerate(entries):
        al = alias(i)
        alias_map[e['name']] = al
        if only and e['name'] not in only:
            continue
        jobs.append((e['name'], al, e['xml'], max(1, len(e.get('frames', [])))))
    json.dump(alias_map, open(os.path.join(WORK, 'results', 'alias_map.json'), 'w'),
              indent=1)
    os.makedirs(os.path.join(WORK, 'out'), exist_ok=True)
    os.makedirs(os.path.join(WORK, 'logs'), exist_ok=True)
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(run_one, *j) for j in jobs]
        for fut in concurrent.futures.as_completed(futs):
            results.append(fut.result())
    results.sort(key=lambda r: r['name'])
    outp = os.path.join(WORK, 'results', 'cm_offline_recon_runs.json')
    old = {}
    if only and os.path.exists(outp):
        old = {r['name']: r for r in json.load(open(outp))}
    old.update({r['name']: r for r in results})
    json.dump(old, open(outp, 'w'), indent=1)
    print('ran', len(results), 'cases;', sum(1 for r in results if r['rc'] == 0),
          'rc0;', sum(1 for r in results if r['outputs']), 'with outputs')


if __name__ == '__main__':
    main()
