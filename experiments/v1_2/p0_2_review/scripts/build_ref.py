#!/usr/bin/env python3
"""Build RPU-reconstructed reference XMLs from dovi_tool export JSON.

Rules under test (from P0-2, re-validated here on new cases):
  L1 XML (min,avg,max) = (min_pq, avg_pq, max_pq)/4095, full precision or 6 decimals
  L2 XML <Trim> pos3..8 = inverse of cm_offline L2 parameterisation
  MD min/peak nits = PQ_EOTF(source_min_pq/4095), PQ_EOTF(source_max_pq/4095)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cases
import xmlbuild

ROOT = os.path.dirname(HERE)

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


def build(case, l1_digits='full', l2_digits='full', version='v510', md_override=None):
    d = json.load(open(os.path.join(ROOT, 'json', case + '.json')))[0]
    dm = d['vdr_dm_data']
    l1 = None
    l2 = None
    for b in dm['cmv29_metadata']['ext_metadata_blocks']:
        if 'Level1' in b:
            l1 = b['Level1']
        if 'Level2' in b and b['Level2'].get('target_max_pq') == 2081:
            l2 = b['Level2']
    assert l1 and l2, (case, l1, l2)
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
    if md_override is not None:
        md = md_override
    if version == 'v510':
        text = xmlbuild.v510(l1xml, l2xml, md, minimal=True)
    else:
        text = xmlbuild.v205(l1xml, l2xml, md)
    return text, dict(codes=codes, l1xml=l1xml, trim=trim, l2xml=l2xml,
                      md=md, direct=direct_cm_params(l2), l2codes=l2,
                      source_codes=[dm['source_min_pq'], dm['source_max_pq']])


def main():
    outdir = os.path.join(ROOT, 'xml', 'ref')
    os.makedirs(outdir, exist_ok=True)
    meta = {}
    for case, tags in cases.REF_TAGS.items():
        for tag in tags:
            if tag == 'full':
                l1d, l2d, ver = 'full', 'full', 'v510'
            elif tag == 'lsix':
                l1d, l2d, ver = 'six', 'full', 'v510'
            elif tag == 'tsix':
                l1d, l2d, ver = 'full', 'six', 'v510'
            elif tag == 'old':
                l1d, l2d, ver = 'full', 'full', 'v205'
            elif tag == 'md':
                l1d, l2d, ver = 'full', 'full', 'v510'
            else:
                raise SystemExit('unknown tag ' + tag)
            text, info = build(case, l1d, l2d, ver, md_override=cases.CASES[case]['md'] if tag == 'md' else None)
            p = os.path.join(outdir, '%s_%s.xml' % (case, tag))
            open(p, 'w').write(text)
            meta.setdefault(case, {})[tag] = info
    json.dump(meta, open(os.path.join(ROOT, 'ref_meta.json'), 'w'), indent=1)
    print('built', sum(len(v) for v in meta.values()), 'reference XMLs')


if __name__ == '__main__':
    main()
