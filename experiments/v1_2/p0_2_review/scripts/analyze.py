#!/usr/bin/env python3
"""Aggregate / verify CM29Params against the P0-2 rules on the new review data.

Checks per captured target-1 struct:
  * L1 raw triple (idx8-10) == float32(expected L1)
  * sourceMin/Max (idx5/idx7) == L1 min/max; sourceMid (idx6) == clamp(avg, 25%, 75%)
  * L2 fields (idx18-22,24) == direct formula from RPU codes (or XML trim for orig)
  * base curve (target points + sor + c1/c2/c3) recomputed with idx5-7 vs idx8-10
  * target PQ endpoints (idx3/idx4)
"""
import json
import math
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cases

ROOT = '/mnt/data/DV'
REV = 'work/v1_2/p0_2_review'

m1 = 2610 / 16384
m2 = 2523 / 32
c1p = 3424 / 4096
c2p = 2413 / 4096 * 32
c3p = 2392 / 4096 * 32


def pq(nits):
    Y = nits / 10000.0
    return ((c1p + c2p * Y ** m1) / (1 + c3p * Y ** m1)) ** m2


def pqe(v):
    y = v ** (1 / m2)
    n = max(y - c1p, 0.0) / (c2p - c3p * y)
    return 10000.0 * n ** (1 / m1) if n > 0 else 0.0


def f32(x):
    return float(np.float32(x))


TPQ0, TPQ1 = pq(0.005), pq(100.0)


def parse_xml(path):
    txt = open(path).read()
    m = re.search(r'<ImageCharacter>([^<]+)</ImageCharacter>', txt)
    l1 = [float(x) for x in re.split(r'[,\s]+', m.group(1).strip()) if x]
    m2_ = re.search(r'<Trim>([^<]+)</Trim>', txt)
    l2 = [float(x) for x in re.split(r'[,\s]+', m2_.group(1).strip()) if x]
    return l1, l2


def xml_l2(l2):
    lift, gain, gamma, chroma, sat, ms = l2[3:9]
    return dict(slope=(1 - lift / 2) * (1 + gain / 2),
                offset=(lift / 2) * (1 + gain / 2),
                power=1.0 / (1 + gamma / 2),
                chroma=chroma / 2.0,
                edge=1.0 + sat / 2.0,
                ms=ms)


def rpu_l2_direct(x):
    return dict(
        slope=(x['trim_slope'] / 2048 + 1) / 2,
        offset=(x['trim_offset'] / 2048 - 1) / 2,
        power=(x['trim_power'] / 2048 + 1) / 2,
        chroma=(x['trim_chroma_weight'] - 2048) / 4096,
        edge=1 + (x['trim_saturation_gain'] - 2048) / 4096,
        ms=(x['ms_weight'] - 2048) / 2048,
    )


def base_curve(S, spq0, spq1, idx6):
    """Recompute sor, target points and c1/c2/c3 from source anchors S=(min,mid,max)."""
    r = math.sqrt((TPQ0 + TPQ1) / (spq0 + spq1))
    sor = 3.0 * math.sqrt(1.0 / r) if r < 1.0 else 3.0
    smid = idx6
    delta = 2.0 * ((smid - spq0) / (spq1 - spq0)) * (1.0 - r) * smid if r < 1.0 else 0.0
    tmin = max(TPQ0, S[0] - delta)
    tmax = max(TPQ0, min(TPQ1, S[2] - delta))
    tmid = min(max(smid - delta, tmin), tmax)
    X = [s ** sor for s in S]
    Y = [t ** 3 for t in (tmin, tmid, tmax)]
    A = np.array([[1.0, X[i], -X[i] * Y[i]] for i in range(3)], dtype=np.float64)
    c = np.linalg.solve(A, np.array(Y, dtype=np.float64))
    return dict(sor=sor, tmin=tmin, tmid=tmid, tmax=tmax,
                c1=float(c[0]), c2=float(c[1]), c3=float(c[2]))


