#!/usr/bin/env python3
"""Independent P1-A review probe: build Dolby XML cases with controllable
L2/L8 block document order, then (separately) run dovi_tool 2.3.4.

This script only writes files under work/v1_2/p1_design_review/.
It does not touch DVTrim sources or git.

XML template structure follows DVTrim/experiments/v1_2/p0_1b_review/xml/*.xml
(schema http://www.dolby.com/schemas/dvmd/5_1_0, Version 5.1.0) but the cases
here are newly authored for this review; the source XML is not reused verbatim.
"""
import os
import sys

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "probe", "xml")
os.makedirs(OUT, exist_ok=True)

# Preset target display IDs (libdovi level10::PRESET_TARGET_DISPLAYS) so that
# dovi_tool does not auto-add L10 blocks.  peak_nits matches the XML parser's
# level8::trim_target_nits mapping / usual Dolby target display definitions.
TARGETS = [
    ("1", 100, "100-nit, BT.709, BT.1886, Full (HOME)", "bt709", "gamma_bt1886",
     "0.64 0.33", "0.3 0.6", "0.15 0.06"),
    ("16", 48, "48-nit, BT.709, BT.1886, Full", "bt709", "gamma_bt1886",
     "0.64 0.33", "0.3 0.6", "0.15 0.06"),
    ("18", 48, "48-nit, BT.2020, ST.2084, Full", "bt2020", "pq",
     "0.708 0.292", "0.17 0.797", "0.131 0.046"),
    ("21", 48, "48-nit, BT.2020, ST.2084, Full", "bt2020", "pq",
     "0.708 0.292", "0.17 0.797", "0.131 0.046"),
    ("27", 600, "600-nit, BT.2020, ST.2084, Full", "bt2020", "pq",
     "0.708 0.292", "0.17 0.797", "0.131 0.046"),
    ("28", 600, "600-nit, BT.2020, ST.2084, Full (HOME)", "bt2020", "pq",
     "0.708 0.292", "0.17 0.797", "0.131 0.046"),
    ("37", 2000, "2000-nit, BT.2020, ST.2084, Full", "bt2020", "pq",
     "0.708 0.292", "0.17 0.797", "0.131 0.046"),
    ("38", 2000, "2000-nit, BT.2020, ST.2084, Full", "bt2020", "pq",
     "0.708 0.292", "0.17 0.797", "0.131 0.046"),
    ("42", 108, "108-nit, BT.2020, ST.2084, Full", "bt2020", "pq",
     "0.708 0.292", "0.17 0.797", "0.131 0.046"),
    ("48", 1000, "1000-nit, BT.2020, ST.2084, Full", "bt2020", "pq",
     "0.708 0.292", "0.17 0.797", "0.131 0.046"),
    ("49", 1000, "1000-nit, BT.2020, ST.2084, Full (HOME)", "bt2020", "pq",
     "0.708 0.292", "0.17 0.797", "0.131 0.046"),
]

HEAD = """<?xml version="1.0" encoding="UTF-8"?>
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
"""

TAIL_GLOBAL = """            </DVGlobalData>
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
"""


def target_xml():
    out = []
    for (tid, peak, name, space, eotf, r, g, b) in TARGETS:
        out.append(f"""              <TargetDisplay>
                <ID>{tid}</ID>
                <Name>{name}</Name>
                <Primaries>
                  <Red>{r}</Red>
                  <Green>{g}</Green>
                  <Blue>{b}</Blue>
                </Primaries>
                <WhitePoint>0.3127 0.329</WhitePoint>
                <PeakBrightness>{peak}</PeakBrightness>
                <MinimumBrightness>0.005</MinimumBrightness>
                <EOTF>{eotf}</EOTF>
                <DiagonalSize>42</DiagonalSize>
                <ApplicationType>HOME</ApplicationType>
              </TargetDisplay>
""")
    return "".join(out)


