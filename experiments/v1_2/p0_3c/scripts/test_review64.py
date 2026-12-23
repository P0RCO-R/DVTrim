import sys, numpy as np
from pathlib import Path
ROOT=Path('/mnt/data/DV'); HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE/'scripts')); sys.path.insert(0,str(HERE))
from render_exact import params, render
from tiffio import read_tiff16
from cm29_lut import load_lut
lut,hdr=load_lut()
inp=read_tiff16(ROOT/'work/v1_2/p0_3b_review/inputs/review_cases.tif')
rgb=inp.reshape(-1,3).astype(np.uint16)
for name,xml,actf in [('review64_neutral',ROOT/'work/cmtest/neutral_cm29_v205.xml',ROOT/'work/v1_2/p0_3b_review/out/refNeutral.tif'),
                      ('review64_liftgamma',ROOT/'work/cmtest/t_lift_gamma.xml',ROOT/'work/v1_2/p0_3b_review/out/refLift.tif')]:
    p=params(xml); out,ipt,(I,P,T)=render(rgb,p,lut,hdr['domain'])
    act=read_tiff16(actf).reshape(-1,3)
    d=np.abs(out.astype(int)-act.astype(int))
    print(f'{name}: pixels={len(rgb)} bad={int(np.sum(d.max(1)>0))} maxdiff={int(d.max())}')
