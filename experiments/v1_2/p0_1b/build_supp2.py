#!/usr/bin/env python3
"""Build TID-fallback-order discriminators (suppF1/suppF2), work dir only."""
import re

XML = '/mnt/data/DV/work/v1_2/p0_1_l2l8/xml'
s0 = open(XML + '/oscar.xml').read()
# drop Level8 blocks (L8 present in oscar; not wanted here)
s, n = re.subn(r'[ \t]*<Level8 level="8">.*?</Level8>\n', '', s0, flags=re.S)
assert n == 2, n
assert 'Level8' not in s
# remove TID1 -> TID49 in the remaining L2 blocks
s, n = re.subn(r'<TID>1</TID>', '<TID>49</TID>', s)
assert n == 2, n
LIFT = '0 0 0 0.4 0 0 0 0 0'
NEUT = '0 0 0 0 0 0 0 0 0'

# suppF1: TID49 neutral, TID28 lift
f1, n = re.subn(r'(<TID>49</TID>\s*<Trim>)' + re.escape(LIFT) + r'(</Trim>)', r'\g<1>' + NEUT + r'\g<2>', s)
assert n == 2, n
open(XML + '/suppF1.xml', 'w').write(f1)

# suppF2: TID49 lift, TID28 neutral
f2, n = re.subn(r'(<TID>28</TID>\s*<Trim>)' + re.escape(LIFT) + r'(</Trim>)', r'\g<1>' + NEUT + r'\g<2>', s)
assert n == 2, n
open(XML + '/suppF2.xml', 'w').write(f2)
print('wrote suppF1, suppF2')
