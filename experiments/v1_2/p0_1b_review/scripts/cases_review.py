#!/usr/bin/env python3
"""Case definitions for the independent P0-1b review.

Each case is a dict:
  case        : short name (ASCII letters only, used for XML/log; output names too)
  kind        : 'v510' or 'v205'
  n           : number of frames
  shot_l2     : list of (TID, lift) in document order, shot-level
  shot_l8     : list of dict(tid, lift, mid, clip, sat, hue), shot-level
  frames      : list of dict(l2=[...], l8=[...]) per frame (document order)
  expect      : list (per frame) of lists of reference names the output is
                expected to equal; 'parse_fail' means expected parse failure;
                None means exploratory (compare against every reference)
  claim       : which P0-1b claim this case tests
  note        : free text
"""

L8_DEFAULT = dict(lift=0.0, mid=0.0, clip=0.0, sat=[0.0] * 6, hue=[0.0] * 6)


def l8(tid, lift, mid=0.0, clip=0.0, sat=None, hue=None):
    d = dict(L8_DEFAULT)
    d.update(tid=tid, lift=lift, mid=mid, clip=clip,
             sat=sat if sat is not None else [0.0] * 6,
             hue=hue if hue is not None else [0.0] * 6)
    return d


def C(case, claim, note, expect, shot_l2=(), shot_l8=(), frames=None,
      kind='v510', exploratory=False):
    n = len(frames) if frames is not None else 1
    if frames is None:
        frames = [dict(l2=[], l8=[])]
    return dict(case=case, kind=kind, n=n, shot_l2=list(shot_l2),
                shot_l8=list(shot_l8), frames=frames, expect=expect,
                claim=claim, note=note, exploratory=exploratory)


# single-frame mirror helper: same L2/L8 at shot and frame level
def both(l2=(), l8s=()):
    return dict(shot_l2=list(l2), shot_l8=list(l8s),
                frames=[dict(l2=list(l2), l8=list(l8s))])


def single(case, claim, note, expect, l2=(), l8s=(), exploratory=False):
    d = both(l2, l8s)
    return C(case, claim, note, expect, shot_l2=d['shot_l2'],
             shot_l8=d['shot_l8'], frames=d['frames'],
             exploratory=exploratory)


