#!/usr/bin/env python3
"""End-to-end RGB16 check: input_exact (A) + confirmed tone/LUT stage (B) vs cm_offline."""
import json, sys, numpy as np
sys.path.insert(0, '/mnt/data/DV/work/v1_2/p0_3a_input')
sys.path.insert(0, '/mnt/data/DV/work/reverse_tone')
import input_exact as E
import cm_offline_tone as T
import struct

def read_tif(path):
    d = open(path, 'rb').read()
    ifd = struct.unpack('<I', d[4:8])[0]
    n = struct.unpack('<H', d[ifd:ifd+2])[0]
    tags = {}
    for i in range(n):
        o = ifd+2+i*12
        tag, typ, cnt, val = struct.unpack('<HHII', d[o:o+12])
        tags[tag] = (typ, cnt, val)
    w, h = tags[256][2], tags[257][2]
    return np.frombuffer(d, dtype='<u2', offset=8, count=w*h*3).reshape(h, w, 3)

cases = json.load(open('inputs/cases.json'))['cases']
ref = read_tif('out/cases_out.tif')[0]           # row 0 = 64 cases
A = np.load('data/a_row0_planes.npy')            # captured pre-tone IPT
lut = T.load_gamut_lut()
p = T.CM29Params()
out_model = np.zeros((64, 3), dtype=np.int64)
out_capA = np.zeros((64, 3), dtype=np.int64)
for x, c in enumerate(cases):
    # full model: exact A + tone module B
    ipt = E.rgb16_to_ipt(c['rgb16'])
    If, Pf, Tf = T.tone_map(*ipt, p)
    rgb = T.lut_sample(lut, If, Pf, Tf)
    out_model[x] = [int(np.clip(np.round(float(v)*65535.0), 0, 65535)) for v in rgb]
    # captured A + tone module B (isolates B stage)
    If2, Pf2, Tf2 = T.tone_map(A[0, x], A[1, x], A[2, x], p)
    rgb2 = T.lut_sample(lut, If2, Pf2, Tf2)
    out_capA[x] = [int(np.clip(np.round(float(v)*65535.0), 0, 65535)) for v in rgb2]

dm = out_model - ref.astype(np.int64)
dc = out_capA - ref.astype(np.int64)
print('full model (exact A + tone module B) vs cm_offline: max|d|', np.abs(dm).max(), 'nonzero pixels', int((np.abs(dm).max(axis=1)>0).sum()))
print('captured A + tone module B vs cm_offline: max|d|', np.abs(dc).max(), 'nonzero pixels', int((np.abs(dc).max(axis=1)>0).sum()))
for x in range(64):
    if np.abs(dm[x]).max() > 0 or np.abs(dc[x]).max() > 0:
        print(x, cases[x]['rgb16'], 'ref', ref[x].tolist(), 'model', out_model[x].tolist(), 'd', dm[x].tolist(), '| capA', out_capA[x].tolist(), 'dc', dc[x].tolist())
