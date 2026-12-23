#!/usr/bin/env python3
"""Build all XML variants for P0-1 (cm_offline CM2.9 L2/L8 fallback boundary).

All v5.1.0 XMLs share one base (targets 1/28/49, L1, L9, L254 CMVersion 2 2) so
that the only difference between cases is the Level2/Level8 payload.

v2.0.5 XMLs are derived from the copied reference v205_l8_ref.xml (native CM2.9).
"""
import json
import os
import re
import difflib
import hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
XMLDIR = os.path.join(ROOT, 'xml')

NEUTRAL = [0] * 9
LIFT04 = [0, 0, 0, 0.4, 0, 0, 0, 0, 0]
FULL = [0, 0, 0, 0.4, 0.2, 0.3, 0.4, 0.5, 0.6]

L1 = '0 0.300122 0.751893'
L9 = '''                <Level9 level="9">
                  <SourceColorModel>255</SourceColorModel>
                  <SourceColorPrimary>0.708 0.292 0.17 0.797 0.131 0.046 0.3127 0.329</SourceColorPrimary>
                </Level9>
'''


def l2_block(tid, trim):
    t = ' '.join('%g' % v for v in trim)
    return ('                <Level2 level="2">\n'
            '                  <TID>%d</TID>\n'
            '                  <Trim>%s</Trim>\n'
            '                </Level2>\n' % (tid, t))


def l8_block(tid, l8trim, mid=0, clip=0, sat=(0,) * 6, hue=(0,) * 6):
    t = ' '.join('%g' % v for v in l8trim)
    s = ' '.join('%g' % v for v in sat)
    h = ' '.join('%g' % v for v in hue)
    return ('                <Level8 level="8">\n'
            '                  <TID>%d</TID>\n'
            '                  <L8Trim>%s</L8Trim>\n'
            '                  <MidContrastBias>%g</MidContrastBias>\n'
            '                  <HighlightClipping>%g</HighlightClipping>\n'
            '                  <SaturationVectorField>%s</SaturationVectorField>\n'
            '                  <HueVectorField>%s</HueVectorField>\n'
            '                </Level8>\n' % (tid, t, mid, clip, s, h))


GLOBAL = '''          <PluginNode>
            <DVGlobalData level="0">
              <MasteringDisplay>
                <ID>21</ID>
                <Name>1000-nit, BT.2020, D65, ST.2084, Full</Name>
                <Primaries>
                  <Red>0.708 0.292</Red>
                  <Green>0.17 0.797</Green>
                  <Blue>0.131 0.046</Blue>
                </Primaries>
                <WhitePoint>0.3127 0.329</WhitePoint>
                <PeakBrightness>1000</PeakBrightness>
                <MinimumBrightness>0.0001</MinimumBrightness>
                <DiagonalSize>42</DiagonalSize>
                <ApplicationType>ALL</ApplicationType>
              </MasteringDisplay>
              <TargetDisplay>
                <ID>1</ID>
                <Name>100-nit, BT.709, BT.1886, Full (HOME)</Name>
                <Primaries>
                  <Red>0.64 0.33</Red>
                  <Green>0.3 0.6</Green>
                  <Blue>0.15 0.06</Blue>
                </Primaries>
                <WhitePoint>0.3127 0.329</WhitePoint>
                <PeakBrightness>100</PeakBrightness>
                <MinimumBrightness>0.005</MinimumBrightness>
                <EOTF>gamma_bt1886</EOTF>
                <DiagonalSize>42</DiagonalSize>
                <ApplicationType>HOME</ApplicationType>
              </TargetDisplay>
              <TargetDisplay>
                <ID>28</ID>
                <Name>600-nit, BT.2020, ST.2084, Full (HOME)</Name>
                <Primaries>
                  <Red>0.708 0.292</Red>
                  <Green>0.17 0.797</Green>
                  <Blue>0.131 0.046</Blue>
                </Primaries>
                <WhitePoint>0.3127 0.329</WhitePoint>
                <PeakBrightness>600</PeakBrightness>
                <MinimumBrightness>0</MinimumBrightness>
                <EOTF>pq</EOTF>
                <DiagonalSize>42</DiagonalSize>
                <ApplicationType>HOME</ApplicationType>
              </TargetDisplay>
              <TargetDisplay>
                <ID>49</ID>
                <Name>1000-nit, BT.2020, ST.2084, Full (HOME)</Name>
                <Primaries>
                  <Red>0.708 0.292</Red>
                  <Green>0.17 0.797</Green>
                  <Blue>0.131 0.046</Blue>
                </Primaries>
                <WhitePoint>0.3127 0.329</WhitePoint>
                <PeakBrightness>1000</PeakBrightness>
                <MinimumBrightness>0</MinimumBrightness>
                <EOTF>pq</EOTF>
                <DiagonalSize>42</DiagonalSize>
                <ApplicationType>HOME</ApplicationType>
              </TargetDisplay>
            </DVGlobalData>
            <Level11 level="11">
              <ContentType>0</ContentType>
              <IntendedWhitePoint>0</IntendedWhitePoint>
            </Level11>
            <Level254 level="254">
              <DMMode>0</DMMode>
              <DMVersion>2</DMVersion>
              <CMVersion>2 2</CMVersion>
            </Level254>
          </PluginNode>
'''

