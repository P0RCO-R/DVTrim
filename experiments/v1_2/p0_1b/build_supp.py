#!/usr/bin/env python3
"""Build supplementary discriminating XMLs for P0-1b (work dir only)."""
import os

XML = '/mnt/data/DV/work/v1_2/p0_1_l2l8/xml'
L2_LIFT = '0 0 0 0.4 0 0 0 0 0'
L2_NEUT = '0 0 0 0 0 0 0 0 0'
L8_04 = '0.4 0 0 0 0 0'
L8_02 = '0.2 0 0 0 0 0'


def read(name):
    return open(os.path.join(XML, name + '.xml')).read()


def write(name, s, n_expect=None):
    p = os.path.join(XML, name + '.xml')
    open(p, 'w').write(s)
    print('wrote', name, len(s), 'bytes')


def rep(s, old, new, count):
    got = s.count(old)
    assert got == count, (old, got, count)
    return s.replace(old, new)


# 1. reference: L2 TID1 lift=0.2 only (no L8)
s = read('bravo')
s = rep(s, '<Trim>' + L2_LIFT + '</Trim>', '<Trim>0 0 0 0.2 0 0 0 0 0</Trim>', 2)
write('suppRef02', s)

# 2. L2 TID28 lift=0.4 + L8 TID1 lift=0.2
s = read('lima')
s = rep(s, '<L8Trim>' + L8_04 + '</L8Trim>', '<L8Trim>' + L8_02 + '</L8Trim>', 2)
write('suppX', s)

# 3. L2 TID28 neutral + L8 TID1 lift=0.4
s = read('lima')
s = rep(s, '<Trim>' + L2_LIFT + '</Trim>', '<Trim>' + L2_NEUT + '</Trim>', 2)
write('suppY', s)

# 4. L2 TID1 neutral + L8 TID28 lift=0.4  (swap TIDs of lima, neutralise L2)
s = read('lima')
s = rep(s, '<TID>28</TID>', '<TID>__T1__</TID>', 2)
s = rep(s, '<TID>1</TID>', '<TID>28</TID>', 2)
s = rep(s, '<TID>__T1__</TID>', '<TID>1</TID>', 2)
s = rep(s, '<Trim>' + L2_LIFT + '</Trim>', '<Trim>' + L2_NEUT + '</Trim>', 2)
write('suppZ', s)

# 5. no L2 + L8 TID49 lift=0.4
s = read('foxtrot')
s = rep(s, '<TID>1</TID>', '<TID>49</TID>', 2)
write('suppT49', s)

# 6. L2 TID49 lift=0.4 only
s = read('bravo')
s = rep(s, '<TID>1</TID>', '<TID>49</TID>', 2)
write('suppL2T49', s)
