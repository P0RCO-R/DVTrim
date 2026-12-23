#!/usr/bin/env python3
"""RPU(export JSON) -> cm_offline reference XML reconstructor (P0-6 experiment).

Scope: CM 2.9 target 1 acceptance-fixture reconstruction only.  Writes XML that
cm_offline reads.  No production code, no DVTtrim imports, no git writes.

Rules implemented (all derived from P0-2 / P0-2-review / P1-A review):
  * flatten shot/frame: use the per-frame RPU block lists (the RPU has no shot
    object); every frame gets one shot-level record with the frame's effective
    blocks, no <Frame> elements.
  * preserve RPU bitstream order for L2 and L8 blocks (as exported by
    dovi_tool from the parsed RPU).
  * L1: ImageCharacter min,avg,max = code/4095 in float32-precision decimal.
  * L2: target_max_pq -> TID via {2081:1, 2851:28, 3079:49}; other targets are
    flagged unknown_target (excluded from acceptance; emitted only if the
    caller asks for an annotated mapping, see target_tid()).
  * L2/L8 trim: inverse of cm_offline's CM29Params parameterisation
        S=trim_slope/2048-1, O=trim_offset/2048-1, P=trim_power/2048-1
        gain=S+O, lift=2O/(S+2+O), gamma=2*(2/(P+2)-1)
        chroma=(chroma_w-2048)/2048, sat=(sat-2048)/2048, ms=(ms-2048)/2048
  * mastering display: nits = PQ_EOTF(source_min_pq/4095), PQ_EOTF(source_max_pq/4095)
  * L8: <L8Trim> six values from the same inverse; TID = target_display_index;
    length/extras re-encoded only for completeness (mid/clip/vectors).
  * version: v5.1.0 + <Level254><CMVersion>2 2</CMVersion> when any L8 block
    exists; v2.0.5 when only L1/L2 (no L8).
"""
import json
import math

M1 = 2610.0 / 16384.0
M2 = 2523.0 / 32.0
C1 = 3424.0 / 4096.0
C2 = 2413.0 / 128.0
C3 = 2392.0 / 128.0

TID_TO_TARGET = {1: 2081, 28: 2851, 49: 3079}
TARGET_TO_TID = {v: k for k, v in TID_TO_TARGET.items()}
# research-only canonical representative TIDs for non-{1,28,49} targets (many-to-one):
# 1787 -> TID16/18/21 (48 nit), 2112 -> TID42 (108 nit), 3388 -> TID37/38 (2000 nit)
TARGET_TO_TID_RESEARCH = {1787: 16, 2112: 42, 3388: 37}


def target_tid_for_recon(code):
    """Known-target TID, else research representative; None for unknown code."""
    if code in TARGET_TO_TID:
        return TARGET_TO_TID[code]
    return TARGET_TO_TID_RESEARCH.get(code)


def pq_eotf(code):
    """PQ EOTF: normalized code [0,1] -> nits (ST.2084)."""
    v = min(max(float(code), 0.0), 1.0)
    y = v ** (1.0 / M2)
    n = max(y - C1, 0.0) / (C2 - C3 * y)
    return (n ** (1.0 / M1) * 10000.0) if n > 0.0 else 0.0


def fmt(x):
    """Full-precision decimal (12 significant digits, like P0-2)."""
    return '%.12g' % float(x)


def l1_from_codes(c):
    """c = [min_pq,max_pq,avg_pq] -> XML ImageCharacter triple (min,avg,max)."""
    return [fmt(c[0] / 4095.0), fmt(c[2] / 4095.0), fmt(c[1] / 4095.0)]


def trim_inverse(codes):
    """Six L2/L8 12-bit codes -> XML lift,gain,gamma,chroma,sat,ms."""
    slope, offset, power, chroma, sat, ms = codes
    S = slope / 2048.0 - 1.0
    O = offset / 2048.0 - 1.0
    P = power / 2048.0 - 1.0
    gain = S + O
    lift = 2.0 * O / (S + 2.0 + O)
    gamma = 2.0 * (2.0 / (P + 2.0) - 1.0)
    return [lift, gain, gamma, (chroma - 2048) / 2048.0,
            (sat - 2048) / 2048.0, (ms - 2048) / 2048.0]


