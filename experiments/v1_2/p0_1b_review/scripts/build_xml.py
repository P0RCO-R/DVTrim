#!/usr/bin/env python3
"""Generate the review's own XML files (v5.1.0+CMVersion 2 2 and v2.0.5).

Writes under work/v1_2/p0_1b_review/xml/ only. Also emits xml_manifest.json
with a machine-checked summary of each XML's key fields.
"""
import hashlib
import json
import os
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = '/mnt/data/DV/work/v1_2/p0_1b_review'
XMLDIR = os.path.join(ROOT, 'xml')
sys.path.insert(0, HERE)
from cases_review import CASES, CASES_BY_NAME  # noqa: E402

NS = 'http://www.dolby.com/schemas/dvmd/5_1_0'


def fmt(v):
    s = '%g' % v
    return s


def trim_l2(lift):
    a = ['0'] * 9
    a[3] = fmt(lift)
    return ' '.join(a)


def trim_l8(lift):
    a = ['0'] * 6
    a[0] = fmt(lift)
    return ' '.join(a)


def l2_xml(tid, lift, indent):
    p = ' ' * indent
    return (f'{p}<Level2 level="2">\n'
            f'{p}  <TID>{tid}</TID>\n'
            f'{p}  <Trim>{trim_l2(lift)}</Trim>\n'
            f'{p}</Level2>\n')


def l8_xml(d, indent):
    p = ' ' * indent
    return (f'{p}<Level8 level="8">\n'
            f'{p}  <TID>{d["tid"]}</TID>\n'
            f'{p}  <L8Trim>{trim_l8(d["lift"])}</L8Trim>\n'
            f'{p}  <MidContrastBias>{fmt(d["mid"])}</MidContrastBias>\n'
            f'{p}  <HighlightClipping>{fmt(d["clip"])}</HighlightClipping>\n'
            f'{p}  <SaturationVectorField>{" ".join(fmt(x) for x in d["sat"])}</SaturationVectorField>\n'
            f'{p}  <HueVectorField>{" ".join(fmt(x) for x in d["hue"])}</HueVectorField>\n'
            f'{p}</Level8>\n')


V510_HEAD = '''<?xml version="1.0" encoding="UTF-8"?>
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
          <PluginNode>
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
          <Shot>
            <UniqueID>6f87b253-e58a-abd9-8df2-bc449219f294</UniqueID>
            <Record>
              <In>0</In>
              <Duration>{duration}</Duration>
            </Record>
            <PluginNode>
              <DVDynamicData>
                <Level1 level="1">
                  <ImageCharacter>0 0.300122 0.751893</ImageCharacter>
                </Level1>
{shot_blocks}                <Level9 level="9">
                  <SourceColorModel>255</SourceColorModel>
                  <SourceColorPrimary>0.708 0.292 0.17 0.797 0.131 0.046 0.3127 0.329</SourceColorPrimary>
                </Level9>
              </DVDynamicData>
            </PluginNode>
{frames}          </Shot>
        </Track>
      </Video>
    </Output>
  </Outputs>
</DolbyLabsMDF>
'''

V510_FRAME = '''            <Frame>
              <EditOffset>{i}</EditOffset>
              <PluginNode>
                <DVDynamicData>
                  <Level1 level="1">
                    <ImageCharacter>0 0.300122 0.751893</ImageCharacter>
                  </Level1>
{blocks}                </DVDynamicData>
              </PluginNode>
            </Frame>
'''

