import sys, numpy as np, json
from pathlib import Path
ROOT=Path('/mnt/data/DV'); HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(Path(__file__).resolve().parent)); sys.path.insert(0,str(HERE))
from render_exact import params, render
from tiffio import read_tiff16
from cm29_lut import load_lut
lut,hdr=load_lut()
res={}
def run_case(name, xml, inp, act, rows, cols):
    p=params(xml)
    rgb=inp[rows][:,cols,:].reshape(len(rows),3).astype(np.uint16)
    out,ipt,(I,P,T)=render(rgb,p,lut,hdr['domain'])
    a=act[rows][:,cols,:]
    d=np.abs(out.astype(int)-a.astype(int))
    bad=int(np.sum(d.max(1)>0)); md=int(d.max())
    res[name]={'rows':len(rows),'bad':bad,'maxdiff':md,'n':int(len(rows)*3)}
    print(f'{name}: rows={len(rows)} bad={bad} maxdiff={md}')
    return out,a,d,I,P,T
# neutral ramp
rows=np.arange(1080)*60
ramp=np.repeat(rows[:,None],3,axis=1).astype(np.uint16)
act=read_tiff16(ROOT/'work/cmtest/vramp_rgb.tif')[:,0,:]
p=params(ROOT/'work/cmtest/neutral_cm29_v205.xml')
out,ipt,(I,P,T)=render(ramp,p,lut,hdr['domain'])
d=np.abs(out.astype(int)-act.astype(int))
res['ramp_neutral']={'rows':1080,'bad':int(np.sum(d.max(1)>0)),'maxdiff':int(d.max()),'n':1080*3}
print(f"ramp_neutral: rows=1080 bad={np.sum(d.max(1)>0)} maxdiff={d.max()}")
# patches
inp=read_tiff16(ROOT/'work/reverse_lut/patcolors.tif')
cases=[('patches_neutral',ROOT/'work/cmtest/neutral_cm29_v205.xml',ROOT/'work/reverse_lut/patcolors_neutral_out.tif'),
       ('patches_field_6',ROOT/'work/cmtest/field_6.xml',ROOT/'work/cmtest/patrun/alpha.tif'),
       ('patches_field_7',ROOT/'work/cmtest/field_7.xml',ROOT/'work/cmtest/patrun/beta.tif'),
       ('patches_field_3',ROOT/'work/cmtest/field_3.xml',ROOT/'work/cmtest/patrun/gamma.tif')]
for name,xml,af in cases:
    run_case(name,xml,inp,read_tiff16(af),list(range(0,32,2)),0)
sat=read_tiff16(ROOT/'work/reverse_lut/satcolors.tif')
run_case('satcolors',ROOT/'work/cmtest/neutral_cm29_v205.xml',sat,read_tiff16(ROOT/'work/reverse_lut/satcolors_sat_out.tif'),list(range(0,32,2)),0)
# L2 trims on the neutral ramp
for name,xml,af in [('lift_0.4',ROOT/'work/reverse_tone/t3.xml',ROOT/'work/reverse_tone/lift.tif'),
                    ('gain_0.4',ROOT/'work/reverse_tone/t4.xml',ROOT/'work/reverse_tone/gain.tif'),
                    ('gamma_0.4',ROOT/'work/reverse_tone/t5.xml',ROOT/'work/reverse_tone/gamma.tif'),
                    ('lift_gamma',ROOT/'work/cmtest/t_lift_gamma.xml',ROOT/'work/cmtest/lift_gamma.tif')]:
    p=params(xml)
    out,ipt,(I,P,T)=render(ramp,p,lut,hdr['domain'])
    a=read_tiff16(af)[:,0,:]
    d=np.abs(out.astype(int)-a.astype(int))
    res[name]={'rows':1080,'bad':int(np.sum(d.max(1)>0)),'maxdiff':int(d.max()),'n':1080*3}
    print(f"{name}: rows=1080 bad={np.sum(d.max(1)>0)} maxdiff={d.max()}")
    if d.max()>0:
        for r in np.where(d.max(1)>0)[0][:10]: print('  ',r,rows[r],out[r].tolist(),a[r].tolist(),d[r].tolist())
json.dump(res,open(str(HERE/'data/test_all_exact.json'),'w'),indent=2)