def main():
    gdb = json.load(open(os.path.join(ROOT, REV, 'results_gdb.json')))
    rpu = {}
    for c in cases.CASES:
        d = json.load(open(os.path.join(ROOT, REV, 'json', c + '.json')))[0]['vdr_dm_data']
        l1 = [b['Level1'] for b in d['cmv29_metadata']['ext_metadata_blocks'] if 'Level1' in b][0]
        l2 = [b['Level2'] for b in d['cmv29_metadata']['ext_metadata_blocks']
              if 'Level2' in b and b['Level2'].get('target_max_pq') == 2081][0]
        rpu[c] = dict(l1=l1, l2=l2, src=(d['source_min_pq'], d['source_max_pq']))

    out = {}
    fracs = []
    for c in cases.CASES:
        for tag, info in gdb[c].items():
            v = info.get('params')
            if not v:
                out.setdefault(c, {})[tag] = dict(ok=False, why=info.get('why'))
                continue
            xml = os.path.join(ROOT, REV, 'xml', 'orig', c + '.xml') if tag == 'orig' \
                else os.path.join(ROOT, REV, 'xml', 'ref', '%s_%s.xml' % (c, tag))
            xl1, xl2 = parse_xml(xml)
            codes = [rpu[c]['l1']['min_pq'], rpu[c]['l1']['avg_pq'], rpu[c]['l1']['max_pq']]
            if tag == 'orig':
                l1exp = [f32(x) for x in xl1]
                l2exp = xml_l2(xl2)
                spq0, spq1 = pq(xl1[0]), pq(xl1[2])  # unused, MD below
                # MD nits from the case definition
                md = cases.CASES[c]['md']
                spq0, spq1 = pq(md[0]), pq(md[1])
                md_src = 'PQ(MD nits)'
            else:
                if tag == 'lsix':
                    l1exp = [f32(float('%.6f' % (x / 4095.0))) for x in codes]
                else:
                    l1exp = [f32(x / 4095.0) for x in codes]
                l2exp = rpu_l2_direct(rpu[c]['l2'])
                spq0, spq1 = codes[0] / 4095.0, codes[2] / 4095.0
                spq0, spq1 = rpu[c]['src'][0] / 4095.0, rpu[c]['src'][1] / 4095.0
                md_src = 'source codes/4095'

            r = dict(l1_expected=l1exp, spq=[spq0, spq1], md_src=md_src)
            r['l1_raw_err'] = max(abs(v[8 + i] - l1exp[i]) for i in range(3))
            r['l1_raw_ok'] = r['l1_raw_err'] < 1e-7
            r['l1_raw_actual'] = v[8:11]
            r['l1_idx5_7'] = v[5:8]

            rng = l1exp[2] - l1exp[0]
            lo, hi = l1exp[0] + 0.25 * rng, l1exp[0] + 0.75 * rng
            smid_pred = min(max(l1exp[1], lo), hi)
            r['sourceMid_pred'] = smid_pred
            r['sourceMid_actual'] = v[6]
            r['sourceMid_err'] = abs(v[6] - smid_pred)
            r['sourceMid_ok'] = r['sourceMid_err'] < 1e-6
            r['sourceMid_frac_actual'] = (v[6] - v[5]) / (v[7] - v[5]) if v[7] != v[5] else None
            r['sourceMinMax_err'] = max(abs(v[5] - l1exp[0]), abs(v[7] - l1exp[2]))
            r['sourceMinMax_ok'] = r['sourceMinMax_err'] < 1e-7
            if abs(l1exp[1] - l1exp[0]) > 1e-6:
                fracs.append((c, tag, l1exp[0], l1exp[1], l1exp[2],
                              r['sourceMid_frac_actual'], lo, hi))

            r['l2_expected'] = l2exp
            l2_idx = dict(slope=18, offset=19, power=20, chroma=21, edge=22, ms=24)
            r['l2_err'] = {k: abs(v[i] - l2exp[k]) for k, i in l2_idx.items()}
            r['l2_ok'] = max(r['l2_err'].values()) < 1e-7
            r['l2_actual'] = {k: v[i] for k, i in l2_idx.items()}

            bc57 = base_curve(v[5:8], spq0, spq1, v[6])
            bc810 = base_curve(v[8:11], spq0, spq1, v[9])
            r['base_idx5_7'] = bc57
            r['base_idx8_10'] = bc810
            tgt = dict(tmin=0, tmid=1, tmax=2, sor=14, c1=15, c2=16, c3=17)
            r['base_err_idx5_7'] = {k: abs(v[i] - bc57[k]) for k, i in tgt.items()}
            r['base_err_idx8_10'] = {k: abs(v[i] - bc810[k]) for k, i in tgt.items()}
            r['base_ok_idx5_7'] = max(r['base_err_idx5_7'].values()) < 2e-6
            r['base_ok_idx8_10'] = max(r['base_err_idx8_10'].values()) < 2e-6
            r['targetPQ_err'] = max(abs(v[3] - TPQ0), abs(v[4] - TPQ1))
            out.setdefault(c, {})[tag] = r

    json.dump(dict(cases=out, sourceMid_fracs=fracs),
              open(os.path.join(ROOT, REV, 'analysis.json'), 'w'), indent=1)

    print('%-11s %-9s rawL1 srcMM srcMid  frac    L2    base57 base810' % ('case', 'tag'))
    for c in cases.CASES:
        for tag, r in out[c].items():
            if not r.get('l1_expected'):
                print(c, tag, 'NO PARAMS', r.get('why'))
                continue
            print('%-11s %-9s %-5s %-5s %-7.2e %-7.5f %-5s %-6s %-6s' % (
                c, tag, 'ok' if r['l1_raw_ok'] else 'FAIL',
                'ok' if r['sourceMinMax_ok'] else 'FAIL',
                r['sourceMid_err'], r['sourceMid_frac_actual'] or 0,
                'ok' if r['l2_ok'] else 'FAIL',
                'ok' if r['base_ok_idx5_7'] else 'FAIL',
                'ok' if r['base_ok_idx8_10'] else 'FAIL'))
    print('\nsourceMid fraction (actual / predicted bounds):')
    for x in fracs:
        print('  %-11s %-9s L1=(%.5f,%.5f,%.5f) frac=%.6f  lo=%.6f hi=%.6f' % x)


if __name__ == '__main__':
    main()
