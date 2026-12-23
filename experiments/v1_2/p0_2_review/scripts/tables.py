#!/usr/bin/env python3
"""Emit markdown tables for the review report."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cases

ROOT = '/mnt/data/DV'
REV = 'work/v1_2/p0_2_review'


def load(n):
    return json.load(open(os.path.join(ROOT, REV, n)))


def main():
    gen = load('results_gen.json'); cm = load('results_cm.json')
    gdb = load('results_gdb.json'); comp = load('results_compare.json')
    ana = load('analysis.json')['cases']; refmeta = load('ref_meta.json')
    out = []

    # Table 1: cases and codes
    out.append('### T1 新 case 与 RPU 码\n')
    out.append('| case | authored L1 (min,avg,max) | authored L2 pos3–8 | MD nits | RPU L1 codes (min,avg,max) | RPU L2 codes (s,o,p,c,sat,ms) | source codes |')
    out.append('|---|---|---|---|---|---|---|')
    for c in cases.CASES:
        ca = cases.CASES[c]; rm = refmeta[c]['full']
        out.append('| %s | %s | %s | %s | %s | %s | %s |' % (
            c, ','.join(ca['l1']), ','.join(ca['l2'][3:]), '%.4g/%.4g' % ca['md'],
            ','.join(str(x) for x in rm['codes']),
            ','.join(str(rm['l2codes'][k]) for k in ['trim_slope', 'trim_offset', 'trim_power', 'trim_chroma_weight', 'trim_saturation_gain', 'ms_weight']),
            ','.join(str(x) for x in rm['source_codes'])))

    # Table 2: CM29Params key fields (full ref + orig)
    out.append('\n### T2 CM29Params 关键字段（GDB 捕获）\n')
    out.append('| case | tag | idx5–7 (sourceMin/Mid/Max) | idx8–10 (raw L1) | idx0–2 (targetMin/Mid/Max) | sor | c2 | c3 |')
    out.append('|---|---|---|---|---|---|---|---|')
    for c in cases.CASES:
        for t in ['orig', 'full']:
            v = gdb[c][t]['params']
            out.append('| %s | %s | %.7f, %.7f, %.7f | %.7f, %.7f, %.7f | %.7f, %.7f, %.7f | %.7f | %.7f | %.7f |' % (
                c, t, v[5], v[6], v[7], v[8], v[9], v[10], v[0], v[1], v[2], v[14], v[16], v[17]))

    # Table 3: L2 params
    out.append('\n### T3 L2 CM29Params（idx18–22,24）\n')
    out.append('| case | tag | slope | offset | power | chroma | edge | ms |')
    out.append('|---|---|---|---|---|---|---|---|')
    for c in ['revNeutral', 'revL2', 'revL2B']:
        for t in ['orig', 'full', 'tsix', 'old']:
            if t not in gdb[c]:
                continue
            v = gdb[c][t]['params']
            out.append('| %s | %s | %.8f | %.8f | %.8f | %.8f | %.8f | %.8f |' % (
                c, t, v[18], v[19], v[20], v[21], v[22], v[24]))

    # Table 4: comparisons
    out.append('\n### T4 输出比较（16-bit RGB，65535 满量程；max / mean / ndiff）\n')
    out.append('| case | orig vs full | orig vs refmd | refmd vs full | full vs old | full vs lsix | full vs tsix |')
    out.append('|---|---|---|---|---|---|---|')
    for c in cases.CASES:
        p = comp[c]['pairs']
        def f(k):
            if k not in p:
                return '—'
            x = p[k]
            return 'max %d, mean %.3f, %d px%s' % (x['max'], x['mean'], x['ndiff'],
                                                   ', IDENTICAL' if x['identical'] else '')
        out.append('| %s | %s | %s | %s | %s | %s | %s |' % (
            c, f('orig_vs_full'), f('orig_vs_md'), f('md_vs_full'),
            f('full_vs_old'), f('full_vs_lsix'), f('full_vs_tsix')))

    # Table 5: clamp probes
    cl = load('probe/clamp_probe.json')
    out.append('\n### T5 dovi_tool 2.3.4 L1 / ms_weight 探针\n')
    out.append('| v5.1.0 XML L1 | 导出 L1 codes | v2.0.5 XML L1 | 导出 L1 codes |')
    out.append('|---|---|---|---|')
    for name in cl['v510_l1']:
        a = cl['v510_l1'][name]; b = cl['v205_l1'][name]
        out.append('| %s | %s | %s | %s |' % (
            ','.join(a['xml_l1']), ','.join(str(x) for x in a.get('l1_codes', [])),
            ','.join(b['xml_l1']), ','.join(str(x) for x in b.get('l1_codes', []))))
    out.append('\nms_weight: ' + '; '.join(
        'XML %s → %s' % (v['xml_ms'], v.get('ms_weight')) for v in cl['ms'].values()))

    # Table 6: sourceMid probes
    pr = load('results_probe_l1.json')
    out.append('\n### T6 直接 cm_offline L1 探针（sourceMid 规则）\n')
    out.append('| probe | L1 (min,avg,max) | idx5–7 | frac=(idx6−min)/(max−min) | clamp 预测 |')
    out.append('|---|---|---|---|---|')
    for name, i in pr.items():
        mn, av, mx = [float(x) for x in i['l1']]
        lo, hi = mn + 0.25 * (mx - mn), mn + 0.75 * (mx - mn)
        pred = min(max(av, lo), hi)
        if not i['params']:
            out.append('| %s | %s | 未捕获（GDB 监视点未命中） | — | %.5f |' % (name, ','.join(i['l1']), pred))
            continue
        v = i['params']
        out.append('| %s | %s | %.6f, %.6f, %.6f | %.5f | %.6f |' % (
            name, ','.join(i['l1']), v[5], v[6], v[7], (v[6] - v[5]) / (v[7] - v[5]), pred))

    open(os.path.join(ROOT, REV, 'tables.md'), 'w').write('\n'.join(out) + '\n')
    print('\n'.join(out))


if __name__ == '__main__':
    main()
