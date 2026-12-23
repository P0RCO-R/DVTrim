#!/usr/bin/env python3
"""Bit-exact Python reference for ``dee_dv_renderer`` CM 2.9 L2-only ``sdr_100_10``.

Scope
-----
* Dolby Vision CM 2.9 (``cmv29_metadata``), L2 only, target ``sdr_100_10``
  (100 nits, BT.709, BT.1886, tminPQ 0.005, tmaxPQ 100).
* Input: raw YUV420P10LE (10-bit codes) + RPU.
* Output: raw YUV420P10LE, byte-identical to the official
  ``dee_dv_renderer --target sdr_100_10`` output.

The pipeline implemented here is the one measured from the renderer (see
``research/bitexact/report.md`` and ``REPORT.md`` in this directory):

    4:2:0 10-bit YUV
      -> integer 4:2:0->4:4:4 chroma upsampler (0xb63be0) and 10->12->16 bit
      -> float32 AVX2 colour kernel (0xb610c0), per pixel, in this order:
           YUV->RGB (RPU ycc_to_rgb/8192)
           PQ EOTF (16384-entry LUT, linear interp with FMA)
           RGB->LMS (X * RPU rgb_to_lms/16384, X = 0.92 diag + 0.04 off-diag)
           LMS*0.3, fp32->fp16 round-to-nearest-even, >>1, PQ OETF LUT (32768)
           LMS'->IPT (fixed 3x3)
           L2 tone map (T1/T2/T3 1024-entry LUTs + scalar formula)
           IPT->LMS' (fixed 3x3)
           PQ EOTF (16384-entry LUT)
           LMS->target RGB (fixed 3x3), clamp [0.005,100]
           BT.1886 encode (16384-entry LUT)
           *1023, BT.709 RGB->YUV narrow, clamp [0,1023], +0.5, truncate
      -> integer 4:4:4->4:2:0 chroma downsampler: horizontal 9-tap
         [11,47,-262,1228,2048,1228,-262,47,11]@(2k-7..2k+7), >>12, then
         vertical 12-tap [2,6,-16,-30,69,225,225,69,-30,-16,6,2]/512,
         (+256)>>9; Y is passed through unfiltered.

Everything in the colour kernel is IEEE-754 binary32 with explicit FMA.
``fma32`` below computes a correctly-rounded float32 FMA without relying on
float64 double rounding, so the result is independent of the host's FMA
behaviour.

Tables, the tone-table builder, and the L1/L2 -> CM parameter block
-------------------------------------------------------------------
The colour kernel's tables (PQ EOTF, PQ OETF, BT.1886, T1/T2/T3) and its
scalar constants are the runtime image of the renderer's *kernel object*
(dumped with gdb at 0xb610c0, ``kobj2.bin`` in research/bitexact).  The
per-pixel maths is fully implemented here.

**Everything L1/L2-derived is computed in Python** (no capture needed):

* **CM tone-parameter block** (CM setup 0xb51ac0, CM 2.9, L2-only
  ``sdr_100_10``): ``compute_cm_params()`` / ``CM29Params.from_rpu()``
  reproduces the 0xE8-byte block from the RPU's L1 codes, source PQ
  endpoints, and L2 trims:
  - DVTrim-style base curve: ``r = sqrt((TPQ0+TPQ1)/(SPQ0+SPQ1))``,
    ``Slope = sqrt(1/r)``, ``delta = 2*((S[1]-SPQ0)/(SPQ1-SPQ0))*(1-r)*S[1]``,
    ``SoR = Slope/(1/3)``, ``TMin/TMid/TMax = clamp(S[i]-delta, TPQ0, TPQ1)``,
    and the cubic-rational ``c1,c2,c3`` solving
    ``(c1+c2*t^SoR)/(1+c3*t^SoR) = T^3`` at the three control points.
  - L2 trims: ``slope = trim_slope/4096+0.5``,
    ``offset = trim_offset/4096-0.5``, ``power = trim_power/4096+0.5``,
    ``sat_gain = trim_saturation_gain/4096+0.5``;
    ``trimmed(t) = (base(t)*slope+offset)^power``.
  - T1 piecewise cubic: knots/values at 5 % / f1 / 97 % of the trimmed
    target range (``f1 = 0.55-0.8*r^3`` for ``r<=0.5`` else
    ``0.35-0.8*(r-1)^3`` with ``r = range/0.9``), knots are the inverse
    trimmed curve, slopes are secants (``D = range/1024`` for lin1/lin2,
    ``TMax'-c2`` for lin3), quad/cubic from C1 continuity using the
    float32-cast slopes.
  - T2 struct: gamma 1, TMin/TMax = PQ(0.005)/PQ(100), trim thresholds 0,
    sub 0, second curve = identity with the trimmed target knots.
  - tone constants: source/target radial IPT values from the fixed CM 2.9
    sdr_100_10 colour matrices at the PQ code of T1's knot x2 (source) and
    of TPQ1 (target); ``luma_min = I_t/T2(T1(I_s))``,
    ``chroma_min = R_t/(b37ed0*Rmax)``, ``*_slope = -(1-min)/Rmax^3``.
  Verified bit-exact against captured 0xE8-byte blocks for four L1/L2
  configurations (baseline, non-neutral L2, extra L2, extra L1): 46/46
  fields match (the only difference is a ~4e-14 rounding artefact in the
  reference's curve2 cubic term for non-neutral L2, stored as 0 here; it
  cannot change T2 in float32).
* **T1/T2/T3 tables** (builder 0xb39900, verified bit-exact): T3[i] =
  1/(1+(max(i/1022,1/4095)-1)^3); T1[i] = piecewise cubic 0xb37a20 at
  i/1022; T2[i] = 0xb37af0 (TMin/TMax map, second curve, PQ EOTF 0xb3f5b0,
  subtract sub, PQ OETF 0xb3f700, clamp).  The PQ helpers call libm
  ``powf``/``pow`` exactly like the renderer (glibc ``powf`` is not
  correctly rounded).
* **Tone constants**: sat gain, luma/chroma min+slope and tone multipliers
  are the fields of the same block; they are regenerated together with it.

The kernel object is still needed for the target PQ/BT.1886 tables, the
fixed target matrices and the target constants (for ``sdr_100_10``).  The
RPU-derived matrices (``ycc_to_rgb``, ``rgb_to_lms``) are also rebuilt from
the RPU.  ``--cm-params FILE.cmparams`` / ``CM29Params.from_capture()``
remain available as a verification override (capture with
``tools/dump_cm_params.py``).

Scope / caveats: L2-only CM 2.9 ``sdr_100_10``; L8, ``dee_dv_cm`` and
non-100-nit targets are out of scope.  The b378c0 trim-threshold sub-path
(T2 struct fields ``[S+0xc]/[S+0x10]/[S+0x18]``) is 0 for the tested L2
range and raises ``NotImplementedError`` if a future L2 makes ``[S+0x18]``
non-zero.  ``trim_chroma_weight`` and ``ms_weight`` are inert in the
executed CM 2.9 path (measured), and are ignored here.

RPU metadata is parsed directly from the binary RPU (a minimal, self-contained
parser for the fields used by this path; verified against ``dovi_tool info``
for all test RPUs).  A JSON input (``dovi_tool export`` layout) is also
accepted.

Usage
-----
    python3 dee_renderer_cm29.py INPUT.yuv RPU.bin OUTPUT.yuv \
        [--kobj assets/kobj_baseline.bin] [--cm-params FILE.cmparams] [--frames N]

Library:
    from dee_renderer_cm29 import render_file, parse_rpu_file, KernelTables
    render_file("in.yuv", "rpu.bin", "out.yuv")
"""

from __future__ import annotations

import argparse
import ctypes
import dataclasses
import json
import math
import os
import re
import sys
from pathlib import Path

import numpy as np

__all__ = [
    "fma32",
    "load_rpu",
    "KernelTables",
    "RpuFrame",
    "parse_rpu_file",
    "parse_rpu_bytes",
    "upsample_chroma_420_to_444",
    "upsample_chroma_420_to_444_12bit",
    "downsample_chroma_444_to_420",
    "color_kernel_row",
    "color_kernel_row_bypass",
    "render_frame",
    "render_frame_12bit",
    "render_file",
]

F32 = np.float32
F64 = np.float64
U16 = np.uint16
I64 = np.int64

_HERE = Path(__file__).resolve().parent


def _default_kobj_path():
    """Locate the sibling research ``dee_renderer_cm29/assets`` directory.

    The repository keeps the reference implementation under
    ``DVTrim/tests/reference/``; the research assets live in a sibling
    ``dee_renderer_cm29/assets`` tree (relative to the repository or one of
    its parents), never at a hard-coded absolute path.  Set ``DVTRIM_KOBJ``
    to override the kernel-object dump explicitly.
    """
    env = os.environ.get("DVTRIM_KOBJ")
    if env:
        return Path(env)
    for base in (_HERE, *_HERE.parents):
        cand = base / "dee_renderer_cm29" / "assets" / "kobj_baseline.bin"
        if cand.is_file():
            return cand
        # Some workspaces keep the research tree under a sibling DVTrim/
        # directory next to the repository; accept that layout as well.
        cand = base / "DVTrim" / "dee_renderer_cm29" / "assets" / "kobj_baseline.bin"
        if cand.is_file():
            return cand
    # Keep a stable relative path for error messages when no asset is present.
    for base in (_HERE.parents):
        cand = base / "dee_renderer_cm29" / "assets" / "kobj_baseline.bin"
        if base.name == "DVTrim":
            return cand
    return _HERE / "assets" / "kobj_baseline.bin"


DEFAULT_KOBJ = _default_kobj_path()

# Kernel-object size dumped from the renderer at 0xb610c0.
_KOBJ_SIZE = 0x120000

# float32 constants that live in the binary's .rodata (not in the kernel object).
_C_ONE = F32(1.0)
_C_HALF = F32(0.5)
_C_NEG_HALF = F32(-0.5)
_C_NEG_ONE = F32(-1.0)
_C_TWO = F32(2.0)
_C_INV4095 = np.frombuffer(np.uint32(964691969).tobytes(), dtype=F32)[0]  # 1/4095
_C_IDX_MAX = np.int32(16382)
_C_IDX1022 = np.int32(1022)


# ---------------------------------------------------------------------------
# Exact binary32 arithmetic
# ---------------------------------------------------------------------------

def fma32(a, b, c):
    """Correctly-rounded binary32 ``fma(a, b, c)`` for float32 array inputs.

    The product of two float32 values is exact in float64 (48-bit mantissa).
    ``TwoSum`` recovers the exact residual of the float64 sum, and the final
    rounding to float32 is decided by an exact comparison of that residual
    with the half-ulp of the candidate float32, so no double rounding can
    occur.  Verified bit-for-bit against libm ``fmaf`` on 10^6 random inputs
    including wide exponent ranges and special values.
    """
    a = np.asarray(a, dtype=F32)
    b = np.asarray(b, dtype=F32)
    c = np.asarray(c, dtype=F32)
    p = a.astype(F64) * b.astype(F64)              # exact 48-bit product
    s = p + c.astype(F64)                          # correctly rounded to f64
    # TwoSum(p, c): s + e == p + c exactly
    v = s - p
    e = (p - (s - v)) + (c.astype(F64) - v)
    f = s.astype(F32)                              # candidate float32
    t = s - f.astype(F64)                          # exact (Sterbenz)
    # TwoSum(t, e): u_hi + u_lo == t + e exactly
    u_hi = t + e
    vv = u_hi - t
    u_lo = (t - (u_hi - vv)) + (e - vv)
    fn = np.nextafter(f, np.float32(np.inf)).astype(F64)
    fp = np.nextafter(f, np.float32(-np.inf)).astype(F64)
    up_ulp = fn - f.astype(F64)
    dn_ulp = f.astype(F64) - fp
    half = np.where(u_hi >= 0, up_ulp, dn_ulp) * 0.5
    gt = (u_hi > half) | ((u_hi == half) & (u_lo > 0))
    lt = (u_hi < -half) | ((u_hi == -half) & (u_lo < 0))
    tie = ((u_hi == half) | (u_hi == -half)) & (u_lo == 0)
    even = (f.view(np.uint32) & np.uint32(1)) == 0
    step_up = gt | (tie & ~even & (u_hi > 0))
    step_dn = lt | (tie & ~even & (u_hi < 0))
    out = np.where(step_up, fn, np.where(step_dn, fp, f)).astype(F32)
    out = np.where(np.isnan(s), F32(np.nan), out).astype(F32)
    return out