def classify_blocks(blocks):
    """Extract ordered L1/L2/L8 lists from a generic RPU frame block list."""
    l1, l2, l8, other = None, [], [], []
    for b in blocks:
        name = next(iter(b))
        if name == 'Level1':
            v = b['Level1']; l1 = [v['min_pq'], v['max_pq'], v['avg_pq']]
        elif name == 'Level2':
            l2.append(b['Level2'])
        elif name == 'Level8':
            l8.append(b['Level8'])
        else:
            other.append(name)
    return l1, l2, l8, other


def frame_scope(frame):
    """Combine the cmv29 + cmv40 block lists of one RPU frame in bitstream order.

    The JSON export parts the block list by container: cmv29_metadata holds
    L1/L2/L5/L6 and cmv40_metadata holds L3/L8/... .  L2 order is the order in
    cmv29_metadata.ext_metadata_blocks; L8 order is the order in
    cmv40_metadata.ext_metadata_blocks.  L1 lives in cmv29.
    """
    dm = frame['vdr_dm_data']
    v29 = dm.get('cmv29_metadata') or {}
    v40 = dm.get('cmv40_metadata') or {}
    b29 = v29.get('ext_metadata_blocks') or []
    b40 = v40.get('ext_metadata_blocks') or []
    l1, l2, l8, other = classify_blocks(b29)
    _, _, l8b, otherb = classify_blocks(b40)
    l8 = l8b
    other = other + otherb + ['Level254'] * sum(1 for b in b40 if 'Level254' in b)
    l25 = [b['Level254'] for b in b40 if 'Level254' in b]
    return dict(l1=l1, l2=l2, l8=l8, other=other,
                l254=(l25[0] if l25 else None),
                source_min=dm.get('source_min_pq'), source_max=dm.get('source_max_pq'))


def reconstruct(frames, version=None):
    """Build a reference XML for a sequence of RPU frame JSON objects.

    Returns (xml_text, meta) where meta records per-frame block order and
    any unknown target/TID classifications.
    """
    scopes = [frame_scope(f) for f in frames]
    any_l8 = any(s['l8'] for s in scopes)
    if version is None:
        version = 'v510' if any_l8 else 'v205'
    metas = []
    for idx, s in enumerate(scopes):
        known, unknown = [], []
        for b in s['l2']:
            tid = TARGET_TO_TID.get(b['target_max_pq'])
            if tid is None:
                unknown.append(('L2', b['target_max_pq']))
            else:
                known.append(('L2', tid, b['target_max_pq']))
        for b in s['l8']:
            tid = b['target_display_index']
            if tid in TID_TO_TARGET:
                known.append(('L8', tid))
            else:
                unknown.append(('L8', tid))
        metas.append(dict(frame=idx, l1=s['l1'],
                          l2_order=[b['target_max_pq'] for b in s['l2']],
                          l8_order=[b['target_display_index'] for b in s['l8']],
                          known=known, unknown=unknown,
                          source_codes=[s['source_min'], s['source_max']],
                          l254=s['l254']))
    return build_xml(scopes, version), dict(version=version, frames=metas)


def build_xml(scopes, version):
    """Emit the cm_offline XML (v2.0.5 or v5.1.0+L254 2 2)."""
    if version == 'v205':
        return build_v205(scopes)
    return build_v510(scopes)


def _num(s):
    return fmt(s)


def _trim_text(vals):
    return ' '.join(fmt(v) for v in vals)


def _l8_fields(b):
    """Return L8Trim values and optional mid/clip/vectors (only if non-default)."""
    trim = trim_inverse([b['trim_slope'], b['trim_offset'], b['trim_power'],
                         b['trim_chroma_weight'], b['trim_saturation_gain'],
                         b['ms_weight']])[:6]
    mid = b.get('target_mid_contrast', 2048)
    clip = b.get('clip_trim', 2048)
    sat = [b.get('saturation_vector_field%d' % i, 128) for i in range(6)]
    hue = [b.get('hue_vector_field%d' % i, 128) for i in range(6)]
    return trim, mid, clip, sat, hue


