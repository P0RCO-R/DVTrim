#!/usr/bin/env python3
"""Independent unittest suite for the fixed CM 2.9 Python reference copy.

DEE/1.1.0 legacy test: exercises the DEE reference implementation; the default
DVTrim 1.2.0 engine is cm_offline.


Run with::

    python3 -B tests/reference/test_reference_cm29.py

The tests read the sibling research assets (``dee_renderer_cm29/assets``)
read-only and write every generated RPU/input/output file into a temporary
directory.  ``DVTRIM_KOBJ`` may be used to point at another kernel-object
dump; nothing here writes into the asset tree.
"""

from __future__ import annotations

import copy
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError as exc:  # explicit dependency diagnostic
    sys.stderr.write(
        "ERROR: tests/reference/test_reference_cm29.py 需要 numpy (>=1.20)。\n"
        "请先安装依赖（例如 `pip install numpy` 或使用项目 requirements.txt），"
        "再以 `python3 -B` 运行。原始错误: %s\n" % (exc,)
    )
    raise SystemExit(2)

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import dee_renderer_cm29 as D  # noqa: E402

W, H = 1920, 1080
FRAME_BYTES = W * H * 3 // 2 * 2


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
if ASSETS is None:
    raise unittest.SkipTest(
        "未找到外部同级研究资产 dee_renderer_cm29/assets（需要 kobj_baseline.bin、"
        "rpu_l2_neutral.bin 等）；请将 dee_renderer_cm29 放在仓库同级目录，"
        "或用环境变量 DVTRIM_KOBJ 指向 kobj_baseline.bin。"
    )

KOBJ = ASSETS / "kobj_baseline.bin"
RPU_NEUTRAL = ASSETS / "rpu_l2_neutral.bin"
CMPARAMS_BASELINE = ASSETS / "cmparams_baseline.bin"
INPUT_YUV = ASSETS / "colorpatches.yuv"


