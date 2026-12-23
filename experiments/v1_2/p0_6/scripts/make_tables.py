#!/usr/bin/env python3
"""Build the P0-6 case list, class summary and acceptance matrix."""
import json
import os
from collections import defaultdict

WORK = '/mnt/data/DV/work/v1_2/p0_6_refxml'
res = os.path.join(WORK, 'results')

ORDER = ['id_accept', 'flatten_accept', 'rpu_order_accept', 'extras', 'dedup_note',
         'unknown_target']


def yes_no(b):
    if b is None:
        return '-'
    return 'yes' if b else 'no'


def main():
    man = json.load(open(os.path.join(res, 'recon_manifest.json')))
    ana = json.load(open(os.path.join(res, 'p0_6_analysis.json')))
    anamap = {r['name']: r for r in ana['generated']}
    runs = json.load(open(os.path.join(res, 'cm_offline_recon_runs.json')))
    cases = []
    for e in man['generated']:
        a = anamap[e['name']]; r = runs[e['name']]
        py0 = a.get('py_vs_cmoffline_badpix')
        py0ok = None
        if py0 is not None:
            py0ok = all(x == 0 for x in py0 if x is not None)
        # accept_scope decisions
        cls = e['cls']
        if cls in ('id_accept', 'flatten_accept'):
            scope = 'ACCEPT-CORE'
        elif cls == 'rpu_order_accept':
            scope = 'ACCEPT-RPUORDER (crafted RPU)'
        elif cls == 'extras':
            scope = 'ACCEPT-AUX (CM2.9 ignores extras)'
        elif cls == 'dedup_note':
            scope = 'DOC-ONLY (dovi_tool already collapsed duplicate)'
        else:
            scope = 'EXCLUDE (unknown target/TID deviation)'
        cases.append(dict(
            name=e['name'], cls=cls, accept_scope=scope,
            version=e['version'], frames=len(e['frames']),
            l2_order=[fr['l2_order'] for fr in e['frames']],
            l8_order=[fr['l8_order'] for fr in e['frames']],
            unknown=e.get('unknown_values', []),
            xml=e['xml'], xml_sha256=e['xml_sha'],
            rpu_json=e['rpu_json'], rpu_json_sha256=e['rpu_json_sha'],
            rc=r['rc'], output_sha256=[o['sha256'] for o in r.get('outputs', [])],
            output_sha12=[o['sha256'][:12] for o in r.get('outputs', [])],
            n_outputs=len(r.get('outputs', [])),
            orig_xml_out_sha12=a.get('orig_xml_out_sha12'),
            same_as_orig_xml=a.get('same_as_orig_xml'),
            py_ref_maxdiff=a.get('py_vs_cmoffline_maxdiff'),
            py_ref_badpixels=py0,
            py_ref_0lsb=py0ok,
            note=e['note'],
        ))
    cases.sort(key=lambda c: (ORDER.index(c['cls']), c['name']))
    summary = defaultdict(lambda: dict(n=0, py0=0, rc0=0))
    for c in cases:
        s = summary[c['cls']]; s['n'] += 1
        if c['py_ref_0lsb']: s['py0'] += 1
        if c['rc'] == 0: s['rc0'] += 1
    json.dump(dict(cases=cases, class_summary=summary,
                   order=ORDER),
              open(os.path.join(res, 'case_list.json'), 'w'), indent=1)

    # TSV for quick diff
    cols = ['name', 'cls', 'accept_scope', 'version', 'frames', 'l2_order',
            'l8_order', 'unknown', 'rc', 'output_sha12', 'py_ref_0lsb']
    with open(os.path.join(res, 'acceptance_matrix.tsv'), 'w') as f:
        f.write('\t'.join(cols) + '\n')
        for c in cases:
            row = [c['name'], c['cls'], c['accept_scope'], c['version'],
                   str(c['frames']),
                   json.dumps(c['l2_order'], separators=(',', ':')),
                   json.dumps(c['l8_order'], separators=(',', ':')),
                   ','.join(str(x) for x in c['unknown']) or '-',
                   str(c['rc']), ','.join(c['output_sha12']) or '-',
                   yes_no(c['py_ref_0lsb'])]
            f.write('\t'.join(row) + '\n')

    # Markdown report table
    with open(os.path.join(res, 'CASE_LIST.md'), 'w') as f:
        f.write('# P0-6 case list (57 reconstructed P1-A-review-derived + 12 P0-2)\n\n')
        f.write('Acceptance scopes: ACCEPT-CORE = known TID {1,28,49} only, '
                'RPU-derived reference; ACCEPT-RPUORDER = crafted RPU, '
                'bitstream-order test; ACCEPT-AUX = known TID with L8 extras / '
                'length variants (CM2.9 ignores extras); DOC-ONLY = dovi_tool '
                'already collapsed duplicate; EXCLUDE = unknown target/TID '
                'deviation (metadata research only).\n\n')
        f.write('## Class summary\n\n| class | n | rc0 | py_ref 0 LSB |\n|---|---:|---:|---:|\n')
        for k in ORDER:
            s = summary[k]
            f.write('| %s | %d | %d | %d |\n' % (k, s['n'], s['rc0'], s['py0']))
        f.write('\n## Cases\n\n')
        f.write('| case | class | scope | ver | L2 order | L8 order | unknown | '
                'rc | out sha12 | py 0LSB |\n|---|---|---|---|---|---|---|---|---|---|\n')
        for c in cases:
            f.write('| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |\n' % (
                c['name'], c['cls'], c['accept_scope'].split(' ')[0],
                c['version'],
                ';'.join(json.dumps(x, separators=(',', ':')) for x in c['l2_order']),
                ';'.join(json.dumps(x, separators=(',', ':')) for x in c['l8_order']),
                ','.join(str(x) for x in c['unknown']) or '-',
                c['rc'], ','.join(c['output_sha12']) or '-', yes_no(c['py_ref_0lsb'])))
    print('cases', len(cases), 'summary', dict(summary))


if __name__ == '__main__':
    main()