def _l8_xml_block(b, indent):
    # cm_offline's Level8 XML parser REQUIRES all four extra children even in
    # CM2.9 mode (they are ignored there); a missing tag is a fatal parse FAIL.
    trim, mid, clip, sat, hue = _l8_fields(b)
    lines = []
    lines.append(indent + '<Level8 level="8">')
    lines.append(indent + '  <TID>%d</TID>' % b['target_display_index'])
    lines.append(indent + '  <L8Trim>%s</L8Trim>' % _trim_text(trim))
    lines.append(indent + '  <MidContrastBias>%s</MidContrastBias>' % fmt((mid - 2048) / 2048.0))
    lines.append(indent + '  <HighlightClipping>%s</HighlightClipping>' % fmt((clip - 2048) / 2048.0))
    lines.append(indent + '  <SaturationVectorField>%s</SaturationVectorField>' %
                 _trim_text([(v - 128) / 128.0 for v in sat]))
    lines.append(indent + '  <HueVectorField>%s</HueVectorField>' %
                 _trim_text([(v - 128) / 128.0 for v in hue]))
    lines.append(indent + '</Level8>')
    return lines


def _l2_xml_block(b, tid, indent):
    vals = trim_inverse([b['trim_slope'], b['trim_offset'], b['trim_power'],
                         b['trim_chroma_weight'], b['trim_saturation_gain'],
                         b['ms_weight']])[:6]
    return [indent + '<Level2 level="2">',
            indent + '  <TID>%d</TID>' % tid,
            indent + '  <Trim>0 0 0 %s</Trim>' % _trim_text(vals),
            indent + '</Level2>']


def _targets_xml():
    # All 11 libdovi preset target displays (mirrors the P1-A review template).
    # They are structural: cm_offline matches trims by TID and looks up the
    # target's peak nits to derive target_max_pq.  Only {1,28,49} are in the
    # 1.2.0 acceptance whitelist; the others are present so research-only
    # unknown-target reference XMLs can be evaluated.
    targets = [
        ('1', '100-nit, BT.709, BT.1886, Full (HOME)', '0.64 0.33', '0.3 0.6', '0.15 0.06', '100', '0.005', 'gamma_bt1886'),
        ('16', '48-nit, BT.709, BT.1886, Full', '0.64 0.33', '0.3 0.6', '0.15 0.06', '48', '0.005', 'gamma_bt1886'),
        ('18', '48-nit, BT.2020, ST.2084, Full', '0.708 0.292', '0.17 0.797', '0.131 0.046', '48', '0.005', 'pq'),
        ('21', '48-nit, BT.2020, ST.2084, Full', '0.708 0.292', '0.17 0.797', '0.131 0.046', '48', '0.005', 'pq'),
        ('27', '600-nit, BT.2020, ST.2084, Full', '0.708 0.292', '0.17 0.797', '0.131 0.046', '600', '0.005', 'pq'),
        ('28', '600-nit, BT.2020, ST.2084, Full (HOME)', '0.708 0.292', '0.17 0.797', '0.131 0.046', '600', '0', 'pq'),
        ('37', '2000-nit, BT.2020, ST.2084, Full', '0.708 0.292', '0.17 0.797', '0.131 0.046', '2000', '0.005', 'pq'),
        ('38', '2000-nit, BT.2020, ST.2084, Full', '0.708 0.292', '0.17 0.797', '0.131 0.046', '2000', '0.005', 'pq'),
        ('42', '108-nit, BT.2020, ST.2084, Full', '0.708 0.292', '0.17 0.797', '0.131 0.046', '108', '0.005', 'pq'),
        ('48', '1000-nit, BT.2020, ST.2084, Full', '0.708 0.292', '0.17 0.797', '0.131 0.046', '1000', '0.005', 'pq'),
        ('49', '1000-nit, BT.2020, ST.2084, Full (HOME)', '0.708 0.292', '0.17 0.797', '0.131 0.046', '1000', '0', 'pq'),
    ]
    out = []
    for tid, name, r, g, b, peak, mn, eotf in targets:
        out.append(f'''              <TargetDisplay>
                <ID>{tid}</ID>
                <Name>{name}</Name>
                <Primaries>
                  <Red>{r}</Red>
                  <Green>{g}</Green>
                  <Blue>{b}</Blue>
                </Primaries>
                <WhitePoint>0.3127 0.329</WhitePoint>
                <PeakBrightness>{peak}</PeakBrightness>
                <MinimumBrightness>{mn}</MinimumBrightness>
                <EOTF>{eotf}</EOTF>
                <DiagonalSize>42</DiagonalSize>
                <ApplicationType>HOME</ApplicationType>
              </TargetDisplay>
''')
    return ''.join(out)


def _md_nits(s):
    return (pq_eotf(s['source_min'] / 4095.0), pq_eotf(s['source_max'] / 4095.0))


