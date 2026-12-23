#!/usr/bin/env python3
"""Full 65536-neutral-code boundary analysis.

Inputs (all produced in this dir):
  scan_frac.npy  [131072,4]  pix, xmm19[0]=frac_L, xmm19[1]=frac_S, xmm15[0]=frac_M
  scan_z.npy     [131072,4]  pix, xmm0=z_S, xmm1=z_L, xmm2=z_M
  probe_lut1.npy, probe_lut2.npy
Outputs: data/scan_full_analysis.json
"""
import json, math
import numpy as np

ROOT = __file__.rsplit('/',2)[0]
F = np.float32

def fma(a,b,c): return F(np.float64(a)*np.float64(b)+np.float64(c))

def load_scan():
    ff = np.load(ROOT+'/data/scan_frac.npy'); zz = np.load(ROOT+'/data/scan_z.npy')
    df = {}; dz = {}
    for r in ff: df.setdefault(int(r[0]), r[1:4])
    for r in zz: dz.setdefault(int(r[0]), r[1:4])
    return df, dz

def main():
    import importlib.util
    spec = importlib.util.spec_from_file_location('fp', ROOT+'/scripts/find_probe_codes.py')
    fp = importlib.util.module_from_spec(spec); spec.loader.exec_module(fp)
    l1 = np.load(ROOT+'/data/probe_lut1.npy'); l2 = np.load(ROOT+'/data/probe_lut2.npy')
    df, dz = load_scan()
    # channel lane mapping (verified on mixed probe):
    #  frac tuple idx: 0=L, 1=S, 2=M
    #  z tuple idx:    0=S, 1=L, 2=M
    lane = {'L': (0,1), 'S': (1,0), 'M': (2,2)}
    THI = float(F(1e-4)); THH = float(F(0.9999))
    out = {'thresholds_f32': {'1e-4': THI, '0.9999': THH,
                              '1e-4_hex': hex(int(F(1e-4).view(np.uint32))),
                              '0.9999_hex': hex(int(F(0.9999).view(np.uint32))) }}
    per = {k: {'n':0,'fb':0,'agree':0,'flip_true':0,'flip_model':0,'max_abs_u_err':0.0,
               'sum_abs_u_err':0.0,'sum_u_err':0.0, 'max_abs_u_err_model':0.0} for k in lane}

    # for speed precompute per-channel c (from find_probe_codes.neutral_lms = decode_pq->XYZ->LMS without fast_ln)
    import sys
    sys.path.insert(0, ROOT+'/../cm_input_kernel_audit/scripts')
    import audit_model as AM   # for fast_ln (audit model)
    errs = {k: [] for k in lane}
    for code in range(65536):
        L, M, S = fp.neutral_lms(code)
        cs = {'L': L, 'M': M, 'S': S}
        for nm,(fi,zi) in lane.items():
            fr = float(df[code][fi]); z = float(dz[code][zi]); c = F(cs[nm])
            x = F(1.0) + F(8.0)*c
            ut = math.log(float(x))*83.4796219
            j0 = int(round(ut - fr)); ujit = j0 + fr
            e = ujit - ut
            errs[nm].append(e)
            uref = float(F(F(math.log(float(x)))*F(83.4796219)))
            fref = uref - math.floor(uref)
            um = float(F(AM.fast_ln(x)*F(83.4796219))); fm = um - math.floor(um)
            pred = (fr <= THI) or (fr >= THH)
            btrue = (fref <= THI) or (fref >= THH)
            bmodel = (fm <= THI) or (fm >= THH)
            per[nm]['n'] += 1
            per[nm]['fb'] += int(pred)
            per[nm]['flip_true'] += int(pred != btrue)
            per[nm]['flip_model'] += int(pred != bmodel)
            per[nm]['max_abs_u_err'] = max(per[nm]['max_abs_u_err'], abs(e))
            per[nm]['sum_abs_u_err'] += abs(e)
            per[nm]['sum_u_err'] += e
            per[nm]['max_abs_u_err_model'] = max(per[nm]['max_abs_u_err_model'], abs(um-ujit))
    for nm in per:
        per[nm]['mean_abs_u_err'] = per[nm]['sum_abs_u_err']/per[nm]['n']
        per[nm]['mean_u_err'] = per[nm]['sum_u_err']/per[nm]['n']
        del per[nm]['sum_abs_u_err']; del per[nm]['sum_u_err']
        per[nm]['q99_abs_u_err'] = float(np.quantile(np.abs(errs[nm]),0.99))
    out['per_channel'] = per

    # nearest below/above threshold per channel (both directions)
    near = {}
    for nm,(fi,zi) in lane.items():
        fr = np.array([df[c][fi] for c in range(65536)], dtype=np.float32)
        a = {'low_closest_fallback': None, 'low_closest_nonfallback': None,
             'high_closest_fallback': None, 'high_closest_nonfallback': None}
        idxfb = np.where(fr <= THI)[0]
        idxnfb = np.where(fr > THI)[0]
        i = idxfb[np.argmax(fr[idxfb])]; a['low_closest_fallback'] = {'code': int(i), 'frac': float(fr[i])}
        j = idxnfb[np.argmin(fr[idxnfb])]; a['low_closest_nonfallback'] = {'code': int(j), 'frac': float(fr[j])}
        idxfb = np.where(fr >= THH)[0]; idxnfb = np.where(fr < THH)[0]
        i = idxfb[np.argmin(fr[idxfb])]; a['high_closest_fallback'] = {'code': int(i), 'frac': float(fr[i])}
        j = idxnfb[np.argmax(fr[idxnfb])]; a['high_closest_nonfallback'] = {'code': int(j), 'frac': float(fr[j])}
        a['min_abs_dist_low'] = float(np.abs(fr - THI).min())
        a['min_abs_dist_high'] = float(np.abs(fr - THH).min())
        a['n_eq_low'] = int((fr == THI).sum()); a['n_eq_high'] = int((fr == THH).sum())
        near[nm] = a
    out['nearest_threshold_neighbours'] = near

    # list of codes where true-ln classification differs from JIT
    flips = []
    for code in range(65536):
        L,_,_ = fp.neutral_lms(code)
        fr = float(df[code][0]); c=F(L); x=F(1.0)+F(8.0)*c
        ut = math.log(float(x))*83.4796219
        fref = ut - math.floor(ut)
        pred = (fr <= THI) or (fr >= THH); btrue = (fref <= THI) or (fref >= THH)
        if pred != btrue: flips.append({'code': code, 'jit_frac': fr, 'true_frac': fref})
    out['flips_true_vs_jit'] = flips

    # classify mismatch counts vs captured z for variants (z-level)
    # variant A: audit model pipeline (fast_ln + idx<0 rule) ; variant B: fast_ln + frac rule
    def nl_fastln_rule(cc, rule):
        c=F(min(max(float(cc),0.0),10000.0)); c=F(abs(c))
        x=AM.fma(F(8.0),c,F(1.0)); u=F(AM.fast_ln(x)*F(83.4796219))
        j0=int(np.trunc(u)); fr=F(u-F(j0)); j0=max(0,min(j0,942))
        z0=AM.fma(F(AM.LUT1[j0+1]-AM.LUT1[j0]),fr,AM.LUT1[j0])
        if rule=='frac' and (float(fr)<=float(F(1e-4)) or float(fr)>=float(F(0.9999))):
            return float(z0)
        j=int(np.trunc(z0)); L2=lambda k: F(AM.LUT2[max(0,min(k,1024))])
        a,b=L2(j),L2(j+1)
        if c<=a: idx,lo,hi=j-1,L2(j-1),a
        elif c>b: idx,lo,hi=j+1,b,L2(j+2)
        else: idx,lo,hi=j,a,b
        if rule=='idx' and (idx<0 or idx>=1024): return float(z0)
        if idx<0 or idx>=1024: return float(z0)
        den=F(hi-lo); frac=F(F(c-lo)/den) if den!=0 else F(0.0)
        return float(F(min(max(float(F(idx)+frac),0.0),1024.0)))
    out['model_vs_capture_z'] = {}
    for rule in ['idx','frac']:
        mx=0.0; nz=0
        for code in range(0,65536,7):   # stride 7 sample to keep script quick
            L,M,S = fp.neutral_lms(code)
            for nm,c in zip(['L','M','S'],[L,M,S]):
                p = nl_fastln_rule(c, rule)
                zt = float(dz[code][lane[nm][1]])
                d=abs(p-zt)
                if d>0: nz+=1
                mx=max(mx,d)
        out['model_vs_capture_z'][rule] = {'sample_stride':7, 'n_channels':len(range(0,65536,7))*3,
                                           'nonzero':nz, 'max_abs':mx}
    json.dump(out, open(ROOT+'/data/scan_full_analysis.json','w'), indent=1)
    print(json.dumps(out['per_channel'], indent=1))
    print('flips_true_vs_jit', out['flips_true_vs_jit'])
    print('nearest', json.dumps(out['nearest_threshold_neighbours'], indent=1))
    print('model vs capture', out['model_vs_capture_z'])

if __name__ == '__main__':
    main()
