import sys, numpy as np
from pathlib import Path
ROOT=Path('/mnt/data/DV'); sys.path.insert(0,str(Path(__file__).resolve().parent)); sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from render_exact import params, render
from tiffio import read_tiff16
from cm29_lut import load_lut
lut,hdr=load_lut()
p=params(ROOT/'work/cmtest/neutral_cm29_v205.xml')
rows=np.arange(1080)*60
rgb=np.repeat(rows[:,None],3,axis=1).astype(np.uint16)
out,ipt,(I,P,T)=render(rgb,p,lut,hdr['domain'])
act=read_tiff16(ROOT/'work/cmtest/vramp_rgb.tif')[:,0,:]
d=np.abs(out.astype(int)-act.astype(int))
bad=np.where(d.max(1)>0)[0]
print('bad rows',bad.tolist(),'maxdiff',d.max())
for r in bad: print(r,rows[r],out[r].tolist(),act[r].tolist(),d[r].tolist())
np.save(str(Path(__file__).resolve().parents[1]/'data/ramp_exact_rgb.npy'),out)
np.save(str(Path(__file__).resolve().parents[1]/'data/ramp_exact_I.npy'),I)
np.save(str(Path(__file__).resolve().parents[1]/'data/ramp_exact_ipt.npy'),ipt)
# compare I with captured LUT-inverted Ipost
cap=np.load(ROOT/'work/reverse_tone/ramp_Ipost.npy')
dd=np.abs(I.astype(float)-cap)
print('I vs captured ramp_Ipost max',dd.max(),'mean',dd.mean(),'at',np.argmax(dd))
print('I range',I.min(),I.max())
