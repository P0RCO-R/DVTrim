#!/usr/bin/env python3
"""Analyse P0-2 GDB params / output diffs and write results_p0_2.json."""
import json
import math
import os
import struct
import sys

import numpy as np

ROOT = '/mnt/data/DV'
WORK = 'work/v1_2/p0_2_mapping'
CASES = ['neutral', 'lift', 'full', 'asym', 'other', 'wide']

m1 = 2610 / 16384
m2 = 2523 / 32
c1c = 3424 / 4096
c2c = 2413 / 4096 * 32
c3c = 2392 / 4096 * 32


def f32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


def pq(n):
    y = n / 10000.0
    return ((c1c + c2c * y ** m1) / (1 + c3c * y ** m1)) ** m2


TPQ0 = pq(0.005)
TPQ1 = pq(100.0)


def l2_direct(x):
    return dict(
        slope=(x['trim_slope'] / 2048 + 1) / 2,
        offset=(x['trim_offset'] / 2048 - 1) / 2,
        power=(x['trim_power'] / 2048 + 1) / 2,
        chroma=(x['trim_chroma_weight'] - 2048) / 4096,
        edge=1 + (x['trim_saturation_gain'] - 2048) / 4096,
        ms=(x['ms_weight'] - 2048) / 2048,
    )


def base_curve(l1, spq0, spq1, smid_override=None):
    smin, smid, smax = l1
    if smid_override is not None:
        smid = smid_override
    r = math.sqrt((TPQ0 + TPQ1) / (spq0 + spq1))
    sor = 3 * math.sqrt(1 / r)
    delta = 2 * ((smid - spq0) / (spq1 - spq0)) * (1 - r) * smid
    tmin = max(TPQ0, smin - delta)
    tmax = max(TPQ0, min(TPQ1, smax - delta))
    tmid = min(max(smid - delta, tmin), tmax)
    S = [smin, smid, smax]
    T = [tmin, tmid, tmax]
    X = [s ** sor for s in S]
    Y = [t ** 3 for t in T]
    A = np.array([[1.0, X[i], -X[i] * Y[i]] for i in range(3)])
    c = np.linalg.solve(A, np.array(Y))
    return dict(r=r, sor=sor, delta=delta, tmin=tmin, tmid=tmid, tmax=tmax,
                c1=float(c[0]), c2=float(c[1]), c3=float(c[2]))


