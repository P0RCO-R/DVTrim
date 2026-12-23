#!/usr/bin/env python3
"""Verify input_exact.py against the GDB register traces (c, bracket, index, z).

Traces:
  data/trace_corr.json : 0x7ffff7787d30 (S corr: c=xmm14, brk=xmm16/xmm26, ebp=idx)
                         0x7ffff7787d99 (L corr: c=xmm12, brk=xmm0/xmm31, ebx=idx)
                         0x7ffff77881e3 (z: xmm0=S, xmm1=L, xmm2=M)
  data/trace_m.json    : 0x7ffff7788199 (M corr: c=xmm13, brk=xmm16/xmm15, eax=idx)
"""
import json, sys, numpy as np
sys.path.insert(0, '/mnt/data/DV/work/v1_2/p0_3a_input')
import input_exact as E
F32 = np.float32

tc = json.load(open('data/trace_corr.json'))
tm = json.load(open('data/trace_m.json'))
rS = tc['rec']['0x7ffff7787d30'][:64]
rL = tc['rec']['0x7ffff7787d99'][:64]
rz = tc['rec']['0x7ffff77881e3'][:64]
rM = tm['rec']['0x7ffff7788199'][:64]
cases = json.load(open('inputs/cases.json'))['cases']

def internals(c):
    r, g, b = (F32(F32(int(v))*F32(1/65535)) for v in c)
    R, G, B = E._decode_pq(r), E._decode_pq(g), E._decode_pq(b)
    Z = E.fma(F32(E.RGB2XYZ[8]), B, F32(F32(E.RGB2XYZ[5])*G))
    X = E.fma(F32(E.RGB2XYZ[6]), B, E.fma(F32(E.RGB2XYZ[0]), R, F32(F32(E.RGB2XYZ[3])*G)))
    Y = E.fma(F32(E.RGB2XYZ[7]), B, E.fma(F32(E.RGB2XYZ[4]), G, F32(F32(E.RGB2XYZ[1])*R)))
    L = E.fma(F32(E.XYZ2LMS[3]), Y, E.fma(F32(E.XYZ2LMS[0]), X, F32(F32(E.XYZ2LMS[6])*Z)))
    M = E.fma(F32(E.XYZ2LMS[4]), Y, F32(F32(F32(E.XYZ2LMS[1])*X)+F32(F32(E.XYZ2LMS[7])*Z)))
    S = F32(F32(E.XYZ2LMS[8])*Z)
    return L, M, S

def refine(cc):
    """Return (z, idx, lo, hi, j) for channel c."""
    c = F32(min(max(float(cc), 0.0), 10000.0))
    x = E.fma(F32(8), c, F32(1)); u = F32(E.fast_ln(x)*F32(83.4796219))
    j0 = int(np.trunc(u)); fr = F32(u-F32(j0)); j0 = max(0, min(j0, 942))
    z0 = E.fma(F32(E.LUT1[j0+1]-E.LUT1[j0]), fr, E.LUT1[j0])
    j = int(np.trunc(z0))
    L2 = lambda k: F32(E.LUT2[max(0, min(k, 1024))])
    a = L2(j); b = L2(j+1)
    if c <= a: idx, lo, hi = j-1, L2(j-1), a
    elif c > b: idx, lo, hi = j+1, b, L2(j+2)
    else: idx, lo, hi = j, a, b
    return float(E.nonlinearity(cc)), idx, float(lo), float(hi), j

maxc = maxb = maxz = 0.0
idx_mis = 0
for x, case in enumerate(cases):
    L, M, S = internals(case['rgb16'])
    for ch, cc, rec, lo_r, hi_r, c_r, idx in [
            ('S', S, rS[x], 'xmm16', 'xmm26', 'xmm14', rS[x]['gpr']['ebp']),
            ('L', L, rL[x], 'xmm0', 'xmm31', 'xmm12', rL[x]['gpr']['ebx']),
            ('M', M, rM[x], 'xmm16', 'xmm15', 'xmm13', rM[x]['gpr']['eax'])]:
        z, mi, lo, hi, j = refine(cc)
        ccl = float(F32(min(max(float(cc), 0.0), 10000.0)))
        maxc = max(maxc, abs(ccl - rec['xmm'][c_r][0]))
        maxb = max(maxb, abs(lo - rec['xmm'][lo_r][0]), abs(hi - rec['xmm'][hi_r][0]))
        if (mi & 0xffffffff) != (idx & 0xffffffff): idx_mis += 1
    zL, zM, zS = rz[x]['xmm']['xmm1'][0], rz[x]['xmm']['xmm2'][0], rz[x]['xmm']['xmm0'][0]
    maxz = max(maxz, abs(zL-float(E.nonlinearity(L))), abs(zM-float(E.nonlinearity(M))),
               abs(zS-float(E.nonlinearity(S))))
print('max |clamped c trace - model| =', maxc)
print('max |bracket trace - model|   =', maxb)
print('max |z trace - model|         =', maxz)
print('final idx mismatches (192 channel-cases) =', idx_mis)
