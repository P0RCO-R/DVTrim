import sys, numpy as np
from pathlib import Path
ROOT=Path('/mnt/data/DV')
sys.path.insert(0,str(ROOT/'cm_offline_reverse/python'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cm_offline_ref import parse_xml
from cm29_params import CM29Params
from cm29_lut import load_lut, sample_lut
from cm_offline_input_exact import rgb16_to_ipt
from tone_exact import tone_ipt

def params(xml):
    l1,trim,smin,smax,tmin,tmax=parse_xml(xml)
    return CM29Params.from_l1_l2(l1,source_min_nits=smin,source_max_nits=smax,target_min_nits=tmin,target_max_nits=tmax,trim=trim)

def render(rgb16, p, lut, dom):
    """rgb16 (N,3) uint16 -> (N,3) uint16, exact input + exact tone + LUT."""
    N=rgb16.shape[0]
    ipt=np.empty((N,3),np.float32)
    for i in range(N):
        ipt[i]=rgb16_to_ipt(rgb16[i])
    I,P,T=tone_ipt(ipt,p,dom[0],dom[1])
    out=np.empty((N,3),np.uint16)
    for i in range(N):
        out[i]=sample_lut(lut,float(I[i]),float(P[i]),float(T[i]))
    return out,ipt,(I,P,T)
