#!/usr/bin/env python3
"""Tests for the native 12-bit reference entry points (R02/R06/R07).

DEE/1.1.0 legacy test: exercises the DEE reference pipeline; the default
DVTrim 1.2.0 engine is cm_offline.


Run with::

    python3 -B tests/reference/test_native12.py

The input-validation and chroma-upsampling tests are self-contained and run
without any research assets.  When the sibling
``dee_renderer_cm29/assets`` directory is available (or ``DVTRIM_KOBJ``
points into it), additional tests cover 12-bit low bits, 10-bit expansion
equivalence, and non-multiple-of-8 widths.  Nothing here writes into the
asset tree.
"""

from __future__ import annotations

import dataclasses
import os
import sys
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError as exc:  # explicit dependency diagnostic
    sys.stderr.write(
        "ERROR: tests/reference/test_native12.py requires numpy (>=1.20). "
        "Original error: %s\n" % (exc,)
    )
    raise SystemExit(2)

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import dee_renderer_cm29 as D  # noqa: E402

UP_H = (22, 94, -524, 2456, 2456, -524, 94, 22)


def _find_assets():
    """Locate the sibling research assets without hard-coding /mnt paths."""
    candidates = []
    env_kobj = os.environ.get("DVTRIM_KOBJ")
    if env_kobj:
        candidates.append(Path(env_kobj).parent)
    for base in (HERE, *HERE.parents):
        candidates.append(base / "dee_renderer_cm29" / "assets")
        candidates.append(base / "DVTrim" / "dee_renderer_cm29" / "assets")
    for cand in candidates:
        if (cand / "kobj_baseline.bin").is_file() and (cand / "rpu_l2_neutral.bin").is_file():
            return cand
    return None


ASSETS = _find_assets()


def _ref_upsample_12bit(u12):
    """Independent scalar implementation of the R06 chroma upsample."""
    u = np.asarray(u12, dtype=np.int64)
    hc, wc = u.shape
    v = np.empty((2 * hc, wc), dtype=np.int64)
    for y in range(2 * hc):
        k = y // 2
        if y % 2 == 0:
            if k == 0:
                v[y] = u[0]
            else:
                v[y] = (3 * u[k] + u[k - 1] + 2) >> 2
        else:
            nxt = u[min(k + 1, hc - 1)]
            v[y] = (3 * u[k] + nxt + 2) >> 2
    out = np.empty((2 * hc, 2 * wc), dtype=np.int64)
    out[:, 0::2] = v
    for y in range(2 * hc):
        for x in range(wc):
            acc = 0
            for i, wt in enumerate(UP_H):
                xx = min(max(x + i - 3, 0), wc - 1)
                acc += wt * int(v[y, xx])
            out[y, 2 * x + 1] = min(max((acc + 2048) >> 12, 0), 4095)
    return (out << 4).astype(np.uint16)


class _ReachedKernel(Exception):
    pass


class _StopTables:
    """Stand-in tables object: validation/upsampling must finish first."""

    @property
    def c(self):
        raise _ReachedKernel()