# ---- v2.0.5 template (schema reference: P0-1b's v205_l8_ref.xml layout) ----
V205_HEAD = '''<?xml version="1.0" encoding="UTF-8"?>
<DolbyLabsMDF version="2.0.5" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <RevisionHistory>
    <Revision>
      <DateTime>2026-12-23T01:44:45+08:00</DateTime>
      <Author>Dolby</Author>
      <Software>metafier</Software>
      <SoftwareVersion>6.0.0-alpha1</SoftwareVersion>
      <Comment>Metadata downgraded from version 5.1.0 to version 2.0.5</Comment>
    </Revision>
  </RevisionHistory>
  <SourceList>
    <Source type="Video">
      <UniqueID>9bd17f11-7daf-47ae-affc-d302c42c08aa</UniqueID>
    </Source>
  </SourceList>
  <Outputs>
    <Output name="compostion name">
      <UniqueID>e02148f3-7956-d8b6-8f79-bd55f42a8294</UniqueID>
      <NumberVideoTracks>1</NumberVideoTracks>
      <CanvasAspectRatio>1.777778</CanvasAspectRatio>
      <ImageAspectRatio>1.777778</ImageAspectRatio>
      <Video>
        <Track name="track name">
          <UniqueID>a34e595f-a9e3-c2ec-6e08-b958c35c7e76</UniqueID>
          <Rate>
            <n>24</n>
            <d>1</d>
          </Rate>
          <ColorEncoding>
            <Primaries>
              <Red>0.708,0.292</Red>
              <Green>0.17,0.797</Green>
              <Blue>0.131,0.046</Blue>
            </Primaries>
            <WhitePoint>0.3127,0.329</WhitePoint>
            <MinimumBrightness>0</MinimumBrightness>
            <PeakBrightness>10000</PeakBrightness>
            <Encoding>pq</Encoding>
            <ColorSpace>rgb</ColorSpace>
            <SignalRange>computer</SignalRange>
            <BitDepth>16</BitDepth>
            <ChromaFormat>444</ChromaFormat>
          </ColorEncoding>
          <PluginNode>
            <DolbyEDR>
              <AlgorithmVersions>2,2</AlgorithmVersions>
              <Characteristics level="0">
                <MasteringDisplay id="21" name="1000-nit, BT.2020, D65, ST.2084, Full">
                  <ID>21</ID>
                  <Name>1000-nit, BT.2020, D65, ST.2084, Full</Name>
                  <Primaries>
                    <Red>0.708,0.292</Red>
                    <Green>0.17,0.797</Green>
                    <Blue>0.131,0.046</Blue>
                  </Primaries>
                  <WhitePoint>0.3127,0.329</WhitePoint>
                  <MinimumBrightness>0.0001</MinimumBrightness>
                  <PeakBrightness>1000</PeakBrightness>
                  <Encoding>pq</Encoding>
                  <ColorSpace>rgb</ColorSpace>
                  <SignalRange>computer</SignalRange>
                  <DiagonalSize>42</DiagonalSize>
                  <BitDepth>16</BitDepth>
                  <ChromaFormat>444</ChromaFormat>
                </MasteringDisplay>
                <TargetDisplay id="1" name="100-nit, BT.709, BT.1886, Full (HOME)">
                  <ID>1</ID>
                  <Name>100-nit, BT.709, BT.1886, Full (HOME)</Name>
                  <Primaries>
                    <Red>0.64,0.33</Red>
                    <Green>0.3,0.6</Green>
                    <Blue>0.15,0.06</Blue>
                  </Primaries>
                  <WhitePoint>0.3127,0.329</WhitePoint>
                  <MinimumBrightness>0.005</MinimumBrightness>
                  <PeakBrightness>100</PeakBrightness>
                  <Encoding>gamma_bt1886</Encoding>
                  <ColorSpace>rgb</ColorSpace>
                  <SignalRange>computer</SignalRange>
                  <DiagonalSize>42</DiagonalSize>
                  <BitDepth>16</BitDepth>
                  <ChromaFormat>444</ChromaFormat>
                </TargetDisplay>
                <TargetDisplay id="28" name="600-nit, BT.2020, ST.2084, Full (HOME)">
                  <ID>28</ID>
                  <Name>600-nit, BT.2020, ST.2084, Full (HOME)</Name>
                  <Primaries>
                    <Red>0.708,0.292</Red>
                    <Green>0.17,0.797</Green>
                    <Blue>0.131,0.046</Blue>
                  </Primaries>
                  <WhitePoint>0.3127,0.329</WhitePoint>
                  <MinimumBrightness>0</MinimumBrightness>
                  <PeakBrightness>600</PeakBrightness>
                  <Encoding>pq</Encoding>
                  <ColorSpace>rgb</ColorSpace>
                  <SignalRange>computer</SignalRange>
                  <DiagonalSize>42</DiagonalSize>
                  <BitDepth>16</BitDepth>
                  <ChromaFormat>444</ChromaFormat>
                </TargetDisplay>
                <TargetDisplay id="49" name="1000-nit, BT.2020, ST.2084, Full (HOME)">
                  <ID>49</ID>
                  <Name>1000-nit, BT.2020, ST.2084, Full (HOME)</Name>
                  <Primaries>
                    <Red>0.708,0.292</Red>
                    <Green>0.17,0.797</Green>
                    <Blue>0.131,0.046</Blue>
                  </Primaries>
                  <WhitePoint>0.3127,0.329</WhitePoint>
                  <MinimumBrightness>0</MinimumBrightness>
                  <PeakBrightness>1000</PeakBrightness>
                  <Encoding>pq</Encoding>
                  <ColorSpace>rgb</ColorSpace>
                  <SignalRange>computer</SignalRange>
                  <DiagonalSize>42</DiagonalSize>
                  <BitDepth>16</BitDepth>
                  <ChromaFormat>444</ChromaFormat>
                </TargetDisplay>
              </Characteristics>
            </DolbyEDR>
          </PluginNode>
          <Shot>
            <UniqueID>6f87b253-e58a-abd9-8df2-bc449219f294</UniqueID>
            <Source>
              <ParentID>0</ParentID>
              <In>0</In>
            </Source>
            <Record>
              <In>0</In>
              <Duration>1</Duration>
            </Record>
            <PluginNode>
              <DolbyEDR level="1">
                <ImageCharacter>0,0.300122,0.751893</ImageCharacter>
              </DolbyEDR>
{shot_blocks}            </PluginNode>
          </Shot>
        </Track>
      </Video>
    </Output>
  </Outputs>
</DolbyLabsMDF>
'''


