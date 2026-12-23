#!/usr/bin/env python3
"""Round-trip checks for the reconstructed reference XMLs.

For every reconstructed XML (57 P1-A-review-derived + 12 P0-2-derived):
  * parse L1 / L2 Trim / L8 L8Trim as cm_offline sees them
  * re-encode with the libdovi XML parser formulas (f32, as dovi_tool uses)
  * compare the 12-bit codes with the RPU export JSON source codes.

Also reports:
  * recon-vs-original-XML output difference for cases with an original-XML
    cm_offline output (P1-A review probe/cmout).
  * every cm_offline log has 'GPU: none' and no FAIL/FATAL (per run rc).
"""
import json
import os
import sys
import struct
import hashlib

import numpy as np

WORK = '/mnt/data/DV/work/v1_2/p0_6_refxml'
ROOT = '/mnt/data/DV'
P1A = os.path.join(ROOT, 'work/v1_2/p1_design_review')
sys.path.insert(0, os.path.join(WORK, 'scripts'))
import refxml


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
    return np.frombuffer(b[off:off + cnt], dtype='<u2').reshape(h, w, 3)


def encode_trim6(v):
    """libdovi XML parser (f32) formulas: lift,gain,gamma,chroma,sat,ms -> codes."""
    lift, gain, gamma, chroma, sat, ms = [np.float32(x) for x in v]
    f32 = np.float32
    t_slope = f32(f32(f32(f32(gain + f32(2.0)) * f32(f32(1.0) - f32(lift / f32(2.0)))) - f32(2.0)) * f32(2048.0) + f32(2048.0))
    t_off = f32(f32(f32(gain + f32(2.0)) * f32(lift / f32(2.0))) * f32(2048.0) + f32(2048.0))
    t_pow = f32(f32(f32(f32(2.0) / f32(f32(1.0) + f32(gamma / f32(2.0)))) - f32(2.0)) * f32(2048.0) + f32(2048.0))
    t_chr = f32(f32(chroma * f32(2048.0)) + f32(2048.0))
    t_sat = f32(f32(sat * f32(2048.0)) + f32(2048.0))
    t_ms = f32(f32(ms * f32(2048.0)) + f32(2048.0))
    def rnd(x):
        # Rust f32::round: half away from zero
        return int(np.floor(float(x) + 0.5)) if x >= 0 else -int(np.floor(-float(x) + 0.5))
    return [rnd(t_slope), rnd(t_off), rnd(t_pow), rnd(t_chr), rnd(t_sat), rnd(t_ms)]


def parse_xml(path):
    import xml.etree.ElementTree as ET
    def local(t): return t.rsplit('}', 1)[-1]
    root = ET.parse(path).getroot()
    frames = []
    seen_shot = [e for e in root.iter() if local(e.tag) == 'Shot']
    for shot in seen_shot:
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
                        elif local(c.tag) == 'Trim': tr = [float(x) for x in c.text.replace(',', ' ').split()]
                    l2.append((tid, tr))
                elif ln == 'Level8':
                    tid = None; tr = None
                    for c in e:
                        if local(c.tag) == 'TID': tid = int(c.text)
                        elif local(c.tag) == 'L8Trim': tr = [float(x) for x in c.text.replace(',', ' ').split()]
                    l8.append((tid, tr))
        if l1 is None:
            for e in shot.iter():
                if local(e.tag) == 'DolbyEDR' and e.attrib.get('level') == '1':
                    for c in e:
                        if local(c.tag) == 'ImageCharacter':
                            l1 = [float(x) for x in c.text.replace(',', ' ').split()]
            for e in shot.iter():
                if local(e.tag) == 'DolbyEDR' and e.attrib.get('level') == '2':
                    tid = None; tr = None
                    for c in e:
                        if local(c.tag) == 'TID': tid = int(c.text)
                        elif local(c.tag) == 'Trim': tr = [float(x) for x in c.text.replace(',', ' ').split()]
                    l2.append((tid, tr))
        frames.append(dict(l1=l1, l2=l2, l8=l8))
    return frames