HEAD = '''<?xml version="1.0" encoding="UTF-8"?>
<DolbyLabsMDF xmlns="http://www.dolby.com/schemas/dvmd/5_1_0">
  <Version>5.1.0</Version>
  <RevisionHistory/>
  <Outputs>
    <Output>
      <CompositionName>compostion name</CompositionName>
      <UniqueID>e02148f3-7956-d8b6-8f79-bd55f42a8294</UniqueID>
      <NumberVideoTracks>1</NumberVideoTracks>
      <CanvasAspectRatio>1.777778</CanvasAspectRatio>
      <ImageAspectRatio>1.777778</ImageAspectRatio>
      <Video>
        <Track>
          <TrackName>track name</TrackName>
          <UniqueID>a34e595f-a9e3-c2ec-6e08-b958c35c7e76</UniqueID>
          <EditRate>24 1</EditRate>
          <ColorEncoding>
            <Primaries>
              <Red>0.708 0.292</Red>
              <Green>0.17 0.797</Green>
              <Blue>0.131 0.046</Blue>
            </Primaries>
            <WhitePoint>0.3127 0.329</WhitePoint>
            <PeakBrightness>10000</PeakBrightness>
            <MinimumBrightness>0</MinimumBrightness>
            <Encoding>pq</Encoding>
            <ColorSpace>rgb</ColorSpace>
            <SignalRange>computer</SignalRange>
          </ColorEncoding>
''' + GLOBAL

TAIL = '''        </Track>
      </Video>
    </Output>
  </Outputs>
</DolbyLabsMDF>
'''


def frame_xml(offset, l2, l8):
    s = '            <Frame>\n              <EditOffset>%d</EditOffset>\n              <PluginNode>\n                <DVDynamicData>\n' % offset
    s += '                  <Level1 level="1">\n                    <ImageCharacter>%s</ImageCharacter>\n                  </Level1>\n' % L1
    for tid, trim in l2:
        s += l2_block(tid, trim)
    for b in l8:
        s += l8_block(*b)
    s += '                </DVDynamicData>\n              </PluginNode>\n            </Frame>\n'
    return s


def shot_xml(duration, shot_l2, shot_l8, frames):
    s = '          <Shot>\n'
    s += '            <UniqueID>6f87b253-e58a-abd9-8df2-bc449219f294</UniqueID>\n'
    s += '            <Record>\n              <In>0</In>\n              <Duration>%d</Duration>\n            </Record>\n' % duration
    s += '            <PluginNode>\n              <DVDynamicData>\n'
    s += '                <Level1 level="1">\n                  <ImageCharacter>%s</ImageCharacter>\n                </Level1>\n' % L1
    for tid, trim in shot_l2:
        s += l2_block(tid, trim)
    s += L9
    for b in shot_l8:
        s += l8_block(*b)
    s += '              </DVDynamicData>\n            </PluginNode>\n'
    for fr in frames:
        s += frame_xml(*fr)
    s += '          </Shot>\n'
    return s


def make_v510(shot_l2, shot_l8, frames, duration=1):
    return HEAD + shot_xml(duration, shot_l2, shot_l8, frames) + TAIL


def w(name, s):
    p = os.path.join(XMLDIR, name + '.xml')
    with open(p, 'w') as f:
        f.write(s)
    return p


