#!/usr/bin/env python3
"""Build v5.1.0 (+L254 2 2) and v2.0.5 CM2.9 XMLs for P0-2.

Original XMLs use the case's exact L1/L2/MD values.  Reference XMLs are built
from RPU-exported values by the caller.
"""
import os

CASES = {
    'neutral': dict(l1=['0', '0.300122', '0.751893'],
                    l2=['0', '0', '0', '0', '0', '0', '0', '0', '0'],
                    md=(0.0001, 1000.0)),
    'lift':    dict(l1=['0', '0.300122', '0.751893'],
                    l2=['0', '0', '0', '0.4', '0', '0', '0', '0', '0'],
                    md=(0.0001, 1000.0)),
    'full':    dict(l1=['0', '0.300122', '0.751893'],
                    l2=['0', '0', '0', '0.4', '0.2', '0.3', '0.4', '0.5', '0.6'],
                    md=(0.0001, 1000.0)),
    'asym':    dict(l1=['0', '0.300122', '0.751893'],
                    l2=['0', '0', '0', '-0.026561', '0.045332', '0.322435', '0', '0', '0'],
                    md=(0.0001, 1000.0)),
    'other':   dict(l1=['0.00293', '0.45899', '0.520394'],
                    l2=['0', '0', '0', '0', '0', '0', '0', '0', '0'],
                    md=(0.0001, 1000.0)),
    'wide':    dict(l1=['0', '0.300122', '0.751893'],
                    l2=['0', '0', '0', '0', '0', '0', '0', '0', '0'],
                    md=(0.001, 4000.0)),
}

TARGETS = '''              <TargetDisplay>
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
'''


def fmt(v):
    if isinstance(v, str):
        return v
    s = ('%.9g' % v)
    return s


def v510(l1, l2, md, minimal=False, l254=True):
    """l1/l2 are sequences of strings or numbers; md=(min_nits, peak_nits)."""
    l1s = ' '.join(fmt(x) for x in l1)
    l2s = ' '.join(fmt(x) for x in l2)
    mdmin, mdpeak = md
    extra = ''
    if not minimal:
        extra = '''            <Level11 level="11">
              <ContentType>0</ContentType>
              <IntendedWhitePoint>0</IntendedWhitePoint>
            </Level11>
'''
    l254s = ''
    if l254:
        l254s = '''            <Level254 level="254">
              <DMMode>0</DMMode>
              <DMVersion>2</DMVersion>
              <CMVersion>2 2</CMVersion>
            </Level254>
'''
    l9 = '' if minimal else '''                <Level9 level="9">
                  <SourceColorModel>255</SourceColorModel>
                  <SourceColorPrimary>0.708 0.292 0.17 0.797 0.131 0.046 0.3127 0.329</SourceColorPrimary>
                </Level9>
'''
    return '''<?xml version="1.0" encoding="UTF-8"?>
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
                <Name>%(mdpeak)s-nit, BT.2020, D65, ST.2084, Full</Name>
                <Primaries>
                  <Red>0.708 0.292</Red>
                  <Green>0.17 0.797</Green>
                  <Blue>0.131 0.046</Blue>
                </Primaries>
                <WhitePoint>0.3127 0.329</WhitePoint>
                <PeakBrightness>%(mdpeak)s</PeakBrightness>
                <MinimumBrightness>%(mdmin)s</MinimumBrightness>
                <DiagonalSize>42</DiagonalSize>
                <ApplicationType>ALL</ApplicationType>
              </MasteringDisplay>
%(targets)s            </DVGlobalData>
%(extra)s%(l254)s          </PluginNode>
          <Shot>
            <UniqueID>6f87b253-e58a-abd9-8df2-bc449219f294</UniqueID>
            <Record>
              <In>0</In>
              <Duration>1</Duration>
            </Record>
            <PluginNode>
              <DVDynamicData>
                <Level1 level="1">
                  <ImageCharacter>%(l1)s</ImageCharacter>
                </Level1>
                <Level2 level="2">
                  <TID>1</TID>
                  <Trim>%(l2)s</Trim>
                </Level2>
%(l9)s              </DVDynamicData>
            </PluginNode>
            <Frame>
              <EditOffset>0</EditOffset>
              <PluginNode>
                <DVDynamicData>
                  <Level1 level="1">
                    <ImageCharacter>%(l1)s</ImageCharacter>
                  </Level1>
                <Level2 level="2">
                  <TID>1</TID>
                  <Trim>%(l2)s</Trim>
                </Level2>
                </DVDynamicData>
              </PluginNode>
            </Frame>
          </Shot>
        </Track>
      </Video>
    </Output>
  </Outputs>
</DolbyLabsMDF>
''' % dict(mdpeak=fmt(mdpeak), mdmin=fmt(mdmin), targets=TARGETS, extra=extra,
           l254=l254s, l1=l1s, l2=l2s, l9=l9)


V205_HEAD = '''<?xml version="1.0" encoding="UTF-8"?>
<DolbyLabsMDF version="2.0.5" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <RevisionHistory>
    <Revision>
      <DateTime>2026-12-23T01:44:45+08:00</DateTime>
      <Author>Dolby</Author>
      <Software>metafier</Software>
      <SoftwareVersion>6.0.0-alpha1</SoftwareVersion>
      <Comment>P0-2 generated reference XML</Comment>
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
                <MasteringDisplay id="21" name="%(mdpeak)s-nit, BT.2020, D65, ST.2084, Full">
                  <ID>21</ID>
                  <Name>%(mdpeak)s-nit, BT.2020, D65, ST.2084, Full</Name>
                  <Primaries>
                    <Red>0.708,0.292</Red>
                    <Green>0.17,0.797</Green>
                    <Blue>0.131,0.046</Blue>
                  </Primaries>
                  <WhitePoint>0.3127,0.329</WhitePoint>
                  <MinimumBrightness>%(mdmin)s</MinimumBrightness>
                  <PeakBrightness>%(mdpeak)s</PeakBrightness>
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
                <ImageCharacter>%(l1s)s</ImageCharacter>
              </DolbyEDR>
              <DolbyEDR level="2">
                <TID>1</TID>
                <Trim>%(l2s)s</Trim>
              </DolbyEDR>
            </PluginNode>
          </Shot>
        </Track>
      </Video>
    </Output>
  </Outputs>
</DolbyLabsMDF>
'''


def v205(l1, l2, md):
    l1s = ','.join(fmt(x) for x in l1)
    l2s = ','.join(fmt(x) for x in l2)
    return V205_HEAD % dict(mdpeak=fmt(md[1]), mdmin=fmt(md[0]), l1s=l1s, l2s=l2s)
