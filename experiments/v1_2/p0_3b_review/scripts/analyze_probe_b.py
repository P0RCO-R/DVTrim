#!/usr/bin/env python3
"""Determine effective kernel-B fast_ln even/odd polynomial from live capture."""
import json, numpy as np
F32 = np.float32
def fma(a,b,c): return F32(np.float64(F32(a))*np.float64(F32(b))+np.float64(F32(c)))
def poly_old(t2):
    p = fma(0.117939234, t2, -0.16862005)
    p = fma(p, t2, -0.249912113)
    p = fma(p, t2, -0.500001073)
    return p
def poly_A(t2):
    a0 = F32(F32(-0.16862005) - F32(F32(0.117939234)*t2))
    p = fma(a0, t2, -0.249912113)
    p = fma(p, t2, -0.500001073)
    return p
def poly_Bdec(t2):
    # vfmsub213: p = 0.117939234*t2 - (-0.16862005)
    p = fma(0.117939234, t2, 0.16862005)
    # vfnmadd213: p = -(p*t2) + (-0.249912113)
    p = F32(-F32(fma(p, t2, 0.0)) + F32(-0.249912113))
    p = fma(p, t2, -0.500001073)
    return p
def odd_old(t2):
    p = fma(0.0511197634, t2, 0.149719939)
    p = fma(p, t2, 0.199806675)
    p = fma(p, t2, 0.333334357)
    p = fma(p, t2, 1.0)
    return p
def odd_A(t2):
    P = fma(0.0511197634, t2, 0.149719939); Pt2 = F32(P*t2)
    d1 = F32(Pt2 + F32(0.199806675))
    p = fma(d1, t2, 0.333334357)
    p = fma(p, t2, 1.0)
    return p
d = json.load(open('data/probe_b.json'))['rec']
print('hits', len(d), 'lanes', len(d[0]['t']))
for name, fn in [('old', poly_old), ('A', poly_A), ('Bdec', poly_Bdec)]:
    ok = tot = 0
    for r in d:
        for i in range(8):
            t2 = F32(r['t2'][i]); pe = F32(r['poly_even'][i])
            tot += 1
            if F32(fn(t2)) == pe: ok += 1
    print('even poly %-5s matches %d/%d' % (name, ok, tot))
for name, fn in [('old', odd_old), ('A', odd_A)]:
    ok = tot = 0
    for r in d:
        for i in range(8):
            t2 = F32(r['t2'][i]); po = F32(r['poly_odd'][i])
            tot += 1
            if F32(fn(t2)) == po: ok += 1
    print('odd  poly %-5s matches %d/%d' % (name, ok, tot))
# show a few values
r = d[0]
for i in range(4):
    t2 = F32(r['t2'][i])
    print('lane %d t=%.9g t2=%.9g cap_even=%.9g old=%.9g A=%.9g Bdec=%.9g' % (i, r['t'][i], t2, r['poly_even'][i], poly_old(t2), poly_A(t2), poly_Bdec(t2)))
json.dump({'even_match': {n: sum(1 for r in d for i in range(8) if F32(fn(F32(r['t2'][i]))) == F32(r['poly_even'][i])) for n, fn in [('old', poly_old), ('A', poly_A), ('Bdec', poly_Bdec)]},
           'odd_match': {n: sum(1 for r in d for i in range(8) if F32(fn(F32(r['t2'][i]))) == F32(r['poly_odd'][i])) for n, fn in [('old', odd_old), ('A', odd_A)]},
           'n': len(d)*8}, open('data/probe_b_analysis.json', 'w'), indent=1)
