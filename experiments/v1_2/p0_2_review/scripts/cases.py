#!/usr/bin/env python3
"""New review cases for P0-2 independent review.

L1 order: min, avg, max (XML <ImageCharacter> order).
L2 order: XML <Trim> positions 0..8 = (0,0,0, lift, gain, gamma, chroma, sat, ms).
MD: (min_nits, peak_nits).

NOTE on dovi_tool 2.3.4 L1 clamps (v5.1.0 XML is parsed as CM v4.0):
  min_pq = min(round(x*4095), 12); avg_pq = max(round(x*4095), 1229);
  max_pq = max(round(x*4095), 2081).
revL1A/revL1B deliberately use authored L1 min > 0.00293 (clamped by dovi_tool);
revL1C..revL1F are authored inside the clamps so the RPU round-trip is
quantisation-only and probes the sourceMid rule at the 25%/75% boundaries.
"""

CASES = {
    # neutral baseline
    'revNeutral': dict(l1=['0', '0.300122', '0.751893'],
                       l2=['0'] * 9,
                       md=(0.0001, 1000.0)),
    # new non-neutral L1, authored min 0.1 (dovi_tool clamps min to 0.00293)
    'revL1A': dict(l1=['0.1', '0.4', '0.7'],
                   l2=['0'] * 9,
                   md=(0.0001, 1000.0)),
    # new non-neutral L1, authored min 0.05, avg above 75% of range
    'revL1B': dict(l1=['0.05', '0.6', '0.65'],
                   l2=['0'] * 9,
                   md=(0.0001, 1000.0)),
    # inside clamps: avg above 75% of range (small range)
    'revL1C': dict(l1=['0.00293', '0.55', '0.6'],
                   l2=['0'] * 9,
                   md=(0.0001, 1000.0)),
    # inside clamps: avg above 75% of range
    'revL1D': dict(l1=['0.00293', '0.7', '0.8'],
                   l2=['0'] * 9,
                   md=(0.0001, 1000.0)),
    # inside clamps: avg just BELOW the 75% point (no adjustment expected)
    'revL1E': dict(l1=['0.00293', '0.51', '0.7'],
                   l2=['0'] * 9,
                   md=(0.0001, 1000.0)),
    # inside clamps: avg just ABOVE the 75% point (adjustment expected)
    'revL1F': dict(l1=['0.00293', '0.53', '0.7'],
                   l2=['0'] * 9,
                   md=(0.0001, 1000.0)),
    # new non-neutral L2 trim, positive fields
    'revL2': dict(l1=['0', '0.300122', '0.751893'],
                  l2=['0', '0', '0', '0.2', '0.1', '0.4', '0.3', '0.2', '0.1'],
                  md=(0.0001, 1000.0)),
    # new non-neutral L2 trim, negative lift/gamma/sat/ms
    'revL2B': dict(l1=['0', '0.300122', '0.751893'],
                   l2=['0', '0', '0', '-0.15', '0.25', '-0.2', '0.3', '-0.1', '0.05'],
                   md=(0.0001, 1000.0)),
    # new mastering display range (source endpoints)
    'revMD': dict(l1=['0', '0.300122', '0.751893'],
                  l2=['0'] * 9,
                  md=(0.001, 4000.0)),
}

# case -> reference XML tags to build
REF_TAGS = {
    'revNeutral': ['full', 'lsix', 'old'],
    'revL1A': ['full', 'lsix', 'old', 'md'],
    'revL1B': ['full', 'lsix'],
    'revL1C': ['full', 'md'],
    'revL1D': ['full', 'md'],
    'revL1E': ['full', 'md'],
    'revL1F': ['full', 'md'],
    'revL2': ['full', 'tsix', 'old', 'md'],
    'revL2B': ['full', 'tsix'],
    'revMD': ['full', 'old'],
}

# (case, tag, xml path, extra flags) cm_offline runs
RUNS = []
for c in CASES:
    RUNS.append((c, 'orig', 'xml/orig/%s.xml' % c, '--disable-validation'))
for c, tags in REF_TAGS.items():
    for t in tags:
        if t == 'old':
            RUNS.append((c, t, 'xml/ref/%s_%s.xml' % (c, t), ''))
        else:
            RUNS.append((c, t, 'xml/ref/%s_%s.xml' % (c, t), '--disable-validation'))

# GDB captures: (case, tag, xml, flags)
GDB_JOBS = []
for c in CASES:
    GDB_JOBS.append((c, 'orig', 'xml/orig/%s.xml' % c, '--disable-validation'))
for c, tags in REF_TAGS.items():
    for t in tags:
        if t == 'md':
            continue  # refmd is only used for output comparison; no GDB capture
        if t == 'old':
            GDB_JOBS.append((c, 'old', 'xml/ref/%s_%s.xml' % (c, t), ''))
        else:
            GDB_JOBS.append((c, t, 'xml/ref/%s_%s.xml' % (c, t), '--disable-validation'))

# Direct cm_offline L1 probes (no RPU) to identify the sourceMid rule.
# name -> (min, avg, max) authored L1
L1_PROBES = {
    'dNoClamp': ('0.1', '0.4', '0.7'),
    'dUpper': ('0.1', '0.6', '0.7'),
    'dLower': ('0.2', '0.25', '1.0'),
    'dLower2': ('0.2', '0.35', '1.0'),
    'dLowerNo': ('0.2', '0.5', '1.0'),
    'dUpper2': ('0.2', '0.9', '1.0'),
    'dMid': ('0.5', '0.55', '0.6'),
    'dRange': ('0', '0.9', '1.0'),
    'dRange2': ('0.3', '0.9', '1.0'),
    'dRange3': ('0.3', '0.4', '1.0'),
    'dNeutral': ('0', '0.300122', '0.751893'),
}
