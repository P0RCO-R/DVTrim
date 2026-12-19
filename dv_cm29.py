"""Dolby Vision CM 2.9: YUV420P12 BT.2020/PQ limited -> YUV420P16 BT.709 limited.

Requires NumPy, VapourSynth, and the DVTrim native shared library next to
this module. The two fixed LUT inputs are embedded in that library as
read-only byte images; the tone LUT is generated at runtime and is not a
file. Importing does not read sources, JSON, or set output; L1/L2 state and
the CM cache belong to each call.
"""

import ctypes as ct
from functools import lru_cache
import json
import math
import os
import struct
import threading
from pathlib import Path

import numpy as np
import vapoursynth as vs

__all__ = ["hdr_to_sdr"]

# ---- 1. RGB -> EOTF / LMS / PQ OETF / IPT ----
F=np.float32
# PQ constants
M1=2610/16384.0; M2=2523/32.0; C1=3424/4096.0; C2=2413/128.0; C3=2392/128.0
def pq_eotf_nits_d(x):
    x=np.asarray(x,dtype=np.float64)
    ym=np.power(np.clip(x,0,1),1/M2)
    n=np.maximum(ym-C1,0)/(C2-C3*ym)
    return np.power(n,1/M1)*10000.0
def pq_oetf_d(nits):
    n=np.maximum(nits,0.0)/10000.0
    y=np.power(n,M1)
    return np.power((C1+C2*y)/(1.0+C3*y),M2)
# Build d2adf0 tables analytically (valid N=31744)
_N=31744
_i=np.arange(_N,dtype=np.int64)
_b=_i>>10; _k=_i&1023
_x=np.where(_b==0,_i.astype(np.float64)*(2.0**-26),np.ldexp(1.0+_k/1024.0,_b.astype(np.int64)-17))
_xtab=_x.astype(np.float32)                    # breakpoints
_ftab=pq_oetf_d(_x).astype(np.float32)        # PQ OETF values
_gtab=(np.float32(4.0)*_xtab).astype(np.float32)  # table 0x4c91c80 = 4*x
_slope=np.empty(_N,dtype=np.float32); _slope[0]=1.0
for _j in range(1,_N):
    _bb=_j>>10
    if _j==_bb*1024 and _bb>=2: _v=2.0**(28-_bb)
    elif _bb==0: _v=2.0**26
    else: _v=2.0**(27-_bb)
    _slope[_j]=F(_v)

def dee_pq_oetf_f32(x):
    """Exact replica of d2adf0 for float32 input array (nits)."""
    x=np.asarray(x,dtype=F)
    y=(F(4.0)*x).astype(F)
    ub=y.view(np.uint32)
    e=(ub>>np.uint32(23)).astype(np.int64)
    m=(ub&np.uint32(0x7fffff)).astype(np.int64)
    out=np.empty(x.shape,dtype=F)
    # default: compute index per DEE branch
    idx=np.zeros(x.shape,dtype=np.int64)
    special_clamp=np.zeros(x.shape,dtype=bool)
    # y==0 -> e==0,m==0 but DEE y==0 returns ftab[0]
    zero=(ub==0).astype(bool)
    # e in 113..142 (table normal blocks)
    norm=(e>=113)&(e<=142)
    base=((e-112)<<10)
    mround=(m + ((m>>13)&1) + 0xfff)>>13
    idx=np.where(norm, base+mround, idx)
    # e <= 102 -> DEE idx=0 path
    tiny=(e<=102) & (~zero)
    idx=np.where(tiny, 0, idx)
    # 103<=e<=112: DEE d2afbe index computation
    # DEE: r10=14-r8, ecx=13-r8, r9=m|0x800000
    #      edx=(r9+(1<<ecx)-1); round=(r9>>r10)&1; idx=(edx+round)>>r10
    mid=(e>=103)&(e<=112)
    if np.any(mid):
        r8=e-112
        r10=0xe-r8
        ecx=0xd-r8
        r9=(m | 0x800000).astype(np.uint64)
        edx=(np.uint64(1) << ecx.astype(np.uint64)) - np.uint64(1) + r9
        rnd=(r9 >> r10.astype(np.uint64)) & np.uint64(1)
        edx=(edx + rnd) >> r10.astype(np.uint64)
        idx=np.where(mid, edx.astype(np.int64), idx)
    # e>=143 -> DEE clamps via dx==0x1f to ftab[N-1]
    hi=(e>=143)
    # e==142 with index >=31744 also clamp; norm includes it but idx may>=N
    over=(idx>=_N)
    clamp=zero|hi|over
    # Compute branch for non-clamped, non-zero
    idxc=np.clip(idx,0,_N-2)
    xi=(_gtab[idxc]*F(0.25)).astype(F)
    fi=_ftab[idxc]
    xip1=(_gtab[idxc+1]*F(0.25)).astype(F)
    fip1=_ftab[idxc+1]
    # forward branch: x > xi
    frac=((x-xi).astype(F)*_slope[idxc+1]).astype(F)
    fwd=(fi + (frac*(fip1-fi)).astype(F)).astype(F)
    # backward branch: x < xi, uses division and prev
    idxp=np.maximum(idxc-1,0)
    xp=(_gtab[idxp]*F(0.25)).astype(F)
    fp=_ftab[idxp]
    den=(xi-xp).astype(F); den=np.where(den==0,F(1.0),den).astype(F)
    fracb=((x-xp).astype(F)/den).astype(F)
    bwd=(fp + (fracb*(fi-fp)).astype(F)).astype(F)
    val=np.where(x>xi,fwd,np.where(x<xi,bwd,fi)).astype(F)
    # special branch e<=102 idx=0: DEE still compares x to g0*0.25=0; if x>0 uses forward slope[1], rsi[1]
    val=np.where(tiny, (lambda: fwd)(), val)  # fwd already computed at idxc=0 if idx=0; but for tiny idx could have been overwritten? idx=tiny 0, idxc=0 -> yes fwd is right
    # d2adf0 / C++ encode(): x <= 0 (including -0.0) returns ftab[0]
    neg=(x <= 0)
    val=np.where(neg, _ftab[0], val).astype(F)
    # zero -> ftab[0]; clamp -> ftab[N-1] or ftab[0] for zero
    val=np.where(zero, _ftab[0], np.where(clamp & (~neg), _ftab[-1], val)).astype(F)
    return val

