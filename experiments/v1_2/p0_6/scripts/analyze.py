#!/usr/bin/env python3
"""Compare reconstructed-XML cm_offline outputs with:
  * P0-2 reffull hashes (already validated in P0-2)
  * original-XML cm_offline hashes from the P1-A review (cmout map)
  * the existing Python reference cm_offline_ref.render_rgb16 (0 LSB domain)

Writes results/p0_6_analysis.json and prints the class table.
"""
import json
import os
import re
import sys
import hashlib
import struct
import xml.etree.ElementTree as ET

ROOT = '/mnt/data/DV'
WORK = os.path.join(ROOT, 'work/v1_2/p0_6_refxml')
sys.path.insert(0, os.path.join(ROOT, 'cm_offline_reverse/python'))
sys.path.insert(0, os.path.join(WORK, 'scripts'))

import numpy as np
from cm29_params import CM29Params, pq_eotf_code
from cm_offline_ref import render_rgb16
from cm29_lut import load_lut

P1A = os.path.join(ROOT, 'work/v1_2/p1_design_review')
P0_2 = os.path.join(ROOT, 'work/v1_2/p0_2_mapping')
INPUT = os.path.join(ROOT, 'work/v1_2/p0_1b_review/input/small.tif')


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def local(tag):
    return tag.rsplit('}', 1)[-1]


def parse_recon_xml(path):
    """Return list of per-frame dict(l1=[min,avg,max], l2=[(tid,trim9)], l8=[(tid,trim6)])."""
    root = ET.parse(path).getroot()
    frames = []
    for shot in [e for e in root.iter() if local(e.tag) == 'Shot']:
        dd = None
        for e in shot.iter():
            if local(e.tag) == 'DVDynamicData':
                dd = e; break
        l1 = None; l2 = []; l8 = []
        if dd is not None:
            for e in dd:
                ln = local(e.tag)
                if ln == 'Level1':
                    for c in e:
                        if local(c.tag) == 'ImageCharacter':
                            l1 = [float(x) for x in c.text.replace(',', ' ').split()]
                elif ln == 'Level2':
                    tid = None; tr = None
                    for c in e:
                        if local(c.tag) == 'TID': tid = int(c.text)
                        if local(c.tag) == 'Trim':
                            tr = [float(x) for x in c.text.replace(',', ' ').split()]
                    l2.append((tid, tr))
                elif ln == 'Level8':
                    tid = None; tr = None
                    for c in e:
                        if local(c.tag) == 'TID': tid = int(c.text)
                        if local(c.tag) == 'L8Trim':
                            tr = [float(x) for x in c.text.replace(',', ' ').split()]
                    l8.append((tid, tr))
        # v2.0.5 path: DolbyEDR level=1/2 under Shot
        if l1 is None:
            for e in shot.iter():
                if local(e.tag) == 'DolbyEDR':
                    lv = e.attrib.get('level')
                    if lv == '1':
                        for c in e:
                            if local(c.tag) == 'ImageCharacter':
                                l1 = [float(x) for x in c.text.replace(',', ' ').split()]
                    elif lv == '2':
                        tid = None; tr = None
                        for c in e:
                            if local(c.tag) == 'TID': tid = int(c.text)
                            if local(c.tag) == 'Trim':
                                tr = [float(x) for x in c.text.replace(',', ' ').split()]
                        l2.append((tid, tr))
        frames.append(dict(l1=l1, l2=l2, l8=l8))
    return frames


def effective_trim(frame):
    """cm_offline CM2.9 target-1 selection.

    Returns (trim9_for_CM29Params, source).  L2 wins over L8 globally (any
    L2, including neutral); L2 TID priority is 1 > 28 > 49 and the last block
    of the chosen TID wins.  Without L2, first L8 TID locks and its last block
    wins.  Unknown TIDs are not handled here (caller only uses this for the
    known-TID acceptance subset).
    """
    l2 = frame['l2']; l8 = frame['l8']
    if l2:
        for tid in (1, 28, 49):
            hits = [tr for (t, tr) in l2 if t == tid]
            if hits:
                return list(hits[-1]), 'L2-tid%d' % tid
        return None, 'L2-unknown-neutral'
    if l8:
        first = l8[0][0]
        hits = [tr for (t, tr) in l8 if t == first]
        return [0.0, 0.0, 0.0] + list(hits[-1]), 'L8-first-tid%d' % first
    return [0.0] * 9, 'neutral'


def read_rgb16_tiff(path):
    b = open(path, 'rb').read()
    ifd = struct.unpack('<I', b[4:8])[0]
    n = struct.unpack('<H', b[ifd:ifd + 2])[0]
    tags = {}
    for i in range(n):
        tag, typ, cnt, val = struct.unpack('<HHII', b[ifd + 2 + i * 12:ifd + 14 + i * 12])
        tags[tag] = (typ, cnt, val)
    w, h = tags[256][2], tags[257][2]
    off, cnt = tags[273][2], tags[279][2]
    a = np.frombuffer(b[off:off + cnt], dtype='<u2')
    return a.reshape(h, w, 3)