class UpsampleSelfContainedTest(unittest.TestCase):
    def test_12bit_upsample_matches_independent_reference(self):
        rng = np.random.default_rng(1234)
        for shape in ((1, 1), (1, 2), (2, 1), (2, 3), (3, 2), (5, 4), (4, 7)):
            with self.subTest(shape=shape):
                u12 = rng.integers(0, 4096, size=shape, dtype=np.uint16)
                got = D.upsample_chroma_420_to_444_12bit(u12)
                want = _ref_upsample_12bit(u12)
                self.assertEqual(got.shape, (2 * shape[0], 2 * shape[1]))
                self.assertEqual(got.dtype, np.uint16)
                self.assertTrue(np.array_equal(got, want))
                self.assertTrue(np.all(got <= 65520))
                self.assertTrue(np.all((got.astype(np.int64) % 16) == 0))

    def test_10bit_wrapper_uses_same_12bit_core(self):
        rng = np.random.default_rng(4321)
        for shape in ((1, 1), (2, 3), (5, 4), (4, 7)):
            with self.subTest(shape=shape):
                u10 = rng.integers(0, 1024, size=shape, dtype=np.uint16)
                got10 = D.upsample_chroma_420_to_444(u10)
                got12 = D.upsample_chroma_420_to_444_12bit(u10.astype(np.int64) << 2)
                want = _ref_upsample_12bit(u10.astype(np.int64) << 2)
                self.assertTrue(np.array_equal(got10, got12))
                self.assertTrue(np.array_equal(got10, want))

    def test_12bit_low_bits_are_not_truncated(self):
        u12 = np.array([[3, 7, 11, 2]], dtype=np.uint16)
        cleared = (u12.astype(np.int64) & ~3).astype(np.uint16)
        got = D.upsample_chroma_420_to_444_12bit(u12)
        got_cleared = D.upsample_chroma_420_to_444_12bit(cleared)
        self.assertFalse(np.array_equal(got, got_cleared))
        self.assertTrue(np.array_equal(got, _ref_upsample_12bit(u12)))

    def test_single_chroma_sample_for_2x2_frame(self):
        for value in (0, 1, 3, 1023, 1024, 3001, 4095):
            with self.subTest(value=value):
                got = D.upsample_chroma_420_to_444_12bit(
                    np.array([[value]], dtype=np.uint16))
                self.assertEqual(got.shape, (2, 2))
                self.assertTrue(np.all(got == value << 4))

    def test_upsample_rejects_invalid_inputs(self):
        bad_10 = (
            np.zeros((2,), dtype=np.uint16),
            np.zeros((1, 2, 3), dtype=np.uint16),
            np.zeros((0, 2), dtype=np.uint16),
            np.zeros((2, 0), dtype=np.uint16),
            np.zeros((2, 2), dtype=np.float32),
            np.zeros((2, 2), dtype=np.bool_),
            np.array([[1024]], dtype=np.uint16),
            np.array([[-1]], dtype=np.int32),
        )
        for arr in bad_10:
            with self.subTest(api="10bit", shape=arr.shape, dtype=arr.dtype):
                with self.assertRaises(ValueError):
                    D.upsample_chroma_420_to_444(arr)
        bad_12 = (
            np.zeros((2,), dtype=np.uint16),
            np.zeros((1, 2, 3), dtype=np.uint16),
            np.zeros((0, 2), dtype=np.uint16),
            np.zeros((2, 2), dtype=np.float32),
            np.zeros((2, 2), dtype=np.bool_),
            np.array([[4096]], dtype=np.uint16),
            np.array([[-1]], dtype=np.int32),
        )
        for arr in bad_12:
            with self.subTest(api="12bit", shape=arr.shape, dtype=arr.dtype):
                with self.assertRaises(ValueError):
                    D.upsample_chroma_420_to_444_12bit(arr)