def single(name, l2, l8, extra_shot_l2=(), extra_shot_l8=(), frame_l2=None, frame_l8=None):
    """Single-frame case: payload repeated at shot and frame level by default."""
    shot_l2 = list(l2) + list(extra_shot_l2)
    shot_l8 = list(l8) + list(extra_shot_l8)
    fl2 = list(l2) if frame_l2 is None else list(frame_l2)
    fl8 = list(l8) if frame_l8 is None else list(frame_l8)
    return make_v510(shot_l2, shot_l8, [(0, fl2, fl8)], 1)


CASES = {}

# --- single-frame core cases (v5.1.0 + L254 2 2) -----------------------------
CASES['alpha'] = ('base_l2_neutral', 'L2 TID1 neutral, no L8', single('alpha', [(1, NEUTRAL)], []))
CASES['bravo'] = ('l2_lift', 'L2 TID1 lift=0.4, no L8', single('bravo', [(1, LIFT04)], []))
CASES['charlie'] = ('l2_full', 'L2 TID1 trim 0 0 0 0.4 0.2 0.3 0.4 0.5 0.6, no L8', single('charlie', [(1, FULL)], []))
CASES['delta'] = ('l2_neutral_plus_l8', 'L2 TID1 neutral + L8 TID1 lift=0.4',
                  single('delta', [(1, NEUTRAL)], [(1, [0.4, 0, 0, 0, 0, 0])]))
CASES['echo'] = ('l2_lift_plus_l8', 'L2 TID1 lift=0.4 + L8 TID1 lift=0.2',
                 single('echo', [(1, LIFT04)], [(1, [0.2, 0, 0, 0, 0, 0])]))
CASES['foxtrot'] = ('l8_only', 'no L2 + L8 TID1 lift=0.4', single('foxtrot', [], [(1, [0.4, 0, 0, 0, 0, 0])]))
CASES['golf'] = ('l8_only_full', 'no L2 + L8 TID1 0.4 0.2 0.3 0.4 0.5 0.6',
                 single('golf', [], [(1, [0.4, 0.2, 0.3, 0.4, 0.5, 0.6])]))
CASES['hotel'] = ('l8_only_midclip', 'no L2 + L8 TID1 mid=0.07 clip=0.08, L8Trim=0',
                  single('hotel', [], [(1, [0] * 6, 0.07, 0.08)]))
CASES['india'] = ('l8_only_vec', 'no L2 + L8 TID1 vectors 0.5, L8Trim=0',
                  single('india', [], [(1, [0] * 6, 0, 0, (0.5, 0, 0, 0, 0, 0), (0.5, 0, 0, 0, 0, 0))]))
CASES['juliet'] = ('l8_only_midclip_vec', 'no L2 + L8 TID1 mid/clip/vectors, L8Trim=0',
                   single('juliet', [], [(1, [0] * 6, 0.07, 0.08, (0.5, 0, 0, 0, 0, 0), (0.5, 0, 0, 0, 0, 0))]))
CASES['kilo'] = ('no_l2_no_l8', 'no L2, no L8 at all', single('kilo', [], []))
CASES['lima'] = ('l2_other_target_plus_l8', 'L2 TID28 lift=0.4 (no TID1) + L8 TID1 lift=0.4',
                 single('lima', [(28, LIFT04)], [(1, [0.4, 0, 0, 0, 0, 0])]))
CASES['mike'] = ('l2_other_target_only', 'L2 TID28 lift=0.4 only (no TID1, no L8)',
                 single('mike', [(28, LIFT04)], []))
CASES['november'] = ('l8_other_target_only', 'no L2 + L8 TID28 lift=0.4 only',
                     single('november', [], [(28, [0.4, 0, 0, 0, 0, 0])]))
CASES['oscar'] = ('l2_t1_t28_plus_l8', 'L2 TID1 lift=0.4 + L2 TID28 lift=0.4 + L8 TID1 lift=0.2',
                  single('oscar', [(1, LIFT04), (28, LIFT04)], [(1, [0.2, 0, 0, 0, 0, 0])]))
# duplicates: only at shot level, frame has no L2/L8 (inherits shot)
CASES['papa'] = ('dup_l2_lift_then_zero', 'duplicate L2 TID1: lift=0.4 first, neutral second (shot only)',
                 make_v510([(1, LIFT04), (1, NEUTRAL)], [], [(0, [], [])], 1))
CASES['quebec'] = ('dup_l2_zero_then_lift', 'duplicate L2 TID1: neutral first, lift=0.4 second (shot only)',
                   make_v510([(1, NEUTRAL), (1, LIFT04)], [], [(0, [], [])], 1))

