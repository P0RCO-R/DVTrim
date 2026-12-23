import struct, numpy as np, sys
from pathlib import Path
def write_tiff16(path, a):
    a=np.asarray(a,dtype='<u2'); h,w,_=a.shape; raw=a.tobytes(); ifd_off=8+len(raw)
    entries=[]
    def e(tag,typ,cnt,val): entries.append(struct.pack('<HHII',tag,typ,cnt,val))
    e(256,3,1,w); e(257,3,1,h); e(258,3,3,0); e(259,3,1,1); e(262,3,1,2)
    e(273,4,1,8); e(277,3,1,3); e(279,4,1,len(raw)); e(284,3,1,1)
    bps_off=ifd_off+2+len(entries)*12+4; entries[2]=struct.pack('<HHII',258,3,3,bps_off)
    ifd=struct.pack('<H',len(entries))+b''.join(entries)+struct.pack('<I',0)
    Path(path).write_bytes(b'II*\x00'+struct.pack('<I',ifd_off)+raw+ifd+struct.pack('<3H',16,16,16))
if __name__=='__main__':
    code=int(sys.argv[1]); out=sys.argv[2]
    a=np.full((1080,1920,3),code,dtype='<u2')
    write_tiff16(out,a)
    print('wrote',out,code)
