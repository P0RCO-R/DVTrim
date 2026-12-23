#!/usr/bin/env python3
"""Compact field check for the P0-1b XMLs (lima..tango, seqA..seqE)."""
import json, sys
import xml.etree.ElementTree as ET

CASES = ['lima','mike','november','oscar','papa','quebec','romeo','sierra','tango',
         'seqA','seqB','seqC','seqD','seqE']
XMLMAP = {c: ('xml/v205_l8_ref.xml' if c == 'tango' else 'xml/%s.xml' % c) for c in CASES}

def strip(tag):
    return tag.split('}')[-1]

def txt(e):
    return (e.text or '').strip() if e is not None else None

out = {}
for c in CASES:
    p = XMLMAP[c]
    root = ET.parse(p).getroot()
    d = {'xml': p, 'root_tag': strip(root.tag), 'root_attrs': root.attrib}
    ver = root.find('./{*}Version')
    d['Version'] = txt(ver) if ver is not None else None
    cmv = root.find('.//{*}CMVersion')
    d['CMVersion'] = txt(cmv) if cmv is not None else None
    alg = root.find('.//{*}AlgorithmVersions')
    d['AlgorithmVersions'] = txt(alg) if alg is not None else None
    # L8 at global scope? count all level 8 blocks
    l8 = root.findall('.//{*}Level8') + root.findall('.//{*}DolbyEDR[@level="8"]')
    d['L8_count'] = len(l8)
    shots = root.findall('.//{*}Shot')
    d['shot_count'] = len(shots)
    frames = []
    shotnodes = []
    for s in shots:
        pn = s.find('./{*}PluginNode')
        lv = []
        if pn is not None:
            for ch in pn:
                nm = strip(ch.tag)
                if nm in ('DVDynamicData',):
                    for g in ch:
                        n2 = strip(g.tag)
                        if n2 in ('Level2','Level8'):
                            lv.append((n2, txt(g.find('./{*}TID')), txt(g.find('./{*}Trim')), txt(g.find('./{*}L8Trim'))))
                elif nm == 'DolbyEDR' and ch.get('level') in ('2','8'):
                    lv.append(('L'+ch.get('level'), txt(ch.find('./{*}TID')), txt(ch.find('./{*}Trim')), txt(ch.find('./{*}L8Trim'))))
        shotnodes.append(lv)
        for fr in s.findall('./{*}Frame'):
            eo = txt(fr.find('./{*}EditOffset'))
            fl = []
            pn2 = fr.find('./{*}PluginNode')
            if pn2 is not None:
                for ch in pn2:
                    nm = strip(ch.tag)
                    if nm == 'DVDynamicData':
                        for g in ch:
                            n2 = strip(g.tag)
                            if n2 in ('Level2','Level8'):
                                fl.append((n2, txt(g.find('./{*}TID')), txt(g.find('./{*}Trim')), txt(g.find('./{*}L8Trim'))))
                    elif nm == 'DolbyEDR' and ch.get('level') in ('2','8'):
                        fl.append(('L'+ch.get('level'), txt(ch.find('./{*}TID')), txt(ch.find('./{*}Trim')), txt(ch.find('./{*}L8Trim'))))
            frames.append({'EditOffset': eo, 'L2L8': fl})
    d['shot_level'] = shotnodes
    d['frames'] = frames
    out[c] = d

for c in CASES:
    d = out[c]
    print('== %s  xml=%s  Version=%s CMVersion=%s AlgorithmVersions=%s root=%s L8_total=%d shots=%d' % (
        c, d['xml'], d['Version'], d['CMVersion'], d['AlgorithmVersions'], d['root_tag'], d['L8_count'], d['shot_count']))
    print('   shot_level:', d['shot_level'])
    for fr in d['frames']:
        print('   frame@%s:' % fr['EditOffset'], fr['L2L8'])
with open('xml_check.json','w') as f:
    json.dump(out, f, indent=2)
