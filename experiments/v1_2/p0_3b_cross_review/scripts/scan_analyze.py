#!/usr/bin/env python3
"""Analyse the full 65536 neutral-code scan (256x256? no: 1024x64) x GDB capture.
Validates the fallback rule per channel over ALL neutral 16-bit codes.
"""
import json, math, numpy as np

ROOT = __file__.rsplit('/',2)[0]
F = np.float32

def fma(a,b,c): return F(np.float64(a)*np.float64(b)+np.float64(c))

def main():
    ff = np.load(ROOT+'/data/scan_frac.npy'); zz = np.load(ROOT+'/data/scan_z.npy')
    l1 = np.load(ROOT+'/data/probe_lut1.npy'); l2 = np.load(ROOT+'/data/probe_lut2.npy')
    df = {}; dz = {}
    for r in ff: df.setdefault(int(r[0]), r[1:4])
    for r in zz: dz.setdefault(int(r[0]), r[1:4])
    # use audit model (no fast_ln path) for c values only — c depends on decode_pq/matrices which are established.
    import importlib.util
    spec = importlib.util.spec_from_file_location('fp', ROOT+'/scripts/find_probe_codes.py')
    fp = importlib.util.module_from_spec(spec); spec.loader.exec_module(fp)
    chs = {'L': (0,1), 'S': (1,0), 'M': (2,2)}
    stats = {k: {'unamb':0,'agree':0,'coincide':0} for k in chs}
    for code in range(65536):
        L,M,S = fp.neutral_lms(code); cs = {'L':L,'M':M,'S':S}
        for nm,(fi,zi) in chs.items():
            fr = float(df[code][fi]); z = float(dz[code][zi]); c = F(cs[nm])
            x = F(1.0) + F(8.0)*c; ut = math.log(float(x))*83.4796219
            j0 = int(round(ut-fr))
            z0 = fma(F(l1[j0+1]-l1[j0]), F(fr), F(l1[j0]))
            # LUT2 inverse computation
            j = int(np.trunc(float(z0)))
            l2k = lambda k: F(l2[max(0,min(k,1024))])
            a,b = l2k(j), l2k(j+1)
            if c<=a: idx,lo,hi = j-1,l2k(j-1),a
            elif c>b: idx,lo,hi = j+1,b,l2k(j+2)
            else: idx,lo,hi = j,a,b
            den = F(hi-lo); fr2 = F(F(c-lo)/den) if den!=0 else F(0.0)
            zinv = float(F(min(max(float(F(idx)+fr2),0.0),1024.0)))
            if float(z0)==zinv:
                stats[nm]['coincide']+=1; continue
            pred = (fr <= float(F(1e-4))) or (fr >= float(F(0.9999)))
            obs = (z == float(z0))
            stats[nm]['unamb']+=1
            if pred==obs: stats[nm]['agree']+=1
            else: print('MISMATCH', code, nm, fr, pred, obs, z, float(z0), zinv)
    print(json.dumps(stats, indent=1))
    json.dump(stats, open(ROOT+'/data/scan_rule_stats.json','w'), indent=1)

if __name__ == '__main__':
    main()
