#!/usr/bin/env python3
"""Independently check the captured LUT0/LUT1/LUT2 tables against PQ formulas."""
import json, numpy as np
D='data/'
l0=np.load(D+'lut0.npy').astype(np.float64)
l1=np.load(D+'lut1.npy').astype(np.float64)
l2=np.load(D+'lut2.npy').astype(np.float64)
m1=2610/16384; m2=2523/4096*128; c1=3424/4096; c2=2413/4096*32; c3=2392/4096*32
def eotf(e):
    p=np.power(np.maximum(e,0),1/m2)
    return 10000.0*np.power(np.maximum(p-c1,0)/(c2-c3*p),1/m1)
def oetf(y):
    p=np.power(np.maximum(y,0),m1)
    return np.power((c1+c2*p)/(1+c3*p),m2)
i0=np.arange(len(l0)); ref0=eotf(i0*1.1/1024)
i1=np.arange(len(l1)); ref1=930.909058*oetf((np.exp(i1/83.4796219)-1)/8)
i2=np.arange(len(l2)); ref2=eotf(i2*1.1/1024)
def rel(a,b):
    d=np.abs(a-b); den=np.maximum(np.abs(b),1e-12)
    return d/den
def report(name, tab, ref, claimed_n):
    r=rel(tab,ref)
    # last index with rel error < 1e-5 (formula match)
    good=np.where(r<1e-5)[0]
    print(f'{name}: claimed valid {claimed_n}; indices matching formula (rel<1e-5): {good.min()}..{good.max()} count={len(good)}')
    print(f'   rel err 0..{claimed_n-1}: max={r[:claimed_n].max():.3e}  at idx {int(np.argmax(r[:claimed_n]))}')
    if len(tab)>claimed_n:
        for k in range(claimed_n, min(claimed_n+5,len(tab))):
            print(f'   {name}[{k}] = {tab[k]!r}  formula={ref[k]!r}  rel={r[k]:.3e}')
report('LUT0',l0,ref0,932)
report('LUT1',l1,ref1,944)
report('LUT2',l2,ref2,1025)
# LUT0 vs LUT2 overlap
print('LUT0 vs LUT2 [0:932] max abs diff =', np.abs(l0[:932]-l2[:932]).max())
print('LUT0[930..933]', l0[930:934].tolist())
print('LUT1[0]', l1[0], 'LUT1[942..946]', l1[942:947].tolist())
print('LUT2[0..3]', l2[0:4].tolist(), 'LUT2[1023..1026]', l2[1023:1027].tolist())
print('LUT1[943]=',l1[943],' formula=',ref1[943],' rel=',rel(l1,ref1)[943])
print('LUT1[944]=',l1[944],' formula=',ref1[944],' rel=',rel(l1,ref1)[944])
# exact formula variants
print('LUT0[0:3]',l0[0:3].tolist(),'ref',ref0[0:3].tolist())
json.dump({'lut0_valid':932,'lut1_valid':944,'lut2_valid':1025,
 'lut0_max_rel_0_931':float(rel(l0,ref0)[:932].max()),
 'lut1_max_rel_0_943':float(rel(l1,ref1)[:944].max()),
 'lut2_max_rel_0_1024':float(rel(l2,ref2)[:1025].max()),
 'lut0_932':float(l0[932]),'lut1_944':float(l1[944]),'lut2_1025':float(l2[1025]),
 'lut0_vs_lut2_overlap_maxabs':float(np.abs(l0[:932]-l2[:932]).max())},
 open(D+'lut_check.json','w'),indent=1)
