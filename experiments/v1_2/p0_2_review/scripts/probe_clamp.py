#!/usr/bin/env python3
"""dovi_tool 2.3.4 L1 clamp / ms_weight probes (independent review evidence)."""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import xmlbuild

ROOT = '/mnt/data/DV'
REV = 'work/v1_2/p0_2_review'
DOVI = '/home/shad/.local/bin/dovi_tool'

L1_PROBES = [
    ('min00005', ['0.0005', '0.4', '0.7']),
    ('min0001', ['0.001', '0.4', '0.7']),
    ('min0002', ['0.002', '0.4', '0.7']),
    ('min00029', ['0.0029', '0.4', '0.7']),
    ('min0003', ['0.003', '0.4', '0.7']),
    ('min001', ['0.01', '0.4', '0.7']),
    ('min01', ['0.1', '0.4', '0.7']),
    ('avg015', ['0.1', '0.15', '0.7']),
    ('avg020', ['0.1', '0.2', '0.7']),
    ('avg025', ['0.1', '0.25', '0.7']),
    ('avg029', ['0.1', '0.29', '0.7']),
    ('avg030', ['0.1', '0.3', '0.7']),
    ('avg031', ['0.1', '0.31', '0.7']),
    ('avg050', ['0.1', '0.5', '0.7']),
    ('max015', ['0', '0.3', '0.15']),
    ('max050', ['0', '0.3', '0.5']),
    ('max051', ['0', '0.3', '0.51']),
    ('max060', ['0', '0.3', '0.6']),
]

MS_PROBES = [('msneg02', '-0.2'), ('msneg1', '-1.0'), ('ms15', '1.5'), ('ms20', '2.0')]


def gen(name, text, tag=''):
    d = os.path.join(ROOT, REV, 'probe')
    os.makedirs(d, exist_ok=True)
    xml = os.path.join(d, name + '.xml')
    rpu = os.path.join(d, name + '.rpu')
    js = os.path.join(d, name + '.json')
    open(xml, 'w').write(text)
    g = subprocess.run([DOVI, 'generate', '-x', xml, '-o', rpu],
                       capture_output=True, text=True)
    e = subprocess.run([DOVI, 'export', '-d', 'all=' + js, rpu],
                       capture_output=True, text=True)
    if not os.path.exists(js):
        return dict(error=(g.stderr or e.stderr)[-200:])
    dm = json.load(open(js))[0]['vdr_dm_data']
    l1 = [b['Level1'] for b in dm['cmv29_metadata']['ext_metadata_blocks']
          if 'Level1' in b][0]
    l2 = [b['Level2'] for b in dm['cmv29_metadata']['ext_metadata_blocks']
          if 'Level2' in b and b['Level2'].get('target_max_pq') == 2081][0]
    return dict(l1_codes=[l1['min_pq'], l1['avg_pq'], l1['max_pq']],
                ms_weight=l2['ms_weight'])


def main():
    res = {'v510_l1': {}, 'v205_l1': {}, 'ms': {}}
    for name, l1 in L1_PROBES:
        res['v510_l1'][name] = dict(
            xml_l1=l1,
            **gen('c510_' + name, xmlbuild.v510(l1, ['0'] * 9, (0.0001, 1000.0), minimal=True)))
    for name, l1 in L1_PROBES:
        res['v205_l1'][name] = dict(
            xml_l1=l1,
            **gen('c205_' + name, xmlbuild.v205(l1, ['0'] * 9, (0.0001, 1000.0))))
    for name, ms in MS_PROBES:
        l2 = ['0', '0', '0', '0', '0', '0', '0', '0', ms]
        res['ms'][name] = dict(
            xml_ms=ms,
            **gen('cms_' + name, xmlbuild.v510(['0', '0.300122', '0.751893'], l2,
                                               (0.0001, 1000.0), minimal=True)))
    json.dump(res, open(os.path.join(ROOT, REV, 'probe/clamp_probe.json'), 'w'), indent=1)
    for grp in ('v510_l1', 'v205_l1'):
        print('==', grp)
        for n, v in res[grp].items():
            print('  %-8s xml=%s -> codes=%s' % (n, v['xml_l1'], v.get('l1_codes')))
    print('== ms')
    for n, v in res['ms'].items():
        print('  %-8s xml=%s -> ms_weight=%s' % (n, v['xml_ms'], v.get('ms_weight')))


if __name__ == '__main__':
    main()