def build_v510(scopes):
    """One shot per frame (flattened), no <Frame> elements.  v5.1.0+L254 2 2."""
    first = scopes[0]
    mdmin, mdmax = _md_nits(first)
    parts = ['''<?xml version="1.0" encoding="UTF-8"?>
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
                <Name>%s-nit, BT.2020, D65, ST.2084, Full</Name>
                <Primaries>
                  <Red>0.708 0.292</Red>
                  <Green>0.17 0.797</Green>
                  <Blue>0.131 0.046</Blue>
                </Primaries>
                <WhitePoint>0.3127 0.329</WhitePoint>
                <PeakBrightness>%s</PeakBrightness>
                <MinimumBrightness>%s</MinimumBrightness>
                <DiagonalSize>42</DiagonalSize>
                <ApplicationType>ALL</ApplicationType>
              </MasteringDisplay>
%s            </DVGlobalData>
            <Level254 level="254">
              <DMMode>0</DMMode>
              <DMVersion>2</DMVersion>
              <CMVersion>2 2</CMVersion>
            </Level254>
          </PluginNode>
''' % (fmt(mdmax), fmt(mdmax), fmt(mdmin), _targets_xml())]
    # Per-frame shot records (flat scope: exactly the frame's RPU effective blocks)
    for i, s in enumerate(scopes):
        parts.append('''          <Shot>
            <UniqueID>6f87b253-e58a-abd9-8df2-bc449219f294</UniqueID>
            <Record>
              <In>%d</In>
              <Duration>1</Duration>
            </Record>
            <PluginNode>
              <DVDynamicData>
''' % i)
        l1 = l1_from_codes(s['l1'])
        parts.append('                <Level1 level="1">\n'
                     '                  <ImageCharacter>%s</ImageCharacter>\n'
                     '                </Level1>\n' % ' '.join(l1))
        for b in s['l2']:
            tid = target_tid_for_recon(b['target_max_pq'])
            if tid is None:
                tid = b['target_max_pq']  # annotated/unmapped fallback
            parts.append('\n'.join(_l2_xml_block(b, tid, '                ')) + '\n')
        for b in s['l8']:
            parts.append('\n'.join(_l8_xml_block(b, '                ')) + '\n')
        parts.append('''              </DVDynamicData>
            </PluginNode>
          </Shot>
''')
    parts.append('''        </Track>
      </Video>
    </Output>
  </Outputs>
</DolbyLabsMDF>
''')
    return ''.join(parts)


def _targets_xml_v205():
    """v2.0.5 uses comma decimals; same 11 target displays as _targets_xml()."""
    rows = [
        ('1', '100-nit, BT.709, BT.1886, Full (HOME)', '0.64,0.33', '0.3,0.6', '0.15,0.06', '100', '0.005', 'gamma_bt1886'),
        ('16', '48-nit, BT.709, BT.1886, Full', '0.64,0.33', '0.3,0.6', '0.15,0.06', '48', '0.005', 'gamma_bt1886'),
        ('18', '48-nit, BT.2020, ST.2084, Full', '0.708,0.292', '0.17,0.797', '0.131,0.046', '48', '0.005', 'pq'),
        ('21', '48-nit, BT.2020, ST.2084, Full', '0.708,0.292', '0.17,0.797', '0.131,0.046', '48', '0.005', 'pq'),
        ('27', '600-nit, BT.2020, ST.2084, Full', '0.708,0.292', '0.17,0.797', '0.131,0.046', '600', '0.005', 'pq'),
        ('28', '600-nit, BT.2020, ST.2084, Full (HOME)', '0.708,0.292', '0.17,0.797', '0.131,0.046', '600', '0', 'pq'),
        ('37', '2000-nit, BT.2020, ST.2084, Full', '0.708,0.292', '0.17,0.797', '0.131,0.046', '2000', '0.005', 'pq'),
        ('38', '2000-nit, BT.2020, ST.2084, Full', '0.708,0.292', '0.17,0.797', '0.131,0.046', '2000', '0.005', 'pq'),
        ('42', '108-nit, BT.2020, ST.2084, Full', '0.708,0.292', '0.17,0.797', '0.131,0.046', '108', '0.005', 'pq'),
        ('48', '1000-nit, BT.2020, ST.2084, Full', '0.708,0.292', '0.17,0.797', '0.131,0.046', '1000', '0.005', 'pq'),
        ('49', '1000-nit, BT.2020, ST.2084, Full (HOME)', '0.708,0.292', '0.17,0.797', '0.131,0.046', '1000', '0', 'pq'),
    ]
    out=[]
    for tid,name,r,g,b,peak,mn,eotf in rows:
        out.append("""                <TargetDisplay id="%s" name="%s">
                  <ID>%s</ID>
                  <Name>%s</Name>
                  <Primaries>
                    <Red>%s</Red>
                    <Green>%s</Green>
                    <Blue>%s</Blue>
                  </Primaries>
                  <WhitePoint>0.3127,0.329</WhitePoint>
                  <MinimumBrightness>%s</MinimumBrightness>
                  <PeakBrightness>%s</PeakBrightness>
                  <Encoding>%s</Encoding>
                  <ColorSpace>rgb</ColorSpace>
                  <SignalRange>computer</SignalRange>
                  <DiagonalSize>42</DiagonalSize>
                  <BitDepth>16</BitDepth>
                  <ChromaFormat>444</ChromaFormat>
                </TargetDisplay>
""" % (tid,name,tid,name,r,g,b,mn,peak,eotf))
    return ''.join(out)


