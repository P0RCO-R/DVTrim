#!/usr/bin/env python3
"""Analyse 64x64 fallback probe capture (64 columns, 3 channels).

Reconstruct per-channel c, frac(u) (JIT), z, z0 and test the rule:
    fallback iff frac(u) <= 1e-4  OR  frac(u) >= 0.9999
Also quantifies: (a) whether z == z0 exactly at fallback, (b) the magnitude
of choosing z0 vs LUT2 reverse, (c) distances of frac to the thresholds.
"""
import json, math
import numpy as np

ROOT = __file__.rsplit('/',2)[0]
F = np.float32

def fma(a,b,c): return F(np.float64(a)*np.float64(b)+np.float64(c))

THI = F(1e-4); THH = F(0.9999)

def load():
    st = json.load(open(ROOT+'/data/probe_state.json'))
    pr = json.load(open(ROOT+'/data/fallback_probe.json'))['cases']
    l1 = np.load(ROOT+'/data/probe_lut1.npy').astype(F)
    l2 = np.load(ROOT+'/data/probe_lut2.npy').astype(F)
    tr = {r['x']: r for r in st['trace_7d30']}
    tr58 = {r['x']: r for r in st['trace_7d58']}
    trz = {r['x']: r for r in st['trace_81e3']}
    return tr, tr58, trz, pr, l1, l2

def infer_j0(c, frac):
    x = F(1.0) + F(8.0)*F(c)
    ut = math.log(float(x)) * 83.4796219
    return int(round(ut - float(frac)))

def main():
    tr, tr58, trz, pr, l1, l2 = load()
    # determine register -> channel mapping using z trace first
    rows = []
    for i in range(64):
        r = tr[i]; z = trz[i]
        # 0x81e3: xmm1=L z, xmm2=M z, xmm0=S z  (verified by model on mixed cases)
        spec = [('L', r['xmm']['xmm12'][0], r['xmm']['xmm19'][0], z['xmm']['xmm1'][0]),
                ('M', r['xmm']['xmm13'][0], r['xmm']['xmm15'][0], z['xmm']['xmm2'][0]),
                ('S', r['xmm']['xmm14'][0], r['xmm']['xmm19'][1], z['xmm']['xmm0'][0])]
        for nm, c, fr, zt in spec:
            j0 = infer_j0(c, fr)
            z0 = fma(F(l1[j0+1]-l1[j0]), F(fr), F(l1[j0]))
            pred = (F(fr) <= THI) or (F(fr) >= THH)
            obs = (float(zt) == float(z0))
            rows.append(dict(x=i, ch=nm, rgb16=pr[i]['rgb16'], c=float(c), frac=float(fr),
                             j0=j0, z0=float(z0), z=float(zt), pred_fallback=bool(pred),
                             observed_fallback=bool(obs)))
    # verify: for non-fallback, z==z0 should be false
    mism=[r for r in rows if r['pred_fallback']!=r['observed_fallback']]
    agree=len(rows)-len(mism)
    print('channels', len(rows), 'rule agreement', agree, '/', len(rows))
    print('mismatches:', mism[:8])
    # fraction distributions at/away from boundaries
    # distance to nearest threshold measured as ULP distance of float32 frac to the f32 constant
    def ulpd(a,b):
        return int(abs(int(np.float32(a).view(np.uint32)) - int(np.float32(b).view(np.uint32))))
    print('\nclosest 30 channels (frac, ulp-to-threshold, fallback bits):')
    for r in sorted(rows, key=lambda r: min(ulpd(r['frac'], THI) if r['frac']<0.5 else 10**9,
                                               ulpd(r['frac'], THH) if r['frac']>=0.5 else 10**9))[:30]:
        print('x=%2d %s frac=%.12g ulp=%d pred=%s obs=%s z=%.9g z0=%.9g' % (
            r['x'], r['ch'], r['frac'],
            ulpd(r['frac'], THI) if r['frac']<0.5 else ulpd(r['frac'], THH),
            r['pred_fallback'], r['observed_fallback'], r['z'], r['z0']))
    # also check: did the code always fall back on exact frac==0 / c==0?
    print('\nfrac==0 rows:', [(r['x'],r['ch'],r['z'],r['z0'],r['observed_fallback']) for r in rows if r['frac']==0.0])
    # impact magnitude if taking z0 instead of reverse (only for fallback rows)
    # compute reverse z from c and z0 bracket exactly as the model does (float32)
    def l2k(k): return F(l2[max(0,min(k,1024))])
    def rev(c,z0):
        j=int(np.trunc(float(z0)))
        a,b=l2k(j),l2k(j+1)
        if c <= a: idx,lo,hi=j-1,l2k(j-1),a
        elif c > b: idx,lo,hi=j+1,b,l2k(j+2)
        else: idx,lo,hi=j,a,b
        if idx<0 or idx>=1024: return float(z0)
        den=F(hi-lo); fr=F(F(c-lo)/den) if den!=0 else F(0.0)
        return float(F(min(max(float(F(idx)+fr),0.0),1024.0)))
    diffs=[]
    for r in rows:
        if r['observed_fallback']:
            zv=rev(F(r['c']),F(r['z0']))
            diffs.append(abs(zv-r['z']))
    print('\nfallback rows:',sum(r['observed_fallback'] for r in rows),'max|z_reverse - z0| =',max(diffs) if diffs else None)
    print('implied max|dI| ~ s*0.4*dz =', (0.0010742187732830644*0.4)*(max(diffs) if diffs else 0))
    json.dump({'agree':agree,'total':len(rows),'rows':rows,
               'max_reverse_minus_z0':(max(diffs) if diffs else 0)},
              open(ROOT+'/data/probe_analysis.json','w'), indent=1)

if __name__=='__main__':
    main()