LMS_M=np.array([[0.4408198277280452,0.5353595771650322,0.02382059510692265],
[0.1619862543651019,0.7586381363744829,0.07937560926041544],
[4.585713265418194e-17,0.025777047203878783,0.9742229527961214]],dtype=np.float64).astype(F)
# The RGB input is uint16, so every possible EOTF input fits in one table.
_EOTF = pq_eotf_nits_d(np.arange(65536, dtype=np.float64) / 65535.0).astype(F)
_EOTF[0] = F(-3.4675862e-13)

def dee_ipt_from_rgb(img_u16):
    nits = _EOTF[img_u16]
    n0=nits[...,0]; n1=nits[...,1]; n2=nits[...,2]
    # sequential float32 row dot products as d38180
    L=(((LMS_M[0,0]*n0).astype(F)+(LMS_M[0,1]*n1).astype(F)).astype(F)+(LMS_M[0,2]*n2).astype(F)).astype(F)
    M=(((LMS_M[1,0]*n0).astype(F)+(LMS_M[1,1]*n1).astype(F)).astype(F)+(LMS_M[1,2]*n2).astype(F)).astype(F)
    S=(((LMS_M[2,0]*n0).astype(F)+(LMS_M[2,1]*n1).astype(F)).astype(F)+(LMS_M[2,2]*n2).astype(F)).astype(F)
    Lp=dee_pq_oetf_f32(L); Mp=dee_pq_oetf_f32(M); Sp=dee_pq_oetf_f32(S)
    # ca0910 double matrix then cast f32; +0.5 f32 to P,T
    I=((0.4*Lp.astype(np.float64)+0.4*Mp.astype(np.float64))+0.2*Sp.astype(np.float64)).astype(F)
    P=((4.455*Lp.astype(np.float64)+(-4.851)*Mp.astype(np.float64))+0.396*Sp.astype(np.float64)).astype(F)
    T=((0.8056*Lp.astype(np.float64)+0.3572*Mp.astype(np.float64))+(-1.1628)*Sp.astype(np.float64)).astype(F)
    P=(P+F(0.5)).astype(F); T=(T+F(0.5)).astype(F)
    return I,P,T,Lp,Mp,Sp

# ---- 2. CM 2.9 core ----
F=np.float32
_LUT_SHAPE = (3, 65, 65, 65)
_HDR_RANGES_OFFSET = 0x80
_RANGE_COUNT = 9
_LUT65_SIZE = 3 * 65 * 65 * 65 * 4
_HDR_MIN_SIZE = _HDR_RANGES_OFFSET + _RANGE_COUNT * 4
_LUT = None
_LUT_LOCK = threading.Lock()
_NATIVE = None
_NATIVE_LOCK = threading.Lock()

def _native_library():
    """Return the one shared native library used by DVTrim and dv_cm29."""
    global _NATIVE
    if _NATIVE is None:
        with _NATIVE_LOCK:
            if _NATIVE is None:
                names = ('dvtrim.dll', 'libdvtrim.dll') if os.name == 'nt' else ('libdvtrim.so',)
                here = Path(__file__).resolve().parent
                for name in names:
                    path = here / name
                    if path.is_file():
                        _NATIVE = ct.CDLL(str(path))
                        break
                else:
                    raise ImportError('DVTrim native library not found (%s); build it for this platform first'
                                      % ', '.join(names))
                lib = _NATIVE
                lib.dvtrim_verify_embedded.argtypes = []
                lib.dvtrim_verify_embedded.restype = ct.c_int
                for fn in (lib.dvtrim_lut65_data, lib.dvtrim_ranges_data):
                    fn.argtypes = [ct.POINTER(ct.c_size_t)]
                    fn.restype = ct.POINTER(ct.c_ubyte)
                lib.convert.argtypes = [ct.c_int, ct.c_int, ct.c_void_p, ct.c_void_p,
                                        ct.POINTER(ct.c_int), ct.c_void_p]
                lib.convert.restype = ct.c_int
    return _NATIVE


def _embedded_bytes(lib, getter, expected_size, label, exact=True):
    size = ct.c_size_t(0)
    ptr = getter(ct.byref(size))
    if not ptr or (size.value != expected_size if exact else size.value < expected_size):
        raise ValueError('%s embedded data has the wrong size: %d bytes, expected %s%d bytes'
                         % (label, size.value, 'exactly ' if exact else 'at least ', expected_size))
    return ct.string_at(ptr, size.value)