def _vmin(a, b):
    """x86 ``vminps A,B,dest`` (AT&T order A,B): NaN in either -> A."""
    a = np.asarray(a, dtype=F32)
    b = np.asarray(b, dtype=F32)
    return np.where(np.isnan(a), a, np.where(np.isnan(b), a, np.minimum(a, b))).astype(F32)


def _vmax(a, b):
    """x86 ``vmaxps A,B,dest`` (AT&T order A,B): NaN in either -> A."""
    a = np.asarray(a, dtype=F32)
    b = np.asarray(b, dtype=F32)
    return np.where(np.isnan(a), a, np.where(np.isnan(b), a, np.maximum(a, b))).astype(F32)


def _trunc_i32(x):
    """``vcvttps2dq``: truncate toward zero, NaN/out-of-range -> INT_MIN."""
    x = np.asarray(x, dtype=F32)
    with np.errstate(invalid="ignore", over="ignore"):
        return np.trunc(x).astype(np.int32)


def _packusdw_from_i32(v):
    """``vpackusdw``: unsigned saturation of int32 lanes to [0, 65535]."""
    return np.clip(v.astype(I64), 0, 65535)


# ---------------------------------------------------------------------------
# Minimal Dolby Vision RPU parser (CM 2.9 path fields only)
# ---------------------------------------------------------------------------

class _BitReader:
    """MSB-first bit reader (Exp-Golomb ue/se + fixed-width fields)."""

    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0
        self.nbits = len(data) * 8

    def get(self, n: int = 1) -> int:
        v = 0
        data = self.data
        for _ in range(n):
            byte = data[self.pos >> 3]
            v = (v << 1) | ((byte >> (7 - (self.pos & 7))) & 1)
            self.pos += 1
        return v

    def ue(self) -> int:
        z = 0
        while self.get(1) == 0:
            z += 1
            if z > 63:
                raise ValueError("invalid Exp-Golomb code")
        return (1 << z) - 1 + (self.get(z) if z else 0)

    def se(self) -> int:
        v = self.ue()
        return (v + 1) // 2 if (v & 1) else -(v // 2)

    def align(self) -> None:
        while self.pos & 7:
            self.pos += 1

    def available(self) -> int:
        return self.nbits - self.pos


def _unescape_rbsp(data: bytes) -> bytes:
    """Remove H.264/HEVC emulation-prevention bytes (00 00 03 -> 00 00)."""
    out = bytearray()
    i = 0
    n = len(data)
    while i < n:
        if i + 2 < n and data[i] == 0 and data[i + 1] == 0 and data[i + 2] == 3:
            out += b"\x00\x00"
            i += 3
        else:
            out.append(data[i])
            i += 1
    return bytes(out)


def _split_nals(data: bytes):
    """Split a raw RPU file into NAL payloads (strip 00 00 00 01 start codes)."""
    pos = [m.start() for m in re.finditer(b"\x00\x00\x00\x01", data)]
    if not pos:
        return [data]
    nals = []
    for k, p in enumerate(pos):
        end = pos[k + 1] if k + 1 < len(pos) else len(data)
        nals.append(data[p + 4:end])
    return nals


def _parse_header(r: _BitReader) -> dict:
    h = {}
    if r.get(8) != 25:
        raise ValueError("rpu_nal_prefix must be 25")
    h["rpu_type"] = r.get(6)
    h["rpu_format"] = r.get(11)
    h["vdr_rpu_profile"] = r.get(4)
    h["vdr_rpu_level"] = r.get(4)
    h["vdr_seq_info_present_flag"] = r.get(1)
    if h["vdr_seq_info_present_flag"]:
        h["chroma_resampling_explicit_filter_flag"] = r.get(1)
        h["coefficient_data_type"] = r.get(2)
        if h["coefficient_data_type"] == 0:
            h["coefficient_log2_denom"] = r.ue()
        h["vdr_rpu_normalized_idc"] = r.get(2)
        h["bl_video_full_range_flag"] = r.get(1)
        if h["rpu_format"] & 0x700 == 0:
            h["bl_bit_depth_minus8"] = r.ue()
            h["el_bit_depth_minus8"] = r.ue()
            h["vdr_bit_depth_minus8"] = r.ue()
            h["spatial_resampling_filter_flag"] = r.get(1)
            h["reserved_zero_3bits"] = r.get(3)
            h["el_spatial_resampling_filter_flag"] = r.get(1)
            h["disable_residual_flag"] = r.get(1)
        h["coefficient_log2_denom_length"] = (
            h["coefficient_log2_denom"] if h["coefficient_data_type"] == 0 else 32
        )
    h["vdr_dm_metadata_present_flag"] = r.get(1)
    h["use_prev_vdr_rpu_flag"] = r.get(1)
    if h["use_prev_vdr_rpu_flag"]:
        h["prev_vdr_rpu_id"] = r.ue()
    return h


def _parse_mapping(r: _BitReader, h: dict) -> dict:
    """Parse rpu_data_mapping.  Only identity polynomial curves are expected
    for CM 2.9 L2-only; the parser consumes the bitstream for any polynomial
    curve, and raises for MMR/NLQ (out of scope)."""
    m = {
        "vdr_rpu_id": r.ue(),
        "mapping_color_space": r.ue(),
        "mapping_chroma_format_idc": r.ue(),
    }
    bl_depth = h.get("bl_bit_depth_minus8", 2) + 8
    curves = []
    for _c in range(3):
        n = r.ue()
        pivots = [r.get(bl_depth) for _ in range(n + 2)]
        curves.append({"num_pivots_minus2": n, "pivots": pivots})
    m["num_x_partitions_minus1"] = r.ue()
    m["num_y_partitions_minus1"] = r.ue()
    cdt = h.get("coefficient_data_type", 0)
    denom_len = h.get("coefficient_log2_denom_length", 23)
    for c in range(3):
        n_pieces = curves[c]["num_pivots_minus2"] + 1
        pieces = []
        for _ in range(n_pieces):
            midc = r.ue()
            if midc != 0:
                raise NotImplementedError(
                    "RPU mapping_idc != Polynomial is not supported by this CM 2.9 L2 reference"
                )
            order = r.ue()
            lin = r.get(1) if order == 0 else 0
            if order == 0 and lin:
                raise NotImplementedError("linear-interp polynomial mapping not supported")
            cnt = order + 2
            coef_int, coef = [], []
            for _j in range(cnt):
                if cdt == 0:
                    coef_int.append(r.se())
                coef.append(r.get(denom_len))
            pieces.append({"poly_order_minus1": order, "coef_int": coef_int, "coef": coef})
        curves[c]["pieces"] = pieces
    m["curves"] = curves
    return m


def _parse_vdr_dm(r: _BitReader) -> dict:
    d = {}
    d["affected_dm_metadata_id"] = r.ue()
    d["current_dm_metadata_id"] = r.ue()
    d["scene_refresh_flag"] = r.ue()

    def s16():
        v = r.get(16)
        return v - 65536 if v >= 32768 else v

    d["ycc_to_rgb_coef"] = [s16() for _ in range(9)]
    d["ycc_to_rgb_offset"] = [r.get(32) for _ in range(3)]
    d["rgb_to_lms_coef"] = [s16() for _ in range(9)]
    d["signal_eotf"] = r.get(16)
    d["signal_eotf_param0"] = r.get(16)
    d["signal_eotf_param1"] = r.get(16)
    d["signal_eotf_param2"] = r.get(32)
    d["signal_bit_depth"] = r.get(5)
    d["signal_color_space"] = r.get(2)
    d["signal_chroma_format"] = r.get(2)
    d["signal_full_range_flag"] = r.get(2)
    d["source_min_pq"] = r.get(12)
    d["source_max_pq"] = r.get(12)
    d["source_diagonal"] = r.get(10)
    return d


def _parse_cmv29_blocks(r: _BitReader) -> list:
    """Parse the CM v2.9 extension metadata block list (L1/L2 and skip others)."""
    n = r.ue()
    r.align()
    blocks = []
    for _ in range(n):
        length = r.ue()
        level = r.get(8)
        b = {"level": level, "length": length}
        if level == 1:
            b["min_pq"] = r.get(12)
            b["max_pq"] = r.get(12)
            b["avg_pq"] = r.get(12)
            for _ in range(length * 8 - 36):
                r.get(1)
        elif level == 2:
            b["target_max_pq"] = r.get(12)
            b["trim_slope"] = r.get(12)
            b["trim_offset"] = r.get(12)
            b["trim_power"] = r.get(12)
            b["trim_chroma_weight"] = r.get(12)
            b["trim_saturation_gain"] = r.get(12)
            msw = r.get(13)
            b["ms_weight"] = msw - 8192 if msw > 4095 else msw
            for _ in range(length * 8 - 85):
                r.get(1)
        elif level == 5:
            # L5 active area: four 13-bit offsets (left, right, top, bottom).
            b["left"] = r.get(13)
            b["right"] = r.get(13)
            b["top"] = r.get(13)
            b["bottom"] = r.get(13)
            for _ in range(length * 8 - 52):
                r.get(1)
        else:
            for _ in range(length * 8):
                r.get(1)
        blocks.append(b)
    return blocks


@dataclasses.dataclass
class RpuFrame:
    """Metadata for one RPU frame (CM 2.9)."""

    frame: int
    l1: dict
    l2: dict | None
    ycc_to_rgb: list
    rgb_to_lms: list
    blocks: list
    source_min_pq: int = 7
    source_max_pq: int = 3079
    source_diagonal: int = 42
    ycc_to_rgb_offset: list = dataclasses.field(
        default_factory=lambda: [16777216, 134217728, 134217728]
    )
    # Raw L5 active area as (left, right, top, bottom) luma-pixel offsets
    # (R01: used verbatim, never rounded or clamped), or None when absent.
    active_area: tuple | None = None

    @property
    def has_l5(self):
        return self.active_area is not None

    @property
    def target_max_pq(self):
        return None if self.l2 is None else self.l2["target_max_pq"]

    @property
    def l1_codes(self):
        return (self.l1["min_pq"], self.l1["avg_pq"], self.l1["max_pq"])

    @property
    def trims(self):
        if self.l2 is None:
            return dict(
                target_max_pq=None,
                trim_slope=2048,
                trim_offset=2048,
                trim_power=2048,
                trim_chroma_weight=2048,
                trim_saturation_gain=2048,
                ms_weight=2048,
            )
        trims = dict(self.l2)
        # Effective trim_offset when this RpuFrame enters CM computation:
        # without an L5 block (active_area is None) positive offsets above the
        # neutral 2048 clamp to 2048; negative offsets (raw < 2048) are
        # unchanged.  An explicit all-zero L5 block still counts as L5 and
        # keeps the raw value.  self.l2 itself is never modified.
        if not self.has_l5 and "trim_offset" in trims:
            try:
                raw_offset = float(trims["trim_offset"])
            except (TypeError, ValueError):
                raw_offset = None
            if raw_offset is not None and math.isfinite(raw_offset) and raw_offset > 2048.0:
                trims["trim_offset"] = 2048
        return trims


def parse_rpu_bytes(data: bytes) -> list:
    """Parse every NAL/frame of a raw RPU file into :class:`RpuFrame` objects."""
    frames = []
    for idx, nal in enumerate(_split_nals(data)):
        rbsp = _unescape_rbsp(nal)
        r = _BitReader(rbsp)
        h = _parse_header(r)
        if h.get("rpu_format", 0) & 0x700 != 0:
            raise NotImplementedError("only rpu_format with residual disabled is supported")
        mapping = None
        if not h["use_prev_vdr_rpu_flag"]:
            mapping = _parse_mapping(r, h)
        dm = None
        blocks = []
        if h["vdr_dm_metadata_present_flag"]:
            dm = _parse_vdr_dm(r)
            blocks = _parse_cmv29_blocks(r)
        l1 = next((b for b in blocks if b["level"] == 1), None)
        l2s = [b for b in blocks if b["level"] == 2]
        l5 = next((b for b in blocks if b["level"] == 5), None)
        if l1 is None:
            raise ValueError("RPU frame %d has no Level 1 metadata" % idx)
        # Select the L2 block for target_max_pq 2081 (100-nit target).
        l2 = next((b for b in l2s if b.get("target_max_pq") == 2081), None)
        if l2 is None and l2s:
            l2 = l2s[0]
        frames.append(
            RpuFrame(
                frame=idx,
                l1={"min_pq": l1["min_pq"], "max_pq": l1["max_pq"], "avg_pq": l1["avg_pq"]},
                l2=None if l2 is None else {k: v for k, v in l2.items() if k not in ("level", "length")},
                ycc_to_rgb=list(dm["ycc_to_rgb_coef"]),
                rgb_to_lms=list(dm["rgb_to_lms_coef"]),
                blocks=blocks,
                source_min_pq=dm["source_min_pq"],
                source_max_pq=dm["source_max_pq"],
                source_diagonal=dm["source_diagonal"],
                ycc_to_rgb_offset=list(dm["ycc_to_rgb_offset"]),
                active_area=None if l5 is None else (
                    l5["left"], l5["right"], l5["top"], l5["bottom"]),
            )
        )
    return frames


