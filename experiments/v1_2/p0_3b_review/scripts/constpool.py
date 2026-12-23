#!/usr/bin/env python3
import json, struct
b = open('data/cap_a/constpool_live.bin', 'rb').read()
base = 0x7ffff7785000
vals = {}
for off in range(0, len(b), 4):
    v = struct.unpack('<f', b[off:off+4])[0]
    vals['0x%x' % (base+off)] = {'hex': '0x%08x' % struct.unpack('<I', b[off:off+4])[0], 'float': None if v != v else v}
A_block = ['0x7ffff7785034','0x7ffff7785038','0x7ffff778503c','0x7ffff7785040','0x7ffff7785044','0x7ffff7785048','0x7ffff778504c','0x7ffff778505c','0x7ffff7785060','0x7ffff7785180','0x7ffff7785184','0x7ffff7785188','0x7ffff778518c']
B_block = ['0x7ffff7785080','0x7ffff7785084','0x7ffff7785088','0x7ffff778508c','0x7ffff7785090','0x7ffff7785094','0x7ffff7785098','0x7ffff778509c','0x7ffff77850a0','0x7ffff77850a4','0x7ffff77850a8','0x7ffff77850ac']
out = {'base': hex(base), 'A_fast_ln_block': {k: vals[k] for k in A_block},
       'B_fast_ln_block': {k: vals[k] for k in B_block},
       'old_model_coefficients': {'c5': 0.0511197634, 'c4': 0.149719939, 't8': 0.117939234,
                                  'c6': -0.16862005, 'c4b': -0.249912113, 'c3': 0.333334357,
                                  'c2': -0.500001073, 'c1': 1.0, 'dead': 0.199806675, 'ln2': 0.693147182,
                                  'scale': 83.4796219},
       'note': 'A block 0x5034..0x5044 + 0x5180..0x518c; B block 0x5080..0x50ac. Old model coefficients match the B block values; kernel-A effective t^8 sign is negative (vsubps xmm7-xmm16), and live capture shows kernel-B effective t^8 is also negative.'}
json.dump(out, open('data/constpool_review.json', 'w'), indent=1)
print('A block:', {k: vals[k]['float'] for k in A_block})
print('B block:', {k: vals[k]['float'] for k in B_block})