def block_xml(kind, tid, trim, extras=None):
    """kind: 'L2' or 'L8'.  trim: list of numbers for <Trim> (9) or <L8Trim> (6)."""
    if kind == "L2":
        vals = " ".join(str(x) for x in trim)
        return f"""                  <Level2 level="2">
                    <TID>{tid}</TID>
                    <Trim>{vals}</Trim>
                  </Level2>
"""
    vals = " ".join(str(x) for x in trim)
    mid, clip, sat, hue = extras or (0, 0, [0] * 6, [0] * 6)
    sat_s = " ".join(str(x) for x in sat)
    hue_s = " ".join(str(x) for x in hue)
    return f"""                  <Level8 level="8">
                    <TID>{tid}</TID>
                    <L8Trim>{vals}</L8Trim>
                    <MidContrastBias>{mid}</MidContrastBias>
                    <HighlightClipping>{clip}</HighlightClipping>
                    <SaturationVectorField>{sat_s}</SaturationVectorField>
                    <HueVectorField>{hue_s}</HueVectorField>
                  </Level8>
"""


def build_xml(case):
    shot_blocks = case.get("shot", [])
    frame_blocks = case.get("frame", [])
    duration = case.get("duration", 1)
    frames = case.get("frames", {0: frame_blocks} if frame_blocks else {})
    head = HEAD
    if case.get("no_l5"):
        # Omitting CanvasAspectRatio/ImageAspectRatio makes the libdovi XML
        # parser skip L5 generation (parse_global_level5), so the RPU/XML has
        # no L5 block at all.
        head = head.replace("      <CanvasAspectRatio>1.777778</CanvasAspectRatio>\n", "")
        head = head.replace("      <ImageAspectRatio>1.777778</ImageAspectRatio>\n", "")
    s = head + target_xml() + TAIL_GLOBAL
    s += f"""          <Shot>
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
"""
    for b in shot_blocks:
        s += block_xml(*b)
    s += """                <Level9 level="9">
                  <SourceColorModel>255</SourceColorModel>
                  <SourceColorPrimary>0.708 0.292 0.17 0.797 0.131 0.046 0.3127 0.329</SourceColorPrimary>
                </Level9>
              </DVDynamicData>
            </PluginNode>
"""
    for off in sorted(frames):
        s += f"""            <Frame>
              <EditOffset>{off}</EditOffset>
              <PluginNode>
                <DVDynamicData>
                  <Level1 level="1">
                    <ImageCharacter>0 0.300122 0.751893</ImageCharacter>
                  </Level1>
"""
        for b in frames[off]:
            s += block_xml(*b)
        s += """                </DVDynamicData>
              </PluginNode>
            </Frame>
"""
    s += """          </Shot>
        </Track>
      </Video>
    </Output>
  </Outputs>
</DolbyLabsMDF>
"""
    return s


L8T = lambda lift: [lift, 0, 0, 0, 0, 0]
L2T = lambda lift: [0, 0, 0, lift, 0, 0, 0, 0, 0]

