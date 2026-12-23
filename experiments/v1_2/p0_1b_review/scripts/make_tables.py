#!/usr/bin/env python3
"""Emit the review matrix table (markdown) from results_review.json + case defs."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = '/mnt/data/DV/work/v1_2/p0_1b_review'
sys.path.insert(0, HERE)
from cases_review import CASES_BY_NAME  # noqa: E402


def l2s(lst):
    return ', '.join('T%s=%g' % (t, v) for t, v in lst)


def l8s(lst):
    out = []
    for d in lst:
        s = 'T%s=%g' % (d['tid'], d['lift'])
        extra = []
        if d['mid']:
            extra.append('mid=%g' % d['mid'])
        if d['clip']:
            extra.append('clip=%g' % d['clip'])
        if any(d['sat']):
            extra.append('sat=%g' % d['sat'][0])
        if any(d['hue']):
            extra.append('hue=%g' % d['hue'][0])
        if extra:
            s += '[' + ','.join(extra) + ']'
        out.append(s)
    return ', '.join(out)


def xml_desc(c):
    if c['kind'] == 'v205':
        parts = ['v2.0.5']
        if c['shot_l2']:
            parts.append('shot L2: ' + l2s(c['shot_l2']))
        if c['shot_l8']:
            parts.append('shot L8: ' + l8s(c['shot_l8']))
        if not c['shot_l2'] and not c['shot_l8']:
            parts.append('no L2/L8')
        return '; '.join(parts)
    parts = []
    if c['shot_l2']:
        parts.append('shot L2: ' + l2s(c['shot_l2']))
    if c['shot_l8']:
        parts.append('shot L8: ' + l8s(c['shot_l8']))
    if len(c['frames']) == 1:
        fd = c['frames'][0]
        if fd['l2']:
            parts.append('frame L2: ' + l2s(fd['l2']))
        if fd['l8']:
            parts.append('frame L8: ' + l8s(fd['l8']))
    else:
        fr = []
        for i, fd in enumerate(c['frames']):
            seg = []
            if fd['l2']:
                seg.append('L2 ' + l2s(fd['l2']))
            if fd['l8']:
                seg.append('L8 ' + l8s(fd['l8']))
            fr.append('f%d: %s' % (i, ' + '.join(seg) if seg else 'none'))
        parts.append('<br>'.join(fr))
    return '; '.join(parts) if parts else 'no L2/L8'


def main():
    r = json.load(open(os.path.join(ROOT, 'results_review.json')))
    print('| case | claim | XML (target 1 相关) | 输出 | 与自己的参考比较 | 判定 | 标签 |')
    print('|---|---|---|---|---|---|---|')
    for c in r['cases']:
        cid = CASES_BY_NAME[c['case']]
        desc = xml_desc(cid)
        if c['case'] == 'legacyLEight':
            comp = 'rc=1, 无输出; `unknown level 8 in DolbyEDR`'
            out = '—'
            verdict = c['verdict']
        else:
            fcs = c['frame_comparisons']
            comp = '<br>'.join(
                'f%d: %s' % (f['frame'], ','.join(f['matched_refs']) or '无匹配')
                for f in fcs)
            out = ', '.join('`%s`' % o['path'] for o in c['outputs'])
            verdict = c['verdict']
        print('| `%s` | %s | %s | %s | %s | %s | [官方实测] |' % (
            c['case'], c['claim'], desc, out, comp, verdict))


if __name__ == '__main__':
    main()
