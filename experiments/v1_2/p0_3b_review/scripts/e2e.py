#!/usr/bin/env python3
"""End-to-end RGB16: pre-tone IPT (v2 / old / GDB capture) + verified P/T + LUT stage vs cm_offline."""
import json, sys, struct, importlib.util
import numpy as np
sys.path.insert(0, '/mnt/data/DV/work/v1_2/p0_3b_input')
sys.path.insert(0, '/mnt/data/DV/work/reverse_tone')
sys.path.insert(0, '/mnt/data/DV/work/reverse_lut')
import input_exact_v2 as E2
spec = importlib.util.spec_from_file_location('E1', '/mnt/data/DV/work/v1_2/p0_3a_input/input_exact.py')
E1 = importlib.util.module_from_spec(spec); spec.loader.exec_module(E1)
import cm_offline_tone as T
import cm_offline_lut as L

def read_tif(path):
    d = open(path, 'rb').read(); ifd = struct.unpack('<I', d[4:8])[0]
    n = struct.unpack('<H', d[ifd:ifd+2])[0]; tags = {}
    for i in range(n):
        o = ifd + 2 + i*12; tag, typ, cnt, val = struct.unpack('<HHII', d[o:o+12]); tags[tag] = (typ, cnt, val)
    w, h = tags[256][2], tags[257][2]
    return np.frombuffer(d, dtype='<u2', offset=8, count=w*h*3).reshape(h, w, 3)

cases = json.load(open('inputs/review_cases.json'))['cases']
capA = np.load('data/cap_a/a_full_planes.npy')[:, :64]
refN = read_tif('out/refNeutral.tif')[0]
refL = read_tif('out/refLift.tif')[0]
lut, _ = L.load_lut()
pL = T.CM29Params(slope=0.8, offset=0.2, power=1.0/1.2, chroma_weight=0.0, edge_weight=1.0)

def run(ref, p, label):
    outs = {}
    for tag in ['v2', 'old', 'cap']:
        out = np.zeros((64, 3), np.int64)
        for x, c in enumerate(cases):
            if tag == 'cap':
                ipt = (capA[0, x], capA[1, x], capA[2, x])
            else:
                ipt = (E2 if tag == 'v2' else E1).rgb16_to_ipt(c['rgb16'])
            If, Pf, Tf = T.tone_map(*ipt, p)
            P_s, T_s, ip, Ee, gain, scale = L.post_tone_pt(float(ipt[1]), float(ipt[2]), float(ipt[0]),
                chroma_weight=p.chroma_weight, edge_weight=p.edge_weight, slope=p.slope, offset=p.offset,
                power=p.power, i_post=float(If))
            out[x] = L.sample_rgb_u16(lut, ip, P_s, T_s)
        d = out - ref.astype(np.int64)
        nz = int((np.abs(d).max(axis=1) > 0).sum())
        rec = {'max_lsb': int(np.abs(d).max()), 'nonzero_cases': nz,
               'max_per_channel': np.abs(d).max(axis=0).tolist(),
               'nonzero_pixels': [int(x) for x in np.where(np.abs(d).max(axis=1) > 0)[0]]}
        outs[tag] = rec
        print('%-7s %-4s max|d|=%d LSB nonzero=%d/64 per-ch=%s' % (label, tag, rec['max_lsb'], nz, rec['max_per_channel']))
        if nz:
            for x in rec['nonzero_pixels'][:8]:
                print('    x=%2d %-22s %-24s ref=%s out=%s d=%s' % (x, str(cases[x]['rgb16']), cases[x]['kind'], ref[x].tolist(), out[x].tolist(), d[x].tolist()))
    return outs

res = {'params': {'neutral': {}, 'L2': {'slope': 0.8, 'offset': 0.2, 'power': 1/1.2, 'chroma_weight': 0.0, 'edge_weight': 1.0}},
       'refs': {'neutral_sha256': 'ebefe380ee598600f4fc08c65a4edd4ab42cbf3e0596ba253be74a6aec711f8e',
                'lift_sha256': '11775cc2fe5ed69e10ab93805c3ef4ba3aae114c250a834a19206805884a6604'}}
print('=== neutral XML ==='); res['neutral'] = run(refN, T.CM29Params(), 'neutral')
print('=== L2 lift=0.4 gain=0 gamma=0.4 XML ==='); res['L2'] = run(refL, pL, 'L2')
json.dump(res, open('data/e2e.json', 'w'), indent=1)