def parse_rpu_file(path) -> list:
    """Parse a binary RPU file (concatenated NAL units) into RpuFrame objects."""
    return parse_rpu_bytes(Path(path).read_bytes())


def load_rpu(path) -> list:
    """Load RPU metadata from a binary RPU (.bin) or a ``dovi_tool export`` JSON."""
    p = Path(path)
    if p.suffix.lower() == ".json":
        return rpu_frames_from_json(json.loads(p.read_text()))
    return parse_rpu_file(p)


def rpu_frames_from_json(obj) -> list:
    """Build RpuFrame objects from a ``dovi_tool export``-style JSON list."""
    rows = obj if isinstance(obj, list) else [obj]
    out = []
    for i, row in enumerate(rows):
        dm = row.get("vdr_dm_data", {})
        blocks = dm.get("cmv29_metadata", {}).get("ext_metadata_blocks", [])
        l1 = next((b["Level1"] for b in blocks if "Level1" in b), None)
        l2 = next((b["Level2"] for b in blocks if "Level2" in b and b["Level2"].get("target_max_pq") == 2081), None)
        l5 = next((b["Level5"] for b in blocks if "Level5" in b), None)
        if l1 is None:
            raise ValueError("JSON row %d has no Level1" % i)
        out.append(
            RpuFrame(
                frame=i,
                l1={"min_pq": l1["min_pq"], "max_pq": l1["max_pq"], "avg_pq": l1["avg_pq"]},
                l2=l2,
                ycc_to_rgb=[dm["ycc_to_rgb_coef%d" % k] for k in range(9)],
                rgb_to_lms=[dm["rgb_to_lms_coef%d" % k] for k in range(9)],
                blocks=blocks,
                source_min_pq=dm.get("source_min_pq", 7),
                source_max_pq=dm.get("source_max_pq", 3079),
                source_diagonal=dm.get("source_diagonal", 42),
                ycc_to_rgb_offset=[
                    dm.get("ycc_to_rgb_offset%d" % k,
                           (16777216, 134217728, 134217728)[k])
                    for k in range(3)
                ],
                active_area=None if l5 is None else (
                    int(l5["active_area_left_offset"]),
                    int(l5["active_area_right_offset"]),
                    int(l5["active_area_top_offset"]),
                    int(l5["active_area_bottom_offset"]),
                ),
            )
        )
    return out


# ---------------------------------------------------------------------------
# CM 2.9 tone-parameter block and tone-table builder (0xb51ac0 / 0xb39900)
# ---------------------------------------------------------------------------
#
# The renderer's CM setup (0xb51ac0) leaves a 0xE8-byte parameter block at
# renderer+0x120cb8: the 13 coefficients of the T1 piecewise cubic, the T2
# struct (gamma/TMin/TMax and the second curve), and the tone constants
# (saturation gain, luma/chroma min+slope).  The table builder at 0xb39900
# turns that block into the 1024-entry T1/T2/T3 tables; it is reproduced
# exactly below (verified bit-for-bit against the kernel-object tables for
# neutral L2, non-neutral L2, extra-L2 and extra-L1 configurations).
#
# T3 needs no L1/L2 input: T3[i] = 1/(1+(max(i/1022,1/4095)-1)^3) in float32.
# T1 is the piecewise cubic evaluated at i/1022 (clamped [0,1.5]).
# T2 is: x = clamp(i/1022,0,1); t=(x-TMin)/(TMax-TMin); y=t^gamma (odd);
#   z=TMin+(TMax-TMin)*y; z=curve2(z); z=PQ_EOTF(z); z-=sub; z=PQ_OETF(z);
#   clamp [0,1].  The PQ helpers are float32 implementations of the standard
#   PQ EOTF/OETF using libm powf (the binary calls powf@plt; glibc powf is
#   not correctly rounded, so the exact same libm call is used here).

try:
    _libm = ctypes.CDLL("libm.so.6")
    _libm.powf.argtypes = [ctypes.c_float, ctypes.c_float]
    _libm.powf.restype = ctypes.c_float
    _libm.pow.argtypes = [ctypes.c_double, ctypes.c_double]
    _libm.pow.restype = ctypes.c_double
    _HAVE_LIBM = True
except OSError:  # pragma: no cover
    _libm = None
    _HAVE_LIBM = False


def _powf(x, y):
    """float32 pow (libm powf, as called by the renderer)."""
    x = F32(x)
    y = F32(y)
    if _HAVE_LIBM:
        return F32(_libm.powf(float(x), float(y)))
    return F32(np.power(float(x), float(y)))


def _powd(x, y):
    """double pow rounded to float32 (libm pow, as called by 0xb37af0)."""
    if _HAVE_LIBM:
        return F32(_libm.pow(float(x), float(y)))
    return F32(np.power(float(x), float(y)))


def _curve_a(x, coef):
    """Piecewise cubic at 0xb37a20 (13 float32 coefficients)."""
    x0, x1, x2, c0, c1, c2, lin1, lin2, lin3, q1, cu1, q2, cu2 = coef
    x = F32(x)
    x = _vmax(_vmin(x, F32(1.5)), F32(0.0))
    if x <= x1:
        t = (x - x0).astype(F32)
        y = (lin1 * t + c0).astype(F32)
        if t > 0:
            t2 = (t * t).astype(F32)
            t3 = (t * t2).astype(F32)
            y = (y + ((t3 * cu1).astype(F32) + (t2 * q1).astype(F32))).astype(F32)
        return y
    t = (x - x2).astype(F32)
    if t >= 0:
        return (lin3 * t + c2).astype(F32)
    t = (x - x1).astype(F32)
    t2 = (t * t).astype(F32)
    t3 = (t * t2).astype(F32)
    y = (lin2 * t + c1).astype(F32)
    y = (y + (t2 * q2).astype(F32)).astype(F32)
    y = (y + (t3 * cu2).astype(F32)).astype(F32)
    return y


def _pq_eotf_f32(x):
    """0xb3f5b0: PQ EOTF (code -> nits) in float32, including the sub-black
    and super-white branches used by the T2 builder."""
    x = F32(x)
    _BLACK = F32(7.309558895940427e-07)
    _MAXCODE = F32(1.9920501708984375)
    _C = F32(1.4619117791880853e-06)
    _BIG = F32(90618.8125)

    def core(v):
        m = _powf(v, F32(0.012683313339948654))
        num = (m - F32(0.8359375)).astype(F32)
        den = (F32(18.8515625) - (m * F32(18.6875)).astype(F32)).astype(F32)
        q = (num / den).astype(F32)
        q = _vmax(q, F32(0.0))
        return (_powf(q, F32(6.277394771575928)) * F32(10000.0)).astype(F32)

    if x < _BLACK:
        d = (_C - x).astype(F32)
        if d < 0:
            return F32(0.0)
        if _MAXCODE < d:
            return F32(-(_powf(_BIG, F32(6.277394771575928)) * F32(10000.0)).astype(F32))
        return F32(-core(d))
    if _MAXCODE < x:
        return (_powf(_BIG, F32(6.277394771575928)) * F32(10000.0)).astype(F32)
    return core(x)


def _pq_oetf_f32(x):
    """0xb3f700: PQ OETF (nits -> code) in float32 (odd extension for x<0)."""
    x = F32(x)
    neg = x < 0
    v = F32(-x) if neg else x
    m = (v / F32(10000.0)).astype(F32)
    m = _vmax(m, F32(0.0))
    y = _powf(m, F32(0.1593017578125))
    num = ((F32(18.8515625) * y).astype(F32) + F32(0.8359375)).astype(F32)
    den = ((F32(18.6875) * y).astype(F32) + F32(1.0)).astype(F32)
    r = _powf((num / den).astype(F32), F32(78.84375))
    return F32(-r) if neg else r