def rpu_blocks(path):
    """From the RPU export JSON, get per-frame ordered L2/L8 code tuples."""
    d = json.load(open(path))
    out = []
    for fr in d:
        dm = fr['vdr_dm_data']
        def blocks(meta):
            return meta['ext_metadata_blocks'] if meta else []
        l1 = None; l2 = []; l8 = []
        for b in blocks(dm.get('cmv29_metadata')):
            if 'Level1' in b: l1 = b['Level1']
            if 'Level2' in b: l2.append(b['Level2'])
        for b in blocks(dm.get('cmv40_metadata')):
            if 'Level8' in b: l8.append(b['Level8'])
        out.append(dict(l1=l1, l2=l2, l8=l8))
    return out


def md_from_xml(path):
    """Parse MasteringDisplay PeakBrightness/MinimumBrightness (nits) from XML."""
    import xml.etree.ElementTree as ET
    def local(t): return t.rsplit('}', 1)[-1]
    root = ET.parse(path).getroot()
    for e in root.iter():
        if local(e.tag) == 'MasteringDisplay':
            vals = {}
            for c in e:
                if local(c.tag) in ('PeakBrightness', 'MinimumBrightness'):
                    vals[local(c.tag)] = float(c.text)
            return vals
    return None


def pq_eotf(code):
    import math
    m1 = 2610.0 / 16384.0; m2 = 2523.0 / 32.0
    c1 = 3424.0 / 4096.0; c2 = 2413.0 / 128.0; c3 = 2392.0 / 128.0
    v = min(max(float(code), 0.0), 1.0); y = v ** (1.0 / m2)
    n = max(y - c1, 0.0) / (c2 - c3 * y)
    return (n ** (1.0 / m1) * 10000.0) if n > 0 else 0.0


def pq_oetf(nits):
    m1 = 2610.0 / 16384.0; m2 = 2523.0 / 32.0
    c1 = 3424.0 / 4096.0; c2 = 2413.0 / 128.0; c3 = 2392.0 / 128.0
    x = max(float(nits), 0.0) / 10000.0; y = x ** m1
    return ((c1 + c2 * y) / (1.0 + c3 * y)) ** m2


