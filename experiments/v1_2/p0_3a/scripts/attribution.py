#!/usr/bin/env python3
"""Attribute the residual of the old tone model: LUT1-direct vs LUT2-inverse,
rounded vs exact matrix constants."""
import json, sys, numpy as np
sys.path.insert(0, '/mnt/data/DV/work/v1_2/p0_3a_input')
import input_exact as E
F32 = np.float32
cases = json.load(open('inputs/cases.json'))['cases']
A = np.load('data/a_row0_planes.npy').astype(np.float64)

# rounded matrix constants used by the previous tone model
RGB_R = (F32(0.636958), F32(0.2627), F32(0.0), F32(0.144617), F32(0.677998), F32(0.028073),
         F32(0.168881), F32(0.059302), F32(1.060985))
XYZ_R = (F32(0.400238), F32(-0.226298), F32(0.0), F32(0.707593), F32(1.165316), F32(0.0),
         F32(-0.080806), F32(0.045701), F32(0.918225))

def nl_lut1(c):
    c = F32(min(max(float(c), 0.0), 10000.0))
    x = E.fma(F32(8), c, F32(1)); u = F32(E.fast_ln(x)*F32(83.4796219))
    j = int(np.trunc(u)); fr = F32(u-F32(j)); j = max(0, min(j, 942))
    return E.fma(F32(E.LUT1[j+1]-E.LUT1[j]), fr, E.LUT1[j])

def model(rgb, lut1_direct=False, rounded=False):
    r, g, b = (F32(F32(int(v))*F32(1/65535)) for v in rgb)
    R, G, B = E._decode_pq(r), E._decode_pq(g), E._decode_pq(b)
    M_ = RGB_R if rounded else E.RGB2XYZ
    Z = E.fma(F32(M_[8]), B, F32(F32(M_[5])*G))
    X = E.fma(F32(M_[6]), B, E.fma(F32(M_[0]), R, F32(F32(M_[3])*G)))
    Y = E.fma(F32(M_[7]), B, E.fma(F32(M_[4]), G, F32(F32(M_[1])*R)))
    N_ = XYZ_R if rounded else E.XYZ2LMS
    L = E.fma(F32(N_[3]), Y, E.fma(F32(N_[0]), X, F32(F32(N_[6])*Z)))
    M = E.fma(F32(N_[4]), Y, F32(F32(F32(N_[1])*X)+F32(F32(N_[7])*Z)))
    S = F32(F32(N_[8])*Z)
    if lut1_direct:
        Lp, Mp, Sp = nl_lut1(L), nl_lut1(M), nl_lut1(S)
    else:
        Lp, Mp, Sp = E.nonlinearity(L), E.nonlinearity(M), E.nonlinearity(S)
    P = E.fma(E._M4, Mp, E.fma(E._M3, Lp, F32(E._M5*Sp)))
    T = E.fma(E._M7, Mp, E.fma(E._M6, Lp, F32(E._M8*Sp)))
    I = E.fma(E._M1, Mp, E.fma(E._M0, Lp, F32(E._M2*Sp)))
    return F32(I), F32(P), F32(T)

variants = {
    'LUT1-direct + rounded consts (old tone model)': (True, True),
    'LUT1-direct + exact consts': (True, False),
    'LUT2-inverse + rounded consts': (False, True),
    'LUT2-inverse + exact consts (this model)': (False, False),
}
for name, (ld, rd) in variants.items():
    res = []
    for x, c in enumerate(cases):
        m = model(c['rgb16'], ld, rd)
        res.append([float(A[k, x]-m[k]) for k in range(3)])
    res = np.array(res)
    print(f'{name}: max|d| per plane {np.abs(res).max(axis=0)}  max overall {np.abs(res).max():.3e}')