def l2_v205(tid, lift):
    # comma-separated Trim in v2.0.5
    a = ['0'] * 9
    a[3] = fmt(lift)
    return (f'              <DolbyEDR level="2">\n'
            f'                <TID>{tid}</TID>\n'
            f'                <Trim>{",".join(a)}</Trim>\n'
            f'              </DolbyEDR>\n')


def l8_v205(d):
    return (f'              <DolbyEDR level="8">\n'
            f'                <TID>{d["tid"]}</TID>\n'
            f'                <L8Trim>{",".join([fmt(d["lift"])] + ["0"] * 5)}</L8Trim>\n'
            f'                <MidContrastBias>{fmt(d["mid"])}</MidContrastBias>\n'
            f'                <HighlightClipping>{fmt(d["clip"])}</HighlightClipping>\n'
            f'                <SaturationVectorField>{",".join(fmt(x) for x in d["sat"])}</SaturationVectorField>\n'
            f'                <HueVectorField>{",".join(fmt(x) for x in d["hue"])}</HueVectorField>\n'
            f'              </DolbyEDR>\n')


def build_v510(c):
    shot_blocks = ''.join(l2_xml(t, v, 16) for t, v in c['shot_l2'])
    shot_blocks += ''.join(l8_xml(d, 16) for d in c['shot_l8'])
    frames = ''
    for i, fd in enumerate(c['frames']):
        blocks = ''.join(l2_xml(t, v, 18) for t, v in fd['l2'])
        blocks += ''.join(l8_xml(d, 18) for d in fd['l8'])
        frames += V510_FRAME.format(i=i, blocks=blocks)
    return V510_HEAD.format(duration=c['n'], shot_blocks=shot_blocks,
                            frames=frames)


def build_v205(c):
    blocks = ''.join(l2_v205(t, v) for t, v in c['shot_l2'])
    blocks += ''.join(l8_v205(d) for d in c['shot_l8'])
    return V205_HEAD.format(shot_blocks=blocks)


