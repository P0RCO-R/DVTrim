import struct, numpy as np
from pathlib import Path
def read_tiff16(path):
    b=Path(path).read_bytes(); ifd=int.from_bytes(b[4:8],'little'); n=int.from_bytes(b[ifd:ifd+2],'little')
    tags={}
    for i in range(n):
        t,ty,c,v=struct.unpack('<HHII',b[ifd+2+i*12:ifd+14+i*12]); tags[t]=(ty,c,v)
    w,h=tags[256][2],tags[257][2]
    offs=[]; cnts=[]
    if 273 in tags:
        o=tags[273][2]; c=tags[273][1]
        if c==1: offs=[o]
        else: offs=list(struct.unpack('<%dI'%c,b[o:o+4*c]))
    if 279 in tags:
        o=tags[279][2]; c=tags[279][1]
        if c==1: cnts=[o]
        else: cnts=list(struct.unpack('<%dI'%c,b[o:o+4*c]))
    if not offs: raise ValueError('no strips')
    raw=b''.join(b[o:o+(cnts[i] if cnts else 0xffffffff)] for i,o in enumerate(offs))
    a=np.frombuffer(raw,dtype='<u2')
    return a[:w*h*3].reshape(h,w,3)