CASES = {
    # --- L8 multi-block document order vs TID order ---
    "rv_l8_order_t49_t28_t1": {"frame": [("L8", 49, L8T(0.4)), ("L8", 28, L8T(0.2)), ("L8", 1, L8T(0.6))]},
    "rv_l8_order_t28_t1": {"frame": [("L8", 28, L8T(0.4)), ("L8", 1, L8T(0.2))]},
    "rv_l8_order_t1_t28": {"frame": [("L8", 1, L8T(0.2)), ("L8", 28, L8T(0.4))]},
    "rv_l8_order_t42_t28_t1": {"frame": [("L8", 42, L8T(0.4)), ("L8", 28, L8T(0.2)), ("L8", 1, L8T(0.6))]},
    "rv_l8_dup_t28": {"frame": [("L8", 28, L8T(0.4)), ("L8", 28, L8T(0.2))]},
    "rv_l8_only": {"frame": [("L8", 1, L8T(0.4))]},
    "rv_l8_shot_t28_frame_t1": {"shot": [("L8", 28, L8T(0.4))], "frame": [("L8", 1, L8T(0.2))]},
    "rv_l8_tid42": {"frame": [("L8", 42, L8T(0.4))]},
    "rv_l8_t42_then_t1": {"frame": [("L8", 42, L8T(0.4)), ("L8", 1, L8T(0.2))]},
    "rv_l8_t1_then_t42": {"frame": [("L8", 1, L8T(0.2)), ("L8", 42, L8T(0.4))]},
    "rv_l2_t42_only": {"frame": [("L2", 42, L2T(0.4))]},
    "rv_l2_t42_t28": {"frame": [("L2", 42, L2T(0.4)), ("L2", 28, L2T(0.2))]},
    "rv_l2_t42_t1": {"frame": [("L2", 42, L2T(0.4)), ("L2", 1, L2T(0.2))]},
    "rv_l2_t37_only": {"frame": [("L2", 37, L2T(0.4))]},
    "rv_l2_t37_t28": {"frame": [("L2", 37, L2T(0.4)), ("L2", 28, L2T(0.2))]},
    "rv_l2_t28_t42": {"frame": [("L2", 28, L2T(0.2)), ("L2", 42, L2T(0.4))]},
    "rv_l2_t16_only": {"frame": [("L2", 16, L2T(0.4))]},
    "rv_l2_t16_zero": {"frame": [("L2", 16, L2T(0.0))]},
    "rv_l2_t42_zero": {"frame": [("L2", 42, L2T(0.0))]},
    "rv_l2_t16_t42": {"frame": [("L2", 16, L2T(0.4)), ("L2", 42, L2T(0.2))]},
    "rv_l2_t42_t16": {"frame": [("L2", 42, L2T(0.2)), ("L2", 16, L2T(0.4))]},
    "rv_l2_t16_t1": {"frame": [("L2", 16, L2T(0.4)), ("L2", 1, L2T(0.2))]},
    "rv_l2_t1_t16": {"frame": [("L2", 1, L2T(0.2)), ("L2", 16, L2T(0.4))]},
    "rv_l2_t16_t28": {"frame": [("L2", 16, L2T(0.4)), ("L2", 28, L2T(0.2))]},
    "rv_l2_t49_t42": {"frame": [("L2", 49, L2T(0.4)), ("L2", 42, L2T(0.2))]},
    "rv_l2_t42_t49": {"frame": [("L2", 42, L2T(0.2)), ("L2", 49, L2T(0.4))]},
    "rv_l8_t16_only": {"frame": [("L8", 16, L8T(0.4))]},
    "rv_l8_t27_only": {"frame": [("L8", 27, L8T(0.4))]},
    "rv_l8_t48_only": {"frame": [("L8", 48, L8T(0.4))]},
    "rv_l8_t37_only": {"frame": [("L8", 37, L8T(0.4))]},
    "rv_l8_t16_t1": {"frame": [("L8", 16, L8T(0.4)), ("L8", 1, L8T(0.2))]},
    "rv_l8_extras": {"frame": [("L8", 1, L8T(0.4), (0.2, 0.1, [0.1] * 6, [0.2] * 6))]},
    # 6 L8 blocks -> libdovi validate allows at most 5
    "rv_l8_six": {"frame": [("L8", t, L8T(0.4)) for t in (1, 16, 18, 21, 28, 42)]},
    # --- L2 order / duplicates / fallback ---
    "rv_l2_order_t49_t28_t1": {"shot": [("L2", 49, L2T(0.4)), ("L2", 28, L2T(0.2)), ("L2", 1, L2T(0.6))]},
    "rv_l2_dup_t1": {"frame": [("L2", 1, L2T(0.4)), ("L2", 1, L2T(0.2))]},
    "rv_l2_only_t28": {"shot": [("L2", 28, L2T(0.4))]},
    "rv_l2_dup_t28_shot_frame": {"shot": [("L2", 28, L2T(0.4))], "frame": [("L2", 28, L2T(0.2))]},
    "rv_l2_nine": {"shot": [("L2", t, L2T(0.4)) for t in (1, 16, 18, 21, 27, 28, 42, 48, 49)]},
    # --- mixed ---
    "rv_l2_t28_l8_t1": {"shot": [("L2", 28, L2T(0.4)), ("L8", 1, L8T(0.2))]},
    "rv_l2_t42_l8_t1": {"frame": [("L2", 42, L2T(0.4)), ("L8", 1, L8T(0.2))]},
    "rv_l2_t42_l8_t1_swapped": {"frame": [("L8", 1, L8T(0.2)), ("L2", 42, L2T(0.4))]},
    # --- L8 length / default-field cases ---
    "rv_l8_len12": {"frame": [("L8", 1, L8T(0.4), (0.1, 0, [0] * 6, [0] * 6))]},
    "rv_l8_len13": {"frame": [("L8", 1, L8T(0.4), (0, 0.1, [0] * 6, [0] * 6))]},
    "rv_l8_len19": {"frame": [("L8", 1, L8T(0.4), (0, 0, [0.1] * 6, [0] * 6))]},
    "rv_l8_len25": {"frame": [("L8", 1, L8T(0.4), (0.2, 0.1, [0.1] * 6, [0.2] * 6))]},
    "rv_l8_ms1p0": {"frame": [("L8", 1, [0.4, 0, 0, 0, 0, 1.0])]},
    "rv_l8_allfields": {"frame": [("L8", 1, [0.4, 0.1, 0.2, 0.3, 0.4, 0.5])]},
    "rv_l2_allfields": {"frame": [("L2", 1, [0, 0, 0, 0.4, 0.1, 0.2, 0.3, 0.4, 0.5])]},
    "rv_l2_lift04_nol5": {"no_l5": True, "frame": [("L2", 1, L2T(0.4))]},
    "rv_l2_lift04_l5": {"frame": [("L2", 1, L2T(0.4))]},
    "rv_l8_ms_neg0p5": {"frame": [("L8", 1, [0.4, 0, 0, 0, 0, -0.5])]},
    "rv_l2_ms_neg0p5": {"frame": [("L2", 1, [0, 0, 0, 0.4, 0, 0, 0, 0, -0.5])]},
    "rv_l2_ms_neg1p5": {"frame": [("L2", 1, [0, 0, 0, 0.4, 0, 0, 0, 0, -1.5])]},
    "rv_l2_ms_minus1": {"frame": [("L2", 1, [0, 0, 0, 0.4, 0, 0, 0, 0, -1.00048828125])]},
    # --- shot propagation / frame override (2 frames) ---
    "rv_shot2_l8_t28": {"duration": 2, "shot": [("L8", 28, L8T(0.4))]},
    "rv_shot2_l8_t28_frame1_t1": {"duration": 2, "shot": [("L8", 28, L8T(0.4))],
                                  "frames": {1: [("L8", 1, L8T(0.2))]}},
    "rv_shot2_l8_t28_frame1_t28": {"duration": 2, "shot": [("L8", 28, L8T(0.4))],
                                   "frames": {1: [("L8", 28, L8T(0.2))]}},
    "rv_shot2_l2_t28_frame1_t1": {"duration": 2, "shot": [("L2", 28, L2T(0.4))],
                                  "frames": {1: [("L2", 1, L2T(0.2))]}},
}


def main():
    only = sys.argv[1:] or None
    for name, case in CASES.items():
        if only and name not in only:
            continue
        path = os.path.join(OUT, name + ".xml")
        with open(path, "w", encoding="utf-8") as f:
            f.write(build_xml(case))
        print("wrote", os.path.normpath(path))


if __name__ == "__main__":
    main()
