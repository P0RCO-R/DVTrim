#!/usr/bin/env python3
"""Build reference XMLs from RPU export JSON (P0-2).

Rules (to be validated by experiment):
  L1 XML (min,avg,max) = (min_pq, avg_pq, max_pq)/4095
  L2 XML <Trim> pos3..5 = inverse of dovi_tool/cm_offline L2 parameterisation
  MD min/peak nits = PQ_EOTF(source_min_pq/4095), PQ_EOTF(source_max_pq/4095)
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xmlbuild

ROOT = '/mnt/data/DV'
WORK = 'work/v1_2/p0_2_mapping'

m1 = 2610 / 16384
m2 = 2523 / 32
c1 = 3424 / 4096
c2 = 2413 / 4096 * 32
c3 = 2392 / 4096 * 32


def pq_eotf(n):
    p = n ** (1 / m2)
    return 10000.0 * ((max(p - c1, 0.0)) / (c2 - c3 * p)) ** (1 / m1)


def rpu_l2_to_xml(x):
    slope = x['trim_slope']; offset = x['trim_offset']; power = x['trim_power']
    S = slope / 2048 - 1
    O = offset / 2048 - 1
    P = power / 2048 - 1
    gain = S + O
    lift = 2 * O / (S + 2 + O)
    gamma = 2 * (2 / (P + 2) - 1)
    chroma = (x['trim_chroma_weight'] - 2048) / 2048
    sat = (x['trim_saturation_gain'] - 2048) / 2048
    ms = (x['ms_weight'] - 2048) / 2048
    return [0, 0, 0, lift, gain, gamma, chroma, sat, ms]


def direct_cm_params(x):
    """Predicted CM29Params fields from RPU L2 codes (double precision)."""
    return dict(
        slope=(x['trim_slope'] / 2048 + 1) / 2,
        offset=(x['trim_offset'] / 2048 - 1) / 2,
        power=(x['trim_power'] / 2048 + 1) / 2,
        chroma=(x['trim_chroma_weight'] - 2048) / 4096,
        edge=1 + (x['trim_saturation_gain'] - 2048) / 4096,
        ms=(x['ms_weight'] - 2048) / 2048,
    )


def fmt_full(v):
    return '%.12g' % v


def fmt6(v):
    return '%.6f' % v


def build(case, l1_digits='full', l2_digits='full', version='v510'):
    d = json.load(open(os.path.join(ROOT, WORK, 'json', case + '.json')))[0]
    dm = d['vdr_dm_data']
    l1 = None
    l2 = None
    for b in dm['cmv29_metadata']['ext_metadata_blocks']:
        if 'Level1' in b:
            l1 = b['Level1']
        if 'Level2' in b and b['Level2'].get('target_max_pq') == 2081:
            l2 = b['Level2']
    assert l1 and l2
    codes = [l1['min_pq'], l1['avg_pq'], l1['max_pq']]
    if l1_digits == 'full':
        l1xml = [fmt_full(c / 4095.0) for c in codes]
    else:
        l1xml = [fmt6(c / 4095.0) for c in codes]
    trim = rpu_l2_to_xml(l2)
    if l2_digits == 'full':
        l2xml = [fmt_full(v) for v in trim]
    else:
        l2xml = [fmt6(v) for v in trim]
    mdmin = pq_eotf(dm['source_min_pq'] / 4095.0)
    mdpeak = pq_eotf(dm['source_max_pq'] / 4095.0)
    md = (mdmin, mdpeak)
    if version == 'v510':
        text = xmlbuild.v510(l1xml, l2xml, md, minimal=True)
    else:
        text = xmlbuild.v205(l1xml, l2xml, md)
    return text, dict(codes=codes, l1xml=l1xml, trim=trim, l2xml=l2xml,
                      md=md, direct=direct_cm_params(l2), l2codes=l2,
                      source_codes=[dm['source_min_pq'], dm['source_max_pq']])


def main():
    os.makedirs(os.path.join(ROOT, WORK, 'xml', 'ref'), exist_ok=True)
    meta = {}
    for case in xmlbuild.CASES:
        for tag, l1d, l2d, ver in [
            ('v510full', 'full', 'full', 'v510'),
            ('v510l1six', 'six', 'full', 'v510'),
            ('v510l2six', 'full', 'six', 'v510'),
            ('v205full', 'full', 'full', 'v205'),
        ]:
            text, info = build(case, l1d, l2d, ver)
            p = os.path.join(ROOT, WORK, 'xml', 'ref', '%s_%s.xml' % (case, tag))
            open(p, 'w').write(text)
            meta.setdefault(case, {})[tag] = info
    json.dump(meta, open(os.path.join(ROOT, WORK, 'ref_meta.json'), 'w'), indent=1)
    print('built ref xmls')


if __name__ == '__main__':
    main()