@dataclasses.dataclass
class CM29Params:
    """The 0xE8-byte CM tone-parameter block at renderer+0x120cb8."""

    t1_coef: tuple            # 13 float32
    t2_gamma: F32
    t2_tmin: F32
    t2_tmax: F32
    t2_sc: F32                # [S+0xc]   (b378c0 threshold; 0 on tested configs)
    t2_s10: F32               # [S+0x10]
    t2_s18: F32               # [S+0x18]  (b378c0 early-out threshold)
    t2_sub: F32               # [S+0x1c]
    curve2: tuple             # 13 float32 (second curve at S+0x20)
    sat_gain: F32
    luma_max: F32
    luma_min: F32
    luma_slope: F32
    tone_mul0: F32
    tone_mul1: F32
    chroma_min: F32
    chroma_slope: F32
    tone_mul2: F32
    pq_tmin: F32
    c4095: F32
    tone_s_off: F32
    tone_s_slope: F32
    source: str = ""

    @classmethod
    def from_rpu(cls, rpu, tmin_nits=0.005, tmax_nits=100.0):
        """Compute the CM tone-parameter block from the RPU's L1/L2 metadata
        (pure Python, no capture needed)."""
        return compute_cm_params(
            rpu.l1_codes,
            rpu.source_min_pq,
            rpu.source_max_pq,
            rpu.trims,
            tmin_nits=tmin_nits,
            tmax_nits=tmax_nits,
        )

    @classmethod
    def from_capture(cls, path):
        raw = Path(path).read_bytes()
        if len(raw) != 0xE8:
            raise ValueError(
                "CM parameter block %s must be 0xE8 bytes (got 0x%X); capture it with "
                "tools/dump_cm_params.py" % (path, len(raw))
            )
        K = np.frombuffer(raw, dtype="<f4")

        def f(off):
            return F32(K[off // 4])

        return cls(
            t1_coef=tuple(f(4 * i) for i in range(13)),
            t2_gamma=f(0x3C), t2_tmin=f(0x40), t2_tmax=f(0x44),
            t2_sc=f(0x48), t2_s10=f(0x4C), t2_s18=f(0x54), t2_sub=f(0x58),
            curve2=tuple(f(0x5C + 4 * i) for i in range(13)),
            pq_tmin=f(0xAC), c4095=f(0xB0), tone_s_off=f(0xB4), tone_s_slope=f(0xB8),
            sat_gain=f(0xBC), luma_max=f(0xC0), luma_min=f(0xC4), luma_slope=f(0xC8),
            tone_mul0=f(0xCC), tone_mul1=f(0xD0), chroma_min=f(0xD4),
            chroma_slope=f(0xD8), tone_mul2=f(0xDC),
            source=str(path),
        )


    def to_block(self):
        """Serialise the parameters to the renderer's 0xE8-byte layout
        (renderer+0x120cb8), for bitwise comparison with a capture."""
        out = np.zeros(0xE8 // 4, dtype=F32)
        out[0:13] = self.t1_coef
        out[13] = F32(1.0)   # 0x120cec pre-scale
        out[14] = F32(0.0)   # 0x120cf0 pre-offset
        out[0x3C // 4] = self.t2_gamma
        out[0x40 // 4] = self.t2_tmin
        out[0x44 // 4] = self.t2_tmax
        out[0x48 // 4] = self.t2_sc
        out[0x4C // 4] = self.t2_s10
        out[0x54 // 4] = self.t2_s18
        out[0x58 // 4] = self.t2_sub
        out[0x5C // 4: 0x5C // 4 + 13] = self.curve2
        out[0xAC // 4] = self.pq_tmin
        out[0xB0 // 4] = self.c4095
        out[0xB4 // 4] = self.tone_s_off
        out[0xB8 // 4] = self.tone_s_slope
        out[0xBC // 4] = self.sat_gain
        out[0xC0 // 4] = self.luma_max
        out[0xC4 // 4] = self.luma_min
        out[0xC8 // 4] = self.luma_slope
        out[0xCC // 4] = self.tone_mul0
        out[0xD0 // 4] = self.tone_mul1
        out[0xD4 // 4] = self.chroma_min
        out[0xD8 // 4] = self.chroma_slope
        out[0xDC // 4] = self.tone_mul2
        return out


def _t2_eval(x, p: CM29Params):
    """0xb37af0 + 0xb378c0 + 0xb3f5b0 + 0xb3f700 + 0xb37a20 (T2 builder)."""
    x = F32(x)
    x = _vmax(_vmin(x, F32(1.0)), F32(0.0))
    t = ((x - p.t2_tmin) / (p.t2_tmax - p.t2_tmin)).astype(F32)
    if t > 0:
        y = _powd(t, p.t2_gamma)
    elif t < 0:
        y = F32(-_powd(F32(-t), p.t2_gamma))
    else:
        y = F32(0.0)
    z = (p.t2_tmin + ((p.t2_tmax - p.t2_tmin) * y).astype(F32)).astype(F32)
    # b378c0: for the tested CM 2.9 configs [S+0x18] == 0, so it is identity.
    if p.t2_s18 > F32(1.0 / 4096.0):
        raise NotImplementedError(
            "CM parameter block has a non-zero b378c0 trim threshold ([S+0x18]=%r); "
            "that sub-path of 0xb378c0 has not been reversed" % (p.t2_s18,)
        )
    z = _curve_a(z, p.curve2)
    z = _pq_eotf_f32(z)
    z = (z - p.t2_sub).astype(F32)
    z = _pq_oetf_f32(z)
    return _vmax(_vmin(z, F32(1.0)), F32(0.0))


# ---------------------------------------------------------------------------
# L1/L2 -> CM tone-parameter block (CM setup 0xb51ac0, CM 2.9, sdr_100_10)
# ---------------------------------------------------------------------------
#
# Reversed from the renderer's CM setup (0xb51ac0 and its tail branches):
#
#  1. Source/target control points: S = L1 min/avg/max PQ codes / 4095;
#     SPQ0/SPQ1 = RPU source_min_pq/source_max_pq / 4095;
#     TPQ0/TPQ1 = PQ(tmin=0.005 nits), PQ(tmax=100 nits).
#  2. DVTrim-style CM base curve:
#       r = sqrt((TPQ0+TPQ1)/(SPQ0+SPQ1)); Slope = sqrt(1/r);
#       delta = 2*((S[1]-SPQ0)/(SPQ1-SPQ0))*(1-r)*S[1]   (view factor 1);
#       SoR = Slope/(1/3); TMin/TMid/TMax = clamp(S[i]-delta, TPQ0, TPQ1);
#       c1,c2,c3 = solve_cubic_rat(S, T, SoR);
#       base(t) = ((c1+c2*t^SoR)/(1+c3*t^SoR))^(1/3).
#  3. L2 trims: slope = trim_slope/4096+0.5, offset = trim_offset/4096-0.5,
#     power = trim_power/4096+0.5; trimmed(t) = (base(t)*slope+offset)^power.
#     T' = clamp(trimmed(x), TPQ0, TPQ1) at x = 0, S[1], 1.
#  4. T1 spline: c0 = TMin'+0.05*range, c2 = TMin'+0.97*range,
#     f1 = 0.55-0.8*r^3 (r<=0.5) or 0.35-0.8*(r-1)^3 (r>0.5), r = range/0.9,
#     c1 = c0 + f1*(c2-c0); x_i = inv_trimmed(c_i);
#     lin1 = D/(inv(c0+D)-x0), lin2 = D/(inv(c1+D)-x1), D = range/1024,
#     lin3 = (TMax'-c2)/(inv(TMax')-x2);
#     quad/cubic from C1 continuity at x1/x2 using float32(lin1..lin3).
#  5. T2 struct: gamma=1, TMin=TPQ0, TMax=TPQ1, trim thresholds 0, sub=0,
#     second curve = identity with knots T' (lin=1, quad/cubic=0).
#  6. Tone constants: the source/target radial IPT values come from fixed
#     CM 2.9 sdr_100_10 colour matrices (0x125ed0/0x126060/0x4c86160) applied
#     to the PQ code of the T1 knot x2 (source) and of TPQ1 (target):
#       source (I_s,P_s,T_s), Rmax = sqrt(P_s^2+T_s^2);
#       target (I_t,P_t,T_t), Rt = sqrt(P_t^2+T_t^2);
#       T2v = T2(T1(I_s));
#       luma_min = min(1, I_t / max(T2v, 1/4095));
#       ratio = (1+(T2v-1)^3)/(1+(max(I_s,1/4095)-1)^3);
#       b37ed0 = float32(sat_gain * s1 * s3)  (s1,s3 = 1 on the sdr_100_10
#                L2-only range; see _cm_b37ed0);
#       chroma_min = min(1, Rt / max(b37ed0*Rmax, 1/4095));
#       luma_slope = -(1-luma_min)/Rmax^3;
#       chroma_slope = -(1-chroma_min)/Rmax^3.
#
# Verified bit-exact against captured CM parameter blocks (0xE8 bytes) for
# baseline, non-neutral L2, extra L2 and extra L1: 58/58 float32 values match
# except the curve2 cubic2 term for non-neutral L2, which is a ~4e-14 rounding
# artefact of the reference (stored as 0 here; it cannot change T2 in float32).

_CM_SRC_MATRIX = np.array(
    [
        [0.3344926168182536, 0.5763604254798446, 0.08914695770190123],
        [0.15845074775941304, 0.7135356265581042, 0.12801362568248154],
        [0.020539306857402746, 0.09171788228439087, 0.8877428108582062],
    ],
    dtype=np.float64,
)
_CM_TGT_MATRIX = np.array(
    [
        [0.2957621432802954, 0.6230677751567322, 0.08117008156297208],
        [0.15619176691649045, 0.727249275765359, 0.11655895731814973],
        [0.03510228298992487, 0.1565901962390557, 0.8083075207710191],
    ],
    dtype=np.float64,
)
_CM_IPT_MATRIX = np.array(
    [
        [0.5, 0.5, 0.0],
        [0.806884765625, -1.6617431640625, 0.8548583984375],
        [4.378173828125, -4.24560546875, -0.132568359375],
    ],
    dtype=np.float64,
)
_CM_PQ_M1 = 2610.0 / 16384.0
_CM_PQ_M2 = 2523.0 / 32.0
_CM_PQ_C1 = 3424.0 / 4096.0
_CM_PQ_C2 = 2413.0 / 128.0
_CM_PQ_C3 = 2392.0 / 128.0
_CM_TMIN_NITS = 0.005
_CM_TMAX_NITS = 100.0
_CM_PQ_TMIN = 0.015076399042367938  # PQ(0.005 nits), double
_CM_PQ_TMAX = 0.508078421517399     # PQ(100 nits), double
_CM_B37_X0 = 0.006105006            # 0x120d6c (float32)
_CM_B37_K = 4.68                    # 0x120d70 (float32)


def _cm_pq_oetf_nits(nits):
    """PQ OETF (nits -> code) in double, as used by the CM setup."""
    x = max(nits, 0.0) / 10000.0
    y = x ** _CM_PQ_M1
    return ((_CM_PQ_C1 + _CM_PQ_C2 * y) / (1.0 + _CM_PQ_C3 * y)) ** _CM_PQ_M2


def _cm_pq_eotf_code(code):
    """PQ EOTF (code -> nits) in double, as used by the CM setup."""
    v = min(max(code, 0.0), 1.0)
    y = v ** (1.0 / _CM_PQ_M2)
    n = max(y - _CM_PQ_C1, 0.0) / (_CM_PQ_C2 - _CM_PQ_C3 * y)
    return (n ** (1.0 / _CM_PQ_M1)) * 10000.0 if n > 0 else 0.0


def _cm_radial(matrix, nits):
    """CM radial IPT: matrix @ (nits,0,0) -> PQ OETF -> IPT matrix."""
    v = matrix[:, 0] * nits
    pq = np.array([_cm_pq_oetf_nits(max(x, 0.0)) for x in v])
    return _CM_IPT_MATRIX @ pq


def _cm_solve_rat(S, T, SoR):
    """Solve (c1+c2*X)/(1+c3*X) = T^3 at X = S^SoR (the CM's cubic-rat)."""
    X = [s ** SoR for s in S]
    Y = [t ** 3 for t in T]
    A = np.array([[1.0, X[i], -X[i] * Y[i]] for i in range(3)], dtype=np.float64)
    return np.linalg.solve(A, np.array(Y, dtype=np.float64))


def _cm_base(t, c1, c2, c3, SoR):
    """DVTrim-style CM base curve in double."""
    X = 0.0 if t <= 0 else t ** SoR
    Y = (c1 + c2 * X) / (1.0 + c3 * X)
    return Y ** (1.0 / 3.0) if Y > 0 else 0.0


def _cm_trim(t, c1, c2, c3, SoR, slope, offset, power):
    """L2 user trim: (base(t)*slope+offset)^power, clamped at 0."""
    q = _cm_base(t, c1, c2, c3, SoR) * slope + offset
    return (q ** power) if q > 0 else 0.0


def _cm_inv(y, c1, c2, c3, SoR, slope, offset, power):
    """Inverse of the trimmed CM curve (output -> input)."""
    q = y ** (1.0 / power) if y > 0 else 0.0
    pp = (q - offset) / slope
    Y = pp ** 3
    X = (Y - c1) / (c2 - c3 * Y)
    return X ** (1.0 / SoR) if X > 0 else 0.0


def _cm_b37ed0(x0, x1, x2, sat_gain):
    """0xb37ed0 (float32): the sat_gain / smoothstep helper used for chroma_min."""
    x0 = min(max(float(F32(x0)), 0.0), 1.0)
    x1 = min(max(float(F32(x1)), 0.0), 1.0)
    x2 = float(F32(x2))
    v = 4095.0 * max(1.0 / 4095.0, x1 - 0.015076399042367938)
    vv = min(1.0, v)
    s1 = vv * (2.0 - vv)
    u = max(0.0, x0 - _CM_B37_X0) * _CM_B37_K
    uu = min(1.0, u)
    s2 = uu * (2.0 - uu)
    w = s2 * x2
    if w > 1.0:
        s3 = float(F32(w))
    elif x2 < 1.0:
        s3 = x2
    else:
        s3 = 1.0
    return float(F32(sat_gain * s1 * s3))


def compute_cm_params(l1_codes, source_min_pq, source_max_pq, trims,
                      tmin_nits=_CM_TMIN_NITS, tmax_nits=_CM_TMAX_NITS):
    """Compute the 0xE8-byte CM 2.9 tone-parameter block from L1/L2.

    This is the pure-Python replacement for capturing renderer+0x120cb8 with
    tools/dump_cm_params.py: it reproduces the CM setup 0xb51ac0 for the
    CM 2.9 L2-only sdr_100_10 path.
    """
    l1_vals = tuple(float(v) for v in l1_codes)
    if len(l1_vals) != 3 or any(not math.isfinite(v) for v in l1_vals):
        raise ValueError(
            "compute_cm_params: non-finite or malformed L1 codes %r "
            "(source_min_pq=%r, source_max_pq=%r, trims=%r)"
            % (l1_codes, source_min_pq, source_max_pq, trims)
        )
    try:
        src_min = float(source_min_pq)
        src_max = float(source_max_pq)
        tmin_n = float(tmin_nits)
        tmax_n = float(tmax_nits)
        slope = float(trims.get("trim_slope", 2048)) / 4096.0 + 0.5
        offset = float(trims.get("trim_offset", 2048)) / 4096.0 - 0.5
        power = float(trims.get("trim_power", 2048)) / 4096.0 + 0.5
        sat_gain = float(trims.get("trim_saturation_gain", 2048)) / 4096.0 + 0.5
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "compute_cm_params: non-numeric metadata %r "
            "(l1_codes=%r, source_min_pq=%r, source_max_pq=%r, trims=%r)"
            % (exc, l1_codes, source_min_pq, source_max_pq, trims)
        ) from exc
    for _name, _val in (("source_min_pq", src_min), ("source_max_pq", src_max),
                        ("tmin_nits", tmin_n), ("tmax_nits", tmax_n),
                        ("trim_slope", slope), ("trim_offset", offset),
                        ("trim_power", power), ("trim_saturation_gain", sat_gain)):
        if not math.isfinite(_val):
            raise ValueError(
                "compute_cm_params: non-finite %s=%r "
                "(l1_codes=%r, source_min_pq=%r, source_max_pq=%r, trims=%r)"
                % (_name, _val, l1_codes, source_min_pq, source_max_pq, trims)
            )
    # Source PQ endpoints: 0 <= source_min_pq < source_max_pq <= 4095.
    # source_min_pq=0 is valid (R12-verified); the 4095 upper endpoint is
    # sampled verification only, not a claim over the full range.
    if not (0.0 <= src_min < src_max <= 4095.0):
        raise ValueError(
            "compute_cm_params: invalid source PQ endpoints "
            "source_min_pq=%r, source_max_pq=%r (require 0 <= source_min_pq < "
            "source_max_pq <= 4095; l1_codes=%r, trims=%r)"
            % (source_min_pq, source_max_pq, l1_codes, trims)
        )
    if tmin_n <= 0.0 or tmax_n <= tmin_n:
        raise ValueError(
            "compute_cm_params: degenerate target PQ range tmin_nits=%r, tmax_nits=%r "
            "(l1_codes=%r, source_min_pq=%r, source_max_pq=%r, trims=%r)"
            % (tmin_nits, tmax_nits, l1_codes, source_min_pq, source_max_pq, trims)
        )
    s_min, s_mid, s_max = [v / 4095.0 for v in l1_vals]
    spq0 = src_min / 4095.0
    spq1 = src_max / 4095.0
    tpq0 = _cm_pq_oetf_nits(tmin_n)
    tpq1 = _cm_pq_oetf_nits(tmax_n)

    # 1) DVTrim-style control points and base curve.
    r = math.sqrt((tpq0 + tpq1) / (spq0 + spq1))
    if r < 1.0:
        slope_cm = math.sqrt(1.0 / r)
        delta = 2.0 * ((s_mid - spq0) / (spq1 - spq0)) * (1.0 - r) * s_mid
    else:
        slope_cm = 1.0
        delta = 0.0
    SoR = slope_cm / (1.0 / 3.0)
    TMin = max(tpq0, s_min - delta)
    TMax = max(tpq0, min(tpq1, s_max - delta))
    TMid = min(max(s_mid - delta, TMin), TMax)
    c1, c2, c3 = _cm_solve_rat([s_min, s_mid, s_max], [TMin, TMid, TMax], SoR)

    # 2) L2-trimmed target control points T' = clamp(trimmed(x), TPQ0, TPQ1).
    #    The top control point is the trimmed curve evaluated at the end of
    #    the curve domain (x = 1.0), not at the L1 max code S[2]: the official
    #    renderer's T1 table reaches the trimmed value at I = 1.0, which
    #    differs from trimmed(S[2]) whenever trimmed(1.0) stays below TPQ1
    #    (verified on official outputs for trim_offset 0..2049; for the
    #    captured non-neutral L2/extra-L1/L2 cases trimmed(1.0) clamps to
    #    TPQ1, identical to clamped trimmed(S[2])).
    def _clamp_tp(v):
        return min(max(v, tpq0), tpq1)

    _raw0 = _cm_trim(0.0, c1, c2, c3, SoR, slope, offset, power)
    tp = [
        _clamp_tp(_raw0),
        _clamp_tp(_cm_trim(s_mid, c1, c2, c3, SoR, slope, offset, power)),
        _clamp_tp(_cm_trim(1.0, c1, c2, c3, SoR, slope, offset, power)),
    ]
    t_min_p, t_mid_p, t_max_p = tp

    # 3) T1 piecewise-cubic knots/values/slopes.
    rng = t_max_p - t_min_p
    if (rng <= 0.0 and t_min_p == t_max_p and t_mid_p == t_max_p
            and t_max_p == tpq1 and _raw0 >= tpq1):
        # Validated flat-top degenerate curve (official zero-diff
        # run_flat.py): all clamped control points coincide at TPQ1 and the
        # unclamped trim(0) is >= TPQ1.  T1 is identically raw trim(0),
        # x2 = 0, T2 keeps the identity curve built from the same constant
        # knots, and the radial tone constants are still computed below.
        t_min_p = t_mid_p = t_max_p = _raw0
        x0 = x1 = x2 = 0.0
        c0 = c1v = c2v = _raw0
        lin1 = lin2 = lin3 = 0.0
        quad1 = cubic1 = quad2 = cubic2 = 0.0
    elif rng <= 0.0:
        raise ValueError(
            "compute_cm_params: degenerate CM tone curve (TMax' <= TMin') for "
            "l1_codes=%r, source_min_pq=%r, source_max_pq=%r, trims=%r, "
            "trimmed control points T'=%r" % (l1_codes, source_min_pq, source_max_pq, trims, tp)
        )
    else:
        c0 = t_min_p + 0.05 * rng
        c2v = t_min_p + 0.97 * rng
        rr = rng / 0.9
        if rng < 0.0:
            f1 = 0.55
        elif rr <= 0.5:
            f1 = 0.55 - 0.8 * rr ** 3
        else:
            f1 = 0.35 - 0.8 * (rr - 1.0) ** 3
        c1v = c0 + f1 * (c2v - c0)
        try:
            x0 = _cm_inv(c0, c1, c2, c3, SoR, slope, offset, power)
            x1 = _cm_inv(c1v, c1, c2, c3, SoR, slope, offset, power)
            x2 = _cm_inv(c2v, c1, c2, c3, SoR, slope, offset, power)
            D = rng / 1024.0
            lin1 = D / (_cm_inv(c0 + D, c1, c2, c3, SoR, slope, offset, power) - x0)
            lin2 = D / (_cm_inv(c1v + D, c1, c2, c3, SoR, slope, offset, power) - x1)
            lin3 = (t_max_p - c2v) / (_cm_inv(t_max_p, c1, c2, c3, SoR, slope, offset, power) - x2)
            h = x1 - x0
            k = x2 - x1
            L1f = float(F32(lin1))
            L2f = float(F32(lin2))
            L3f = float(F32(lin3))
            quad1 = (-3.0 * (c0 - c1v) / h - 2.0 * L1f - L2f) / h
            cubic1 = (L1f + 2.0 * (c0 - c1v) / h + L2f) / (h * h)
            quad2 = (-3.0 * (c1v - c2v) / k - 2.0 * L2f - L3f) / k
            cubic2 = (2.0 * (c1v - c2v) / k + L2f + L3f) / (k * k)
        except ZeroDivisionError as exc:
            raise ValueError(
                "compute_cm_params: degenerate CM curve (zero knot spacing) for "
                "l1_codes=%r, source_min_pq=%r, source_max_pq=%r, trims=%r, "
                "trimmed control points T'=%r" % (l1_codes, source_min_pq, source_max_pq, trims, tp)
            ) from exc
    if not all(math.isfinite(float(v)) for v in (x0, x1, x2, c0, c1v, c2v,
                                                 lin1, lin2, lin3,
                                                 quad1, cubic1, quad2, cubic2)):
        raise ValueError(
            "compute_cm_params: non-finite CM curve coefficients for "
            "l1_codes=%r, source_min_pq=%r, source_max_pq=%r, trims=%r, "
            "trimmed control points T'=%r" % (l1_codes, source_min_pq, source_max_pq, trims, tp)
        )

    # 4) Tone constants from the source/target radial IPT values.
    src_nits = max(5.0, _cm_pq_eotf_code(min(x2, 1.0)))
    dst_nits = max(5.0, _cm_pq_eotf_code(min(tpq1, 1.0)))
    s_ipt = _cm_radial(_CM_SRC_MATRIX, src_nits)
    t_ipt = _cm_radial(_CM_TGT_MATRIX, dst_nits)
    x_s = float(s_ipt[0])
    r_max = math.sqrt(float(s_ipt[1]) ** 2 + float(s_ipt[2]) ** 2)
    x_t = float(t_ipt[0])
    r_t = math.sqrt(float(t_ipt[1]) ** 2 + float(t_ipt[2]) ** 2)

    t1_coef = tuple(F32(v) for v in (x0, x1, x2, c0, c1v, c2v, lin1, lin2, lin3,
                                     quad1, cubic1, quad2, cubic2))
    curve2 = tuple(F32(v) for v in (t_min_p, t_mid_p, t_max_p,
                                    t_min_p, t_mid_p, t_max_p,
                                    1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0))
    # Evaluate T2(T1(x_s)) with the float32 curve evaluators (b37a20/b37af0).
    params = CM29Params(
        t1_coef=t1_coef,
        t2_gamma=F32(1.0), t2_tmin=F32(tpq0), t2_tmax=F32(tpq1),
        t2_sc=F32(0.0), t2_s10=F32(0.0), t2_s18=F32(0.0), t2_sub=F32(0.0),
        curve2=curve2,
        sat_gain=F32(sat_gain), luma_max=F32(1.0), luma_min=F32(1.0),
        luma_slope=F32(0.0), tone_mul0=F32(0.0), tone_mul1=F32(1.0),
        chroma_min=F32(1.0), chroma_slope=F32(0.0), tone_mul2=F32(0.0),
        pq_tmin=F32(tpq0), c4095=F32(4095.0), tone_s_off=F32(_CM_B37_X0),
        tone_s_slope=F32(_CM_B37_K), source="computed",
    )
    t2_val = _t2_eval(_curve_a(F32(x_s), t1_coef), params)

    luma_min = min(1.0, x_t / max(float(t2_val), 1.0 / 4095.0))
    ratio = (1.0 + (float(t2_val) - 1.0) ** 3) / (1.0 + (max(x_s, 1.0 / 4095.0) - 1.0) ** 3)
    b37 = _cm_b37ed0(x_s, float(t2_val), ratio, sat_gain)
    chroma_min = min(1.0, r_t / max(b37 * r_max, 1.0 / 4095.0))
    luma_slope = max(-60.0, -(1.0 - luma_min) / (r_max ** 3))
    chroma_slope = -(1.0 - chroma_min) / (r_max ** 3)

    return dataclasses.replace(
        params,
        luma_min=F32(luma_min),
        luma_slope=F32(luma_slope),
        chroma_min=F32(chroma_min),
        chroma_slope=F32(chroma_slope),
    )


def build_tone_tables(p: CM29Params):
    """Regenerate the kernel's T1/T2/T3 tables and tone constants from a CM
    parameter block.  Verified bit-exact against the kernel-object tables for
    all captured L1/L2 configurations."""
    i = np.arange(1024, dtype=F32)
    x = (i / F32(1022.0)).astype(F32)
    t1 = np.array([_curve_a(v, p.t1_coef) for v in x], dtype=F32)
    t2 = np.array([_t2_eval(v, p) for v in x], dtype=F32)
    xc = _vmax(x, _C_INV4095)
    d = (xc - F32(1.0)).astype(F32)
    t3 = (F32(1.0) / (F32(1.0) + (d * d * d).astype(F32))).astype(F32)
    return t1, t2, t3


# ---------------------------------------------------------------------------
# Kernel-object tables
# ---------------------------------------------------------------------------

# Fixed target matrices for sdr_100_10 (identical for BT.2020 and P3 RPUs).
_FIXED_MATRIX_OFFSETS = {
    "lms_to_ipt": 0x440,
    "ipt_to_lms": 0x46380,
    "lms_to_rgb": 0x464a0,
    "rgb_to_yuv": 0x46740,
}


@dataclasses.dataclass
class KernelTables:
    """Runtime tables and constants of the CM 2.9 colour kernel (0xb610c0)."""

    t_pq_in: np.ndarray       # 16384 float32, PQ EOTF (nits), index scale 10921.333
    t_oetf: np.ndarray        # 32768 float32, PQ OETF indexed by (fp16 bits >> 1)
    t_pq_out: np.ndarray      # 16384 float32, PQ EOTF after IPT->LMS', scale 8223.688
    t_bt1886: np.ndarray      # 16384 float32, BT.1886 encode, scale 163.82819
    t1: np.ndarray            # 1024 float32, L2 tone table 1
    t2: np.ndarray            # 1024 float32, L2 tone table 2
    t3: np.ndarray            # 1024 float32, L2 tone table 3
    c: dict                   # scalar constants (float32 / int)
    lms_to_ipt: np.ndarray    # 3x3 float32
    ipt_to_lms: np.ndarray    # 3x3 float32
    lms_to_rgb: np.ndarray    # 3x3 float32
    rgb_to_yuv: np.ndarray    # 3x3 float32
    ycc_to_rgb: np.ndarray    # 3x3 float32 (RPU-derived when built with_rpu)
    rgb_to_lms: np.ndarray    # 3x3 float32 (RPU-derived when built with_rpu)
    source: str = ""
    cm_source: str = "kobj"   # "kobj", "computed" or a capture path

    # ---- construction -------------------------------------------------
    @classmethod
    def from_kobj(cls, path=DEFAULT_KOBJ, rpu: RpuFrame | None = None, check: bool = True,
                  cm_params=None):
        raw = Path(path).read_bytes()
        if len(raw) < _KOBJ_SIZE:
            raise ValueError("kernel object dump %s is too small (%d bytes)" % (path, len(raw)))
        K = np.frombuffer(raw, dtype="<f4")
        I = np.frombuffer(raw, dtype="<i4")

        def kf(off):
            return F32(K[off // 4])

        def mat(base):
            return np.array(
                [[kf(base + 0x20 * (3 * r + c)) for c in range(3)] for r in range(3)], dtype=F32
            )

        def tab(off, n):
            return K[off // 4: off // 4 + n].astype(F32).copy()

        # Executed-path flags; anything else is outside this reference's scope.
        flags = {
            "0x20": int(I[0x20 // 4]),
            "0x220": int(I[0x220 // 4]),
            "0x560": int(I[0x560 // 4]),
            "0x40fc0": int(I[0x40fc0 // 4]),
            "0x40c80": int(I[0x40c80 // 4]),
            "0x40ce0": int(I[0x40ce0 // 4]),
            "0x46360": int(I[0x46360 // 4]),
            "0x46720": int(I[0x46720 // 4]),
            "0x46620": int(I[0x46620 // 4]),
        }
        expected = {
            "0x20": 0, "0x220": 0, "0x560": 1, "0x40fc0": 0, "0x40c80": 0,
            "0x40ce0": 0, "0x46360": 0, "0x46720": 0, "0x46620": 2,
        }
        bad = {k: (flags[k], expected[k]) for k in expected if flags[k] != expected[k]}
        if bad:
            raise NotImplementedError(
                "kernel-object flags differ from the sdr_100_10 L2 path: %r" % (bad,)
            )

        scal = {
            # YUV->RGB input offsets/scales and clamps
            "y_off": kf(0x160), "u_off": kf(0x180), "v_off": kf(0x1a0),
            "rgb_min": kf(0x1c0), "rgb_max": kf(0x1e0),
            "norm_off": kf(0x240), "norm_scale": kf(0x260),
            # PQ EOTF input
            "pq_in_scale": kf(0x564), "pq_in_off": kf(0x568),
            # LMS*0.3
            "lms_scale": kf(0x1056c),
            # tone-map constants
            "tone_prescale": kf(0x40720), "tone_preoff": kf(0x40740),
            "pq_tmin": kf(0x40ae0), "c4095": kf(0x40b00),
            "tone_s_off": kf(0x40b20), "tone_s_slope": kf(0x40b40),
            "sat_gain": kf(0x40b60), "luma_max": kf(0x40b80),
            "luma_min": kf(0x40ba0), "luma_slope": kf(0x40bc0),
            "chroma_min": kf(0x40c20), "chroma_slope": kf(0x40c40),
            "tone_mul0": kf(0x40be0), "tone_mul1": kf(0x40c00),
            "tone_mul2": kf(0x40c60),
            "t1_scale": kf(0x40fc8), "t2_scale": kf(0x41fcc), "t3_scale": kf(0x42fd0),
            # IPT clamps: I in [0,1], P/T in [-0.5,0.5]
            "lms_to_ipt_imin": F32(0.0), "lms_to_ipt_imax": F32(1.0),
            "lms_to_ipt_pmin": F32(-0.5), "lms_to_ipt_pmax": F32(0.5),
            # PQ EOTF output
            "pq_out_scale": kf(0x46900), "pq_out_off": kf(0x46904),
            # LMS->RGB clamp
            "rgb_off": kf(0x465c0), "rgb_lo": kf(0x465e0), "rgb_hi": kf(0x46600),
            # BT.1886
            "bt1886_scale": kf(0x76910), "bt1886_off": kf(0x76914),
            # final YUV
            "out_scale": kf(0x46660), "out_off": kf(0x46640),
            "y_off_out": kf(0x46860), "u_off_out": kf(0x46880), "v_off_out": kf(0x468a0),
            "out_min": kf(0x468c0), "out_max": kf(0x468e0),
        }
        ints = {
            "idx_max": _C_IDX_MAX,
            "idx1022": _C_IDX1022,
            "idx_max_out": np.int32(16382),
        }

        tabs = cls(
            t_pq_in=tab(0x56c, 16384),
            t_oetf=tab(0x10574, 32768),
            t_pq_out=tab(0x46908, 16384),
            t_bt1886=tab(0x76918, 16384),
            t1=tab(0x40fcc, 1024),
            t2=tab(0x41fd0, 1024),
            t3=tab(0x42fd4, 1024),
            c={**scal, **ints},
            lms_to_ipt=mat(0x440),
            ipt_to_lms=mat(0x46380),
            lms_to_rgb=mat(0x464a0),
            rgb_to_yuv=mat(0x46740),
            ycc_to_rgb=mat(0x40),
            rgb_to_lms=mat(0x320),
            source=str(path),
        )
        if rpu is not None:
            tabs = tabs.with_rpu(rpu, check=check)
        if cm_params is not None:
            if isinstance(cm_params, (str, Path)):
                cm_params = CM29Params.from_capture(cm_params)
            tabs = tabs.with_cm_params(cm_params)
        return tabs

    def with_rpu(self, rpu: RpuFrame, check: bool = True, cm_params=None):
        """Return a copy whose RPU-derived matrices (and, unless a CM capture
        was supplied, the CM tone-parameter block) are rebuilt from *rpu*."""
        ycc = np.array(rpu.ycc_to_rgb, dtype=F64).reshape(3, 3) / 8192.0
        ycc_m = ycc.astype(F32)
        X = np.array(
            [[0.92, 0.04, 0.04], [0.04, 0.92, 0.04], [0.04, 0.04, 0.92]], dtype=F64
        )
        lms = np.array(rpu.rgb_to_lms, dtype=F64).reshape(3, 3) / 16384.0
        lms_m = (X @ lms).astype(F32)
        if check:
            if not np.array_equal(ycc_m.view(np.uint32), self.ycc_to_rgb.view(np.uint32)):
                raise ValueError(
                    "RPU ycc_to_rgb matrix differs from the kernel object: %r vs %r"
                    % (ycc_m.tolist(), self.ycc_to_rgb.tolist())
                )
            if not np.array_equal(lms_m.view(np.uint32), self.rgb_to_lms.view(np.uint32)):
                raise ValueError(
                    "RPU rgb_to_lms matrix differs from the kernel object: %r vs %r"
                    % (lms_m.tolist(), self.rgb_to_lms.tolist())
                )
        c = dict(self.c)
        offs = list(rpu.ycc_to_rgb_offset)
        if len(offs) != 3:
            raise ValueError("RPU ycc_to_rgb_offset must have 3 entries, got %r" % (offs,))
        for key, raw in zip(("y_off", "u_off", "v_off"), offs):
            c[key] = (F32(raw) / F32(4096.0)).astype(F32)
        out = dataclasses.replace(self, ycc_to_rgb=ycc_m, rgb_to_lms=lms_m, c=c)
        if cm_params is not None:
            if isinstance(cm_params, (str, Path)):
                cm_params = CM29Params.from_capture(cm_params)
            out = out.with_cm_params(cm_params)
        elif self.cm_source in ("", "kobj", "computed"):
            out = out.with_cm_params(CM29Params.from_rpu(rpu))
        return out

    def with_cm_params(self, params: CM29Params):
        """Return a copy whose T1/T2/T3 and tone constants are rebuilt in
        Python from a captured CM parameter block (0xE8 bytes)."""
        t1, t2, t3 = build_tone_tables(params)
        c = dict(self.c)
        c.update(
            sat_gain=params.sat_gain,
            luma_max=params.luma_max,
            luma_min=params.luma_min,
            luma_slope=params.luma_slope,
            tone_mul0=params.tone_mul0,
            tone_mul1=params.tone_mul1,
            chroma_min=params.chroma_min,
            chroma_slope=params.chroma_slope,
            tone_mul2=params.tone_mul2,
            pq_tmin=params.pq_tmin,
            c4095=params.c4095,
            tone_s_off=params.tone_s_off,
            tone_s_slope=params.tone_s_slope,
        )
        return dataclasses.replace(self, t1=t1, t2=t2, t3=t3, c=c,
                                   cm_source=params.source)


# ---------------------------------------------------------------------------
# Pipeline stages
# ---------------------------------------------------------------------------

_UP_H = np.array([22, 94, -524, 2456, 2456, -524, 94, 22], dtype=I64)
_UP_H_OFF = np.arange(-3, 5, dtype=I64)
_DOWN_H = np.array([11, 47, -262, 1228, 2048, 1228, -262, 47, 11], dtype=I64)
_DOWN_H_OFF = np.array([-7, -5, -3, -1, 0, 1, 3, 5, 7], dtype=I64)
_DOWN_V = np.array([2, 6, -16, -30, 69, 225, 225, 69, -30, -16, 6, 2], dtype=I64)
_DOWN_V_OFF = np.arange(-5, 7, dtype=I64)


def _validate_chroma_plane(plane, max_value, label):
    """Validate one 4:2:0 chroma plane and return it as int64."""
    a = np.asarray(plane)
    if a.ndim != 2:
        raise ValueError("%s chroma plane must be 2-D" % label)
    if a.dtype == np.bool_ or not np.issubdtype(a.dtype, np.integer):
        raise ValueError("%s chroma plane must have an integer dtype" % label)
    if a.size == 0:
        raise ValueError("%s chroma plane must not be empty" % label)
    if int(a.min()) < 0 or int(a.max()) > max_value:
        raise ValueError("%s chroma plane values must be in [0, %d]" % (label, max_value))
    return a.astype(I64)


def _upsample_chroma_12bit_i64(u12):
    """Native 12-bit 4:2:0 -> 16-bit left-justified 4:4:4 (validated int64)."""
    hc, wc = u12.shape
    v = np.empty((2 * hc, wc), dtype=I64)
    v[0] = u12[0]
    for k in range(hc):
        nxt = u12[min(k + 1, hc - 1)]
        v[2 * k + 1] = (3 * u12[k] + nxt + 2) >> 2
        if k > 0:
            v[2 * k] = (3 * u12[k] + u12[k - 1] + 2) >> 2
    out = np.empty((2 * hc, 2 * wc), dtype=I64)
    out[:, ::2] = v
    cols = np.arange(wc, dtype=I64)
    acc = np.zeros_like(v)
    for w, o in zip(_UP_H, _UP_H_OFF):
        acc += w * v[:, np.clip(cols + o, 0, wc - 1)]
    out[:, 1::2] = np.clip((acc + 2048) >> 12, 0, 4095)
    return (out << 4).astype(U16)


def upsample_chroma_420_to_444_12bit(u12):
    """Exact 0xb63be0 chroma path: native 12-bit 4:2:0 -> 16-bit 4:4:4.

    Input: integer plane (Hc, Wc) with values in [0, 4095] (R02: no <<2
    expansion).  Output: uint16 (2*Hc, 2*Wc), 16-bit left-justified (<<4).
    A vertical 2-tap (3a+b+2)>>2 produces the even/odd rows, then a horizontal
    8-tap half-band [22,94,-524,2456,2456,-524,94,22]@(k-3..k+4) with
    +2048>>12 and clamp [0,4095] produces the odd columns; even columns are
    passed through.  All edges are clamped, so 1x1 (a 2x2 frame) is valid.
    """
    return _upsample_chroma_12bit_i64(_validate_chroma_plane(u12, 4095, "12-bit"))


def upsample_chroma_420_to_444(u10):
    """Exact 0xb63be0 chroma path: 10-bit 4:2:0 -> 16-bit left-justified 4:4:4.

    Input: uint16/uint10 plane (Hc, Wc) with values in [0, 1023].  Output:
    uint16 (2*Hc, 2*Wc).  Values are first shifted to the internal 12-bit
    domain (<<2) and then passed through the same core as
    :func:`upsample_chroma_420_to_444_12bit`.
    """
    a = _validate_chroma_plane(u10, 1023, "10-bit")
    return _upsample_chroma_12bit_i64(a << 2)


def downsample_chroma_444_to_420(u444):
    """Exact output writer chroma path: 4:4:4 10-bit -> 4:2:0 10-bit.

    Horizontal 9-tap [11,47,-262,1228,2048,1228,-262,47,11] at
    (2k-7,2k-5,2k-3,2k-1,2k,2k+1,2k+3,2k+5,2k+7), edge-clamped, truncated
    (>>12) and clamped to the 10-bit intermediate [0,1023]; then vertical
    12-tap [2,6,-16,-30,69,225,225,69,-30,-16,6,2]/512 on rows
    (2r-5..2r+6), edge-clamped, (+256)>>9, clamped to [0,1023].  Verified
    bit-exact against the renderer for all rows of several synthetic and
    natural frames.
    """
    a = np.asarray(u444)
    if a.ndim != 2:
        raise ValueError("chroma plane must be 2-D")
    h, w = a.shape
    x = a.astype(I64)
    cols = np.arange(w // 2, dtype=I64)
    up = np.pad(x, ((0, 0), (8, 8)), mode="edge")
    base = 2 * cols + 8
    acc = np.zeros((h, w // 2), dtype=I64)
    for wt, o in zip(_DOWN_H, _DOWN_H_OFF):
        acc += wt * up[:, base + o]
    # The horizontal result is stored in a 10-bit intermediate: clamp to
    # [0, 1023] before the vertical 12-tap filter (verified on natural
    # content; ringing can make the 9-tap sum negative / >1023).
    hres = np.clip(acc >> 12, 0, 1023)
    rows = np.arange(h // 2, dtype=I64)
    up = np.pad(hres, ((6, 6), (0, 0)), mode="edge")
    base = 2 * rows + 6
    acc = np.zeros((h // 2, w // 2), dtype=I64)
    for wt, o in zip(_DOWN_V, _DOWN_V_OFF):
        acc += wt * up[base + o, :]
    # The writer's 10-bit output clamps the filtered chroma to [0, 1023]
    # (ringing of the 9-tap/12-tap filters can overshoot).
    return np.clip((acc + 256) >> 9, 0, 1023).astype(U16)


def _interp_lut(x, table, idx_max, exact_fma=fma32):
    """LUT linear interpolation as in the kernel: idx=trunc(x), clamp, FMA."""
    tr = _trunc_i32(x)
    frac = (x - tr.astype(F32)).astype(F32)
    idx = np.minimum(np.maximum(tr, 0), idx_max)
    t0 = table[idx]
    t1 = table[idx + 1]
    return exact_fma(frac, (t1 - t0).astype(F32), t0)


def _pq_oetf_lookup(x, table):
    """fp32 -> fp16 (RNE) -> bits>>1 -> direct LUT lookup (no interpolation)."""
    with np.errstate(over="ignore", invalid="ignore"):
        h = np.asarray(x, dtype=F32).astype(np.float16)
    bits = h.view(np.uint16)
    idx = (bits >> np.uint16(1)).astype(I64)
    return table[idx]


def _color_kernel_row_impl(Y16, U16, V16, t: KernelTables, tone_map):
    """Shared CM 2.9 colour kernel; ``tone_map=False`` bypasses only step 7."""
    c = t.c
    Y16 = np.asarray(Y16, dtype=F32)
    U16 = np.asarray(U16, dtype=F32)
    V16 = np.asarray(V16, dtype=F32)
    y = (Y16 - c["y_off"]).astype(F32)
    u = (U16 - c["u_off"]).astype(F32)
    v = (V16 - c["v_off"]).astype(F32)

    # 1. YUV -> RGB (RPU ycc_to_rgb / 8192)
    M = t.ycc_to_rgb
    R = (y * M[0, 0]).astype(F32)
    G = (y * M[1, 0]).astype(F32)
    B = (y * M[2, 0]).astype(F32)
    R = fma32(u, M[0, 1], R)
    G = fma32(u, M[1, 1], G)
    B = fma32(u, M[2, 1], B)
    R = fma32(v, M[0, 2], R)
    G = fma32(v, M[1, 2], G)
    B = fma32(v, M[2, 2], B)

    # 2. normalize and clamp [0, 1.5]
    sc = c["norm_scale"]
    off = c["norm_off"]
    R = ((R - off) * sc).astype(F32)
    G = ((G - off) * sc).astype(F32)
    B = ((B - off) * sc).astype(F32)
    R = _vmax(_vmin(R, c["rgb_max"]), c["rgb_min"])
    G = _vmax(_vmin(G, c["rgb_max"]), c["rgb_min"])
    B = _vmax(_vmin(B, c["rgb_max"]), c["rgb_min"])

    # 3. PQ EOTF (16384-entry table, nits)
    s = c["pq_in_scale"]
    o = c["pq_in_off"]
    R = _interp_lut(((R - o) * s).astype(F32), t.t_pq_in, c["idx_max"])
    G = _interp_lut(((G - o) * s).astype(F32), t.t_pq_in, c["idx_max"])
    B = _interp_lut(((B - o) * s).astype(F32), t.t_pq_in, c["idx_max"])

    # 4. RGB -> LMS = (X * RPU/16384) * RGB
    ML = t.rgb_to_lms
    L = (R * ML[0, 0]).astype(F32)
    M_ = (R * ML[1, 0]).astype(F32)
    S = (R * ML[2, 0]).astype(F32)
    L = fma32(G, ML[0, 1], L)
    M_ = fma32(G, ML[1, 1], M_)
    S = fma32(G, ML[2, 1], S)
    L = fma32(B, ML[0, 2], L)
    M_ = fma32(B, ML[1, 2], M_)
    S = fma32(B, ML[2, 2], S)

    # 5. LMS *= 0.3, fp16 RNE, >>1, PQ OETF table
    ls = c["lms_scale"]
    Lp = _pq_oetf_lookup((L * ls).astype(F32), t.t_oetf)
    Mp = _pq_oetf_lookup((M_ * ls).astype(F32), t.t_oetf)
    Sp = _pq_oetf_lookup((S * ls).astype(F32), t.t_oetf)

    # 6. LMS' -> IPT
    MI = t.lms_to_ipt
    I = (Lp * MI[0, 0]).astype(F32)
    P = (Lp * MI[1, 0]).astype(F32)
    T = (Lp * MI[2, 0]).astype(F32)
    I = fma32(Mp, MI[0, 1], I)
    P = fma32(Mp, MI[1, 1], P)
    T = fma32(Mp, MI[2, 1], T)
    I = fma32(Sp, MI[0, 2], I)
    P = fma32(Sp, MI[1, 2], P)
    T = fma32(Sp, MI[2, 2], T)
    I = _vmax(_vmin(I, c["lms_to_ipt_imax"]), c["lms_to_ipt_imin"])
    P = _vmax(_vmin(P, c["lms_to_ipt_pmax"]), c["lms_to_ipt_pmin"])
    T = _vmax(_vmin(T, c["lms_to_ipt_pmax"]), c["lms_to_ipt_pmin"])

    # 7. L2 tone map (bypassed for L5 margins: If = I, Pf = P, Tf = T)
    if tone_map:
        I1 = _interp_lut((I * c["t1_scale"]).astype(F32), t.t1, c["idx1022"])
        I1p = fma32(I1, c["tone_prescale"], c["tone_preoff"])
        t2 = _interp_lut((I1p * c["t2_scale"]).astype(F32), t.t2, c["idx1022"])
        t3 = _interp_lut((I * c["t3_scale"]).astype(F32), t.t3, c["idx1022"])

        p2 = (P * P).astype(F32)
        sum_r2 = fma32(T, T, p2)                       # T*T + P*P, one rounding
        Rr = np.sqrt(sum_r2).astype(F32)
        R3 = (sum_r2 * Rr).astype(F32)

        t2c = _vmax(_vmin(t2, _C_ONE), F32(0.0))
        a = (_vmax(_C_INV4095, t2c) - _C_ONE).astype(F32)
        a3 = fma32(a, (a * a).astype(F32), _C_ONE)
        t3a3 = (t3 * a3).astype(F32)
        u_ = _vmin(t3a3, _C_ONE)
        Ic = _vmax(_vmin(I, _C_ONE), F32(0.0))
        s_ = _vmin(
            _C_ONE,
            (_vmax(F32(0.0), (Ic - c["tone_s_off"]).astype(F32)) * c["tone_s_slope"]).astype(F32),
        )
        Iout = _vmax(u_, (t3a3 * (s_ * (_C_TWO - s_)).astype(F32)).astype(F32))
        c_ = _vmin(
            _C_ONE,
            (_vmax(_C_INV4095, (t2c - c["pq_tmin"]).astype(F32)) * c["c4095"]).astype(F32),
        )
        c2 = (c_ * (_C_TWO - c_)).astype(F32)
        cg = (Iout * (c2 * c["sat_gain"]).astype(F32)).astype(F32)
        fac = _vmax(_vmin(fma32(c["chroma_slope"], R3, _C_ONE), c["tone_mul1"]), c["chroma_min"])
        chroma = (cg * fac).astype(F32)
        luma = _vmax(_vmin(fma32(c["luma_slope"], R3, _C_ONE), c["luma_max"]), c["luma_min"])
        If = (luma * t2).astype(F32)
        Pf = (chroma * P).astype(F32)
        Tf = (chroma * T).astype(F32)
    else:
        If, Pf, Tf = I, P, T

    # 8. IPT -> LMS'
    MB = t.ipt_to_lms
    L2 = (If * MB[0, 0]).astype(F32)
    M2 = (If * MB[1, 0]).astype(F32)
    S2 = (If * MB[2, 0]).astype(F32)
    L2 = fma32(Pf, MB[0, 1], L2)
    M2 = fma32(Pf, MB[1, 1], M2)
    S2 = fma32(Pf, MB[2, 1], S2)
    L2 = fma32(Tf, MB[0, 2], L2)
    M2 = fma32(Tf, MB[1, 2], M2)
    S2 = fma32(Tf, MB[2, 2], S2)

    # 9. PQ EOTF
    so = c["pq_out_scale"]
    oo = c["pq_out_off"]
    Ln = _interp_lut(((L2 - oo) * so).astype(F32), t.t_pq_out, c["idx_max_out"])
    Mn = _interp_lut(((M2 - oo) * so).astype(F32), t.t_pq_out, c["idx_max_out"])
    Sn = _interp_lut(((S2 - oo) * so).astype(F32), t.t_pq_out, c["idx_max_out"])

    # 10. LMS -> target RGB, clamp [0.005, 100]
    MR = t.lms_to_rgb
    R3_ = (Ln * MR[0, 0]).astype(F32)
    G3 = (Ln * MR[1, 0]).astype(F32)
    B3 = (Ln * MR[2, 0]).astype(F32)
    R3_ = fma32(Mn, MR[0, 1], R3_)
    G3 = fma32(Mn, MR[1, 1], G3)
    B3 = fma32(Mn, MR[2, 1], B3)
    R3_ = fma32(Sn, MR[0, 2], R3_)
    G3 = fma32(Sn, MR[1, 2], G3)
    B3 = fma32(Sn, MR[2, 2], B3)
    R3_ = _vmax(_vmin((R3_ - c["rgb_off"]).astype(F32), c["rgb_hi"]), c["rgb_lo"])
    G3 = _vmax(_vmin((G3 - c["rgb_off"]).astype(F32), c["rgb_hi"]), c["rgb_lo"])
    B3 = _vmax(_vmin((B3 - c["rgb_off"]).astype(F32), c["rgb_hi"]), c["rgb_lo"])

    # 11. BT.1886 encode (table 0x76918)
    bs = c["bt1886_scale"]
    bo = c["bt1886_off"]
    Rv = _interp_lut(((R3_ - bo) * bs).astype(F32), t.t_bt1886, c["idx_max_out"])
    Gv = _interp_lut(((G3 - bo) * bs).astype(F32), t.t_bt1886, c["idx_max_out"])
    Bv = _interp_lut(((B3 - bo) * bs).astype(F32), t.t_bt1886, c["idx_max_out"])

    # 12. *1023, RGB -> YUV (BT.709 narrow), + offsets, clamp [0,1023]
    os_ = c["out_scale"]
    oo_ = c["out_off"]
    Rv = fma32(Rv, os_, oo_)
    Gv = fma32(Gv, os_, oo_)
    Bv = fma32(Bv, os_, oo_)
    MY = t.rgb_to_yuv
    Yf = (Rv * MY[0, 0]).astype(F32)
    Uf = (Rv * MY[1, 0]).astype(F32)
    Vf = (Rv * MY[2, 0]).astype(F32)
    Yf = fma32(Gv, MY[0, 1], Yf)
    Uf = fma32(Gv, MY[1, 1], Uf)
    Vf = fma32(Gv, MY[2, 1], Vf)
    Yf = fma32(Bv, MY[0, 2], Yf)
    Uf = fma32(Bv, MY[1, 2], Uf)
    Vf = fma32(Bv, MY[2, 2], Vf)
    Yf = (Yf + c["y_off_out"]).astype(F32)
    Uf = (Uf + c["u_off_out"]).astype(F32)
    Vf = (Vf + c["v_off_out"]).astype(F32)
    Yf = _vmax(_vmin(Yf, c["out_max"]), c["out_min"])
    Uf = _vmax(_vmin(Uf, c["out_max"]), c["out_min"])
    Vf = _vmax(_vmin(Vf, c["out_max"]), c["out_min"])

    # 13. +0.5, truncate, saturate to unsigned 16-bit (vcvttps2dq+vpackusdw)
    def q(x):
        with np.errstate(invalid="ignore", over="ignore"):
            t_ = np.trunc((x + _C_HALF).astype(F32))
            q32 = t_.astype(np.int32)
        return _packusdw_from_i32(q32)

    return q(Yf), q(Uf), q(Vf)


def color_kernel_row(Y16, U16, V16, t: KernelTables):
    """Run the CM 2.9 colour kernel (0xb610c0) on one 4:4:4 row.

    Inputs: 16-bit left-justified 4:4:4 planes (uint16, length W).
    Returns: (Y, U, V) uint16 10-bit codes.  All arithmetic is binary32 with
    the exact FMA / clamp order of the executed kernel copy.
    """
    return _color_kernel_row_impl(Y16, U16, V16, t, True)


def color_kernel_row_bypass(Y16, U16, V16, t: KernelTables):
    """L5 margin variant (R01): identical to color_kernel_row except that the
    L2 tone-map step (step 7) is bypassed (If = I, Pf = P, Tf = T).  Every
    other step, including the IPT clamps, is unchanged."""
    return _color_kernel_row_impl(Y16, U16, V16, t, False)


# ---------------------------------------------------------------------------
# Frame / file level
# ---------------------------------------------------------------------------

def _validate_luma_plane(plane, max_value, label):
    """Validate a 4:2:0 luma plane (even size, at least 2x2) -> int64."""
    a = np.asarray(plane)
    if a.ndim != 2:
        raise ValueError("%s luma plane must be 2-D" % label)
    if a.dtype == np.bool_ or not np.issubdtype(a.dtype, np.integer):
        raise ValueError("%s luma plane must have an integer dtype" % label)
    if a.size == 0:
        raise ValueError("%s luma plane must not be empty" % label)
    h, w = a.shape
    if h < 2 or w < 2:
        raise ValueError("%s frame must be at least 2x2, got %dx%d" % (label, w, h))
    if (h % 2) or (w % 2):
        raise ValueError("%s frame width and height must be even, got %dx%d" % (label, w, h))
    if int(a.min()) < 0 or int(a.max()) > max_value:
        raise ValueError("%s luma plane values must be in [0, %d]" % (label, max_value))
    return a.astype(I64)


def _validate_frame_planes(y, u, v, max_value, label):
    """Validate one 4:2:0 frame of integer planes -> (y, u, v) int64."""
    y = _validate_luma_plane(y, max_value, label)
    u = _validate_chroma_plane(u, max_value, label)
    v = _validate_chroma_plane(v, max_value, label)
    h, w = y.shape
    if u.shape != (h // 2, w // 2) or v.shape != (h // 2, w // 2):
        raise ValueError("%s expected YUV420 planes" % label)
    return y, u, v


def _validate_l5(l5, h, w):
    """Validate a raw L5 active area (left, right, top, bottom) for an h x w
    luma frame.  Offsets are used verbatim (no even rounding, no clamping);
    an empty active area is invalid.  Returns the tuple."""
    if l5 is None:
        return (0, 0, 0, 0)
    vals = tuple(l5)
    if len(vals) != 4:
        raise ValueError("L5 active area must be (left, right, top, bottom)")
    out = []
    for name, v in zip(("left", "right", "top", "bottom"), vals):
        if isinstance(v, bool) or not isinstance(v, (int, np.integer)):
            raise ValueError("L5 %s offset must be an integer" % name)
        v = int(v)
        if v < 0:
            raise ValueError("L5 %s offset must be non-negative, got %d" % (name, v))
        out.append(v)
    left, right, top, bottom = out
    if left >= w or right >= w - left:
        raise ValueError(
            "L5 active area is empty horizontally (left=%d right=%d width=%d)"
            % (left, right, w))
    if top >= h or bottom >= h - top:
        raise ValueError(
            "L5 active area is empty vertically (top=%d bottom=%d height=%d)"
            % (top, bottom, h))
    return (left, right, top, bottom)


def _effective_right_margin(w, right):
    """R07 right-edge tail margin for a frame width w.

    Widths below 8 keep the raw right offset.  For widths >= 8 the official
    renderer bypasses the tone map on the last max(R, min(R + pad, 8)) luma
    columns, where R is the raw L5 right offset (0 without L5) and
    pad = (-w) % 8.
    """
    if w < 8:
        return right
    pad = (-w) % 8
    return max(right, min(right + pad, 8))


def _render_frame_core(y12, u12, v12, tables: KernelTables, l5=None):
    """Shared render core: 12-bit planes -> 10-bit (Y, U, V) 4:2:0 arrays.

    ``l5`` is the raw L5 active area (left, right, top, bottom) or None.
    The raw geometry is validated first; for widths >= 8 the effective right
    margin is max(R, min(R + pad, 8)) (R07, pad = (-w) % 8), widths < 8 keep
    the raw right margin.  Pixels outside the active rectangle run
    color_kernel_row_bypass (only the L2 tone map skipped), inside pixels run
    color_kernel_row; if the effective right margin covers the whole active
    width, interior rows run one full-row bypass.  The chroma downsampler
    then filters the whole 4:4:4 frame.
    """
    h, w = y12.shape
    left, right, top, bottom = _validate_l5(l5, h, w)
    right_eff = _effective_right_margin(w, right)
    y16 = (y12 << 4).astype(U16)
    u16 = _upsample_chroma_12bit_i64(u12)
    v16 = _upsample_chroma_12bit_i64(v12)
    Y = np.empty((h, w), dtype=U16)
    U = np.empty((h, w), dtype=U16)
    V = np.empty((h, w), dtype=U16)
    if left == 0 and right_eff == 0 and top == 0 and bottom == 0:
        for r in range(h):
            Y[r], U[r], V[r] = color_kernel_row(y16[r], u16[r], v16[r], tables)
    else:
        inside_end = w - right_eff
        covered = left >= inside_end
        for r in range(h):
            if r < top or r >= h - bottom or covered:
                Y[r], U[r], V[r] = color_kernel_row_bypass(
                    y16[r], u16[r], v16[r], tables)
            else:
                if left:
                    Y[r, :left], U[r, :left], V[r, :left] = color_kernel_row_bypass(
                        y16[r, :left], u16[r, :left], v16[r, :left], tables)
                Y[r, left:inside_end], U[r, left:inside_end], V[r, left:inside_end] = (
                    color_kernel_row(y16[r, left:inside_end], u16[r, left:inside_end],
                                     v16[r, left:inside_end], tables))
                if right_eff:
                    Y[r, inside_end:], U[r, inside_end:], V[r, inside_end:] = (
                        color_kernel_row_bypass(
                            y16[r, inside_end:], u16[r, inside_end:],
                            v16[r, inside_end:], tables))
    Uo = downsample_chroma_444_to_420(U)
    Vo = downsample_chroma_444_to_420(V)
    return Y, Uo, Vo


def render_frame_12bit(y12, u12, v12, rpu: RpuFrame, tables: KernelTables):
    """Render one native 12-bit YUV420P12 frame to (Y, U, V) 10-bit arrays.

    ``y12``/``u12``/``v12`` are integer planes with values in [0, 4095] and
    any legal even size (minimum 2x2; chroma planes are half size).  Per R02
    the 12-bit Y is shifted left by 4 into the 16-bit intermediate and the
    12-bit chroma enters the integer upsampler directly, without a >>2
    truncation.  ``rpu`` and ``tables`` follow the same contract as
    :func:`render_frame`.
    """
    y12, u12, v12 = _validate_frame_planes(y12, u12, v12, 4095, "12-bit")
    l5 = getattr(rpu, "active_area", None) if rpu is not None else None
    return _render_frame_core(y12, u12, v12, tables, l5)


def render_frame(y10, u10, v10, rpu: RpuFrame, tables: KernelTables):
    """Render one YUV420P10 frame to (Y, U, V) 10-bit arrays.

    ``tables`` must already carry the RPU-derived matrices for *rpu*
    (see :meth:`KernelTables.with_rpu`).  The L1/L2-derived T1/T2/T3 tables
    and the five L2 tone constants come from the kernel-object dump.
    10-bit planes are expanded (<<2) to the 12-bit domain and run through
    the same core as :func:`render_frame_12bit`; the output stays 10-bit.
    """
    y10, u10, v10 = _validate_frame_planes(y10, u10, v10, 1023, "10-bit")
    l5 = getattr(rpu, "active_area", None) if rpu is not None else None
    return _render_frame_core(y10 << 2, u10 << 2, v10 << 2, tables, l5)


def _read_yuv420p10(path, frame_index=0):
    raw = Path(path).read_bytes()
    frame_bytes = 1920 * 1080 * 3 // 2 * 2
    if len(raw) % frame_bytes:
        raise ValueError("input %s is not a whole number of 1920x1080 yuv420p10 frames" % path)
    n = len(raw) // frame_bytes
    if frame_index >= n:
        raise IndexError("frame %d out of range (%d frames)" % (frame_index, n))
    a = np.frombuffer(raw, dtype="<u2", count=frame_bytes // 2, offset=frame_index * frame_bytes)
    y = a[: 1920 * 1080].reshape(1080, 1920)
    u = a[1920 * 1080: 1920 * 1080 + 540 * 960].reshape(540, 960)
    v = a[1920 * 1080 + 540 * 960:].reshape(540, 960)
    return y, u, v


def _write_yuv420p10(path, frames):
    with open(path, "wb") as f:
        for Y, U, V in frames:
            f.write(np.ascontiguousarray(Y, dtype="<u2").tobytes())
            f.write(np.ascontiguousarray(U, dtype="<u2").tobytes())
            f.write(np.ascontiguousarray(V, dtype="<u2").tobytes())


def render_file(
    input_yuv,
    rpu_path,
    output_yuv,
    kobj=None,
    tables=None,
    frames=None,
    check_matrices=False,
    verbose=False,
    cm_params=None,
):
    """Render ``input_yuv`` with the RPU at ``rpu_path`` to ``output_yuv``.

    ``kobj`` is the kernel-object dump for the RPU's L1/L2 (default: the
    embedded baseline ``assets/kobj_baseline.bin``).  ``tables`` may be given
    directly.  The RPU-derived matrices (ycc_to_rgb, rgb_to_lms) are always
    rebuilt from the RPU; the kobj's matrix fields are ignored.  Set
    ``check_matrices=True`` only when the kobj was dumped for the *same* RPU
    (it then asserts the rebuilt matrices equal the kernel object's).
    Every frame uses its own RPU metadata (L1/L2-derived CM parameters,
    ycc_to_rgb/rgb_to_lms matrices and ycc_to_rgb input offsets).  An explicit
    ``cm_params`` capture override is applied once and preserved for all
    frames; otherwise the CM block is recomputed from each frame's RPU.
    """
    rpu_frames = load_rpu(rpu_path)
    if tables is None:
        base_tables = KernelTables.from_kobj(kobj or DEFAULT_KOBJ, rpu=None,
                                             check=False, cm_params=cm_params)
    else:
        base_tables = tables
        if cm_params is not None:
            if isinstance(cm_params, (str, Path)):
                cm_params = CM29Params.from_capture(cm_params)
            base_tables = base_tables.with_cm_params(cm_params)
    raw = Path(input_yuv).read_bytes()
    frame_bytes = 1920 * 1080 * 3 // 2 * 2
    if len(raw) % frame_bytes:
        raise ValueError("input %s is not a whole number of 1920x1080 yuv420p10 frames" % input_yuv)
    n = len(raw) // frame_bytes
    if frames is not None:
        n = min(n, frames)
    if len(rpu_frames) < n:
        raise ValueError("RPU has %d frames but input has %d" % (len(rpu_frames), n))
    out = []
    for i in range(n):
        y, u, v = _read_yuv420p10(input_yuv, i)
        frame_tables = base_tables.with_rpu(rpu_frames[i], check=check_matrices)
        Y, U, V = render_frame(y, u, v, rpu_frames[i], frame_tables)
        out.append((Y, U, V))
        if verbose:
            print("frame %d done" % i, file=sys.stderr)
    _write_yuv420p10(output_yuv, out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("input", help="input raw YUV420P10LE file")
    ap.add_argument("rpu", help="input RPU (.bin) or dovi_tool export JSON")
    ap.add_argument("output", help="output raw YUV420P10LE file")
    ap.add_argument("--kobj", default=None, help="kernel-object dump (default: assets/kobj_baseline.bin)")
    ap.add_argument("--cm-params", default=None,
                    help="CM tone-parameter block (0xE8 bytes, tools/dump_cm_params.py); "
                         "T1/T2/T3 and the tone constants are rebuilt from it in Python")
    ap.add_argument("--frames", type=int, default=None, help="limit number of frames")
    ap.add_argument("--check-matrices", action="store_true",
                    help="verify the rebuilt RPU matrices against the kobj (only valid if the kobj was dumped for the same RPU)")
    args = ap.parse_args(argv)
    tables = KernelTables.from_kobj(args.kobj or DEFAULT_KOBJ, cm_params=args.cm_params)
    render_file(
        args.input,
        args.rpu,
        args.output,
        kobj=args.kobj,
        tables=tables,
        frames=args.frames,
        check_matrices=args.check_matrices,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
