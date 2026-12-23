#!/usr/bin/env python3
"""Generate 64 new boundary/random RGB16 cases for P0-3b.

Selection uses input_exact_v2 (already validated bit-exact on P0-3a/P0-3a-review
captures) to target frac(u) fallback patterns, including L-only/M-only/S-only
fallback (to exercise the scalar-M and 2-lane-[L,S] masks separately).
"""
import json, sys, struct, hashlib, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as E

def info(rgb):
    d={}; E.rgb16_to_ipt(rgb, debug=d)
    return d

def fbpat(rgb):
    d=info(rgb)
    return ''.join(ch for ch in 'LMS' if d[ch]['fallback_frac'])

# ---- search random triples for L-only / M-only / S-only fallback patterns ----
rng=np.random.default_rng(20261223)
want={'L':4,'M':4,'S':4}
got={k:[] for k in want}
tries=0
while any(len(got[k])<want[k] for k in want) and tries<800000:
    rgb=tuple(int(v) for v in rng.integers(0,65536,size=3)); tries+=1
    p=fbpat(rgb)
    if p in got and len(got[p])<want[p]:
        got[p].append(rgb)
print('search tries',tries,'got',{k:len(v) for k,v in got.items()})

CASES=[]
def add(kind,rgb,note=''):
    CASES.append((kind,tuple(int(v) for v in rgb),note))

# 1. black (c=0, frac(u)=0 fallback)
add('black',(0,0,0),'c=0, frac(u)=0')
# 2. neutral near-integer u, c>0 fallback
for c in [1098,2531,4266,5854,19276,53702]:
    add('neutral_frac',(c,c,c),'c>0 near-integer u')
# 3. mixed fallback patterns (L-only/M-only/S-only)
for p in ['L','M','S']:
    for rgb in got[p]:
        add('mixed_fb_'+p,rgb,'only '+p+' falls back')
# 4. near-black
for c in [1,2,3,4,5,255,256,257]:
    add('near_black',(c,c,c),'near-black neutral')
# 5. extremes / high saturation
for rgb in [(65535,0,0),(0,65535,0),(0,0,65535),(65535,65535,0),(0,65535,65535),
            (65535,0,65535),(65535,65535,65535),(65535,1,1)]:
    add('extreme',rgb,'extreme/high saturation')
# 6. review x=38 case and a few structured colors
add('review_x38',(45000,12000,30000),'P0-3a-review x=38')
for rgb in [(300,300,300),(65535,32768,0),(1000,2000,3000),(32768,32768,32768),
            (0,1,65535),(65535,65535,1),(4096,0,0),(0,4096,0)]:
    add('structured',rgb,'structured')
# 7. random uniform to fill to 64
rng2=np.random.default_rng(20261224)
while len(CASES)<64:
    rgb=tuple(int(v) for v in rng2.integers(0,65536,size=3))
    add('random',rgb,'random uniform')
CASES=CASES[:64]

# ---- write TIFF (64x64, row = x) ----
img=np.zeros((64,64,3),dtype=np.uint16)
for x,(kind,rgb,note) in enumerate(CASES): img[:,x,:]=rgb
def write_tif(path,img):
    h,w,c=img.shape; data=img.astype('<u2').tobytes(); off=8; ifd_off=off+len(data); n=12
    ifd_end=ifd_off+2+n*12+4; bps_off=ifd_end; sf_off=ifd_end+6
    tags=[(256,3,1,w),(257,3,1,h),(258,3,3,bps_off),(259,3,1,1),(262,3,1,2),(266,3,1,1),(273,4,1,off),(274,3,1,1),(277,3,1,3),(279,4,1,len(data)),(284,3,1,1),(339,3,3,sf_off)]
    out=bytearray(b'II*\x00'+struct.pack('<I',ifd_off)); out+=data; out+=struct.pack('<H',n)
    for tag,typ,cnt,val in tags: out+=struct.pack('<HHII',tag,typ,cnt,val)
    out+=struct.pack('<I',0); out+=struct.pack('<3H',16,16,16); out+=struct.pack('<3H',1,1,1)
    open(path,'wb').write(out)
write_tif('inputs/newcases.tif',img)
h=hashlib.sha256(open('inputs/newcases.tif','rb').read()).hexdigest()

# ---- per-case metadata ----
meta=[]
for x,(kind,rgb,note) in enumerate(CASES):
    d=info(rgb)
    meta.append({'kind':kind,'rgb16':list(rgb),'note':note,
                 'channels':{ch:{'x':d[ch]['x'],'u':d[ch]['u'],'frac':d[ch]['frac'],
                                 'fallback_frac':d[ch]['fallback_frac'],'z0':d[ch]['z0'],
                                 'idx':d[ch]['idx'],'z':d[ch]['z']} for ch in 'LMS'},
                 'fallback_pattern':''.join(ch for ch in 'LMS' if d[ch]['fallback_frac'])})
json.dump({'tiff':'inputs/newcases.tif','sha256':h,'n':len(CASES),'cases':meta},
          open('inputs/newcases.json','w'),indent=1)
from collections import Counter
print('wrote inputs/newcases.tif sha256',h,'n',len(CASES))
print('kinds',Counter(m['kind'] for m in meta))
print('fallback patterns',Counter(m['fallback_pattern'] for m in meta))