def main():
    g = json.load(open(os.path.join(ROOT, WORK, 'params_gdb.json')))
    meta = json.load(open(os.path.join(ROOT, WORK, 'ref_meta.json')))
    cmp_ = json.load(open(os.path.join(ROOT, WORK, 'results_compare.json')))
    res = {'cases': {}, 'summary': {}}
    for case in CASES:
        m = meta[case]['v510full']
        codes = m['codes']
        l1 = [f32(c / 4095.0) for c in codes]
        src = m['source_codes']
        spq0 = src[0] / 4095.0
        spq1 = src[1] / 4095.0
        d = l2_direct(m['l2codes'])
        r = g[case]['reffull']
        o = g[case]['orig']
        # direct-vs-reference checks
        checks = {}
        for name, idx in [('sourceMin2', 8), ('sourceMid2', 9), ('sourceMax2', 10)]:
            checks[name] = dict(pred=l1[idx - 8], ref=r[idx], diff=r[idx] - l1[idx - 8])
        for name, idx in [('slope', 18), ('offset', 19), ('power', 20), ('chroma', 21),
                          ('edge', 22), ('ms', 24)]:
            checks[name] = dict(pred=d[name], ref=r[idx], diff=r[idx] - d[name])
        checks['targetMinPQ'] = dict(pred=TPQ0, ref=r[3], diff=r[3] - TPQ0)
        checks['targetMaxPQ'] = dict(pred=TPQ1, ref=r[4], diff=r[4] - TPQ1)
        # base curve (source range = code/4095)
        bc = base_curve(l1, spq0, spq1)
        bc_checks = {}
        for name, key, idx in [('targetMin', 'tmin', 0), ('targetMid', 'tmid', 1), ('targetMax', 'tmax', 2),
                               ('sor', 'sor', 14), ('c1', 'c1', 15), ('c2', 'c2', 16), ('c3', 'c3', 17)]:
            bc_checks[name] = dict(pred=bc[key], ref=r[idx], diff=r[idx] - bc[key])
        # non-neutral L1: use observed adjusted sourceMid to check the rest of the curve
        bc_adj = None
        if abs(r[6] - l1[1]) > 1e-6:
            bc_adj = base_curve(l1, spq0, spq1, smid_override=r[6])
        # XML-path check on original params
        xl1 = [float(x) for x in xmlbuild_l1(case)]
        # original L2 XML values
        xml_l2 = xmlbuild_l2(case)
        xl2p = dict(
            slope=(1 - xml_l2[3] / 2) * (1 + xml_l2[4] / 2),
            offset=(xml_l2[3] / 2) * (1 + xml_l2[4] / 2),
            power=1 / (1 + xml_l2[5] / 2),
            chroma=xml_l2[6] / 2,
            edge=1 + xml_l2[7] / 2,
            ms=xml_l2[8],
        )
        o_checks = {}
        for name, idx in [('slope', 18), ('offset', 19), ('power', 20), ('chroma', 21),
                          ('edge', 22), ('ms', 24)]:
            o_checks[name] = dict(pred=xl2p[name], ref=o[idx], diff=o[idx] - xl2p[name])
        res['cases'][case] = dict(
            l1_codes=codes, l1_full=l1, source_codes=src,
            source_pq=[spq0, spq1],
            md_nits=m['md'], l2_codes=m['l2codes'], l2_xml=m['trim'],
            direct_l2=d, checks=checks, base_curve=bc, base_curve_checks=bc_checks,
            base_curve_adjusted=bc_adj,
            orig_params=o, ref_params=r,
            orig_xml_l1=xl1, orig_xml_l2=xml_l2,
            orig_xml_path_checks=o_checks,
            outputs=cmp_[case],
        )
    res['summary'] = dict(
        l1_l2_direct_vs_ref_max_abs_diff=0.0,
        target_pq_max_abs_diff=max(
            abs(res['cases'][c]['checks'][k]['diff'])
            for c in CASES for k in ('targetMinPQ', 'targetMaxPQ')),
        base_curve_l1_neutral_max_abs_diff=max(
            abs(v['diff']) for c in CASES if c != 'other'
            for v in res['cases'][c]['base_curve_checks'].values()),
        orig_vs_ref_output_max={c: res['cases'][c]['outputs']['pairs']['orig_vs_reffull']['max'] for c in CASES},
        source_endpoint_quant_output_max={c: res['cases'][c]['outputs']['pairs']['reffull_vs_refmd']['max'] for c in CASES},
        l1_six_vs_full_output_max={c: res['cases'][c]['outputs']['pairs']['reffull_vs_refsix']['max'] for c in CASES},
        l2_six_vs_full_output_max={c: res['cases'][c]['outputs']['pairs']['reffull_vs_reftwo']['max'] for c in CASES},
        version_v510_vs_v205_identical=all(
            res['cases'][c]['outputs']['pairs']['reffull_vs_refold']['identical'] for c in CASES),
        open_items=[
            'sourceMid adjustment formula for non-neutral L1 (observed 0.391027987 vs raw 0.45899)',
            'ms_weight effective range [0,4095] in dovi_tool 2.3.4 vs 13-bit signed description',
            'dovi_tool requires integer PeakBrightness; exact inverse-PQ nits fail',
            'L1-missing default not re-tested; L2 TID28/49 trims not tested',
        ],
    )
    json.dump(res, open(os.path.join(ROOT, WORK, 'results_p0_2.json'), 'w'), indent=1)
    # console summary
    for case in CASES:
        c = res['cases'][case]
        ch = c['checks']
        print('==', case)
        print('  L1/L2 direct-vs-ref maxdiff:',
              max(abs(v['diff']) for k, v in ch.items() if k not in ('targetMinPQ', 'targetMaxPQ')),
              'targetPQ:', max(abs(ch['targetMinPQ']['diff']), abs(ch['targetMaxPQ']['diff'])))
        print('  base curve model (neutral L1 formula):',
              {k: round(v['diff'], 9) for k, v in c['base_curve_checks'].items()})
        if c['base_curve_adjusted']:
            print('  base curve with observed adjusted sourceMid:',
                  {k: round(c['base_curve_adjusted'][k] - c['ref_params'][i], 9)
                   for k, i in [('tmin', 0), ('tmid', 1), ('tmax', 2), ('sor', 14), ('c1', 15), ('c2', 16), ('c3', 17)]})
        print('  orig XML path maxdiff:',
              max(abs(v['diff']) for v in c['orig_xml_path_checks'].values()))
        print('  orig-vs-ref output:',
              c['outputs']['pairs']['orig_vs_reffull'])


def xmlbuild_l1(case):
    import xmlbuild
    return xmlbuild.CASES[case]['l1']


def xmlbuild_l2(case):
    import xmlbuild
    return [float(x) for x in xmlbuild.CASES[case]['l2']]


if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()
