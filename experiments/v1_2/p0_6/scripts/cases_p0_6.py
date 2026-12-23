#!/usr/bin/env python3
"""P0-6 case catalog: existing P0-1b review / P1-A review / P0-2 cases.

Each entry ties an existing RPU-evidence file (dovi_tool export JSON) to a
class, role and notes.  Nothing here generates new inputs; the whole point is
to reuse P0-1b/P1-A review material.
"""

# Evidence source dirs (read-only)
P1_JSON = '/mnt/data/DV/work/v1_2/p1_design_review/probe/json'
P1_XML = '/mnt/data/DV/work/v1_2/p1_design_review/probe/xml'
P1_CMOUT = '/mnt/data/DV/work/v1_2/p1_design_review/probe/cmout'
P1_CMLOG = '/mnt/data/DV/work/v1_2/p1_design_review/probe/cmlogs'
P0_2_JSON = '/mnt/data/DV/work/v1_2/p0_2_mapping/json'
P0_2_XML = '/mnt/data/DV/work/v1_2/p0_2_mapping/xml'
P0_2_REF = '/mnt/data/DV/work/v1_2/p0_2_mapping/xml/ref'
P0_1B_XML = '/mnt/data/DV/work/v1_2/p0_1b_review/xml'

# class values:
#   id_accept        : only known TIDs/targets; acceptance-eligible after reconstruction
#   flatten_accept   : needs shot/frame flattening from RPU; acceptance-eligible
#   rpu_order_accept : crafted RPU order/duplicate; acceptance-eligible only for
#                      "RPU bitstream order" fixedpoint test (not dovi_tool-gen input)
#   unknown_target   : non-{2081,2851,3079} L2 target or non-{1,28,49} L8 TID;
#                      metadata research / intentional deviation (excluded)
#   extras           : L8 mid/clip/vectors / length variants; CM2.9 ignores
#   dedup_note       : dovi_tool already folded duplicates before RPU; document-only