class RenderValidationSelfContainedTest(unittest.TestCase):
    def _valid12(self, h=2, w=2):
        y = np.zeros((h, w), dtype=np.uint16)
        u = np.zeros((h // 2, w // 2), dtype=np.uint16)
        v = np.zeros((h // 2, w // 2), dtype=np.uint16)
        return y, u, v

    def test_valid_even_sizes_reach_kernel_including_2x2_and_non8_width(self):
        for h, w in ((2, 2), (2, 6), (6, 2), (6, 14), (8, 18)):
            with self.subTest(entry="12bit", h=h, w=w):
                y, u, v = self._valid12(h, w)
                with self.assertRaises(_ReachedKernel):
                    D.render_frame_12bit(y, u, v, None, _StopTables())
            with self.subTest(entry="10bit", h=h, w=w):
                y, u, v = self._valid12(h, w)
                with self.assertRaises(_ReachedKernel):
                    D.render_frame(y, u, v, None, _StopTables())

    def test_12bit_validation_rejects_bad_inputs(self):
        ok = self._valid12(4, 4)
        cases = {
            "odd_width": (np.zeros((2, 3), np.uint16),
                          np.zeros((1, 1), np.uint16), np.zeros((1, 1), np.uint16)),
            "odd_height": (np.zeros((3, 2), np.uint16),
                           np.zeros((1, 1), np.uint16), np.zeros((1, 1), np.uint16)),
            "too_small": (np.zeros((1, 1), np.uint16),
                          np.zeros((1, 1), np.uint16), np.zeros((1, 1), np.uint16)),
            "empty": (np.zeros((0, 0), np.uint16),
                      np.zeros((0, 0), np.uint16), np.zeros((0, 0), np.uint16)),
            "chroma_u_shape": (ok[0], np.zeros((2, 1), np.uint16), ok[2]),
            "chroma_v_shape": (ok[0], ok[1], np.zeros((1, 2), np.uint16)),
            "y_1d": (np.zeros((4,), np.uint16), ok[1], ok[2]),
            "u_3d": (ok[0], np.zeros((2, 2, 1), np.uint16), ok[2]),
            "y_float": (np.zeros((4, 4), np.float32), ok[1], ok[2]),
            "v_bool": (ok[0], ok[1], np.zeros((2, 2), np.bool_)),
        }
        for name, (y, u, v) in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(ValueError):
                    D.render_frame_12bit(y, u, v, None, _StopTables())
        for name, idx in (("y", 0), ("u", 1), ("v", 2)):
            for value in (-1, 4096):
                with self.subTest(case="%s_range_%d" % (name, value)):
                    planes = [p.copy() for p in ok]
                    dtype = np.int32 if value < 0 else np.uint16
                    planes[idx] = planes[idx].astype(dtype)
                    planes[idx][0, 0] = value
                    with self.assertRaises(ValueError):
                        D.render_frame_12bit(*planes, None, _StopTables())

    def test_10bit_validation_rejects_bad_inputs(self):
        ok = self._valid12(4, 4)
        cases = {
            "odd_width": (np.zeros((2, 3), np.uint16),
                          np.zeros((1, 1), np.uint16), np.zeros((1, 1), np.uint16)),
            "odd_height": (np.zeros((3, 2), np.uint16),
                           np.zeros((1, 1), np.uint16), np.zeros((1, 1), np.uint16)),
            "too_small": (np.zeros((1, 1), np.uint16),
                          np.zeros((1, 1), np.uint16), np.zeros((1, 1), np.uint16)),
            "chroma_u_shape": (ok[0], np.zeros((2, 1), np.uint16), ok[2]),
            "y_float": (np.zeros((4, 4), np.float32), ok[1], ok[2]),
        }
        for name, (y, u, v) in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(ValueError):
                    D.render_frame(y, u, v, None, _StopTables())
        for name, idx in (("y", 0), ("u", 1), ("v", 2)):
            for value in (-1, 1024):
                with self.subTest(case="%s_range_%d" % (name, value)):
                    planes = [p.copy() for p in ok]
                    dtype = np.int32 if value < 0 else np.uint16
                    planes[idx] = planes[idx].astype(dtype)
                    planes[idx][0, 0] = value
                    with self.assertRaises(ValueError):
                        D.render_frame(*planes, None, _StopTables())


def _make_frame10(h, w):
    """Deterministic 10-bit synthetic 4:2:0 frame for any even h, w >= 2."""
    xs = np.arange(w, dtype=np.int64)[None, :]
    ys = np.arange(h, dtype=np.int64)[:, None]
    y = 448 + (xs * 160) // max(w - 1, 1) + (ys * 64) // max(h - 1, 1)
    xc = np.arange(w // 2, dtype=np.int64)[None, :]
    yc = np.arange(h // 2, dtype=np.int64)[:, None]
    u = 384 + (xc * 200) // max(w // 2 - 1, 1) + (yc * 80) // max(h // 2 - 1, 1)
    v = 640 - (xc * 180) // max(w // 2 - 1, 1) + (yc * 60) // max(h // 2 - 1, 1)
    return y.astype(np.uint16), u.astype(np.uint16), v.astype(np.uint16)


@unittest.skipUnless(ASSETS is not None, "research assets not found")
class Native12AssetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kobj = ASSETS / "kobj_baseline.bin"
        cls.rpu_path = ASSETS / "rpu_l2_neutral.bin"
        cls.rpu = D.load_rpu(cls.rpu_path)[0]
        cls.tables = D.KernelTables.from_kobj(cls.kobj, rpu=cls.rpu, check=True)

    def _render_manual_12bit(self, y12, u12, v12, l5=None):
        h, w = y12.shape
        left, right, top, bottom = (0, 0, 0, 0) if l5 is None else tuple(l5)
        reff = right if w < 8 else max(right, min(right + (-w) % 8, 8))
        y16 = (y12.astype(np.uint16) << 4)
        u16 = D.upsample_chroma_420_to_444_12bit(u12)
        v16 = D.upsample_chroma_420_to_444_12bit(v12)
        Y = np.empty((h, w), dtype=np.uint16)
        U = np.empty((h, w), dtype=np.uint16)
        V = np.empty((h, w), dtype=np.uint16)
        inside_end = w - reff
        covered = left >= inside_end
        for r in range(h):
            if r < top or r >= h - bottom or covered:
                Y[r], U[r], V[r] = D.color_kernel_row_bypass(
                    y16[r], u16[r], v16[r], self.tables)
            else:
                if left:
                    Y[r, :left], U[r, :left], V[r, :left] = D.color_kernel_row_bypass(
                        y16[r, :left], u16[r, :left], v16[r, :left], self.tables)
                Y[r, left:inside_end], U[r, left:inside_end], V[r, left:inside_end] = (
                    D.color_kernel_row(y16[r, left:inside_end], u16[r, left:inside_end],
                                       v16[r, left:inside_end], self.tables))
                if reff:
                    Y[r, inside_end:], U[r, inside_end:], V[r, inside_end:] = (
                        D.color_kernel_row_bypass(
                            y16[r, inside_end:], u16[r, inside_end:],
                            v16[r, inside_end:], self.tables))
        return Y, D.downsample_chroma_444_to_420(U), D.downsample_chroma_444_to_420(V)

    def test_10bit_expansion_matches_12bit_entry_and_original_pipeline(self):
        for h, w in ((2, 2), (6, 14), (4, 6)):
            with self.subTest(h=h, w=w):
                y10, u10, v10 = _make_frame10(h, w)
                got10 = D.render_frame(y10, u10, v10, self.rpu, self.tables)
                got12 = D.render_frame_12bit(
                    (y10.astype(np.uint16) << 2),
                    (u10.astype(np.uint16) << 2),
                    (v10.astype(np.uint16) << 2),
                    self.rpu, self.tables)
                self.assertEqual(len(got10), 3)
                self.assertEqual(got10[0].shape, (h, w))
                self.assertEqual(got10[1].shape, (h // 2, w // 2))
                self.assertEqual(got10[2].shape, (h // 2, w // 2))
                for a, b in zip(got10, got12):
                    self.assertEqual(a.dtype, np.uint16)
                    self.assertTrue(np.array_equal(a, b))
                    self.assertTrue(int(a.max()) <= 1023)
                # Original 10-bit path semantics: <<6 for Y and upsample(<<2).
                y16 = (y10.astype(np.uint16) << 6)
                u16 = D.upsample_chroma_420_to_444(u10)
                v16 = D.upsample_chroma_420_to_444(v10)
                Y = np.empty((h, w), dtype=np.uint16)
                U = np.empty((h, w), dtype=np.uint16)
                V = np.empty((h, w), dtype=np.uint16)
                # R07: widths >= 8 bypass the tone map on the tail pad columns.
                tail = (-w) % 8 if w >= 8 else 0
                for r in range(h):
                    Y[r], U[r], V[r] = D.color_kernel_row(
                        y16[r], u16[r], v16[r], self.tables)
                    if tail:
                        Y[r, w - tail:], U[r, w - tail:], V[r, w - tail:] = (
                            D.color_kernel_row_bypass(
                                y16[r, w - tail:], u16[r, w - tail:],
                                v16[r, w - tail:], self.tables))
                want = (Y, D.downsample_chroma_444_to_420(U),
                        D.downsample_chroma_444_to_420(V))
                for a, b in zip(got10, want):
                    self.assertTrue(np.array_equal(a, b))

    def test_12bit_low_bits_affect_output(self):
        h, w = 8, 16
        y10, u10, v10 = _make_frame10(h, w)
        base = (y10.astype(np.uint16) << 2,
                u10.astype(np.uint16) << 2,
                v10.astype(np.uint16) << 2)
        out_base = D.render_frame_12bit(*base, self.rpu, self.tables)
        for name, idx in (("Y", 0), ("U", 1), ("V", 2)):
            with self.subTest(plane=name):
                planes = [p.copy() for p in base]
                p = planes[idx]
                planes[idx] = p + 1  # low two bits now nonzero
                out_low = D.render_frame_12bit(*planes, self.rpu, self.tables)
                differs = any(not np.array_equal(a, b)
                              for a, b in zip(out_base, out_low))
                self.assertTrue(differs, "%s low bit was ignored" % name)
                # Must also match the explicit 12-bit pipeline.
                man = self._render_manual_12bit(*planes)
                for a, b in zip(out_low, man):
                    self.assertTrue(np.array_equal(a, b))

    def test_non_multiple_of_8_widths_and_2x2(self):
        for h, w in ((2, 2), (2, 6), (4, 10), (6, 14), (8, 18)):
            with self.subTest(h=h, w=w):
                y10, u10, v10 = _make_frame10(h, w)
                y12 = (y10.astype(np.uint16) << 2) | 1
                u12 = (u10.astype(np.uint16) << 2) | 1
                v12 = (v10.astype(np.uint16) << 2) | 1
                got = D.render_frame_12bit(y12, u12, v12, self.rpu, self.tables)
                self.assertEqual(got[0].shape, (h, w))
                self.assertEqual(got[1].shape, (h // 2, w // 2))
                self.assertEqual(got[2].shape, (h // 2, w // 2))
                for a in got:
                    self.assertEqual(a.dtype, np.uint16)
                    self.assertTrue(int(a.max()) <= 1023)
                man = self._render_manual_12bit(y12, u12, v12)
                for a, b in zip(got, man):
                    self.assertTrue(np.array_equal(a, b))
                got10 = D.render_frame(y10, u10, v10, self.rpu, self.tables)
                got12_exp = D.render_frame_12bit(
                    (y10.astype(np.uint16) << 2),
                    (u10.astype(np.uint16) << 2),
                    (v10.astype(np.uint16) << 2), self.rpu, self.tables)
                for a, b in zip(got10, got12_exp):
                    self.assertTrue(np.array_equal(a, b))

    def test_r07_tail_bypass_widths_margins_narrow_and_no_l5(self):
        narrow = {
            130: [(124, 0, 1, 1), (125, 0, 1, 1), (122, 6, 1, 1), (123, 6, 1, 1)],
            132: [(124, 3, 1, 1), (125, 3, 1, 1)],
            134: [(125, 7, 1, 1), (126, 7, 1, 1)],
            136: [(123, 12, 1, 1), (1, 133, 1, 1), (0, 135, 1, 1)],
        }
        for w in (130, 132, 134, 136):
            h = 8
            y10, u10, v10 = _make_frame10(h, w)
            y12 = (y10.astype(np.uint16) << 2)
            u12 = (u10.astype(np.uint16) << 2)
            v12 = (v10.astype(np.uint16) << 2)
            cases = [None, (0, 0, 0, 0)]
            cases += [(1, r, 1, 1) for r in (0, 1, 3, 7, 8, 12)]
            cases += narrow[w]
            for l5 in cases:
                with self.subTest(w=w, l5=l5):
                    fr = dataclasses.replace(self.rpu, active_area=l5)
                    got = D.render_frame_12bit(y12, u12, v12, fr, self.tables)
                    want = self._render_manual_12bit(y12, u12, v12, l5)
                    for a, b in zip(got, want):
                        self.assertTrue(np.array_equal(a, b))
                    if l5 is None or not any(l5):
                        reff = (-w) % 8 if w >= 8 else 0
                        y16 = (y12.astype(np.uint16) << 4)
                        u16 = D.upsample_chroma_420_to_444_12bit(u12)
                        v16 = D.upsample_chroma_420_to_444_12bit(v12)
                        r = h // 2
                        row_y = D.color_kernel_row(y16[r], u16[r], v16[r], self.tables)[0]
                        byp_y = D.color_kernel_row_bypass(
                            y16[r], u16[r], v16[r], self.tables)[0]
                        self.assertTrue(np.array_equal(got[0][r, :w - reff], row_y[:w - reff]))
                        self.assertTrue(np.array_equal(got[0][r, w - reff:], byp_y[w - reff:]))

    def test_non8_width_right_edge_chroma_column_is_used(self):
        h, w = 6, 14
        y10, u10, v10 = _make_frame10(h, w)
        y12 = (y10.astype(np.uint16) << 2)
        u12 = (u10.astype(np.uint16) << 2)
        v12 = (v10.astype(np.uint16) << 2)
        base = D.render_frame_12bit(y12, u12, v12, self.rpu, self.tables)
        u_mod = u12.copy()
        u_mod[:, -1] = u_mod[:, -1] + 4
        mod = D.render_frame_12bit(y12, u_mod, v12, self.rpu, self.tables)
        self.assertTrue(any(not np.array_equal(a, b) for a, b in zip(base, mod)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
