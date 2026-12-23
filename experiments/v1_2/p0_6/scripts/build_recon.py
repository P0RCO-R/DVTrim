#!/usr/bin/env python3
"""Build RPU-reconstructed cm_offline reference XMLs for the P0-6 experiment.

Reads only existing P0-1b/P1-A review/P0-2 evidence. Writes under
work/v1_2/p0_6_refxml/ only.
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import refxml
from cases_p0_6 import CASES, P0_2_CASES, P1_JSON, P0_2_JSON

ROOT = '/mnt/data/DV'
WORK = os.path.join(ROOT, 'work/v1_2/p0_6_refxml')
OUT = os.path.join(WORK, 'xml', 'recon')
os.makedirs(OUT, exist_ok=True)

P0_2_ORIG_JSON = P0_2_JSON
P0_2_SRC = P0_2_JSON


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def load(path):
    return json.load(open(path))


def write(name, src, cls, meta, note):
    text, info = refxml.reconstruct(src)
    p = os.path.join(OUT, name + '.xml')
    with open(p, 'w') as f:
        f.write(text)
    return dict(name=name, path=os.path.relpath(p, WORK), sha256=sha256(p),
                size=os.path.getsize(p), src=cls,
                note=note, meta=info)


def main():
    out = []
    for c in CASES:
        name = c['name']
        jpath = os.path.join(P1_JSON, name + '.json')
        if not os.path.exists(jpath):
            out.append(dict(name=name, missing=jpath)); continue
        frames = load(jpath)
        # decide version: v510 if any frame has L8, else v205
        text, info = refxml.reconstruct(frames)
        p = os.path.join(OUT, name + '.xml')
        open(p, 'w').write(text)
        unknown = sorted({u[1] for f in info['frames'] for u in f['unknown']})
        out.append(dict(name=name, cls=c['cls'], note=c['note'],
                        rpu_json=os.path.relpath(jpath, ROOT),
                        rpu_json_sha=sha256(jpath),
                        xml=os.path.relpath(p, WORK), xml_sha=sha256(p),
                        version=info['version'],
                        frames=[dict(frame=f['frame'], l1=f['l1'],
                                     l2_order=f['l2_order'], l8_order=f['l8_order'],
                                     known=f['known'], unknown=f['unknown'],
                                     source_codes=f['source_codes'],
                                     l254=f['l254']) for f in info['frames']],
                        unknown_values=unknown))
    # P0-2 cases: reconstruct both v510 and v205 for cross-check with P0-2 reffull
    p02 = []
    for name in P0_2_CASES:
        jp = os.path.join(P0_2_SRC, name + '.json')
        frames = load(jp)
        for tag in ('v510', 'v205'):
            text, info = refxml.reconstruct(frames, version=tag)
            p = os.path.join(OUT, 'p02_%s_%s.xml' % (name, tag))
            open(p, 'w').write(text)
            p02.append(dict(name='p02_%s_%s' % (name, tag), case=name,
                            version=tag, rpu_json=os.path.relpath(jp, ROOT),
                            xml=os.path.relpath(p, WORK), xml_sha=sha256(p),
                            frames=[dict(frame=f['frame'], l1=f['l1'],
                                         l2_order=f['l2_order'], l8_order=f['l8_order'])
                                    for f in info['frames']]))
    res = dict(generated=out, p02=p02)
    json.dump(res, open(os.path.join(WORK, 'results', 'recon_manifest.json'), 'w'),
              indent=1)
    print('wrote', len(out), 'p1a-recon,', len(p02), 'p02-recon')
    for r in out[:5]:
        print(r['name'], r['version'], r.get('unknown_values'))


if __name__ == '__main__':
    main()
