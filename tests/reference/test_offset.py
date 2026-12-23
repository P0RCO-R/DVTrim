#!/usr/bin/env python3
"""Self-contained regression tests for CM 2.9 L2 trim_offset handling.

DEE/1.1.0 legacy test: exercises the DEE reference implementation; the default
DVTrim 1.2.0 engine is cm_offline.


Run with::

    python3 -B tests/reference/test_offset.py

The tests exercise ``compute_cm_params`` / ``build_tone_tables`` from the
sibling ``dee_renderer_cm29.py`` only.  When the research assets
(``dee_renderer_cm29/assets``) are available, the computed CM parameter blocks
are additionally compared bit-for-bit against the captured official blocks.
"""
from __future__ import annotations

import math
import os
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import dee_renderer_cm29 as D  # noqa: E402


def _find_assets():
    env = os.environ.get("DVTRIM_KOBJ")
    candidates = []
    if env:
        candidates.append(Path(env).parent)
    for base in (HERE, *HERE.parents):
        candidates.append(base / "dee_renderer_cm29" / "assets")
        candidates.append(base / "DVTrim" / "dee_renderer_cm29" / "assets")
    for cand in candidates:
        if (cand / "kobj_baseline.bin").is_file() and (cand / "rpu_l2_neutral.bin").is_file():
            return cand
    return None


ASSETS = _find_assets()
L1 = (0, 1229, 3079)
SRC_MIN, SRC_MAX = 7, 3079


def _trims(offset, slope=2048, power=2048, sat=2048):
    return {
        "trim_slope": slope,
        "trim_offset": offset,
        "trim_power": power,
        "trim_chroma_weight": 2048,
        "trim_saturation_gain": sat,
        "ms_weight": 2048,
    }