CASES = [
    # ---------- own reference outputs ----------
    single('refNeutral', 'reference', 'L2 TID1 neutral, no L8',
           [['refNeutral']], l2=[('1', 0.0)]),
    single('refLiftFour', 'reference', 'L2 TID1 lift=0.4, no L8',
           [['refLiftFour']], l2=[('1', 0.4)]),
    single('refLiftTwo', 'reference', 'L2 TID1 lift=0.2, no L8',
           [['refLiftTwo']], l2=[('1', 0.2)]),

    # ---------- claim 1: L2 TID fallback TID1 > TID28 > TID49 ----------
    single('tidTwentyEightLift', 'claim1',
           'only L2 TID28 lift=0.4', [['refLiftFour']], l2=[('28', 0.4)]),
    single('tidFortyNineLift', 'claim1',
           'only L2 TID49 lift=0.4', [['refLiftFour']], l2=[('49', 0.4)]),
    single('twentyEightNeutralFortyNineLift', 'claim1',
           'L2 TID28 neutral + L2 TID49 lift=0.4 (TID28 preferred)',
           [['refNeutral']], l2=[('28', 0.0), ('49', 0.4)]),
    single('twentyEightLiftFortyNineNeutral', 'claim1',
           'L2 TID28 lift=0.4 + L2 TID49 neutral (TID28 preferred)',
           [['refLiftFour']], l2=[('28', 0.4), ('49', 0.0)]),
    single('tidOneLiftTwentyEightNeutral', 'claim1',
           'L2 TID1 lift=0.4 + L2 TID28 neutral (TID1 exact match preferred)',
           [['refLiftFour']], l2=[('1', 0.4), ('28', 0.0)]),
    single('tidOneNeutralTwentyEightLift', 'claim1',
           'L2 TID1 neutral + L2 TID28 lift=0.4 (TID1 priority, not last-wins)',
           [['refNeutral']], l2=[('1', 0.0), ('28', 0.4)]),
    single('fortyNineNeutralTwentyEightLift', 'claim1',
           'L2 TID49 neutral + L2 TID28 lift=0.4 (TID28 priority, reversed order)',
           [['refLiftFour']], l2=[('49', 0.0), ('28', 0.4)]),
    single('fortyNineLiftTwentyEightNeutral', 'claim1',
           'L2 TID49 lift=0.4 + L2 TID28 neutral (TID28 priority, reversed order)',
           [['refNeutral']], l2=[('49', 0.4), ('28', 0.0)]),

    # ---------- claim 1/3: L8 TID fallback ----------
    single('lEightTidOne', 'claim1',
           'no L2, only L8 TID1 lift=0.4', [['refLiftFour']],
           l8s=[l8('1', 0.4)]),
    single('lEightTidTwentyEight', 'claim1',
           'no L2, only L8 TID28 lift=0.4', [['refLiftFour']],
           l8s=[l8('28', 0.4)]),
    single('lEightTidFortyNine', 'claim1',
           'no L2, only L8 TID49 lift=0.4', [['refLiftFour']],
           l8s=[l8('49', 0.4)]),

    # ---------- claim 6: any L2 in frame disables that frame's L8 ----------
    single('twentyEightLiftLEightOneTwo', 'claim6',
           'L2 TID28 lift=0.4 + L8 TID1 lift=0.2 -> L2 wins (0.4, not 0.2)',
           [['refLiftFour']], l2=[('28', 0.4)], l8s=[l8('1', 0.2)]),
    single('twentyEightNeutralLEightOneFour', 'claim6',
           'L2 TID28 neutral + L8 TID1 lift=0.4 -> neutral (L8 disabled)',
           [['refNeutral']], l2=[('28', 0.0)], l8s=[l8('1', 0.4)]),
    single('tidOneNeutralLEightTwentyEight', 'claim6',
           'L2 TID1 neutral + L8 TID28 lift=0.4 -> neutral (L8 disabled)',
           [['refNeutral']], l2=[('1', 0.0)], l8s=[l8('28', 0.4)]),
    single('fortyNineNeutralLEightOneFour', 'claim6',
           'L2 TID49 neutral + L8 TID1 lift=0.4 -> neutral (L8 disabled)',
           [['refNeutral']], l2=[('49', 0.0)], l8s=[l8('1', 0.4)]),
    single('fortyNineLiftLEightOneTwo', 'claim6',
           'L2 TID49 lift=0.4 + L8 TID1 lift=0.2 -> L2 wins (0.4)',
           [['refLiftFour']], l2=[('49', 0.4)], l8s=[l8('1', 0.2)]),

    # ---------- claim 2/6: shot vs frame scope (single frame) ----------
    C('shotLTwoFrameLEight', 'claim2',
      'shot L2 TID1 lift=0.4 + frame L8 TID1 lift=0.2 -> shot L2 disables frame L8',
      [['refLiftFour']], shot_l2=[('1', 0.4)],
      frames=[dict(l2=[], l8=[l8('1', 0.2)])]),
    C('shotNeutralFrameLift', 'claim2',
      'shot L2 TID1 neutral + frame L2 TID1 lift=0.4 -> frame overrides shot',
      [['refLiftFour']], shot_l2=[('1', 0.0)],
      frames=[dict(l2=[('1', 0.4)], l8=[])]),
    C('shotLiftFrameNeutral', 'claim2',
      'shot L2 TID1 lift=0.4 + frame L2 TID1 neutral -> frame overrides shot',
      [['refNeutral']], shot_l2=[('1', 0.4)],
      frames=[dict(l2=[('1', 0.0)], l8=[])]),

    # ---------- claim 2: per-frame scope in a 3-frame sequence ----------
    C('seqMixOne', 'claim2',
      'f0 L2 TID1 0.4; f1 L8 TID1 0.4; f2 none -> L8 still applies at f1',
      [['refLiftFour'], ['refLiftFour'], ['refNeutral']],
      frames=[dict(l2=[('1', 0.4)], l8=[]),
              dict(l2=[], l8=[l8('1', 0.4)]),
              dict(l2=[], l8=[])]),
    C('seqMixTwo', 'claim2',
      'f0 L2 TID28 0.4; f1 L8 TID1 0.4; f2 none -> TID28 L2 + L8 at f1',
      [['refLiftFour'], ['refLiftFour'], ['refNeutral']],
      frames=[dict(l2=[('28', 0.4)], l8=[]),
              dict(l2=[], l8=[l8('1', 0.4)]),
              dict(l2=[], l8=[])]),
    C('seqMixThree', 'claim2',
      'f0 L2 TID1 0.4; f1 L8 TID1 0.4; f2 L8 TID1 0.4 -> L8 applies at f1 and f2',
      [['refLiftFour'], ['refLiftFour'], ['refLiftFour']],
      frames=[dict(l2=[('1', 0.4)], l8=[]),
              dict(l2=[], l8=[l8('1', 0.4)]),
              dict(l2=[], l8=[l8('1', 0.4)])]),
    C('seqShotLTwo', 'claim2',
      'extra: shot L2 TID1 0.4; f1 L8 TID1 0.2 -> shot L2 applies to every frame',
      [['refLiftFour'], ['refLiftFour'], ['refLiftFour']],
      shot_l2=[('1', 0.4)],
      frames=[dict(l2=[], l8=[]),
              dict(l2=[], l8=[l8('1', 0.2)]),
              dict(l2=[], l8=[])]),

    # ---------- claim 4: duplicate L2 TID1, last one wins ----------
    C('dupLiftNeutralShot', 'claim4',
      'shot-level duplicate L2 TID1: 0.4 then neutral -> neutral',
      [['refNeutral']], shot_l2=[('1', 0.4), ('1', 0.0)],
      frames=[dict(l2=[], l8=[])]),
    C('dupNeutralLiftShot', 'claim4',
      'shot-level duplicate L2 TID1: neutral then 0.4 -> lift',
      [['refLiftFour']], shot_l2=[('1', 0.0), ('1', 0.4)],
      frames=[dict(l2=[], l8=[])]),
    C('dupLiftNeutralFrame', 'claim4',
      'frame-level duplicate L2 TID1: 0.4 then neutral -> neutral',
      [['refNeutral']], shot_l2=[],
      frames=[dict(l2=[('1', 0.4), ('1', 0.0)], l8=[])]),
    C('dupNeutralLiftFrame', 'claim4',
      'frame-level duplicate L2 TID1: neutral then 0.4 -> lift',
      [['refLiftFour']], shot_l2=[],
      frames=[dict(l2=[('1', 0.0), ('1', 0.4)], l8=[])]),

    # ---------- claim 3: no L2 and no L8 -> neutral, no error ----------
    single('noLTwoNoLEight', 'claim3', 'no L2 and no L8 -> neutral',
           [['refNeutral']], l2=[], l8s=[]),

    # ---------- claim 5: v2.0.5 + L8 parse failure ----------
    C('legacyControl', 'claim5',
      'v2.0.5 control: L2 TID1 neutral, no L8 -> renders neutral',
      [['refNeutral']], kind='v205', shot_l2=[('1', 0.0)],
      frames=[dict(l2=[], l8=[])]),
    C('legacyLEight', 'claim5',
      'v2.0.5 + DolbyEDR level=8 (L8 TID1 lift=0.4) -> parse failure',
      'parse_fail', kind='v205', shot_l2=[], shot_l8=[l8('1', 0.4)],
      frames=[]),

    # ---------- extra: L8 mid/clip/vectors when L8Trim is nonzero ----------
    single('lEightExtras', 'extra-l8extras',
           'no L2, L8 TID1 lift=0.4 + mid=0.07 clip=0.08 sat/hue=0.5',
           [['refLiftFour']], l8s=[l8('1', 0.4, mid=0.07, clip=0.08,
                                      sat=[0.5] * 6, hue=[0.5] * 6)]),
    single('lEightExtrasZero', 'extra-l8extras',
           'control: no L2, L8 TID1 lift=0 + mid=0.07 clip=0.08 sat/hue=0.5',
           [['refNeutral']], l8s=[l8('1', 0.0, mid=0.07, clip=0.08,
                                     sat=[0.5] * 6, hue=[0.5] * 6)]),

    # ---------- extra: L8 TID priority when several TIDs coexist ----------
    single('lEightOneTwoTwentyEightFour', 'extra-l8prio',
           'no L2, L8 TID1 0.2 then L8 TID28 0.4 (priority vs last-wins)',
           None, l8s=[l8('1', 0.2), l8('28', 0.4)], exploratory=True),
    single('lEightTwentyEightTwoFortyNineFour', 'extra-l8prio',
           'no L2, L8 TID28 0.2 then L8 TID49 0.4 (priority vs last-wins)',
           None, l8s=[l8('28', 0.2), l8('49', 0.4)], exploratory=True),
    single('lEightTwentyEightFourOneTwo', 'extra-l8prio',
           'no L2, L8 TID28 0.4 then L8 TID1 0.2 (priority vs first-wins)',
           None, l8s=[l8('28', 0.4), l8('1', 0.2)], exploratory=True),
    single('lEightFortyNineFourTwentyEightTwo', 'extra-l8prio',
           'no L2, L8 TID49 0.4 then L8 TID28 0.2 (priority vs first-wins)',
           None, l8s=[l8('49', 0.4), l8('28', 0.2)], exploratory=True),

    # extra: where do multiple L8 blocks live, and which one is used?
    C('lEightFrameOrderA', 'extra-l8prio',
      'no L2; frame-only L8 TID1 0.2 then TID28 0.4',
      None, shot_l8=[], frames=[dict(l2=[], l8=[l8('1', 0.2), l8('28', 0.4)])],
      exploratory=True),
    C('lEightFrameOrderB', 'extra-l8prio',
      'no L2; frame-only L8 TID28 0.4 then TID1 0.2',
      None, shot_l8=[], frames=[dict(l2=[], l8=[l8('28', 0.4), l8('1', 0.2)])],
      exploratory=True),
    C('lEightShotOrderA', 'extra-l8prio',
      'no L2; shot-only L8 TID1 0.2 then TID28 0.4',
      None, shot_l8=[l8('1', 0.2), l8('28', 0.4)],
      frames=[dict(l2=[], l8=[])], exploratory=True),
    C('lEightShotOrderB', 'extra-l8prio',
      'no L2; shot-only L8 TID28 0.4 then TID1 0.2',
      None, shot_l8=[l8('28', 0.4), l8('1', 0.2)],
      frames=[dict(l2=[], l8=[])], exploratory=True),
    C('lEightShotOneFrameTwentyEight', 'extra-l8prio',
      'no L2; shot L8 TID1 0.2 + frame L8 TID28 0.4',
      None, shot_l8=[l8('1', 0.2)],
      frames=[dict(l2=[], l8=[l8('28', 0.4)])], exploratory=True),
    C('lEightShotTwentyEightFrameOne', 'extra-l8prio',
      'no L2; shot L8 TID28 0.4 + frame L8 TID1 0.2',
      None, shot_l8=[l8('28', 0.4)],
      frames=[dict(l2=[], l8=[l8('1', 0.2)])], exploratory=True),
    C('lEightDupFrame', 'extra-l8prio',
      'no L2; frame-only duplicate L8 TID1: 0.2 then 0.4',
      None, shot_l8=[],
      frames=[dict(l2=[], l8=[l8('1', 0.2), l8('1', 0.4)])], exploratory=True),
    C('lEightDupShot', 'extra-l8prio',
      'no L2; shot-only duplicate L8 TID1: 0.2 then 0.4',
      None, shot_l8=[l8('1', 0.2), l8('1', 0.4)],
      frames=[dict(l2=[], l8=[])], exploratory=True),
    C('lEightShotFrameSameHigh', 'extra-l8prio',
      'no L2; shot L8 TID28 0.4 + frame L8 TID28 0.2',
      None, shot_l8=[l8('28', 0.4)],
      frames=[dict(l2=[], l8=[l8('28', 0.2)])], exploratory=True),
    C('lEightShotFrameSameLow', 'extra-l8prio',
      'no L2; shot L8 TID1 0.2 + frame L8 TID1 0.4',
      None, shot_l8=[l8('1', 0.2)],
      frames=[dict(l2=[], l8=[l8('1', 0.4)])], exploratory=True),
]

CASES_BY_NAME = {c['case']: c for c in CASES}
REF_NAMES = ['refNeutral', 'refLiftFour', 'refLiftTwo']