def build_v205(scopes):
    """v2.0.5: one shot per frame.  No L8 (L8 requires v5.1.0)."""
    first = scopes[0]
    mdmin, mdmax = _md_nits(first)
    head = '''<?xml version="1.0" encoding="UTF-8"?>
<DolbyLabsMDF version="2.0.5" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <RevisionHistory>
    <Revision>
      <DateTime>2026-12-23T01:44:45+08:00</DateTime>
      <Author>Dolby</Author>
      <Software>metafier</Software>
      <SoftwareVersion>6.0.0-alpha1</SoftwareVersion>
      <Comment>P0-6 reconstructed reference XML</Comment>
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
                <MasteringDisplay id="21" name="%s-nit, BT.2020, D65, ST.2084, Full">
                  <ID>21</ID>
                  <Name>%s-nit, BT.2020, D65, ST.2084, Full</Name>
                  <Primaries>
                    <Red>0.708,0.292</Red>
                    <Green>0.17,0.797</Green>
                    <Blue>0.131,0.046</Blue>
                  </Primaries>
                  <WhitePoint>0.3127,0.329</WhitePoint>
                  <MinimumBrightness>%s</MinimumBrightness>
                  <PeakBrightness>%s</PeakBrightness>
                  <Encoding>pq</Encoding>
                  <ColorSpace>rgb</ColorSpace>
                  <SignalRange>computer</SignalRange>
                  <DiagonalSize>42</DiagonalSize>
                  <BitDepth>16</BitDepth>
                  <ChromaFormat>444</ChromaFormat>
                </MasteringDisplay>
@@TARGETS@@              </Characteristics>
            </DolbyEDR>
          </PluginNode>
''' % (fmt(mdmax), fmt(mdmax), fmt(mdmin), fmt(mdmax))
    head = head.replace('@@TARGETS@@', _targets_xml_v205())
    parts = [head]
    for i, s in enumerate(scopes):
        l1 = l1_from_codes(s['l1'])
        parts.append('''          <Shot>
            <UniqueID>6f87b253-e58a-abd9-8df2-bc449219f294</UniqueID>
            <Source>
              <ParentID>0</ParentID>
              <In>%d</In>
            </Source>
            <Record>
              <In>%d</In>
              <Duration>1</Duration>
            </Record>
            <PluginNode>
              <DolbyEDR level="1">
                <ImageCharacter>%s</ImageCharacter>
              </DolbyEDR>
''' % (i, i, ','.join(l1)))
        for b in s['l2']:
            tid = target_tid_for_recon(b['target_max_pq'])
            if tid is None:
                tid = b['target_max_pq']  # annotated/unmapped fallback
            vals = trim_inverse([b['trim_slope'], b['trim_offset'], b['trim_power'],
                                 b['trim_chroma_weight'], b['trim_saturation_gain'],
                                 b['ms_weight']])[:6]
            parts.append('''              <DolbyEDR level="2">
                <TID>%d</TID>
                <Trim>0,0,0,%s</Trim>
              </DolbyEDR>
''' % (tid, ','.join(fmt(v) for v in vals)))
        parts.append('''            </PluginNode>
          </Shot>
''')
    parts.append('''        </Track>
      </Video>
    </Output>
  </Outputs>
</DolbyLabsMDF>
''')
    return ''.join(parts)