def _load_lut():
    lib = _native_library()
    if lib.dvtrim_verify_embedded() != 0:
        raise ValueError('DVTrim native embedded LUT data failed size or SHA-256 verification')
    raw_lut = _embedded_bytes(lib, lib.dvtrim_lut65_data, _LUT65_SIZE, 'builtin_lut_65.bin')
    lut = np.frombuffer(raw_lut, dtype='<f4').reshape(_LUT_SHAPE)
    if not np.all(np.isfinite(lut)):
        raise ValueError('builtin_lut_65.bin contains non-finite values')
    raw_hdr = _embedded_bytes(lib, lib.dvtrim_ranges_data, _HDR_MIN_SIZE, 'lutobj_0x300.bin', exact=False)
    ranges = struct.unpack_from('<9f', raw_hdr, _HDR_RANGES_OFFSET)
    if not all(math.isfinite(v) for v in ranges):
        raise ValueError('lutobj_0x300.bin range parameters contain non-finite values')
    if any(ranges[i] <= 0.0 for i in (2, 5, 8)):
        raise ValueError('lutobj_0x300.bin range spans must be positive: %r' % (ranges,))
    lut.setflags(write=False)
    return lut, ranges

def get_lut():
    global _LUT
    if _LUT is None:
        with _LUT_LOCK:
            if _LUT is None:
                _LUT = _load_lut()
    return _LUT

def build_tone_lut(cm):
    SoR=cm['SoR']; c1,c2,c3=cm['c1'],cm['c2'],cm['c3']; Roll=cm['Rolloff']
    preS,preO=cm['PreScale'],cm['PreOff']; s,o,pw=cm['UserTrimSlope'],cm['UserTrimOffset'],cm['UserTrimPower']
    cl0,cl1=cm['ToneMapClamp0'],cm['ToneMapClamp1']
    lut=np.zeros(4096,dtype=F)
    for i in range(4096):
        t=i/4095.0
        t=min(max(t,0.0),1.0)
        # DEE: X=t^SoR (0 at t=0); Y=(c1+c2*X)/(1+c3*X); p=max(Y,0)^(1/3)
        X = 0.0 if t <= 0.0 else math.exp(math.log(t)*SoR)
        Y = (c1+c2*X)/(1.0+c3*X)
        pp = math.exp(math.log(Y)*Roll) if Y>0 else 0.0
        q=((pp-preO)/preS)*s+o
        q=max(q,0.0)
        pp2=math.exp(math.log(q)*pw) if q>0 else 0.0
        pp2=pp2*preS+preO
        pp2=min(pp2,cl1); pp2=max(pp2,cl0)
        lut[i]=F(pp2)
    return lut

def tone_interp(lut,x):
    t=np.clip(x.astype(F),F(0),F(1)).astype(F)
    f=(t*F(len(lut)-1)).astype(F)
    idx=np.floor(f).astype(np.int64); idx=np.clip(idx,0,len(lut)-2)
    frac=(f-idx.astype(F)).astype(F)
    return (lut[idx] + (frac*(lut[idx+1]-lut[idx])).astype(F)).astype(F)

def stages(img_u16,cm):
    lut65,ranges=get_lut()
    I,P,T,Lp,Mp,Sp=dee_ipt_from_rgb(img_u16)
    # d089d0 radial float32, using shifted P/T
    cw=F(cm['ChromaWeight'])
    Pc=(P-F(0.5)).astype(F); Tc=(T-F(0.5)).astype(F)
    nrm=(Pc*Pc).astype(F); nrm=(nrm+Tc*Tc).astype(F)
    nrm=np.sqrt(nrm).astype(F)
    I1=(I + (cw*nrm).astype(F)).astype(F)
    # d09d00 1D tone
    tone_lut=cm["tone_lut"]
    It=tone_interp(tone_lut,I1)
    # d10e90: for I1<=0 use the right-hand limit; gain 2 when mapped is positive, else 0.
    HG=F(cm['HuntGain']); HO=F(cm['HuntOffset']); SG=F(cm['SaturationGain'])
    pos=(I1>F(0.0))
    ratio=np.zeros_like(I1)
    np.divide(It,I1,out=ratio,where=pos)
    num=((HG*I1).astype(F)+HO).astype(F)
    num=(num*ratio).astype(F)
    den=((HG*It).astype(F)+HO).astype(F)
    Hf=np.zeros_like(I1)
    np.divide(num,den,out=Hf,where=pos)
    Hf=np.where(pos,Hf,np.where(It>F(0.0),F(2.0),F(0.0))).astype(F)
    gain=(np.clip(Hf,F(0.5),F(2.0)).astype(F)*SG).astype(F)
    Pp=(Pc*gain).astype(F); Tp=(Tc*gain).astype(F)
    ymin,ymax,yrng,c1min,c1max,c1rng,c2min,c2max,c2rng=[F(v) for v in ranges]
    maxabs=np.maximum(np.abs(Pp),np.abs(Tp)).astype(F)
    cmax=F(abs(c1max))
    safe=np.where(maxabs>cmax,maxabs,F(1.0)).astype(F)
    scale=np.where(maxabs>cmax,(cmax/safe).astype(F),F(1.0)).astype(F)
    Pp=(Pp*scale).astype(F); Tp=(Tp*scale).astype(F)
    ux=(((It-ymin)/yrng).astype(F)*F(64.0)).astype(F); ux=np.clip(ux,F(0),F(64)).astype(F)
    uy=(((Pp-c1min)/c1rng).astype(F)*F(64.0)).astype(F); uy=np.clip(uy,F(0),F(64)).astype(F)
    uz=(((Tp-c2min)/c2rng).astype(F)*F(64.0)).astype(F); uz=np.clip(uz,F(0),F(64)).astype(F)
    lut=lut65
    def interp(ch,x,y,z):
        def fl(v):
            i=np.floor(v).astype(np.int64); i=np.clip(i,0,64); i1=np.minimum(i+1,64); fr=(v-i.astype(F)).astype(F)
            return i,i1,fr
        x0,x1,fx=fl(x); y0,y1,fy=fl(y); z0,z1,fz=fl(z)
        def lz(yy,xx):
            a=lut[ch,z0,yy,xx]; b=lut[ch,z1,yy,xx]
            return (a + (fz*(b-a)).astype(F)).astype(F)
        v11=lz(y1,x1); v10=lz(y0,x1); v1=(v10 + (fy*(v11-v10)).astype(F)).astype(F)
        v01=lz(y1,x0); v00=lz(y0,x0); v0=(v00 + (fy*(v01-v00)).astype(F)).astype(F)
        return (v0 + (fx*(v1-v0)).astype(F)).astype(F)
    rgb=np.stack([interp(c,ux,uy,uz) for c in range(3)],axis=-1).astype(F)
    # dc5190: clamp [0,1], *65535 f32, round nearest even
    rgbf=np.clip(rgb,F(0),F(1)).astype(F)
    rgb_u16=np.rint((rgbf*F(65535.0)).astype(F)).astype(np.uint32)
    return dict(I=I,P=P,T=T,I1=I1,It=It,Pc=Pc,Tc=Tc,Pp=Pp,Tp=Tp,ux=ux,uy=uy,uz=uz,rgb=rgb,rgb_u16=rgb_u16)

