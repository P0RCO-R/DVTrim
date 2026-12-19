"""Dolby Vision CM 2.9 SDR conversion with a C++20 pixel kernel."""
import ctypes as ct
from pathlib import Path

import numpy as np
import vapoursynth as vs
import dv_cm29 as cm

__all__ = ['DVTrim']

_ptr = ct.POINTER(ct.c_void_p)
_native_lib = cm._native_library()
_convert = _native_lib.convert


def _renderer():
    lut, ranges = cm.get_lut()
    ranges = np.asarray(ranges, dtype=np.float32)
    if ranges.shape != (9,) or not np.all(np.isfinite(ranges)):
        raise ValueError('invalid LUT range parameters: expected 9 finite values')
    static = (cm._EOTF, cm._gtab, cm._ftab, cm._slope, cm.LMS_M, lut, ranges)

    def render(src, dst, params):
        # Keep all array owners alive while CDLL releases the GIL.
        planes = [np.asarray(frame[i]) for frame in (src, dst) for i in range(3)]
        strides = (ct.c_int * 6)(*(p.strides[0] // 2 for p in planes))
        inputs = (ct.c_void_p * 3)(*(p.ctypes.data for p in planes[:3]))
        outputs = (ct.c_void_p * 3)(*(p.ctypes.data for p in planes[3:]))
        gains = np.array([params[k] for k in ('ChromaWeight', 'HuntGain',
                         'HuntOffset', 'SaturationGain')], dtype=np.float32)
        tables = (*static, params['tone_lut'], gains)
        pointers = (ct.c_void_p * 9)(*(a.ctypes.data for a in tables))
        rc = _convert(src.width, src.height, inputs, outputs, strides, pointers)
        if rc == -1:
            raise ValueError('DVTrim C++ frame conversion rejected arguments (native code -1)')
        if rc == -2:
            raise MemoryError('DVTrim C++ frame conversion failed: memory or thread allocation (native code -2)')
        if rc != 0:
            raise RuntimeError('DVTrim C++ frame conversion failed with unknown native code %d' % rc)
    return render


def DVTrim(clip: vs.VideoNode, l1_path, l2_path=None, *, md_min=0.0001,
           md_peak=1000., tgt_min=0.005, tgt_peak=100., diag_m=42., diag_t=42.) -> vs.VideoNode:
    """CM 2.9 YUV420P12 BT.2020/PQ limited to YUV420P16 BT.709 limited.

    Mastering and target luminance are in nits. No L6 is read. L2 is selected
    by the 12-bit PQ code of tgt_peak (2081 for 100 nits). Omit L2 for neutral
    trims; an explicit l2_path that does not exist raises FileNotFoundError.
    The two fixed gamut LUT inputs are embedded in the DVTrim native library
    next to this module and are required even for custom target peaks; the
    tone LUT is generated at runtime.
    """
    if l2_path is not None and not Path(l2_path).is_file():
        raise FileNotFoundError(l2_path)
    return cm.hdr_to_sdr(clip, l1_path, l2_path, md_min=md_min, md_peak=md_peak,
                         tgt_min=tgt_min, tgt_peak=tgt_peak, diag_m=diag_m,
                         diag_t=diag_t, _renderer=_renderer())
