import sys, numpy as np
from pathlib import Path
ROOT=Path('/mnt/data/DV'); sys.path.insert(0,str(ROOT/'cm_offline_reverse/python'))
from cm_offline_ref import parse_xml, render_rgb16
from cm29_params import CM29Params
from cm29_lut import load_lut
def read_tiff(p):
    b=Path(p).read_bytes(); ifd=int.from_bytes(b[4:8],'little'); n=int.from_bytes(b[ifd:ifd+2],'little'); tags={}
    for i in range(n):
        import struct
        t,ty,c,v=struct.unpack('<HHII',b[ifd+2+i*12:ifd+14+i*12])
        tags[int(t)]=(int(ty),int(c),int(v))
    w,h=tags[256][2],tags[257][2]; off,cnt=tags[273][2],tags[279][2]
    return np.frombuffer(b[off:off+cnt],dtype='<u2').reshape(h,w,3)
lut,hdr=load_lut()
l1,trim,smin,smax,tmin,tmax=parse_xml(ROOT/'work/cmtest/neutral_cm29_v205.xml')
p=CM29Params.from_l1_l2(l1,source_min_nits=smin,source_max_nits=smax,target_min_nits=tmin,target_max_nits=tmax,trim=trim)
rows=np.arange(1080)*60
ramp_in=np.zeros((1080,1,3),np.uint16)
for c in range(3): ramp_in[:,0,c]=rows
act=read_tiff(ROOT/'work/cmtest/vramp_rgb.tif')[:,0,:]
out=render_rgb16(ramp_in,p,lut,hdr['domain'])[:,0,:]
d=np.abs(out.astype(int)-act.astype(int)); bad=np.where(d.max(1)>0)[0]
print('bad rows',bad.tolist())
for r in bad:
    print(f'row={r} code={rows[r]} modelRGB={out[r].tolist()} actualRGB={act[r].tolist()} diff={d[r].tolist()}')
np.save(ROOT/'work/v1_2/p0_3c_tone/data/model_ramp_rgb.npy',out)