# --- sequence cases (3 identical frames, per-frame payload only) ------------
SEQ = [
    ('seqA', 'seq_l2_f0_l8_f1', 'frame0 L2 TID1 lift=0.4; frame1 L8 TID1 lift=0.4; frame2 none',
     [(0, [(1, LIFT04)], []), (1, [], [(1, [0.4, 0, 0, 0, 0, 0])]), (2, [], [])]),
    ('seqB', 'seq_l2_f0_l8_f1f2', 'frame0 L2 TID1 lift=0.4; frames1,2 L8 TID1 lift=0.4',
     [(0, [(1, LIFT04)], []), (1, [], [(1, [0.4, 0, 0, 0, 0, 0])]), (2, [], [(1, [0.4, 0, 0, 0, 0, 0])])]),
    ('seqC', 'seq_l2_f0_only', 'frame0 L2 TID1 lift=0.4; frames1,2 none (reference)',
     [(0, [(1, LIFT04)], []), (1, [], []), (2, [], [])]),
    ('seqD', 'seq_l8_all', 'all frames L8 TID1 lift=0.4 (reference)',
     [(0, [], [(1, [0.4, 0, 0, 0, 0, 0])]), (1, [], [(1, [0.4, 0, 0, 0, 0, 0])]),
      (2, [], [(1, [0.4, 0, 0, 0, 0, 0])])]),
    ('seqE', 'seq_l2_f0_t28_l8_f1', 'frame0 L2 TID28 lift=0.4; frame1 L8 TID1 lift=0.4; frame2 none',
     [(0, [(28, LIFT04)], []), (1, [], [(1, [0.4, 0, 0, 0, 0, 0])]), (2, [], [])]),
]
for code, name, desc, frames in SEQ:
    CASES[code] = (name, desc, make_v510([], [], frames, 3))


def main():
    os.makedirs(XMLDIR, exist_ok=True)
    # base reference for diffs: alpha
    base_xml = CASES['alpha'][2]
    meta = {}
    diffs = []
    for code, (name, desc, s) in CASES.items():
        p = w(code, s)
        meta[code] = {
            'name': name, 'description': desc, 'xml': 'xml/%s.xml' % code,
            'sha256': hashlib.sha256(s.encode()).hexdigest(),
        }
        d = list(difflib.unified_diff(base_xml.splitlines(True), s.splitlines(True),
                                      fromfile='alpha.xml(base)', tofile=code + '.xml', n=1))
        if d:
            diffs.append('===== %s (%s) vs alpha =====\n' % (code, name) + ''.join(d))

    # --- v2.0.5 variants derived from the copied reference --------------------
    ref_path = os.path.join(XMLDIR, 'v205_l8_ref.xml')
    ref = open(ref_path).read()
    # strip the DolbyEDR level="8" block
    pat = re.compile(r'\n\s*<DolbyEDR level="8">.*?</DolbyEDR>', re.S)
    assert pat.search(ref), 'level 8 block not found in v205 reference'
    nol8 = pat.sub('', ref)
    p = w('romeo', nol8)
    meta['romeo'] = {'name': 'v205_nol8', 'description': 'v2.0.5 XML, L2 neutral, L8 block removed',
                     'xml': 'xml/romeo.xml', 'sha256': hashlib.sha256(nol8.encode()).hexdigest()}
    # v2.0.5 with L2 TID1 lift=0.4
    lift = nol8.replace('<Trim>0,0,0,0,0,0,0,0,0</Trim>', '<Trim>0,0,0,0.4,0,0,0,0,0</Trim>', 1)
    assert lift != nol8
    p = w('sierra', lift)
    meta['sierra'] = {'name': 'v205_l2_lift', 'description': 'v2.0.5 XML, L2 TID1 lift=0.4, no L8',
                      'xml': 'xml/sierra.xml', 'sha256': hashlib.sha256(lift.encode()).hexdigest()}
    meta['tango'] = {'name': 'v205_l8_ref', 'description': 'v2.0.5 XML with DolbyEDR level=8 (copied reference)',
                     'xml': 'xml/v205_l8_ref.xml',
                     'sha256': hashlib.sha256(ref.encode()).hexdigest()}

    with open(os.path.join(ROOT, 'cases.json'), 'w') as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    with open(os.path.join(ROOT, 'xml_diffs.txt'), 'w') as f:
        f.write('\n'.join(diffs))
    print('wrote %d XMLs; %d diffs' % (len(meta), len(diffs)))


if __name__ == '__main__':
    main()