def xml_summary(path):
    """Machine-check key fields of a generated XML."""
    tree = ET.parse(path)
    root = tree.getroot()
    ns = {'d': NS}

    def strip(tag):
        return tag.split('}')[-1]

    out = {'file': os.path.basename(path),
           'root': strip(root.tag), 'root_version_attr': root.attrib.get('version')}
    if root.attrib.get('version') == '2.0.5':
        out['format'] = 'v2.0.5'
        alg = root.find('.//{*}AlgorithmVersions')
        out['AlgorithmVersions'] = alg.text if alg is not None else None
        out['Version_elem'] = None
        out['CMVersion_elem'] = None
        out['DolbyEDR_levels'] = [e.attrib.get('level') for e in root.iter()
                                  if strip(e.tag) == 'DolbyEDR' and 'level' in e.attrib]
        out['TIDs'] = [e.text for e in root.iter() if strip(e.tag) == 'TID']
        out['Trims'] = [e.text for e in root.iter() if strip(e.tag) == 'Trim']
        out['L8Trims'] = [e.text for e in root.iter() if strip(e.tag) == 'L8Trim']
        out['Frame_count'] = len([e for e in root.iter() if strip(e.tag) == 'Frame'])
        out['Shot_count'] = len([e for e in root.iter() if strip(e.tag) == 'Shot'])
        return out
    out['format'] = 'v5.1.0'
    out['Version_elem'] = root.findtext('{*}Version')
    out['CMVersion_elem'] = root.findtext('.//{*}CMVersion')
    out['DolbyEDR_levels'] = []
    out['Level2_count'] = len([e for e in root.iter() if strip(e.tag) == 'Level2'])
    out['Level8_count'] = len([e for e in root.iter() if strip(e.tag) == 'Level8'])
    out['Frame_count'] = len([e for e in root.iter() if strip(e.tag) == 'Frame'])
    out['Shot_count'] = len([e for e in root.iter() if strip(e.tag) == 'Shot'])
    out['TIDs'] = [e.text for e in root.iter() if strip(e.tag) == 'TID']
    out['Trims'] = [e.text for e in root.iter() if strip(e.tag) == 'Trim']
    out['L8Trims'] = [e.text for e in root.iter() if strip(e.tag) == 'L8Trim']
    return out


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def main():
    os.makedirs(XMLDIR, exist_ok=True)
    manifest = []
    for c in CASES:
        xml = build_v510(c) if c['kind'] == 'v510' else build_v205(c)
        path = os.path.join(XMLDIR, c['case'] + '.xml')
        with open(path, 'w') as f:
            f.write(xml)
        s = xml_summary(path)
        s.update(case=c['case'], claim=c['claim'], kind=c['kind'],
                 sha256=sha256(path), n=c['n'])
        manifest.append(s)
        # sanity checks against case definition
        assert s['format'] == ('v5.1.0' if c['kind'] == 'v510' else 'v2.0.5'), c['case']
        if c['kind'] == 'v510':
            assert s['Version_elem'] == '5.1.0', c['case']
            assert s['CMVersion_elem'] == '2 2', c['case']
            assert s['Frame_count'] == c['n'], (c['case'], s['Frame_count'])
            assert s['Level2_count'] == len(c['shot_l2']) + sum(len(f['l2']) for f in c['frames']), c['case']
            assert s['Level8_count'] == len(c['shot_l8']) + sum(len(f['l8']) for f in c['frames']), c['case']
        else:
            assert s['AlgorithmVersions'] == '2,2', c['case']
            assert s['Frame_count'] == 0, c['case']
    with open(os.path.join(ROOT, 'xml_manifest.json'), 'w') as f:
        json.dump(manifest, f, indent=1, ensure_ascii=False)
    print('generated %d XMLs; manifest -> xml_manifest.json' % len(manifest))
    for s in manifest:
        if s['case'] in ('refNeutral', 'refLiftFour', 'refLiftTwo',
                         'seqMixOne', 'seqMixThree', 'legacyL8',
                         'l8Extras', 'twentyEightLiftL8OneTwo',
                         'dupLiftNeutralFrame', 'shotL2FrameL8'):
            print(' ', s['case'], '| fmt=%s Ver=%s CM=%s frames=%s L2=%s L8=%s TIDs=%s trims=%s L8trims=%s' % (
                s['format'], s.get('Version_elem'), s.get('CMVersion_elem'),
                s['Frame_count'], s.get('Level2_count', '-'),
                s.get('Level8_count', s.get('DolbyEDR_levels')),
                s['TIDs'], s['Trims'], s['L8Trims']))


if __name__ == '__main__':
    main()
