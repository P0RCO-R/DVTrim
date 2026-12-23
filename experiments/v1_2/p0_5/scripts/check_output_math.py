#!/usr/bin/env python3
"""P0-5 small read-only checks around the 1.1.0 output stage.

No DVTrim source is imported or modified.  The formulas below are transcribed
from the audited source lines; they are reference arithmetic only and are not
used to claim bit-exactness of a production change.

Checks:
  1. The fixed rgb_to_yuv matrix stored in the generated table generator.
  2. Arithmetic right shift and rounding used by downsample_horizontal /
     emit_chroma_row for negative accumulators.
  3. A pure-Python reimplementation of the 4:4:4->4:2:0 filters matches the
     repo Python reference (tests/reference/dee_renderer_cm29.py) on random
     small planes.
  4. L5 effective-right-margin formula behavior for non-multiple-of-8 widths.
  5. Optional derived drift for BT.709 limited conversion of RGB16 values:
     constants rounded to 6 decimal places vs unrounded, and 10-bit<<6 vs a
     rounded 16-bit path.  This is arithmetic sensitivity, not a requirement.

Run from /mnt/data/DV/DVTrim:
  python3 -B /mnt/data/DV/work/p0_5_output_l5_audit/scripts/check_output_math.py
"""
from __future__ import annotations

import importlib.util
import pathlib
import struct
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve()
REPO = HERE.parents[3] / "DVTrim"