CASES = [
    # ---- P1-A review: L8 order / duplicates / TID ----
    dict(name='rv_l8_order_t1_t28', src='p1a', cls='id_accept',
         note='2 L8 blocks T1=0.2,T28=0.4; RPU order T1,T28; first L8 TID=1'),
    dict(name='rv_l8_order_t28_t1', src='p1a', cls='id_accept',
         note='XML T28=0.4,T1=0.2; RPU is TID-sorted T1,T28; first TID=1 (0.2)'),
    dict(name='rv_l8_order_t49_t28_t1', src='p1a', cls='id_accept',
         note='3 L8 blocks T49/T28/T1; RPU order T1,T28,T49'),
    dict(name='rv_l8_shot_t28_frame_t1', src='p1a', cls='flatten_accept',
         note='shot L8 T28=0.4 + frame L8 T1=0.2 -> RPU flattened [T1,T28]; '
              'original XML first-TID=28, RPU first-TID=1'),
    dict(name='rv_l8_only', src='p1a', cls='id_accept', note='single L8 T1=0.4'),
    dict(name='rv_l8_dup_t28', src='p1a', cls='dedup_note',
         note='XML duplicate T28 0.4,0.2 collapsed by dovi_tool to one T28=0.2'),
    dict(name='rv_l8_allfields', src='p1a', cls='id_accept',
         note='L8Trim all six non-neutral (1393,2908,1676,2662,2867,3072)'),
    dict(name='rv_l8_ms1p0', src='p1a', cls='id_accept', note='L8 ms=1.0 -> 4095'),
    dict(name='rv_l8_ms_neg0p5', src='p1a', cls='id_accept', note='L8 ms=-0.5 -> 1024'),
    dict(name='rv_l8_extras', src='p1a', cls='extras',
         note='L8 mid/clip/satvec/huevec non-zero; CM2.9 ignores (P0-1b review)'),
    dict(name='rv_l8_len12', src='p1a', cls='extras', note='L8 length 12: mid field'),
    dict(name='rv_l8_len13', src='p1a', cls='extras', note='L8 length 13: clip field'),
    dict(name='rv_l8_len19', src='p1a', cls='extras', note='L8 length 19: satvec'),
    dict(name='rv_l8_len25', src='p1a', cls='extras', note='L8 length 25: all extras'),
    # ---- P1-A review: L8 unknown TIDs ----
    dict(name='rv_l8_t16_only', src='p1a', cls='unknown_target', note='L8 TID16 (48 nit) only'),
    dict(name='rv_l8_t27_only', src='p1a', cls='unknown_target', note='L8 TID27 (600 nit) only'),
    dict(name='rv_l8_t48_only', src='p1a', cls='unknown_target', note='L8 TID48 (1000 nit) only'),
    dict(name='rv_l8_t37_only', src='p1a', cls='unknown_target', note='L8 TID37 (2000 nit) only'),
    dict(name='rv_l8_t42_then_t1', src='p1a', cls='unknown_target', note='L8 T42 first then T1 (RPU T1,T42)'),
    dict(name='rv_l8_t1_then_t42', src='p1a', cls='unknown_target', note='L8 T1 first then T42 (RPU T1,T42)'),
    dict(name='rv_l8_t16_t1', src='p1a', cls='unknown_target', note='L8 T16 first then T1 (RPU T1,T16)'),
    # ---- P1-A review: L2 all-known targets ----
    dict(name='rv_l2_order_t49_t28_t1', src='p1a', cls='id_accept',
         note='L2 T49,T28,T1 -> RPU target-sorted 2081,2851,3079'),
    dict(name='rv_l2_only_t28', src='p1a', cls='id_accept', note='L2 only T28'),
    dict(name='rv_l2_allfields', src='p1a', cls='id_accept', note='L2 all six trim fields'),
    dict(name='rv_l2_dup_t1', src='p1a', cls='dedup_note',
         note='XML duplicate T1 0.4,0.2 collapsed by dovi_tool to one 2081=0.2-code'),
    dict(name='rv_l2_dup_t28_shot_frame', src='p1a', cls='flatten_accept',
         note='shot L2 T28=0.4 + frame L2 T28=0.2 -> RPU one T28 (frame wins)'),
    dict(name='rv_l2_ms_minus1', src='p1a', cls='id_accept', note='L2 ms_weight=-1 (13-bit signed)'),
    dict(name='rv_l2_ms_neg0p5', src='p1a', cls='id_accept', note='L2 ms_weight=-0.5 -> 1024'),
    dict(name='rv_l2_lift04_l5', src='p1a', cls='id_accept', note='L2 lift 0.4 with L5'),
    dict(name='rv_l2_lift04_nol5', src='p1a', cls='id_accept', note='L2 lift 0.4 no L5 (validation-disabled)'),
    dict(name='rv_l2_t28_l8_t1', src='p1a', cls='id_accept',
         note='L2 T28 + L8 T1; any L2 disables L8'),
    # ---- P1-A review: L2 unknown targets ----
    dict(name='rv_l2_nine', src='p1a', cls='unknown_target',
         note='9 target displays -> 5 distinct L2 targets incl 1787,2112'),
    dict(name='rv_l2_t42_only', src='p1a', cls='unknown_target', note='L2 T42 only'),
    dict(name='rv_l2_t42_t28', src='p1a', cls='unknown_target', note='L2 T42+T28'),
    dict(name='rv_l2_t28_t42', src='p1a', cls='unknown_target', note='L2 T28+T42 (reversed)'),
    dict(name='rv_l2_t42_t49', src='p1a', cls='unknown_target', note='L2 T42+T49'),
    dict(name='rv_l2_t49_t42', src='p1a', cls='unknown_target', note='L2 T49+T42 (reversed)'),
    dict(name='rv_l2_t16_only', src='p1a', cls='unknown_target', note='L2 T16 only'),
    dict(name='rv_l2_t16_t42', src='p1a', cls='unknown_target', note='L2 T16+T42'),
    dict(name='rv_l2_t42_t16', src='p1a', cls='unknown_target', note='L2 T42+T16 (reversed)'),
    dict(name='rv_l2_t16_t28', src='p1a', cls='unknown_target', note='L2 T16+T28'),
    dict(name='rv_l2_t16_t1', src='p1a', cls='unknown_target', note='L2 T16+T1'),
    dict(name='rv_l2_t1_t16', src='p1a', cls='unknown_target', note='L2 T1+T16 (reversed)'),
    dict(name='rv_l2_t42_t1', src='p1a', cls='unknown_target', note='L2 T42+T1'),
    dict(name='rv_l2_t37_only', src='p1a', cls='unknown_target', note='L2 T37 only'),
    dict(name='rv_l2_t37_t28', src='p1a', cls='unknown_target', note='L2 T37+T28'),
    dict(name='rv_l2_t16_zero', src='p1a', cls='unknown_target', note='L2 T16 neutral'),
    dict(name='rv_l2_t42_zero', src='p1a', cls='unknown_target', note='L2 T42 neutral'),
    dict(name='rv_l2_t42_l8_t1', src='p1a', cls='unknown_target', note='L2 T42 + L8 T1'),
    dict(name='rv_l2_t42_l8_t1_swapped', src='p1a', cls='unknown_target', note='L2 T42 + L8 T1 swapped order'),
    # ---- P1-A review: multi-frame shot/frame ----
    dict(name='rv_shot2_l8_t28', src='p1a', cls='id_accept', note='2 frames, shot L8 T28 on both'),
    dict(name='rv_shot2_l8_t28_frame1_t1', src='p1a', cls='flatten_accept',
         note='2 frames: f0 T28; f1 T1+T28 (merged)'),
    dict(name='rv_shot2_l8_t28_frame1_t28', src='p1a', cls='flatten_accept',
         note='2 frames: f0 T28=0.4; f1 T28=0.2 (frame override)'),
    dict(name='rv_shot2_l2_t28_frame1_t1', src='p1a', cls='flatten_accept',
         note='2 frames: f0 L2 T28; f1 L2 T1+T28 (merged)'),
    # ---- P1-A review: crafted RPU bitstream-order cases ----
    dict(name='rv_unsorted_l8_t28_then_t1', src='p1a_crafted', cls='rpu_order_accept',
         note='crafted RPU L8 order T28->T1 (not sorted); first TID=28'),
    dict(name='rv_dup_l2_2081', src='p1a_crafted', cls='rpu_order_accept',
         note='crafted RPU: duplicate L2 target 2081 appended at end (slope+1)'),
    dict(name='rv_dup_l8_t1', src='p1a_crafted', cls='rpu_order_accept',
         note='crafted RPU: duplicate L8 TID1 appended at end (slope+1)'),
]

# P0-2 mapping cases (single frame, L1/L2/mastering-source variants) used for the
# L1/mastering/version-equivalence cross-check only (no L8).
P0_2_CASES = ['neutral', 'lift', 'full', 'asym', 'other', 'wide']

# P0-1b review original-XML reference hashes usable for the "original XML vs
# reconstructed XML" contrast (stored via P1-A review hashes; no re-run needed).
P0_1B_REFS = {
    'refNeutral': '0aa7f6dd1874ab0d9e5e01d6e90f947cd07ff2bd492848d67a1a6beb0388e093',
    'refLiftTwo': 'b89b5b45fdd63531c891d6669455d4e91f1791e7a2e3ec4763572bc950e7d91a',
    'refLiftFour': '23ddfecbc9e1742c66aa7359cf6a2eae9022a97e648d8526b4259b39ed478125',
}
