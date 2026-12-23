#!/usr/bin/env python3
"""Document the P1-B1 raw-XML reference sets vs the RPU path.

The P1-B1 references were produced by cm_offline from the original hand-written
XMLs (direct lift/gain/L1/source nits).  The production pipeline consumes the
12-bit RPU codes.  P0-2 rule 7: raw XML vs RPU-reconstructed XML can differ by
up to 107 LSB, so these sets are NOT the 0-LSB acceptance target; the P0-6
RPU-reconstructed references are (see e2e_rgb16.py).  This script records the
difference for the neutral metadata (the closest case) and the code-derived
core golden covers the same large images at 0 LSB.
"""
import json, subprocess, sys
from pathlib import Path
import numpy as np
ROOT=Path('/mnt/data/DV'); WORK=ROOT/'work/v1_2/p1_b3a/e2e'; CLI=ROOT/'work/v1_2/p1_b3a/build/dvtrim_render_rgb16'
sys.path.insert(0,str(ROOT/'work/v1_2/p1_core/tests'))
from common import read_tiff
RPU=ROOT/'work/v1_2/p0_2_mapping/rpu/neutral.rpu'
CASES=[
 ('ramp_neutral','cmtest/vramp.tif','cmtest/vramp_rgb.tif'),
 ('pat_neutral','reverse_lut/patcolors.tif','reverse_lut/patcolors_neutral_out.tif'),
 ('sat_neutral','reverse_lut/satcolors.tif','reverse_lut/satcolors_sat_out.tif'),
 ('newcases_neutral','v1_2/p0_3b_input/inputs/newcases.tif','v1_2/p0_3b_input/out/refNeutral.tif'),
 ('review_neutral','v1_2/p0_3b_review/inputs/review_cases.tif','v1_2/p0_3b_review/out/refNeutral.tif'),
]
out=[]
for name,inp,ref in CASES:
    img=read_tiff(ROOT/'work'/inp); h,w,_=img.shape
    raw=WORK/(name+'_in.raw'); img.astype('<u2').tofile(raw)
    o=WORK/(name+'_out.raw')
    subprocess.run([str(CLI),'--rpu',str(RPU),'--video-frames','1','--frame','0','--width',str(w),'--height',str(h),'--in',str(raw),'--out',str(o)],check=True)
    got=np.fromfile(o,dtype='<u2').reshape(h,w,3); r=read_tiff(ROOT/'work'/ref)
    d=np.abs(got.astype(np.int32)-r.astype(np.int32))
    bad=int(np.sum(d.reshape(-1,3).max(1)>0)); mx=int(d.max())
    print(name,'bad',bad,'maxdiff',mx)
    out.append({'name':name,'pixels':int(w*h),'bad':bad,'maxdiff':mx})
json.dump({'note':'P1-B1 XML-direct references vs the neutral RPU (expected small, not acceptance)','cases':out},open(ROOT/'work/v1_2/p1_b3a/results_p1b1_xml_direct.json','w'),indent=1)