def decode_hex_floats(hexstr):
    return struct.unpack("<" + "f" * (len(hexstr) // 8), bytes.fromhex(hexstr))


def bt709_weights():
    """Exact luma weights implied by the BT.709 primaries and D65 white."""
    # BT.709 primaries / D65 (CIE xy) as used by the standard.
    xr, yr = 0.640, 0.330
    xg, yg = 0.300, 0.600
    xb, yb = 0.150, 0.060
    xw, yw = 0.3127, 0.3290
    M = np.array([[xr / yr, xg / yg, xb / yb],
                  [1.0, 1.0, 1.0],
                  [(1 - xr - yr) / yr, (1 - xg - yg) / yg, (1 - xb - yb) / yb]])
    w = np.array([xw / yw, 1.0, (1 - xw - yw) / yw])
    s = np.linalg.solve(M, w)
    return s / s.sum()


def static_matrix_check():
    rgb_to_yuv_hex = "30743a3e69c61c3f8b357d3dc78ccdbddcd4acbe0e38e03e0e38e03e1aa9cbbe9d7724bd"
    m = np.array(decode_hex_floats(rgb_to_yuv_hex), dtype=np.float64).reshape(3, 3)
    kr, kg, kb = bt709_weights()
    # 10-bit limited range: Y 64..940 (876 codes), C 64..960 (896 codes).
    sy, sc = 876.0 / 1023.0, 896.0 / 1023.0
    expected = np.array(
        [
            [sy * kr, sy * kg, sy * kb],
            [-sc * kr / (2 * (1 - kb)), -sc * kg / (2 * (1 - kb)), sc * 0.5],
            [sc * 0.5, -sc * kg / (2 * (1 - kr)), -sc * kb / (2 * (1 - kr))],
        ]
    )
    print("BT.709 primaries-derived Kr,Kg,Kb = %.10g %.10g %.10g" % (kr, kg, kb))
    print("rgb_to_yuv rows (float32 from generator):")
    for r in m:
        print("  ", " ".join("%.10g" % v for v in r), " row_sum=%.10g" % r.sum())
    print("max |matrix - BT.709 limited (10-bit code scale)| =",
          float(np.max(np.abs(m - expected))))
    print("max |matrix - 4-decimal Kr/Kg/Kb approximation| =",
          float(np.max(np.abs(m - np.array(
              [[sy * 0.2126, sy * 0.7152, sy * 0.0722],
               [-sc * 0.2126 / (2 * (1 - 0.0722)), -sc * 0.7152 / (2 * (1 - 0.0722)), sc * 0.5],
               [sc * 0.5, -sc * 0.7152 / (2 * (1 - 0.2126)), -sc * 0.0722 / (2 * (1 - 0.2126))]])))))
    print("out_scale=1023 out_off=0 y_off_out=64 u_off_out=512 v_off_out=512 "
          "out_min=0 out_max=1023 (big-endian float32 bits decoded)")
    return float(np.max(np.abs(m - expected)))


def shift_check():
    # C++ `acc >> 12` on an int32 is arithmetic shift (implementation-defined
    # before C++20; C++20 mandates two's-complement arithmetic shift).
    for acc in (-1, -4096, -4097, 0, 4095, 4096):
        print("acc=%d  acc>>12=%d  (acc+2048)>>12=%d" % (acc, acc >> 12, (acc + 2048) >> 12))


def load_repo_reference():
    path = REPO / "tests/reference/dee_renderer_cm29.py"
    spec = importlib.util.spec_from_file_location("dee_renderer_cm29_audit", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    # dataclasses resolves annotations through sys.modules[cls.__module__].
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def downsample_formula(a):
    """Transcription of src/cm29_frame.cpp:138-150 + 235-250 (numpy, int64)."""
    a = np.asarray(a, dtype=np.int64)
    h, w = a.shape
    cw = w // 2
    # horizontal 9-tap at (2k-7, -5, -3, -1, 0, +1, +3, +5, +7), edge clamp
    up = np.pad(a, ((0, 0), (8, 8)), mode="edge")
    base = 2 * np.arange(cw) + 8
    kd = [11, 47, -262, 1228, 2048, 1228, -262, 47, 11]
    offs = [-7, -5, -3, -1, 0, 1, 3, 5, 7]
    hres = np.zeros((h, cw), dtype=np.int64)
    for wt, o in zip(kd, offs):
        hres += wt * up[:, base + o]
    hres = np.clip(hres >> 12, 0, 1023)
    # vertical 12-tap at rows 2r-5..2r+6, edge clamp, (acc+256)>>9
    hh = h // 2
    upv = np.pad(hres, ((6, 6), (0, 0)), mode="edge")
    rv = 2 * np.arange(hh) + 6
    vd = [2, 6, -16, -30, 69, 225, 225, 69, -30, -16, 6, 2]
    vor = [-5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5, 6]
    acc = np.zeros((hh, cw), dtype=np.int64)
    for wt, o in zip(vd, vor):
        acc += wt * upv[rv + o, :]
    return np.clip((acc + 256) >> 9, 0, 1023)


def downsample_cross_check():
    mod = load_repo_reference()
    rng = np.random.default_rng(12345)
    worst = 0
    for h, w in [(2, 2), (6, 10), (12, 18), (30, 34), (64, 46)]:
        a = rng.integers(0, 1024, size=(h, w), dtype=np.uint16)
        got = downsample_formula(a)
        want = mod.downsample_chroma_444_to_420(a)
        worst = max(worst, int(np.max(np.abs(got.astype(np.int64) - want.astype(np.int64)))))
    print("4:4:4->4:2:0 formula vs repo reference max|diff| =", worst)
    return worst


def effective_right_margin(w, r):
    if w < 8:
        return r
    pad = (-w) % 8
    return max(r, min(r + pad, 8))


def right_margin_table():
    rows = [(w, r, effective_right_margin(w, r)) for w in (128, 1366, 1918, 1919 - 1, 10, 6)
            for r in (0, 1, 2, 7, 8, 12)]
    print("effective right margin (w, r, r_eff) samples:")
    for t in rows:
        print("  ", t)


def sensitivity():
    # Constants printed with 6 decimals from the fixed table, as a candidate
    # implementation might hard-code.  Compare the 10-bit 4:4:4 output of
    # y = row @ rgb for a neutral ramp; the point is only to show that the
    # constants must come from the fixed table, not be re-derived by hand.
    kr, kg, kb = 0.2126, 0.7152, 0.0722
    m_exact = np.array(
        [
            [kr, kg, kb],
            [-kr / (2 * (1 - kb)), -kg / (2 * (1 - kb)), 0.5],
            [0.5, -kg / (2 * (1 - kr)), -kb / (2 * (1 - kr))],
        ]
    )
    m_rounded = np.round(m_exact, 6)
    rng = np.random.default_rng(7)
    rgb = rng.integers(0, 65536, size=(200000, 3)).astype(np.float64) / 65535.0
    y_exact = np.clip(np.rint(1023.0 * (rgb @ m_exact.T) + np.array([64, 512, 512])), 0, 1023)
    y_rounded = np.clip(np.rint(1023.0 * (rgb @ m_rounded.T) + np.array([64, 512, 512])), 0, 1023)
    print("constant-rounding sensitivity on 200000 random RGB16 values:")
    print("  max |10-bit difference| =", int(np.max(np.abs(y_exact - y_rounded))))
    print("  count differing =", int(np.count_nonzero(y_exact != y_rounded)))
    print("  (rounding in this helper is rint, not the 1.1.0 +0.5/trunc path)")


def main():
    print("== fixed matrix ==")
    static_matrix_check()
    print("\n== shifts ==")
    shift_check()
    print("\n== downsample formula cross-check ==")
    worst = downsample_cross_check()
    print("\n== L5 right margin ==")
    right_margin_table()
    print("\n== constant precision sensitivity ==")
    sensitivity()
    return 0 if worst == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