def main():
    manifest = json.load(open(os.path.join(WORK, 'results', 'recon_manifest.json')))
    runs = json.load(open(os.path.join(WORK, 'results', 'cm_offline_recon_runs.json')))
    if os.path.exists(os.path.join(WORK, 'results', 'alias_map.json')):
        alias = json.load(open(os.path.join(WORK, 'results', 'alias_map.json')))
    else:
        alias = {}
    # P0-2 reffull hashes
    p02 = json.load(open(os.path.join(P0_2, 'results_compare.json')))
    # original-XML P1-A cmout mapping (case -> hash)
    txt = open(os.path.join(P1A, 'scripts', 'run_cm_offline.sh')).read()
    pairs = re.findall(r'^run\s+(\S+)\s+(\S+)', txt, re.M)
    orig_hash = {}
    for stem, case in pairs:
        p = os.path.join(P1A, 'probe', 'cmout', stem + '.tif')
        if os.path.exists(p):
            orig_hash[case] = sha256_file(p)[:12]
    # load input once, unique colours
    img = read_rgb16_tiff(INPUT)
    uniq, inv = np.unique(img.reshape(-1, 3), axis=0, return_inverse=True)
    lut, hdr = load_lut()
    dom = hdr['domain']

    results = []
    for e in manifest['generated']:
        name = e['name']; r = runs.get(name)
        rec = dict(name=name, cls=e['cls'], version=e['version'],
                   note=e['note'], unknown=e.get('unknown_values', []),
                   recon_xml_sha=e['xml_sha'],
                   frames=len(e['frames']))
        if r:
            rec['rc'] = r['rc']
            rec['output_shas'] = [o['sha256'] for o in r.get('outputs', [])]
            rec['output_shas12'] = [o['sha256'][:12] for o in r.get('outputs', [])]
            rec['n_outputs'] = len(r.get('outputs', []))
        if name in orig_hash:
            rec['orig_xml_out_sha12'] = orig_hash[name]
            rec['same_as_orig_xml'] = bool(rec.get('output_shas12') == [orig_hash[name]])
        # Python reference comparison for the acceptance subset only
        if e['cls'] in ('id_accept', 'flatten_accept', 'rpu_order_accept', 'extras', 'dedup_note'):
            frames = parse_recon_xml(os.path.join(WORK, e['xml']))
            pyouts = []
            for fr in frames:
                tid_trim = effective_trim(fr)
                if tid_trim[0] is None:
                    tr = [0.0] * 9
                else:
                    tr = tid_trim[0]
                p = CM29Params.from_l1_l2(
                    fr['l1'], source_min_nits=pq_eotf_code(fr['l1'][0]) if False else 0.0,
                    source_max_nits=0.0, trim=tr)
                # use source codes for exact source range: reconstruct from manifest source_codes
                sc = e['frames'][len(pyouts)]['source_codes']
                p = CM29Params.from_l1_l2(
                    fr['l1'], source_min_pq=sc[0], source_max_pq=sc[1],
                    target_min_nits=0.005, target_max_nits=100, trim=tr)
                out = render_rgb16(uniq.reshape(-1, 1, 3), p, lut, dom)[:, 0, :]
                # expand unique->full image so the comparison is against the
                # 64x64 cm_offline output (row-major pixel order)
                pyouts.append(out[inv].reshape(img.shape))
            # compare with cm_offline output image
            ok = []; maxdiff = []; badpix = []
            for i, out in enumerate(pyouts):
                if r and i < len(r.get('outputs', [])):
                    act = read_rgb16_tiff(os.path.join(WORK, r['outputs'][i]['path']))
                    d = np.abs(act.astype(np.int32) - out.astype(np.int32))
                    maxdiff.append(int(d.max())); badpix.append(int((d.reshape(-1,3).max(1)>0).sum()))
                else:
                    maxdiff.append(None); badpix.append(None)
            rec['py_vs_cmoffline_maxdiff'] = maxdiff
            rec['py_vs_cmoffline_badpix'] = badpix
        results.append(rec)

    # P0-2 cross-check
    p02res = []
    for e in manifest['p02']:
        name = e['name']; case = e['case']
        r = runs.get(name)
        rec = dict(name=name, case=case, version=e['version'],
                   xml_sha=e['xml_sha'])
        if r and r.get('outputs'):
            rec['out_sha12'] = r['outputs'][0]['sha256'][:12]
            rec['p02_reffull_sha12'] = p02[case]['shas']['reffull'][:12]
            rec['matches_p02_reffull'] = bool(rec['out_sha12'] == rec['p02_reffull_sha12'])
            rec['p02_orig_sha12'] = p02[case]['shas']['orig'][:12]
        p02res.append(rec)
    out = dict(generated=results, p02=p02res,
               note='py_vs_cmoffline only computed for acceptance-eligible classes; '
                    'source codes from manifest; L1 parsed from reconstructed XML')
    json.dump(out, open(os.path.join(WORK, 'results', 'p0_6_analysis.json'), 'w'),
              indent=1)
    for rec in results:
        print('%-32s %-16s rc=%s out=%s orig=%s same=%s py=%s' % (
            rec['name'], rec['cls'], rec.get('rc'), rec.get('output_shas12'),
            rec.get('orig_xml_out_sha12'), rec.get('same_as_orig_xml'),
            rec.get('py_vs_cmoffline_badpix')))
    for rec in p02res:
        print('P02 %-22s %s match_ref=%s' % (rec['name'], rec.get('out_sha12'), rec.get('matches_p02_reffull')))


if __name__ == '__main__':
    main()
