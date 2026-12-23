#!/usr/bin/env python3
"""P1-B3b API-level timing: cm_offline (AVX2/scalar) vs DEE (AVX2/scalar).

Calls the production shared library through the C ABI on 1920x1080 YUV420P12
frames (10 timed frames after 2 warm-ups).  This includes the ABI validation
and the per-call frame buffers, so it is slightly slower than the in-process
core benchmark (results_bench.json).  Output: JSON on stdout.
"""
from __future__ import annotations

import ctypes as ct
import json
import statistics
import time
from pathlib import Path
import numpy as np

ROOT = Path("/mnt/data/DV")
LIB = ROOT / "work/v1_2/p1_b3b/build/runtime/libdvtrim.so"
RPU = ROOT / "work/v1_2/p0_2_mapping/rpu/neutral.rpu"
W, H = 1920, 1080
ITERS, WARMUP = 10, 2


class Frame(ct.Structure):
    _fields_ = [("y", ct.POINTER(ct.c_uint16)), ("u", ct.POINTER(ct.c_uint16)),
                ("v", ct.POINTER(ct.c_uint16)), ("y_stride", ct.c_size_t),
                ("u_stride", ct.c_size_t), ("v_stride", ct.c_size_t)]


class CreateOpts(ct.Structure):
    _fields_ = [("struct_size", ct.c_uint32), ("engine", ct.c_uint32),
                ("warning_mode", ct.c_uint32), ("reserved", ct.c_uint32 * 5)]


class RenderOpts(ct.Structure):
    _fields_ = [("kernel", ct.c_uint32), ("reserved", ct.c_uint32 * 3)]


def main() -> int:
    lib = ct.CDLL(str(LIB))
    lib.dvt_version.restype = ct.c_char_p
    lib.dvt_create_ex.argtypes = [ct.c_char_p, ct.c_uint64, ct.POINTER(CreateOpts),
                                  ct.c_void_p, ct.c_void_p, ct.POINTER(ct.c_void_p),
                                  ct.c_char_p, ct.c_size_t]
    lib.dvt_create_ex.restype = ct.c_int
    lib.dvt_render.argtypes = [ct.c_void_p, ct.c_uint64, ct.c_uint32, ct.c_uint32,
                               ct.POINTER(Frame), ct.POINTER(Frame), ct.c_void_p,
                               ct.c_char_p, ct.c_size_t]
    lib.dvt_render.restype = ct.c_int
    lib.dvt_destroy.argtypes = [ct.c_void_p]
    lib.dvt_destroy.restype = None

    rng = np.random.default_rng(12345)
    cw, ch = W // 2, H // 2
    y = rng.integers(0, 4096, size=(H, W), dtype=np.uint16)
    u = rng.integers(0, 4096, size=(ch, cw), dtype=np.uint16)
    v = rng.integers(0, 4096, size=(ch, cw), dtype=np.uint16)
    yp = np.zeros((H, W + 8), dtype=np.uint16)
    up = np.zeros((ch, cw + 8), dtype=np.uint16)
    vp = np.zeros((ch, cw + 8), dtype=np.uint16)
    yp[:, :W] = y
    up[:, :cw] = u
    vp[:, :cw] = v
    fin = Frame(yp.ctypes.data_as(ct.POINTER(ct.c_uint16)),
                up.ctypes.data_as(ct.POINTER(ct.c_uint16)),
                vp.ctypes.data_as(ct.POINTER(ct.c_uint16)),
                yp.strides[0], up.strides[0], vp.strides[0])
    # Output planes are separate from the input planes (the render overwrites
    # the output with 10-bit codes << 6, which are not valid 12-bit input).
    yo = np.zeros((H, W + 8), dtype=np.uint16)
    uo = np.zeros((ch, cw + 8), dtype=np.uint16)
    vo = np.zeros((ch, cw + 8), dtype=np.uint16)
    fout = Frame(yo.ctypes.data_as(ct.POINTER(ct.c_uint16)),
                 uo.ctypes.data_as(ct.POINTER(ct.c_uint16)),
                 vo.ctypes.data_as(ct.POINTER(ct.c_uint16)),
                 yo.strides[0], uo.strides[0], vo.strides[0])

    out = {}
    for engine_name, engine in (("cm_offline", 0), ("dee", 1)):
        copts = CreateOpts()
        copts.struct_size = ct.sizeof(CreateOpts)
        copts.engine = engine
        copts.warning_mode = 0
        clip = ct.c_void_p()
        err = ct.create_string_buffer(1024)
        rc = lib.dvt_create_ex(str(RPU).encode(), 1, ct.byref(copts), None, None,
                               ct.byref(clip), err, 1024)
        if rc != 0:
            out[engine_name] = {"error": f"create rc={rc}: {err.value.decode()}"}
            continue
        entry = {}
        for kernel_name, kernel in (("default", None), ("scalar", 0)):
            ropts = None
            if kernel is not None:
                ropts = RenderOpts()
                ropts.kernel = kernel
            ro = None if ropts is None else ct.byref(ropts)

            def render() -> int:
                return lib.dvt_render(clip, 0, W, H, ct.byref(fin), ct.byref(fout), ro,
                                      err, 1024)

            rc = render()
            if rc != 0:
                entry[kernel_name] = {"error": f"render rc={rc}: {err.value.decode()}"}
                continue
            for _ in range(WARMUP):
                render()
            times = []
            for _ in range(ITERS):
                t0 = time.perf_counter()
                render()
                t1 = time.perf_counter()
                times.append((t1 - t0) * 1000.0)
            entry[kernel_name] = {
                "mean_ms": round(statistics.mean(times), 4),
                "median_ms": round(statistics.median(times), 4),
                "min_ms": round(min(times), 4),
                "low6_zero": bool(
                    np.all(yo[:, :W] & 0x3F == 0) and np.all(uo[:, :cw] & 0x3F == 0)
                    and np.all(vo[:, :cw] & 0x3F == 0)),
            }
        if "default" in entry and "scalar" in entry and "mean_ms" in entry["default"] \
                and "mean_ms" in entry["scalar"]:
            entry["speedup_median"] = round(
                entry["scalar"]["median_ms"] / entry["default"]["median_ms"], 3)
        out[engine_name] = entry
        lib.dvt_destroy(clip)

    print(json.dumps({
        "width": W, "height": H, "frames_timed": ITERS, "warmup": WARMUP,
        "rpu": str(RPU), "results": out,
    }, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