def main():
    man = json.load(open(os.path.join(WORK, 'results', 'recon_manifest.json')))
    runs = json.load(open(os.path.join(WORK, 'results', 'cm_offline_recon_runs.json')))
    out = []
    for e in man['generated'] + man['p02']:
        name = e['name']
        xml = os.path.join(WORK, e['xml'])
        jp = os.path.join(ROOT, e['rpu_json'])
        frames_x = parse_xml(xml)
        frames_r = rpu_blocks(jp)
        rec = dict(name=name, xml_sha=e['xml_sha'])
        rec['n_frames_xml'] = len(frames_x); rec['n_frames_rpu'] = len(frames_r)
        ok = True; details = []
        for i, (fx, fr) in enumerate(zip(frames_x, frames_r)):
            # L1: XML values vs codes/4095 float32
            l1codes = [fr['l1']['min_pq'], fr['l1']['avg_pq'], fr['l1']['max_pq']]
            want = [float(np.float32(c / 4095.0)) for c in l1codes]
            got = [float(np.float32(x)) for x in fx['l1']]
            if got != want:
                ok = False; details.append(dict(frame=i, what='L1', got=got, want=want))
            # L2
            if len(fx['l2']) != len(fr['l2']):
                ok = False; details.append(dict(frame=i, what='L2len', got=len(fx['l2']), want=len(fr['l2'])))
            else:
                for (tid, tr), b in zip(fx['l2'], fr['l2']):
                    wantc = [b['trim_slope'], b['trim_offset'], b['trim_power'],
                             b['trim_chroma_weight'], b['trim_saturation_gain'], b['ms_weight']]
                    gotc = encode_trim6(tr[3:9])
                    if gotc != wantc:
                        ok = False; details.append(dict(frame=i, what='L2code', got=gotc, want=wantc))
                    want_tid = refxml.TARGET_TO_TID.get(b['target_max_pq']) or refxml.TARGET_TO_TID_RESEARCH.get(b['target_max_pq'])
                    if tid != want_tid:
                        ok = False; details.append(dict(frame=i, what='L2tid', got=tid, want=want_tid))
            # L8
            if len(fx['l8']) != len(fr['l8']):
                ok = False; details.append(dict(frame=i, what='L8len', got=len(fx['l8']), want=len(fr['l8'])))
            else:
                for (tid, tr), b in zip(fx['l8'], fr['l8']):
                    wantc = [b['trim_slope'], b['trim_offset'], b['trim_power'],
                             b['trim_chroma_weight'], b['trim_saturation_gain'], b['ms_weight']]
                    gotc = encode_trim6(tr)
                    if gotc != wantc:
                        ok = False; details.append(dict(frame=i, what='L8code', got=gotc, want=wantc))
                    if tid != b['target_display_index']:
                        ok = False; details.append(dict(frame=i, what='L8tid', got=tid, want=b['target_display_index']))
        # mastering display inverse-PQ roundtrip (code-level)
        md = md_from_xml(xml)
        if md is not None and 'frames' in e and e['frames'][0].get('source_codes'):
            smin, smax = e['frames'][0]['source_codes']
            if abs(pq_oetf(md['MinimumBrightness']) * 4095.0 - smin) > 0.51 or \
               abs(pq_oetf(md['PeakBrightness']) * 4095.0 - smax) > 0.51:
                ok = False
                details.append(dict(what='MD_inverse_pq', md=md, smin=smin, smax=smax))
        rec['roundtrip_ok'] = ok
        rec['details'] = details[:20]
        out.append(rec)
    n_ok = sum(1 for r in out if r['roundtrip_ok'])
    print('roundtrip ok: %d / %d' % (n_ok, len(out)))
    for r in out:
        if not r['roundtrip_ok']: print('  BAD', r['name'], r['details'][:3])

    # recon vs original-XML cm_offline outputs where available
    import re
    txt = open(os.path.join(P1A, 'scripts', 'run_cm_offline.sh')).read()
    pairs = re.findall(r'^run\s+(\S+)\s+(\S+)', txt, re.M)
    diffs = []
    for stem, case in pairs:
        p_orig = os.path.join(P1A, 'probe', 'cmout', stem + '.tif')
        r = runs.get(case)
        if not (os.path.exists(p_orig) and r and r.get('outputs')):
            continue
        if len(r['outputs']) != 1:
            continue
        a = read_rgb16_tiff(p_orig).astype(np.int32)
        b = read_rgb16_tiff(os.path.join(WORK, r['outputs'][0]['path'])).astype(np.int32)
        d = np.abs(a - b)
        diffs.append(dict(case=case, maxdiff=int(d.max()),
                          ndiff=int((d.reshape(-1, 3).max(1) > 0).sum()),
                          total=int(d.size // 3), same=bool(d.max() == 0),
                          orig_sha12=hashlib.sha256(open(p_orig, 'rb').read()).hexdigest()[:12],
                          recon_sha12=r['outputs'][0]['sha256'][:12]))
    # GPU/rc checks
    gpu_ok = 0; rc_bad = []
    for n, r in runs.items():
        lg = os.path.join(WORK, r['log'])
        t = open(lg, errors='replace').read()
        if 'GPU: none' in t: gpu_ok += 1
        if r['rc'] != 0: rc_bad.append((n, r['rc']))
    print('logs with GPU: none:', gpu_ok, '/', len(runs), 'rc_bad:', len(rc_bad))
    json.dump(dict(roundtrip=out, diffs=diffs, gpu_none_logs=gpu_ok,
                   runs_total=len(runs), rc_bad=rc_bad),
              open(os.path.join(WORK, 'results', 'roundtrip_check.json'), 'w'), indent=1)
    print('wrote roundtrip_check.json; diffs:', len(diffs))


if __name__ == '__main__':
    main()