class OffsetCurveTests(unittest.TestCase):
    def test_nonzero_minimum_uses_full_domain(self):
        p = D.compute_cm_params((12, 1200, 2500), 7, 3079, _trims(2160))
        self.assertEqual(p.curve2[0], np.float32(0.042413373))
        self.assertEqual(p.t1_coef[3], np.float32(0.06569663))

    def test_finite_curve_across_offsets(self):
        for off in (0, 1, 27, 28, 29, 30, 1042, 2047, 2048, 2049, 3061, 4066, 4067):
            p = D.compute_cm_params(L1, SRC_MIN, SRC_MAX, _trims(off))
            self.assertEqual(len(p.t1_coef), 13)
            for v in p.t1_coef:
                self.assertTrue(math.isfinite(float(v)), (off, p.t1_coef))
            for v in p.curve2:
                self.assertTrue(math.isfinite(float(v)), (off, p.curve2))
            t1, t2, t3 = D.build_tone_tables(p)
            for name, tab in (("t1", t1), ("t2", t2), ("t3", t3)):
                self.assertTrue(np.all(np.isfinite(tab)), (off, name))

    def test_top_control_point_at_domain_end(self):
        # For offset 0 the trimmed curve at S[2]=0.7519 is below TPQ0 while
        # trimmed(1.0) is above it: the T1 spline must reach the latter, not
        # collapse to a constant (official output is non-constant there).
        p = D.compute_cm_params(L1, SRC_MIN, SRC_MAX, _trims(0))
        t1, _, _ = D.build_tone_tables(p)
        self.assertGreater(float(t1.max()), float(t1.min()))
        self.assertTrue(0.04 < float(t1.max()) < 0.06, float(t1.max()))

    def test_flat_top_degenerate_uses_raw_trim0(self):
        # Official zero-diff verification (/tmp/dvt-flat-dFAmQ7/run_flat.py):
        # at the flat-top endpoint all clamped control points coincide at
        # TPQ1 and unclamped trim(0) >= TPQ1.  T1 is the constant raw trim(0)
        # (x2 = 0), which changes with the raw offset; radial constants stay
        # finite; T2 keeps the identity curve; non-degenerate controls stay.
        prev = None
        for off in (4068, 4069, 4094, 4095):
            p = D.compute_cm_params(L1, SRC_MIN, SRC_MAX, _trims(off))
            self.assertEqual(len(p.t1_coef), 13)
            self.assertEqual(float(p.t1_coef[2]), 0.0, off)
            for v in (*p.t1_coef, *p.curve2):
                self.assertTrue(math.isfinite(float(v)), (off, v))
            for v in (p.luma_min, p.luma_slope, p.chroma_min, p.chroma_slope):
                self.assertTrue(math.isfinite(float(v)), (off, v))
            self.assertTrue(0.0 <= float(p.luma_min) <= 1.0, off)
            self.assertTrue(0.0 <= float(p.chroma_min) <= 1.0, off)
            self.assertLessEqual(float(p.luma_slope), 0.0, off)
            self.assertLessEqual(float(p.chroma_slope), 0.0, off)
            t1, t2, t3 = D.build_tone_tables(p)
            self.assertTrue(np.all(t1 == t1[0]), off)
            self.assertTrue(np.all(np.isfinite(t1)) and np.all(np.isfinite(t2)), off)
            self.assertGreater(float(t1[0]), float(p.t2_tmax), off)
            self.assertEqual(float(t2[0]), 0.0, off)
            self.assertEqual(float(t2[1023]), 1.0, off)
            if prev is not None:
                self.assertGreater(float(t1[0]), prev, off)
            prev = float(t1[0])
        p4067 = D.compute_cm_params(L1, SRC_MIN, SRC_MAX, _trims(4067))
        t1_4067, _, _ = D.build_tone_tables(p4067)
        self.assertGreater(float(t1_4067.max()), float(t1_4067.min()))
        self.assertNotEqual(float(t1_4067[0]), prev)

    def test_other_degenerate_curve_still_raises(self):
        # Collapse at TPQ0 with unclamped trim(0) < TPQ1 is not the verified
        # flat-top path and must still raise.
        with self.assertRaises(ValueError) as cm:
            D.compute_cm_params(L1, SRC_MIN, SRC_MAX, _trims(0, slope=0, power=0))
        self.assertIn("degenerate", str(cm.exception))

    def test_non_finite_inputs_raise_valueerror(self):
        bad = [
            ((0, float("nan"), 3079), SRC_MIN, SRC_MAX, _trims(2048)),
            ((0, 1229, 3079), float("inf"), SRC_MAX, _trims(2048)),
            ((0, 1229, 3079), SRC_MIN, SRC_MAX, _trims(2048, slope=float("nan"))),
            ((0, 1229, 3079), 0, 0, _trims(2048)),
        ]
        for l1, smin, smax, tr in bad:
            with self.assertRaises(ValueError):
                D.compute_cm_params(l1, smin, smax, tr)

    def test_zero_source_min_pq_generates_finite_tables(self):
        # R12-verified source_min_pq=0 must be accepted and yield finite tables.
        p = D.compute_cm_params(L1, 0, SRC_MAX, _trims(2048))
        self.assertEqual(len(p.t1_coef), 13)
        for v in (*p.t1_coef, *p.curve2):
            self.assertTrue(math.isfinite(float(v)), v)
        t1, t2, t3 = D.build_tone_tables(p)
        for name, tab in (("t1", t1), ("t2", t2), ("t3", t3)):
            self.assertTrue(np.all(np.isfinite(tab)), name)

    def test_source_pq_endpoint_validation(self):
        # Equal, reversed, negative and overflow endpoints must raise ValueError.
        for name, smin, smax in (
            ("equal", 7, 7),
            ("reversed", 3079, 7),
            ("negative_min", -1, 3079),
            ("overflow_max", 7, 4096),
        ):
            with self.subTest(name=name):
                with self.assertRaises(ValueError) as cm:
                    D.compute_cm_params(L1, smin, smax, _trims(2048))
                msg = str(cm.exception)
                self.assertIn("source_min_pq", msg)
                self.assertIn("source_max_pq", msg)
                self.assertIn(str(smin), msg)
                self.assertIn(str(smax), msg)

    def test_upper_source_endpoint_sampled(self):
        # Upper endpoint 4095 is sampled verification only, not a claim over
        # the full source-endpoint range.
        p = D.compute_cm_params(L1, SRC_MIN, 4095, _trims(2048))
        t1, t2, t3 = D.build_tone_tables(p)
        for name, tab in (("t1", t1), ("t2", t2), ("t3", t3)):
            self.assertTrue(np.all(np.isfinite(tab)), name)

    def test_b37_smoothstep_continuity_at_2931_to_2932(self):
        # Regression: s1/s2 must be t=min(1,v or u), t*(2-t).  The old
        # (1-t)*t / 1 branch jumped when u crossed 1, making chroma_min jump
        # from ~0.756 at trim_offset 2931 to 1.0 at 2932.
        c2931 = float(D.compute_cm_params(L1, SRC_MIN, SRC_MAX, _trims(2931)).chroma_min)
        c2932 = float(D.compute_cm_params(L1, SRC_MIN, SRC_MAX, _trims(2932)).chroma_min)
        self.assertLess(abs(c2932 - c2931), 0.01, (c2931, c2932))
        self.assertAlmostEqual(c2931, 0.756118655204773, places=6)
        self.assertAlmostEqual(c2932, 0.755994975566864, places=6)
        self.assertLess(c2932, 0.99)
        prev = float(D.compute_cm_params(L1, SRC_MIN, SRC_MAX, _trims(2925)).chroma_min)
        for off in range(2926, 2941):
            cur = float(D.compute_cm_params(L1, SRC_MIN, SRC_MAX, _trims(off)).chroma_min)
            self.assertLess(abs(cur - prev), 0.01, (off, prev, cur))
            prev = cur

    def test_b37_smoothstep_continuous_across_unit_u(self):
        # At x1=0 (s1=1), x2=1 (s3=1), sat_gain=1 the helper returns s2:
        # smoothstep min(1,u)*(2-min(1,u)) approaches 1 continuously at u=1.
        x0_unit = D._CM_B37_X0 + 1.0 / D._CM_B37_K
        lo = D._cm_b37ed0(x0_unit - 1e-6, 0.0, 1.0, 1.0)
        hi = D._cm_b37ed0(x0_unit + 1e-6, 0.0, 1.0, 1.0)
        self.assertLess(abs(hi - lo), 1e-4, (lo, hi))
        self.assertGreater(lo, 0.999)
        self.assertGreater(hi, 0.999)

    @unittest.skipIf(ASSETS is None, "research assets not found")
    def test_captured_blocks_match(self):
        for name, rpu_name in (
            ("baseline", "rpu_l2_neutral.bin"),
            ("l2", "rpu_l2.bin"),
            ("extra_l2", "rpu_extra_l2.bin"),
            ("extra_l1", "rpu_extra_l1.bin"),
        ):
            cap = D.CM29Params.from_capture(ASSETS / ("cmparams_%s.bin" % name))
            rpu = D.load_rpu(ASSETS / rpu_name)[0]
            got = D.compute_cm_params(rpu.l1_codes, rpu.source_min_pq, rpu.source_max_pq, rpu.trims)
            a = np.asarray(cap.t1_coef, dtype=np.float32)
            b = np.asarray(got.t1_coef, dtype=np.float32)
            self.assertTrue(np.array_equal(a, b), (name, "t1_coef", a, b))
            ca = np.asarray(cap.curve2, dtype=np.float32)
            cb = np.asarray(got.curve2, dtype=np.float32)
            # The captured reference stores a ~4e-14 rounding artefact in
            # curve2 cubic2 for non-neutral L2; all other entries match.
            self.assertTrue(np.array_equal(ca[:12], cb[:12]), (name, "curve2", ca, cb))
            self.assertLessEqual(abs(float(ca[12]) - float(cb[12])), 1e-12)
            for field in ("luma_min", "luma_slope", "chroma_min", "chroma_slope", "sat_gain"):
                self.assertEqual(float(getattr(cap, field)), float(getattr(got, field)), (name, field))


if __name__ == "__main__":
    unittest.main()
