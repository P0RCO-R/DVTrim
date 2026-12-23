#!/usr/bin/env python3
"""Generate a 64x64 RGB16 image targeting the LUT1 frac(u) near-integer boundary."""
import hashlib, json, struct, numpy as np
codes=[int(x) for x in open('data/frac_codes.txt').read().split()]
CASES=[]
for c in codes: CASES.append(('frac_boundary',(c,c,c)))
for c in codes: CASES.append(('frac_boundary_p1',(c+1,c+1,c+1)))
rng=np.random.default_rng(777)
while len(CASES)<64:
    CASES.append(('random',tuple(int(v) for v in rng.integers(0,65536,size=3))))
CASES=CASES[:64]
def write_tif(path,img):
    h,w,c=img.shape; data=img.astype('<u2').tobytes(); off=8; ifd_off=off+len(data); n=12
    ifd_end=ifd_off+2+n*12+4; bps_off=ifd_end; sf_off=ifd_end+6
    tags=[(256,3,1,w),(257,3,1,h),(258,3,3,bps_off),(259,3,1,1),(262,3,1,2),(266,3,1,1),(273,4,1,off),(274,3,1,1),(277,3,1,3),(279,4,1,len(data)),(284,3,1,1),(339,3,3,sf_off)]
    out=bytearray(b'II*\x00'+struct.pack('<I',ifd_off)); out+=data; out+=struct.pack('<H',n)
    for tag,typ,cnt,val in tags: out+=struct.pack('<HHII',tag,typ,cnt,val)
    out+=struct.pack('<I',0); out+=struct.pack('<3H',16,16,16); out+=struct.pack('<3H',1,1,1)
    open(path,'wb').write(out)
img=np.zeros((64,64,3),dtype=np.uint16)
for x,(kind,rgb) in enumerate(CASES): img[:,x,:]=rgb
write_tif('inputs/fraccases.tif',img)
h=hashlib.sha256(open('inputs/fraccases.tif','rb').read()).hexdigest()
json.dump({'tiff':'inputs/fraccases.tif','sha256':h,'cases':[{'kind':k,'rgb16':list(map(int,r))} for k,r in CASES]},open('inputs/fraccases.json','w'),indent=1)
print('wrote inputs/fraccases.tif sha256',h,'cases',len(CASES))