def yuv_from_rgb_u16(rgb_u16):
    # Exact DEE d34c20 RGB u16 -> full-res Q6 YUV (float32 arithmetic), then d9e380 filters.
    v0=(rgb_u16[...,0].astype(F)/F(65535.0)).astype(F)
    v1=(rgb_u16[...,1].astype(F)/F(65535.0)).astype(F)
    v2=(rgb_u16[...,2].astype(F)/F(65535.0)).astype(F)
    # ca0910 mode1: (0.7152*G + 0.2126*R) + 0.0722*B
    a=(F(0.7152)*v1).astype(F); b=(F(0.2126)*v0).astype(F); c=(F(0.0722)*v2).astype(F)
    y=((a+b).astype(F)+c).astype(F)
    def norm_out(val):
        o=(((F(219.0*256.0)*val).astype(F)+F(16.0*256.0)).astype(F)/F(65535.0)).astype(F)
        return o
    outY=(((F(219.0*256.0)*y).astype(F)+F(16.0*256.0)).astype(F)/F(65535.0)).astype(F)
    ud=((v2-y).astype(F)/F(1.8556)).astype(F)
    outU=(((F(224.0*256.0)*ud).astype(F)+F(128.0*256.0)).astype(F)/F(65535.0)).astype(F)
    vd=((v0-y).astype(F)/F(1.5748)).astype(F)
    outV=(((F(224.0*256.0)*vd).astype(F)+F(128.0*256.0)).astype(F)/F(65535.0)).astype(F)
    def q6_from_norm(o):
        # *65535 + 0.5 f32, cvttss2si trunc; clamp branches
        t=(((o*F(65535.0)).astype(F)+F(0.5)).astype(F))
        t=np.where(t>=F(65535.0),F(65535.0),t).astype(F)
        t=np.where(t<=F(0.0),F(0.0),t).astype(F)
        return np.trunc(t).astype(np.int64)
    Yq6=q6_from_norm(outY); Uq6=q6_from_norm(outU); Vq6=q6_from_norm(outV)
    # d9c3f0 horizontal 9-tap float32 (pairs summed, integer weights, scale 1/4096)
    def hfilt(pl):
        H,W=pl.shape
        x=pl.astype(F)
        k=np.arange(W//2,dtype=np.int64); c=2*k
        # DEE d9c3f0 unrolled first 4 outputs (k=0..3) unconditionally reads
        # input[0..13]. For W<14, right-side taps beyond width read zero
        # padding instead of clamping to the last pixel. Tail outputs (k>=4)
        # and left-side out-of-range taps clamp as usual.
        def at(idx):
            idx=np.asarray(idx)
            vals=x[:,np.clip(idx,0,W-1)].astype(F)
            if W < 14:
                zmask=(idx>=W) & (k<4)
                vals=np.where(zmask[None,:],F(0.0),vals).astype(F)
            return vals
        pw=lambda idx: (at(2*k-idx)+at(2*k+idx)).astype(F)
        acc=(pw(7)*F(11.0)).astype(F)
        acc=(acc+(pw(5)*F(47.0)).astype(F)).astype(F)
        acc=(acc+(pw(3)*F(-262.0)).astype(F)).astype(F)
        acc=(acc+(pw(1)*F(1228.0)).astype(F)).astype(F)
        acc=(acc+(at(2*k)*F(2048.0)).astype(F)).astype(F)
        return (acc*F(0.000244140625)).astype(F)
    # d9e380 vertical 12-tap float32, weights [2,6,-16,-30,69,225,225,69,-30,-16,6,2]/512
    wts=[F(2.0/512.0),F(6.0/512.0),F(-16.0/512.0),F(-30.0/512.0),F(69.0/512.0),F(225.0/512.0),
         F(225.0/512.0),F(69.0/512.0),F(-30.0/512.0),F(-16.0/512.0),F(6.0/512.0),F(2.0/512.0)]
    def vfilt(h):
        Hh,K=h.shape; m=np.arange(Hh//2,dtype=np.int64)
        rows=np.clip(2*m[:,None]-5+np.arange(12)[None,:],0,Hh-1)
        t=(h[rows[:,0],:]*wts[0]).astype(F)
        for j in range(1,12):
            t=(t+(h[rows[:,j],:]*wts[j]).astype(F)).astype(F)
        t=(t+F(0.5)).astype(F)
        t=np.where(t>=F(65535.0),F(65535.0),t).astype(F)
        t=np.where(t<=F(0.0),F(0.0),t).astype(F)
        return np.trunc(t).astype(np.int64)
    Uo=vfilt(hfilt(Uq6)); Vo=vfilt(hfilt(Vq6))
    # Preserve all six fractional bits discarded by the old 10-bit output.
    return np.concatenate([Yq6.ravel(), Uo.ravel(), Vo.ravel()], dtype=np.uint16, casting='unsafe')

def process_rgb(img_u16, cm):
    # Only the pointwise stages are tiled. Chroma filters see the full frame.
    rgb = np.empty_like(img_u16)
    rows = max(1, 65536 // img_u16.shape[1])
    for start in range(0, len(rgb), rows):
        block = slice(start, start + rows)
        rgb[block] = stages(img_u16[block], cm)['rgb_u16']
    return yuv_from_rgb_u16(rgb)

# ---- 3. YUV front-end / pipeline ----
# ---- exact constants from DEE ca3cf0 (YUV444p16 -> RGB444p16) ----
c65535 = F(65535.0)
c05 = F(0.5)
c16k = F(4096.0)
c128k = F(32768.0)
c219k = F(56064.0)
c224k = F(57344.0)
KR = F(0.26269999146461487)   # from 0x3e86809d
KB = F(0.059300001710653305)  # from 0x3d72e48f
KG = F(0.6780000329017639)    # from 0x3f2d9169
RCR = F(1.474600076675415)    # 2*(1-Kr) float constant at 0x3fbcbfb2
BCB = F(1.8813999891281128)   # 2*(1-Kb) float constant at 0x3ff0d1b7

def _round_u16(v):
    """DEE conversion: clamp [0,65535], f32 +0.5, cvttss2si trunc."""
    t = F(v + c05)
    return np.where(t >= c65535, F(65535.0),
           np.where(t > F(0.0), np.trunc(t), F(0.0))).astype(np.uint16)

def upsample_chroma_420_to_444(src12):
    """Exact 0xd936e0: uint12 420 plane -> uint16 left-justified 444 plane.

    Vertical 6-tap (2 output rows per source row) then horizontal half-band
    8-tap. Source pixels are first left-justified to 16-bit (x16).
    """
    src = (np.minimum(np.asarray(src12, dtype=np.uint16), np.uint16(4095)).astype(F) * F(16.0)).astype(F)
    Hc, Wc = src.shape
    c = np.array([8, -48, 260, 888, -100, 16], dtype=np.float32) / F(1024.0)
    # Vertical pass (tap order exactly rcx=0..6):
    A = np.zeros((Hc, Wc), dtype=F)
    B = np.zeros((Hc, Wc), dtype=F)
    ks = np.arange(Hc, dtype=np.int64)
    for rcx in range(7):
        rows = np.clip(ks - 3 + rcx, 0, Hc - 1)
        s = src[rows]
        if rcx == 0:
            A = (A + (s * c[0]).astype(F)).astype(F)
        elif rcx <= 5:
            A = (A + (s * c[rcx]).astype(F)).astype(F)
            B = (B + (s * c[6 - rcx]).astype(F)).astype(F)
        else:
            B = (B + (s * c[0]).astype(F)).astype(F)
    # Horizontal pass on both phase buffers. buf shape (2,Hc,Wc)
    bufs = np.stack([A, B], axis=0)
    h94 = F(94.0 / 4096.0)
    h22 = F(22.0 / 4096.0)
    hn524 = F(-524.0 / 4096.0)
    h2456 = F(2456.0 / 4096.0)
    outview = np.empty((2, Hc, 2 * Wc), dtype=np.uint16)
    padded = np.pad(bufs, ((0, 0), (0, 0), (3, 4)), mode='edge')
    def col(offset):
        return padded[:, :, 3 + offset:3 + offset + Wc]
    outview[:, :, ::2] = _round_u16(bufs)
    acc = (col(3) + col(-2)) * h94
    acc += (col(4) + col(-3)) * h22
    acc += (col(2) + col(-1)) * hn524
    acc += (bufs + col(1)) * h2456
    outview[:, :, 1::2] = _round_u16(acc)
    # Interleave vertical phases: row 2k = A[k], row 2k+1 = B[k]
    return outview.transpose(1, 0, 2).reshape(2 * Hc, 2 * Wc)

def yuv444p16_to_rgb444p16(Y16, U16, V16):
    """Exact d34c20 first pass (ca3cf0 matrix index2, BT.2020 YCbCr->RGB)."""
    # d34c20 normalizes source uint16 to float32 by division by 65535
    Yn0 = (Y16.astype(F) / c65535).astype(F)
    Un0 = (U16.astype(F) / c65535).astype(F)
    Vn0 = (V16.astype(F) / c65535).astype(F)
    # ca3cf0: scale back, subtract black/lift, divide by ranges
    Yn = (((Yn0 * c65535).astype(F) - c16k).astype(F) / c219k).astype(F)
    Cb = (((Un0 * c65535).astype(F) - c128k).astype(F) / c224k).astype(F)
    Cr = (((Vn0 * c65535).astype(F) - c128k).astype(F) / c224k).astype(F)
    # Matrix output order in ca3cf0 is R (rdi), G (rsi), B (r12)
    R = (Yn + (Cr * RCR).astype(F)).astype(F)
    B = (Yn + (Cb * BCB).astype(F)).astype(F)
    # G = (Yn - R*KR - B*KB) / KG with exact sequential float32 ops
    G = ((((Yn - (R * KR).astype(F)).astype(F) - (B * KB).astype(F)).astype(F)) / KG).astype(F)
    return (_round_u16(R * c65535), _round_u16(G * c65535), _round_u16(B * c65535))

def process_yuv420p12(y12, u12, v12, cm):
    """Input uint12 planar 4:2:0; output flat uint16 yuv420p16le (Y,U,V)."""
    y12 = np.minimum(np.asarray(y12, dtype=np.uint16), np.uint16(4095))
    u12 = np.minimum(np.asarray(u12, dtype=np.uint16), np.uint16(4095))
    v12 = np.minimum(np.asarray(v12, dtype=np.uint16), np.uint16(4095))
    Y16 = (y12 * np.uint16(16))
    U16 = upsample_chroma_420_to_444(u12)
    V16 = upsample_chroma_420_to_444(v12)
    R, G, B = yuv444p16_to_rgb444p16(Y16, U16, V16)
    rgb_in = np.stack([R, G, B], axis=-1)
    return process_rgb(rgb_in, cm)

# ---- 4. L1/L2 metadata -> cm params ----
M1=2610/16384; M2=2523/32; C1=3424/4096; C2=2413/128; C3=2392/128

def pq_encode_code(nits):
    x = min(max(nits,0.0),10000.0)/10000.0
    if x <= 0: return 0.0
    # DEE uses exp/log; same math
    y = math.exp(math.log(x)*M1)
    v = (C1 + C2*y)/(1.0 + C3*y)
    return math.exp(math.log(v)*M2)

def solve_cubic_rat(S, T, SoR):
    def monotone_fallback():
        if not (S[2] > S[0] and T[2] > T[0]):
            return float(T[0] ** 3), 0.0, 0.0
        x0, x2 = S[0] ** SoR, S[2] ** SoR
        c2 = (T[2] ** 3 - T[0] ** 3) / (x2 - x0)
        return float(T[0] ** 3 - c2 * x0), float(c2), 0.0
    if not (S[0] < S[1] < S[2] and T[0] < T[1] < T[2]):
        return monotone_fallback()
    X = [s**SoR for s in S]
    Y = [t**3 for t in T]
    A = np.array([[1.0, X[i], -X[i]*Y[i]] for i in range(3)],dtype=np.float64)
    b = np.array(Y,dtype=np.float64)
    try:
        if not np.isfinite(np.linalg.cond(A)) or np.linalg.cond(A) > 1e9:
            return monotone_fallback()
        c1,c2,c3 = np.linalg.solve(A,b)
    except np.linalg.LinAlgError:
        return monotone_fallback()
    c1,c2,c3 = float(c1),float(c2),float(c3)
    if not all(math.isfinite(v) for v in (c1,c2,c3)):
        return monotone_fallback()
    if 1.0 + min(c3,0.0) <= 0.0 or c2 - c3*c1 < 0.0:
        return monotone_fallback()
    if max(abs((c1+c2*X[i])/(1.0+c3*X[i]) - Y[i]) for i in range(3)) > 1e-9:
        return monotone_fallback()
    return c1,c2,c3

def _validate_diag(diag_m, diag_t):
    for name, val in (('diag_m', diag_m), ('diag_t', diag_t)):
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise TypeError('%s must be a finite real number' % name)
        if not math.isfinite(val) or val <= 1.0:
            raise ValueError('%s must be a finite number of inches greater than 1: %r' % (name, val))

_L1_KEYS = ('min_pq', 'avg_pq', 'max_pq')
_L2_TRIM_KEYS = ('trim_slope', 'trim_offset', 'trim_power',
                 'trim_chroma_weight', 'trim_saturation_gain')
_MS_WEIGHT_DEFAULT = 2048
# ms_weight is signed: negative values are allowed, along with the neutral default 2048 and 12-bit codes.
_MS_WEIGHT_MIN, _MS_WEIGHT_MAX = -4095, 4095
_L2_KEYS = _L2_TRIM_KEYS + ('ms_weight',)

def compute_cm(l1_raw, md_min, md_peak, tgt_min, tgt_peak, l2=None, diag_m=42.0, diag_t=42.0):
    """l1_raw: tuple of 12-bit code ints (min,avg,max) or fractions [0..1] if floats?"""
    _validate_diag(diag_m, diag_t)
    S = [v/4095.0 for v in l1_raw]
    SPQ0 = pq_encode_code(md_min); SPQ1 = pq_encode_code(md_peak)
    TPQ0 = pq_encode_code(tgt_min); TPQ1 = pq_encode_code(tgt_peak)
    r = math.sqrt((TPQ0+TPQ1)/(SPQ0+SPQ1))
    viewFactor = math.sqrt(math.log2(diag_t)/math.log2(diag_m))
    if r < 1.0:
        S2Tratio = r
        Slope = math.sqrt(1.0/r)*viewFactor
        delta = 2.0*((S[1]-SPQ0)/(SPQ1-SPQ0))*(1.0-r)*S[1]*viewFactor
    else:
        S2Tratio = 1.0
        Slope = viewFactor
        delta = 0.0
    Rolloff = 1.0/3.0
    SoR = Slope/Rolloff
    TMin = min(max(TPQ0, S[0]-delta), TPQ1)
    TMax = max(TPQ0, min(TPQ1, S[2]-delta))
    TMid = min(max(S[1]-delta,TMin),TMax)
    c1,c2,c3 = solve_cubic_rat(S, (TMin,TMid,TMax), SoR)
    # L2 defaults
    if l2 is None:
        l2 = dict(trim_slope=2048,trim_offset=2048,trim_power=2048,trim_chroma_weight=2048,trim_saturation_gain=2048,ms_weight=_MS_WEIGHT_DEFAULT)
    else:
        l2 = dict(l2)
        l2.setdefault('ms_weight', _MS_WEIGHT_DEFAULT)
    cm = dict(
        SMin=S[0], SMid=S[1], SMax=S[2],
        TMin=TMin, TMid=TMid, TMax=TMax,
        Slope=Slope, Rolloff=Rolloff, SoR=SoR,
        c1=c1,c2=c2,c3=c3,
        SPQ0=SPQ0,SPQ1=SPQ1,TPQ0=TPQ0,TPQ1=TPQ1,S2Tratio=S2Tratio,
        UserTrimSlope=l2['trim_slope']/4096.0+0.5,
        UserTrimOffset=l2['trim_offset']/4096.0-0.5,
        UserTrimPower=l2['trim_power']/4096.0+0.5,
        ChromaWeight=l2['trim_chroma_weight']/4096.0-0.5,
        SaturationGain=l2['trim_saturation_gain']/4096.0+0.5,
        MSWeight=l2['ms_weight']/2048.0,
        PreScale=1.0, PreOff=0.0, ToneMapClamp0=0.0, ToneMapClamp1=1.0,
        HuntGain=0.5, HuntOffset=1.0,
    )
    cm["tone_lut"] = build_tone_lut(cm)
    return cm


def _meta_int(row, key, path, idx, lo, hi, label):
    if key not in row:
        raise ValueError('%s %s record %d is missing field %s'
                         % (path, label, idx, key))
    val = row[key]
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError('%s %s record %d field %s must be an integer, got %r'
                         % (path, label, idx, key, val))
    if not (lo <= val <= hi):
        raise ValueError('%s %s record %d field %s=%r is outside the range [%d, %d]'
                         % (path, label, idx, key, val, lo, hi))
    return val


def _load_metadata(path, keys, target=None):
    label = 'L1' if target is None else 'L2'
    with open(path, 'r', encoding='utf-8') as fp:
        rows = json.load(fp)
    if not isinstance(rows, list):
        raise ValueError('%s %s top level must be a JSON array, got %s'
                         % (path, label, type(rows).__name__))
    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError('%s %s record %d must be a JSON object, got %s'
                             % (path, label, idx, type(row).__name__))
    if target is None:
        if not rows:
            raise ValueError('%s L1 is an empty array, no usable metadata records' % path)
        # L1: frame numbers strictly increase; values satisfy 0 <= min <= avg <= max <= 4095.
        by_frame = {}
        prev = -1
        for idx, row in enumerate(rows):
            frame = _meta_int(row, 'frame', path, idx, 0,
                              np.iinfo(np.int64).max, label)
            if frame <= prev:
                raise ValueError('%s %s record %d frame=%r is not strictly increasing or is duplicated'
                                 % (path, label, idx, frame))
            prev = frame
            vals = tuple(_meta_int(row, k, path, idx, 0, 4095, label)
                         for k in _L1_KEYS)
            if not (vals[0] <= vals[1] <= vals[2]):
                raise ValueError('%s %s record %d must satisfy min_pq <= avg_pq <= '
                                 'max_pq, got %r' % (path, label, idx, vals))
            by_frame[frame] = vals
        frames = np.asarray(sorted(by_frame), dtype=np.int64)
        values = np.asarray([by_frame[int(n)] for n in frames],
                            dtype=np.int32).reshape(-1, len(_L1_KEYS))
        return frames, values
    # L2: validate every record first (before target filtering), then filter by
    # target. The same frame with different targets is valid; a duplicate frame
    # and target pair is an error. ms_weight may be omitted (default 2048) and is signed.
    if not rows:
        raise ValueError('%s L2 is an empty array, no usable metadata records' % path)
    by_key = {}
    for idx, row in enumerate(rows):
        frame = _meta_int(row, 'frame', path, idx, 0,
                          np.iinfo(np.int64).max, label)
        tgt = _meta_int(row, 'target_max_pq', path, idx, 0, 4095, label)
        vals = []
        for k in keys:
            if k == 'ms_weight':
                if k in row:
                    vals.append(_meta_int(row, k, path, idx,
                                          _MS_WEIGHT_MIN, _MS_WEIGHT_MAX, label))
                else:
                    vals.append(_MS_WEIGHT_DEFAULT)
            else:
                vals.append(_meta_int(row, k, path, idx, 0, 4095, label))
        key = (tgt, frame)
        if key in by_key:
            raise ValueError('%s %s record %d duplicates an earlier record: frame=%r, '
                             'target_max_pq=%r' % (path, label, idx, frame, tgt))
        by_key[key] = tuple(vals)
    selected = sorted((frame, vals) for (tgt, frame), vals in by_key.items()
                      if tgt == target)
    if not selected:
        raise ValueError(f'L2 has no target_max_pq={target}; omit l2_path for neutral trims')
    frames = np.asarray([f for f, _ in selected], dtype=np.int64)
    values = np.asarray([v for _, v in selected],
                        dtype=np.int32).reshape(-1, len(keys))
    return frames, values


def _row_at_frame(frames, values, n):
    i = int(np.searchsorted(frames, n, side='right')) - 1
    return values[i] if i >= 0 else None


def hdr_to_sdr(
    clip: vs.VideoNode,
    l1_path,
    l2_path=None,
    *,
    md_min=0.0001,
    md_peak=1000.0,
    tgt_min=0.005,
    tgt_peak=100.0,
    diag_m=42.0,
    diag_t=42.0,
    _renderer=None,
) -> vs.VideoNode:
    """Convert an already FEL-baked YUV420P12 HDR clip to YUV420P16 SDR.

    Example:
        sdr = hdr_to_sdr(hdr, "L1.json", "L2.json")
        sdr = hdr_to_sdr(clip=hdr, l1_path="L1.json", l2_path="L2.json")

    clip must be BT.2020/PQ limited with frame numbers aligned to the L1/L2
    JSON; this function does not read BL/EL, run MapDolbyVision, or call
    set_output. JSON is a list of objects with a frame field: L1 has
    min_pq/avg_pq/max_pq, L2 has five trim parameters and an optional
    ms_weight (default 2048; CM 2.9 multi-scale detail enhancement is not
    implemented). Fields must be non-boolean integers, frame numbers
    non-negative with strictly increasing L1 frames, and PQ codes in
    [0, 4095]. Duplicate L2 frame and target pairs raise an error; multiple
    targets per frame are valid; missing frames reuse the previous record.
    Before the first L1 record the original script defaults apply, but at
    least one L1 record must fall within the clip range. L1 is required; L2
    of None uses neutral trims (as in the original script), and an explicit
    L2 path that does not exist raises an error.
    Relative JSON paths resolve against the current working directory; the
    fixed LUTs are read from the native library next to this module.
    md/tgt luminance is in nits; diag_m/diag_t are in inches.
    """
    if not isinstance(clip, vs.VideoNode):
        raise TypeError('clip must be a VapourSynth VideoNode')
    if clip.format is None or clip.format.id != vs.YUV420P12:
        raise ValueError('clip must have a fixed YUV420P12 format (BT.2020/PQ limited)')
    if clip.width <= 0 or clip.height <= 0 or clip.width % 2 or clip.height % 2:
        raise ValueError('clip must have fixed even width and height')
    l1_path = Path(l1_path)
    if not l1_path.is_file():
        raise FileNotFoundError('missing L1 metadata file: %s' % l1_path)
    l1_fr, l1_va = _load_metadata(l1_path, _L1_KEYS)
    if clip.num_frames > 0 and l1_fr[0] >= clip.num_frames:
        raise ValueError('%s has no usable L1 record: first frame=%d is beyond the clip length %d'
                         % (l1_path, int(l1_fr[0]), clip.num_frames))
    if not (0 <= md_min < md_peak <= 10000 and 0 <= tgt_min < tgt_peak <= 10000):
        raise ValueError('mastering and target luminance must satisfy 0 <= min < peak <= 10000 nit')
    _validate_diag(diag_m, diag_t)
    if l2_path is not None:
        l2_path = Path(l2_path)
        if not l2_path.is_file():
            raise FileNotFoundError('missing L2 metadata file: %s' % l2_path)
        target = round(pq_encode_code(tgt_peak) * 4095)
        l2_fr, l2_va = _load_metadata(l2_path, _L2_KEYS, target)
    else:
        l2_fr = np.empty(0, dtype=np.int64)
        l2_va = np.empty((0, len(_L2_KEYS)), dtype=np.int32)
    # Check the LUT at graph construction so missing data is not reported only at frame fetch.
    get_lut()
    # Bound retained 4096-entry tone tables even for frame-by-frame metadata.
    # tone_lut depends only on trim_slope/offset/power and L1; chroma weight,
    # saturation gain, and the unused ms_weight are excluded from the cache key
    # and applied per frame.
    @lru_cache(maxsize=128)
    def cached_tone_cm(l1, tone_trims):
        if tone_trims is None:
            l2 = None
        else:
            l2 = dict(zip(_L2_TRIM_KEYS, tone_trims))
            for k in _L2_TRIM_KEYS[3:]:
                l2[k] = 2048
        return compute_cm(l1, md_min, md_peak, tgt_min, tgt_peak, l2, diag_m, diag_t)

    def get_cm_for_frame(n):
        l1row = _row_at_frame(l1_fr, l1_va, n)
        l1 = tuple(int(x) for x in l1row) if l1row is not None else (0, 819, 2081)
        l2row = _row_at_frame(l2_fr, l2_va, n)
        if l2row is None:
            return cached_tone_cm(l1, None)
        trims = tuple(map(int, l2row))
        cm = dict(cached_tone_cm(l1, trims[:3]))
        cm['ChromaWeight'] = trims[3] / 4096.0 - 0.5
        cm['SaturationGain'] = trims[4] / 4096.0 + 0.5
        cm['MSWeight'] = trims[5] / 2048.0
        return cm

    core = vs.core
    tmpl = core.std.BlankClip(clip=clip, format=vs.YUV420P16)

    def cm_frame(n, f):
        out = f[0].copy()
        src = f[1]
        # Keep per-frame timing/SAR and other source props, but drop stale HDR and Dolby Vision props.
        out.props.clear()
        for k, v in src.props.items():
            if not k.startswith(('_MasteringDisplay', '_ContentLightLevel', 'DolbyVision')):
                out.props[k] = v
        if _renderer is not None:
            _renderer(src, out, get_cm_for_frame(n))
            return out
        y, u, v = (np.asarray(src[i]) for i in range(3))
        flat = process_yuv420p12(y, u, v, get_cm_for_frame(n))
        h, w = y.shape
        h2, w2 = h // 2, w // 2
        ny, nc = h * w, h2 * w2
        np.asarray(out[0])[:] = flat[:ny].reshape(h, w)
        np.asarray(out[1])[:] = flat[ny:ny + nc].reshape(h2, w2)
        np.asarray(out[2])[:] = flat[ny + nc:].reshape(h2, w2)
        return out

    sdr = core.std.ModifyFrame(tmpl, [tmpl, clip], cm_frame)
    return core.std.SetFrameProps(
        sdr,
        _Matrix=vs.MATRIX_BT709,
        _Transfer=vs.TRANSFER_BT709,
        _Primaries=vs.PRIMARIES_BT709,
        _Range=vs.RANGE_LIMITED,
        _ChromaLocation=vs.CHROMA_LEFT,
    )