def _make_gradient_frame():
    xs = np.arange(W, dtype=np.int32)[None, :]
    ys = np.arange(H, dtype=np.int32)[:, None]
    Y = (448 + (xs * 160) // (W - 1) + (ys * 64) // (H - 1)).astype("<u2")
    xc = np.arange(W // 2, dtype=np.int32)[None, :]
    yc = np.arange(H // 2, dtype=np.int32)[:, None]
    U = (384 + (xc * 200) // (W // 2 - 1) + (yc * 80) // (H // 2 - 1)).astype("<u2")
    V = (640 - (xc * 180) // (W // 2 - 1) + (yc * 60) // (H // 2 - 1)).astype("<u2")
    return Y, U, V


def _write_yuv(path, frames):
    with open(path, "wb") as f:
        for Y, U, V in frames:
            f.write(np.ascontiguousarray(Y, dtype="<u2").tobytes())
            f.write(np.ascontiguousarray(U, dtype="<u2").tobytes())
            f.write(np.ascontiguousarray(V, dtype="<u2").tobytes())


def _read_yuv(path):
    raw = Path(path).read_bytes()
    assert len(raw) == FRAME_BYTES, (str(path), len(raw))
    a = np.frombuffer(raw, dtype="<u2")
    n = W * H
    m = (W // 2) * (H // 2)
    return (a[:n].reshape(H, W).copy(),
            a[n:n + m].reshape(H // 2, W // 2).copy(),
            a[n + m:].reshape(H // 2, W // 2).copy())


def _frames_equal(a, b):
    return all(np.array_equal(x, y) for x, y in zip(a, b))


def _f32bits(v):
    return tuple(int(x) for x in np.asarray(v, dtype=np.float32).reshape(-1).view(np.uint32))


def _base_export_row():
    """Build one dovi_tool-export-style JSON row from the neutral binary RPU."""
    fr = D.load_rpu(RPU_NEUTRAL)[0]
    dm = {
        "source_min_pq": fr.source_min_pq,
        "source_max_pq": fr.source_max_pq,
        "source_diagonal": fr.source_diagonal,
        "cmv29_metadata": {
            "ext_metadata_blocks": [
                {"Level1": dict(fr.l1)},
                {"Level2": dict(fr.l2)},
            ]
        },
    }
    for k in range(9):
        dm["ycc_to_rgb_coef%d" % k] = fr.ycc_to_rgb[k]
        dm["rgb_to_lms_coef%d" % k] = fr.rgb_to_lms[k]
    for k in range(3):
        dm["ycc_to_rgb_offset%d" % k] = fr.ycc_to_rgb_offset[k]
    return {"vdr_dm_data": dm}


def _row_with_edit(row, level, key, value):
    out = copy.deepcopy(row)
    blocks = out["vdr_dm_data"]["cmv29_metadata"]["ext_metadata_blocks"]
    if level == "L1":
        next(b["Level1"] for b in blocks if "Level1" in b)[key] = value
    elif level == "L2":
        next(b["Level2"] for b in blocks if "Level2" in b)[key] = value
    elif level == "source":
        out["vdr_dm_data"][key] = value
    elif level == "offset":
        out["vdr_dm_data"][key] = value
    else:
        raise ValueError(level)
    return out


# --- minimal binary RPU offset patcher (fixed-width DM fields + CRC) --------

def _unescape_rbsp(data):
    out = bytearray()
    i, n = 0, len(data)
    while i < n:
        if i + 2 < n and data[i] == 0 and data[i + 1] == 0 and data[i + 2] == 3:
            out += b"\x00\x00"
            i += 3
        else:
            out.append(data[i])
            i += 1
    return bytes(out)


def _escape_rbsp(data):
    out = bytearray()
    zeros = 0
    for b in data:
        if zeros >= 2 and b < 4:
            out.append(3)
            zeros = 0
        out.append(b)
        zeros = zeros + 1 if b == 0 else 0
    return bytes(out)


def _crc32_mpeg2(data):
    crc = 0xFFFFFFFF
    for b in data:
        crc ^= b << 24
        for _ in range(8):
            if crc & 0x80000000:
                crc = ((crc << 1) ^ 0x04C11DB7) & 0xFFFFFFFF
            else:
                crc = (crc << 1) & 0xFFFFFFFF
    return crc


class _BitReader:
    def __init__(self, data):
        self.data = data
        self.pos = 0
        self.nbits = len(data) * 8

    def get(self, n):
        v = 0
        for _ in range(n):
            byte = self.data[self.pos >> 3]
            v = (v << 1) | ((byte >> (7 - (self.pos & 7))) & 1)
            self.pos += 1
        return v

    def ue(self):
        z = 0
        while self.get(1) == 0:
            z += 1
        return (1 << z) - 1 + (self.get(z) if z else 0)

    def se(self):
        v = self.ue()
        return (v + 1) // 2 if (v & 1) else -(v // 2)

    def align(self):
        self.pos = (self.pos + 7) & ~7


def _skip_mapping(r, h):
    r.ue(); r.ue(); r.ue()
    bl_depth = h.get("bl_bit_depth_minus8", 2) + 8
    curves = []
    for _ in range(3):
        n = r.ue()
        for _ in range(n + 2):
            r.get(bl_depth)
        curves.append(n)
    r.ue(); r.ue()
    denom_len = h.get("coefficient_log2_denom", 23) if h.get("coefficient_data_type", 0) == 0 else 32
    for c in range(3):
        for _ in range(curves[c] + 1):
            r.ue()
            order = r.ue()
            if order == 0:
                r.get(1)
            for _j in range(order + 2):
                if h.get("coefficient_data_type", 0) == 0:
                    r.se()
                r.get(denom_len)


def _offset_bit_positions(rbsp):
    """Return bit positions of the 3x32-bit ycc_to_rgb_offset fields."""
    r = _BitReader(rbsp)
    h = {}
    if r.get(8) != 25:
        raise ValueError("bad rpu_nal_prefix")
    r.get(6)
    h["rpu_format"] = r.get(11)
    r.get(4); r.get(4)
    if r.get(1):
        r.get(1)
        h["coefficient_data_type"] = r.get(2)
        if h["coefficient_data_type"] == 0:
            r.ue()
        r.get(2); r.get(1)
        if h["rpu_format"] & 0x700 == 0:
            h["bl_bit_depth_minus8"] = r.ue()
            r.ue(); r.ue()
            r.get(1); r.get(3); r.get(1); r.get(1)
    dm_present = r.get(1)
    use_prev = r.get(1)
    if use_prev:
        r.ue()
    if not use_prev:
        _skip_mapping(r, h)
    if not dm_present:
        raise ValueError("RPU frame has no DM metadata")
    r.ue(); r.ue(); r.ue()          # affected/current id, scene_refresh_flag
    for _ in range(9):
        r.get(16)                   # ycc_to_rgb_coef[0..8]
    start = r.pos
    return start


def _patch_binary_rpu_offsets(src_path, dst_path, offsets):
    """Patch all frames' ycc_to_rgb_offset0..2 and recompute CRC32/MPEG-2."""
    if len(offsets) != 3:
        raise ValueError("need 3 offsets")
    data = Path(src_path).read_bytes()
    starts = []
    idx = 0
    while True:
        p = data.find(b"\x00\x00\x00\x01", idx)
        if p < 0:
            break
        starts.append(p)
        idx = p + 4
    if not starts or starts[0] != 0:
        raise ValueError("expected Annex-B start codes")
    out = bytearray()
    for k, s in enumerate(starts):
        e = starts[k + 1] if k + 1 < len(starts) else len(data)
        nal = data[s + 4:e]
        rbsp = bytearray(_unescape_rbsp(nal))
        if rbsp[-1] != 0x80:
            raise ValueError("unexpected trailing byte 0x%02x" % rbsp[-1])
        body = rbsp[:-5]
        bitpos = _offset_bit_positions(bytes(body))
        bits = "".join(f"{b:08b}" for b in body)
        newbits = "".join(f"{int(v) & 0xFFFFFFFF:032b}" for v in offsets)
        bits = bits[:bitpos] + newbits + bits[bitpos + 96:]
        body = bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))
        crc = _crc32_mpeg2(body[1:])
        new_rbsp = body + crc.to_bytes(4, "big") + b"\x80"
        out += b"\x00\x00\x00\x01" + _escape_rbsp(new_rbsp)
    Path(dst_path).write_bytes(bytes(out))


class ReferenceCM29Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="dvt_ref_test_")
        cls.tmpdir = Path(cls.tmp.name)
        cls.frame = _make_gradient_frame()
        cls.input1 = cls.tmpdir / "in_1f.yuv"
        _write_yuv(cls.input1, [cls.frame])
        cls.base_row = _base_export_row()
        cls.base_frames = D.rpu_frames_from_json([cls.base_row])
        cls.base_tables = D.KernelTables.from_kobj(KOBJ, rpu=cls.base_frames[0], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    # ---- default kernel-object location / env override -------------------
    def test_default_kobj_points_to_sibling_assets_without_hardcoded_abs(self):
        resolved = Path(D.DEFAULT_KOBJ).resolve()
        self.assertEqual(resolved.name, "kobj_baseline.bin")
        self.assertEqual(resolved, (ASSETS / "kobj_baseline.bin").resolve())
        # No hard-coded absolute asset path in the DEFAULT_KOBJ helper.
        src = (HERE / "dee_renderer_cm29.py").read_text()
        self.assertNotIn("/mnt/", src.split("def _default_kobj_path", 1)[1].split("DEFAULT_KOBJ =", 1)[0])
        env_kobj = str(self.tmpdir / "env_kobj.bin")
        env = dict(os.environ)
        env["DVTRIM_KOBJ"] = env_kobj
        code = (
            "import sys; sys.path.insert(0, %r); import dee_renderer_cm29 as D; "
            "print(str(D.DEFAULT_KOBJ))" % (str(HERE),)
        )
        r = subprocess.run([sys.executable, "-B", "-c", code], env=env,
                           capture_output=True, text=True, check=True)
        self.assertEqual(r.stdout.strip(), env_kobj)

    # ---- A B A: only L1 / L2 / source PQ changed -------------------------
    def _check_aba(self, name, edit_level, edit_key, edit_value):
        row_a = self.base_row
        row_b = _row_with_edit(row_a, edit_level, edit_key, edit_value)
        seq = [row_a, row_b, row_a]
        jpath = self.tmpdir / ("%s_ABA.json" % name)
        jpath.write_text(json.dumps(seq))
        frames = D.load_rpu(jpath)
        self.assertEqual(len(frames), 3)
        # Frame 0 and 2 are A, frame 1 is B; only the intended field differs.
        self.assertEqual(frames[0].l1, frames[2].l1)
        self.assertEqual(frames[0].l2, frames[2].l2)
        self.assertEqual(frames[0].source_min_pq, frames[2].source_min_pq)
        self.assertEqual(frames[0].source_max_pq, frames[2].source_max_pq)
        self.assertNotEqual(
            (frames[0].l1, frames[0].l2, frames[0].source_min_pq, frames[0].source_max_pq),
            (frames[1].l1, frames[1].l2, frames[1].source_min_pq, frames[1].source_max_pq),
        )
        p_a = D.CM29Params.from_rpu(frames[0])
        p_b = D.CM29Params.from_rpu(frames[1])
        self.assertNotEqual(_f32bits(p_a.t1_coef), _f32bits(p_b.t1_coef),
                            "%s: B frame must change the CM parameters" % name)

        in3 = self.tmpdir / ("%s_in_3f.yuv" % name)
        _write_yuv(in3, [self.frame] * 3)
        out3 = self.tmpdir / ("%s_render_file.yuv" % name)
        got = D.render_file(in3, jpath, out3, kobj=KOBJ, frames=3, check_matrices=True)
        self.assertEqual(len(got), 3)
        self.assertTrue(_frames_equal(got[0], got[2]), "%s: frame 0 and 2 (A) must match" % name)
        self.assertFalse(_frames_equal(got[0], got[1]), "%s: B frame must differ from A" % name)

        # Real render_file output must match independent per-frame tables.
        for i, fr in enumerate(frames):
            tt = D.KernelTables.from_kobj(KOBJ, rpu=fr, check=True)
            ind = D.render_frame(*self.frame, fr, tt)
            self.assertTrue(_frames_equal(got[i], ind),
                            "%s: render_file frame %d != independent frame" % (name, i))
        # Output file on disk matches the returned frames.
        raw = out3.read_bytes()
        self.assertEqual(len(raw), 3 * FRAME_BYTES)
        disk = np.frombuffer(raw, dtype="<u2")
        n = W * H
        m = (W // 2) * (H // 2)
        fsz = n + 2 * m
        for i in range(3):
            a = disk[i * fsz:(i + 1) * fsz]
            Y = a[:n].reshape(H, W)
            U = a[n:n + m].reshape(H // 2, W // 2)
            V = a[n + m:].reshape(H // 2, W // 2)
            self.assertTrue(_frames_equal((Y, U, V), got[i]))

    def test_aba_l1_change_only(self):
        self._check_aba("B1_L1avg", "L1", "avg_pq", 1600)

    def test_aba_l2_change_only(self):
        self._check_aba("B2_L2slope", "L2", "trim_slope", 2600)

    def test_aba_source_pq_change_only(self):
        self._check_aba("B3_sourcePQ", "source", "source_max_pq", 2851)

    # ---- with_rpu updates CM per frame and keeps explicit capture --------
    def test_with_rpu_recomputes_cm_per_frame_and_preserves_capture(self):
        row_a = self.base_row
        row_b = _row_with_edit(row_a, "L2", "trim_slope", 2600)
        fa, fb = D.rpu_frames_from_json([row_a, row_b])
        base = D.KernelTables.from_kobj(KOBJ, rpu=None)
        self.assertEqual(base.cm_source, "kobj")
        ta = base.with_rpu(fa, check=True)
        tb = ta.with_rpu(fb, check=True)
        self.assertEqual(ta.cm_source, "computed")
        self.assertEqual(tb.cm_source, "computed")
        self.assertFalse(np.array_equal(ta.t1.view(np.uint32), tb.t1.view(np.uint32)))
        # Going back to A reproduces A's tables exactly.
        ta2 = tb.with_rpu(fa, check=True)
        self.assertTrue(np.array_equal(ta.t1.view(np.uint32), ta2.t1.view(np.uint32)))
        self.assertTrue(np.array_equal(ta.t2.view(np.uint32), ta2.t2.view(np.uint32)))
        self.assertTrue(np.array_equal(ta.t3.view(np.uint32), ta2.t3.view(np.uint32)))

        # Explicit capture override is preserved even when RPU L1/L2 changes.
        cap = D.CM29Params.from_capture(CMPARAMS_BASELINE)
        tc_a = base.with_rpu(fa, check=True, cm_params=cap)
        tc_b = base.with_rpu(fb, check=True, cm_params=cap)
        self.assertEqual(tc_a.cm_source, str(CMPARAMS_BASELINE))
        self.assertEqual(tc_b.cm_source, str(CMPARAMS_BASELINE))
        for key in ("t1", "t2", "t3"):
            self.assertTrue(np.array_equal(getattr(tc_a, key).view(np.uint32),
                                           getattr(tc_b, key).view(np.uint32)))
        # Passing the capture path also works.
        tc_path = base.with_rpu(fb, check=True, cm_params=str(CMPARAMS_BASELINE))
        self.assertEqual(tc_path.cm_source, str(CMPARAMS_BASELINE))

        # render_file with explicit capture: A B input gives identical frames
        # because the CM override is fixed for every frame, and CM source is
        # the capture path; without override B differs.
        jpath = self.tmpdir / "capture_ABA.json"
        jpath.write_text(json.dumps([row_a, row_b, row_a]))
        in3 = self.tmpdir / "capture_in_3f.yuv"
        _write_yuv(in3, [self.frame] * 3)
        out_cap = self.tmpdir / "capture_out.yuv"
        got_cap = D.render_file(in3, jpath, out_cap, kobj=KOBJ, frames=3,
                                check_matrices=True, cm_params=CMPARAMS_BASELINE)
        self.assertTrue(_frames_equal(got_cap[0], got_cap[1]))
        self.assertTrue(_frames_equal(got_cap[0], got_cap[2]))
        # Capture-based render must match explicit table override render.
        tt = base.with_rpu(fa, check=True, cm_params=cap)
        exp0 = D.render_frame(*self.frame, fa, tt)
        self.assertTrue(_frames_equal(got_cap[0], exp0))

    # ---- no-L5 trim_offset policy and L5 presence distinction -------------
    def test_no_l5_trim_offset_policy_and_l5_distinction(self):
        def row_with_l5(row, offsets):
            out = copy.deepcopy(row)
            blocks = out["vdr_dm_data"]["cmv29_metadata"]["ext_metadata_blocks"]
            blocks[:] = [b for b in blocks if "Level5" not in b]
            if offsets is not None:
                left, right, top, bottom = offsets
                blocks.append({
                    "Level5": {
                        "active_area_left_offset": left,
                        "active_area_right_offset": right,
                        "active_area_top_offset": top,
                        "active_area_bottom_offset": bottom,
                    }
                })
            return out

        row_2500 = _row_with_edit(self.base_row, "L2", "trim_offset", 2500)
        row_2500_no_l5 = row_with_l5(row_2500, None)
        row_2500_l5z = row_with_l5(row_2500, (0, 0, 0, 0))
        frames = D.rpu_frames_from_json([row_2500_l5z, row_2500_no_l5, row_2500_l5z])
        f_l5a, f_no, f_l5b = frames
        self.assertIsNone(f_no.active_area)
        self.assertFalse(f_no.has_l5)
        self.assertEqual(f_l5a.active_area, (0, 0, 0, 0))
        self.assertTrue(f_l5a.has_l5)
        for fr in frames:
            self.assertEqual(fr.l2["trim_offset"], 2500)
        self.assertEqual([fr.trims["trim_offset"] for fr in frames], [2500, 2048, 2500])

        # Has -> no-L5 -> has enters CM computation as 2500 -> 2048 -> 2500.
        p_l5a = D.CM29Params.from_rpu(f_l5a)
        p_no = D.CM29Params.from_rpu(f_no)
        p_l5b = D.CM29Params.from_rpu(f_l5b)
        self.assertEqual(_f32bits(p_l5a.t1_coef), _f32bits(p_l5b.t1_coef))
        self.assertNotEqual(_f32bits(p_l5a.t1_coef), _f32bits(p_no.t1_coef))
        self.assertEqual(f_l5a.l2["trim_offset"], 2500)
        self.assertEqual(f_no.l2["trim_offset"], 2500)
        self.assertEqual(f_l5b.l2["trim_offset"], 2500)

        # Direct compute_cm_params treats passed trims as already effective.
        trims_2500 = dict(f_l5a.trims)
        trims_2048 = dict(trims_2500, trim_offset=2048)
        direct_2500 = D.compute_cm_params(
            f_no.l1_codes, f_no.source_min_pq, f_no.source_max_pq, trims_2500)
        direct_2048 = D.compute_cm_params(
            f_no.l1_codes, f_no.source_min_pq, f_no.source_max_pq, trims_2048)
        self.assertEqual(_f32bits(direct_2500.t1_coef), _f32bits(p_l5a.t1_coef))
        self.assertEqual(_f32bits(direct_2048.t1_coef), _f32bits(p_no.t1_coef))

        # Boundary 2049: raw with explicit zero L5, clamped to 2048 without L5.
        row_2049_l5z = _row_with_edit(row_2500_l5z, "L2", "trim_offset", 2049)
        row_2049_no = _row_with_edit(row_2500_no_l5, "L2", "trim_offset", 2049)
        f2049_l5, f2049_no = D.rpu_frames_from_json([row_2049_l5z, row_2049_no])
        self.assertEqual(f2049_l5.trims["trim_offset"], 2049)
        self.assertEqual(f2049_no.trims["trim_offset"], 2048)
        self.assertEqual(f2049_l5.l2["trim_offset"], 2049)
        self.assertEqual(f2049_no.l2["trim_offset"], 2049)

        # Negative offsets (raw < 2048) are unchanged with or without L5.
        row_1500_l5z = _row_with_edit(row_2500_l5z, "L2", "trim_offset", 1500)
        row_1500_no = _row_with_edit(row_2500_no_l5, "L2", "trim_offset", 1500)
        f_neg_l5, f_neg_no = D.rpu_frames_from_json([row_1500_l5z, row_1500_no])
        self.assertEqual(f_neg_l5.l2["trim_offset"], 1500)
        self.assertEqual(f_neg_no.l2["trim_offset"], 1500)
        self.assertEqual(f_neg_l5.trims["trim_offset"], 1500)
        self.assertEqual(f_neg_no.trims["trim_offset"], 1500)
        p_neg_l5 = D.CM29Params.from_rpu(f_neg_l5)
        p_neg_no = D.CM29Params.from_rpu(f_neg_no)
        self.assertEqual(_f32bits(p_neg_l5.t1_coef), _f32bits(p_neg_no.t1_coef))

        # Binary and JSON parsing distinguish None from an explicit all-zero L5.
        bin_frames = D.load_rpu(RPU_NEUTRAL)
        self.assertEqual(bin_frames[0].active_area, (0, 0, 0, 0))
        self.assertTrue(bin_frames[0].has_l5)
        self.assertEqual(bin_frames[0].l2["trim_offset"], 2048)
        self.assertIsNone(f_no.active_area)
        self.assertFalse(f_no.has_l5)
        self.assertEqual(f_l5a.active_area, (0, 0, 0, 0))
        self.assertTrue(f_l5a.has_l5)

    # ---- JSON and binary ycc_to_rgb_offset parsing / per-frame bias ------
    def test_json_offsets_override_bias_per_frame(self):
        offs = [16779264, 134220800, 134221808]  # fractional /4096 values
        row_a = self.base_row
        row_b = _row_with_edit(row_a, "offset", "ycc_to_rgb_offset0", offs[0])
        row_b = _row_with_edit(row_b, "offset", "ycc_to_rgb_offset1", offs[1])
        row_b = _row_with_edit(row_b, "offset", "ycc_to_rgb_offset2", offs[2])
        frames = D.rpu_frames_from_json([row_a, row_b])
        self.assertEqual(frames[0].ycc_to_rgb_offset, [16777216, 134217728, 134217728])
        self.assertEqual(frames[1].ycc_to_rgb_offset, offs)
        # JSON file path through load_rpu too.
        jpath = self.tmpdir / "offset_AB.json"
        jpath.write_text(json.dumps([row_a, row_b]))
        loaded = D.load_rpu(jpath)
        self.assertEqual(loaded[1].ycc_to_rgb_offset, offs)
        for fr, expected in ((loaded[0], [16777216, 134217728, 134217728]),
                             (loaded[1], offs)):
            t = D.KernelTables.from_kobj(KOBJ, rpu=fr, check=True)
            for key, raw in zip(("y_off", "u_off", "v_off"), expected):
                want = np.float32(raw) / np.float32(4096.0)
                self.assertEqual(int(np.float32(t.c[key]).view(np.uint32)),
                                 int(np.float32(want).view(np.uint32)),
                                 "%s: %s must be float32(%d/4096.0)" % (key, key, raw))
        # Fractional offsets are retained (not rounded to integers).
        t_b = D.KernelTables.from_kobj(KOBJ, rpu=loaded[1], check=True)
        self.assertNotEqual(float(t_b.c["y_off"]), 4096.0)
        self.assertAlmostEqual(float(t_b.c["y_off"]), offs[0] / 4096.0, places=6)
        # with_rpu going A -> B -> A restores offsets.
        base = D.KernelTables.from_kobj(KOBJ, rpu=None)
        ta = base.with_rpu(loaded[0], check=True)
        tb = ta.with_rpu(loaded[1], check=True)
        ta2 = tb.with_rpu(loaded[0], check=True)
        self.assertFalse(np.array_equal(ta.ycc_to_rgb, tb.ycc_to_rgb) and
                         _f32bits(ta.c["y_off"]) == _f32bits(tb.c["y_off"]))
        for key in ("y_off", "u_off", "v_off"):
            self.assertEqual(_f32bits(ta.c[key]), _f32bits(ta2.c[key]))
            self.assertEqual(_f32bits(ta.c[key]), _f32bits(base.with_rpu(loaded[0]).c[key]))
        # Rendering with offset-overridden frame differs from baseline.
        Yb, Ub, Vb = D.render_frame(*self.frame, loaded[1], tb)
        Y0, U0, V0 = D.render_frame(*self.frame, loaded[0], ta)
        self.assertFalse(_frames_equal((Y0, U0, V0), (Yb, Ub, Vb)))

    def test_binary_offsets_parsed_and_override_bias(self):
        offs = [16779264, 134220800, 134221808]
        patched = self.tmpdir / "rpu_offsets.bin"
        _patch_binary_rpu_offsets(RPU_NEUTRAL, patched, offs)
        frames = D.load_rpu(patched)
        self.assertGreaterEqual(len(frames), 1)
        for fr in frames:
            self.assertEqual(fr.ycc_to_rgb_offset, offs)
        base_frames = D.load_rpu(RPU_NEUTRAL)
        self.assertEqual(base_frames[0].ycc_to_rgb_offset, [16777216, 134217728, 134217728])

        # Per-frame tables: bias is float32(offset/4096.0) with fractions kept.
        fr = frames[0]
        t = D.KernelTables.from_kobj(KOBJ, rpu=fr, check=True)
        for key, raw in zip(("y_off", "u_off", "v_off"), offs):
            want = np.float32(raw) / np.float32(4096.0)
            self.assertEqual(_f32bits(t.c[key]), _f32bits(want))
        # Compare against the JSON path: both must produce identical tables.
        row = _row_with_edit(self.base_row, "offset", "ycc_to_rgb_offset0", offs[0])
        row = _row_with_edit(row, "offset", "ycc_to_rgb_offset1", offs[1])
        row = _row_with_edit(row, "offset", "ycc_to_rgb_offset2", offs[2])
        jf = D.rpu_frames_from_json([row])[0]
        tj = D.KernelTables.from_kobj(KOBJ, rpu=jf, check=True)
        for key in ("y_off", "u_off", "v_off"):
            self.assertEqual(_f32bits(t.c[key]), _f32bits(tj.c[key]))
        # Real render_file with the patched binary RPU.
        out_bin = self.tmpdir / "binary_offset_out.yuv"
        got_bin = D.render_file(self.input1, patched, out_bin, kobj=KOBJ, frames=1)
        Yb, Ub, Vb = D.render_frame(*self.frame, fr, t)
        self.assertTrue(_frames_equal(got_bin[0], (Yb, Ub, Vb)))
        # Baseline output differs from the patched-offset output.
        out_base = self.tmpdir / "baseline_out.yuv"
        got_base = D.render_file(self.input1, RPU_NEUTRAL, out_base, kobj=KOBJ, frames=1)
        self.assertFalse(_frames_equal(got_base[0], got_bin[0]))

    # ---- render_file does not build the first frame twice ----------------
    def test_render_file_builds_base_tables_once(self):
        calls = {"from_kobj": 0, "with_rpu": 0}
        orig_from = D.KernelTables.from_kobj.__func__
        orig_with = D.KernelTables.with_rpu

        def spy_from(cls, *args, **kwargs):
            calls["from_kobj"] += 1
            return orig_from(cls, *args, **kwargs)

        def spy_with(self, *args, **kwargs):
            calls["with_rpu"] += 1
            return orig_with(self, *args, **kwargs)

        row_b = _row_with_edit(self.base_row, "L2", "trim_slope", 2600)
        jpath = self.tmpdir / "spy_ABA.json"
        jpath.write_text(json.dumps([self.base_row, row_b, self.base_row]))
        in3 = self.tmpdir / "spy_in_3f.yuv"
        _write_yuv(in3, [self.frame] * 3)
        out3 = self.tmpdir / "spy_out.yuv"
        D.KernelTables.from_kobj = classmethod(spy_from)
        D.KernelTables.with_rpu = spy_with
        try:
            D.render_file(in3, jpath, out3, kobj=KOBJ, frames=3)
        finally:
            D.KernelTables.from_kobj = classmethod(orig_from)
            D.KernelTables.with_rpu = orig_with
        self.assertEqual(calls["from_kobj"], 1, "base kobj should be loaded once")
        self.assertEqual(calls["with_rpu"], 3, "one with_rpu per frame")

    # ---- outputs stay in temp dir; assets are read-only ------------------
    def test_outputs_in_temp_dir_and_assets_untouched(self):
        before = {p.name: (p.stat().st_size, p.stat().st_mtime_ns)
                  for p in ASSETS.iterdir() if p.is_file()}
        out = self.tmpdir / "write_check.yuv"
        D.render_file(self.input1, RPU_NEUTRAL, out, kobj=KOBJ, frames=1)
        self.assertTrue(out.is_file())
        self.assertTrue(str(out.resolve()).startswith(str(self.tmpdir.resolve())))
        after = {p.name: (p.stat().st_size, p.stat().st_mtime_ns)
                 for p in ASSETS.iterdir() if p.is_file()}
        self.assertEqual(before, after)
        # KOBJ resolves into the sibling assets dir, not the repo copy.
        self.assertEqual(Path(D.DEFAULT_KOBJ).resolve(), KOBJ.resolve())


if __name__ == "__main__":
    unittest.main(verbosity=2)
