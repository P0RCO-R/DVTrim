#!/usr/bin/env python3
"""L5 active-area acceptance test (R01): Python reference and native renderer.

DEE/1.1.0 legacy test: exercises the DEE reference pipeline and the four fixed
tables; the default DVTrim 1.2.0 engine is cm_offline.


Run with::

    python3 -B tests/reference/test_l5.py [FIXED_DATA_OBJECT]

The fixed-data object (``cm29_fixed_data.o``) may be passed positionally, via
``--fixed-obj`` or ``DVTRIM_FIXED_OBJ``.  The script compiles a small native
harness from ``src/cm29_{color,tables,cache,frame}.cpp`` + the fixed-data
object and compares ``render_frame_12to16`` with ``render_frame_12bit`` from
``dee_renderer_cm29.py`` for L5 active areas (even, odd, dynamic per frame).
It also checks that the Python reference parses L5 from both binary RPU
(``dovi_tool editor`` when available) and ``dovi_tool export`` JSON, that
margin pixels are not black-filled, and that invalid margins are rejected
without modifying input.  Temporary files go into a fresh
``tempfile.mkdtemp`` directory (or under ``DVTRIM_TEST_TMP`` when set).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

try:
    import numpy as np
except ImportError as exc:  # pragma: no cover
    sys.stderr.write("ERROR: tests/reference/test_l5.py requires numpy: %s\n" % (exc,))
    raise SystemExit(2)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import dee_renderer_cm29 as D  # noqa: E402


def _find_assets():
    env_kobj = os.environ.get("DVTRIM_KOBJ")
    candidates = []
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
    raise SystemExit("ERROR: dee_renderer_cm29/assets not found (set DVTRIM_KOBJ)")
KOBJ = ASSETS / "kobj_baseline.bin"
RPU_NEUTRAL = ASSETS / "rpu_l2_neutral.bin"

HARNESS_SRC = r"""
#include "cm29_frame.hpp"
#include "cm29_tables.hpp"
#include "cm29_types.hpp"
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>
using namespace dvtrim::cm29;
static std::vector<std::uint8_t> rd(const std::string &p) {
    std::ifstream f(p, std::ios::binary);
    if (!f) throw std::runtime_error("open " + p);
    f.seekg(0, std::ios::end);
    std::vector<std::uint8_t> d(static_cast<std::size_t>(f.tellg()));
    f.seekg(0, std::ios::beg);
    if (!d.empty()) f.read(reinterpret_cast<char *>(d.data()), static_cast<std::streamsize>(d.size()));
    return d;
}
struct R {
    const std::vector<std::uint8_t> &d;
    std::size_t p = 0;
    void need(std::size_t n) const { if (p + n > d.size()) throw std::runtime_error("truncated"); }
    std::uint8_t u8() { need(1); return d[p++]; }
    std::uint16_t u16() { need(2); std::uint16_t v = static_cast<std::uint16_t>(d[p] | (d[p+1] << 8)); p += 2; return v; }
    std::int16_t i16() { return static_cast<std::int16_t>(u16()); }
    std::uint32_t u32() { need(4); std::uint32_t v = d[p] | (d[p+1]<<8) | (d[p+2]<<16) | (static_cast<std::uint32_t>(d[p+3])<<24); p += 4; return v; }
    std::int32_t i32() { return static_cast<std::int32_t>(u32()); }
    std::vector<std::uint16_t> plane(std::size_t n) {
        need(n * 2);
        std::vector<std::uint16_t> v(n);
        for (std::size_t i = 0; i < n; ++i) v[i] = u16();
        return v;
    }
};
int main(int argc, char **argv) {
    if (argc != 3) return 2;
    try {
        const std::vector<std::uint8_t> data = rd(argv[1]);
        R r{data};
        if (r.u32() != 0x4C355431u) return 2;
        const std::size_t W = r.u32(), H = r.u32(), nf = r.u32();
        if (W < 2 || H < 2 || (W & 1u) || (H & 1u) || nf == 0) return 2;
        FrameMetadata frame;
        frame.has_l1 = true;
        frame.has_dm = true;
        frame.l1_min_pq = r.u16();
        frame.l1_avg_pq = r.u16();
        frame.l1_max_pq = r.u16();
        frame.source_min_pq = r.u16();
        frame.source_max_pq = r.u16();
        frame.source_diagonal = r.u16();
        for (int i = 0; i < 9; ++i) frame.ycc_to_rgb_coef[static_cast<std::size_t>(i)] = r.i16();
        for (int i = 0; i < 3; ++i) frame.ycc_to_rgb_offset[static_cast<std::size_t>(i)] = r.u32();
        for (int i = 0; i < 9; ++i) frame.rgb_to_lms_coef[static_cast<std::size_t>(i)] = r.i16();
        if (r.u8() != 0) {
            L2Block b;
            b.target_max_pq = r.u16();
            b.trim_slope = r.u16();
            b.trim_offset = r.u16();
            b.trim_power = r.u16();
            b.trim_chroma_weight = r.u16();
            b.trim_saturation_gain = r.u16();
            b.ms_weight = r.i32();
            frame.l2_blocks.push_back(b);
        }
        std::vector<FrameMetadata> frames(nf, frame);
        for (std::size_t f = 0; f < nf; ++f) {
            const std::uint8_t has = r.u8();
            L5ActiveArea l5;
            l5.offset_left = r.u16();
            l5.offset_right = r.u16();
            l5.offset_top = r.u16();
            l5.offset_bottom = r.u16();
            frames[f].has_l5 = has != 0;
            frames[f].l5 = l5;
        }
        const std::size_t cw = W / 2, ch = H / 2;
        std::vector<std::vector<std::uint16_t>> iy(nf), iu(nf), iv(nf);
        for (std::size_t f = 0; f < nf; ++f) {
            iy[f] = r.plane(W * H);
            iu[f] = r.plane(cw * ch);
            iv[f] = r.plane(cw * ch);
        }
        std::vector<std::uint8_t> out;
        const auto put = [&](std::uint16_t v) { out.push_back(static_cast<std::uint8_t>(v & 0xFF)); out.push_back(static_cast<std::uint8_t>(v >> 8)); };
        for (std::size_t f = 0; f < nf; ++f) {
            const auto y0 = iy[f], u0 = iu[f], v0 = iv[f];
            const ToneTables tables = build_tone_tables(frames[f]);
            FrameInput in;
            in.y = iy[f].data(); in.u = iu[f].data(); in.v = iv[f].data();
            in.y_stride = W * 2; in.u_stride = cw * 2; in.v_stride = cw * 2;
            std::vector<std::uint16_t> oy(W * H), ou(cw * ch), ov(cw * ch);
            FrameOutput fo;
            fo.y = oy.data(); fo.u = ou.data(); fo.v = ov.data();
            fo.y_stride = W * 2; fo.u_stride = cw * 2; fo.v_stride = cw * 2;
            try {
                render_frame_12to16(W, H, in, fo, frames[f], tables);
            } catch (const std::invalid_argument &) {
                return 10;
            }
            if (iy[f] != y0 || iu[f] != u0 || iv[f] != v0) return 12;
            for (std::uint16_t v : oy) put(v);
            for (std::uint16_t v : ou) put(v);
            for (std::uint16_t v : ov) put(v);
        }
        std::ofstream of(argv[2], std::ios::binary);
        if (!of) return 2;
        of.write(reinterpret_cast<const char *>(out.data()), static_cast<std::streamsize>(out.size()));
        return of ? 0 : 2;
    } catch (const std::exception &e) {
        std::fprintf(stderr, "harness error: %s\n", e.what());
        return 11;
    }
}
"""


def pack_request(W, H, rpu, l5_list, planes):
    parts = [struct.pack("<IIII", 0x4C355431, W, H, len(l5_list))]
    l1 = rpu.l1
    parts.append(struct.pack("<6H", l1["min_pq"], l1["avg_pq"], l1["max_pq"],
                             rpu.source_min_pq, rpu.source_max_pq, rpu.source_diagonal))
    parts.append(struct.pack("<9h", *rpu.ycc_to_rgb))
    parts.append(struct.pack("<3I", *rpu.ycc_to_rgb_offset))
    parts.append(struct.pack("<9h", *rpu.rgb_to_lms))
    l2 = rpu.l2
    if l2 is None:
        parts.append(struct.pack("<B", 0))
    else:
        parts.append(struct.pack("<BHHHHHHI", 1, l2["target_max_pq"], l2["trim_slope"],
                                 l2["trim_offset"], l2["trim_power"],
                                 l2["trim_chroma_weight"], l2["trim_saturation_gain"],
                                 int(l2["ms_weight"]) & 0xFFFFFFFF))
    for l5 in l5_list:
        has = 0 if l5 is None else 1
        left, right, top, bottom = (0, 0, 0, 0) if l5 is None else l5
        parts.append(struct.pack("<BHHHH", has, left, right, top, bottom))
    for y, u, v in planes:
        for arr in (y, u, v):
            parts.append(np.ascontiguousarray(arr, dtype="<u2").tobytes())
    return b"".join(parts)


def compile_harness(tmp, fixed_obj):
    src = tmp / "l5_harness.cpp"
    src.write_text(HARNESS_SRC)
    exe = tmp / "l5_harness"
    cmd = [os.environ.get("CXX", "g++"), "-std=c++20", "-O3", "-mavx2", "-fno-fast-math",
           "-ffp-contract=off", "-I", str(ROOT / "src"), str(src),
           str(ROOT / "src" / "cm29_color.cpp"), str(ROOT / "src" / "cm29_tables.cpp"),
           str(ROOT / "src" / "cm29_cache.cpp"), str(ROOT / "src" / "cm29_frame.cpp"),
           str(fixed_obj), "-pthread", "-o", str(exe)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit("ERROR: harness compilation failed:\n%s%s" % (r.stdout, r.stderr))
    return exe


def make_planes(W, H, seed):
    rng = np.random.default_rng(seed)
    return (rng.integers(0, 4096, size=(H, W), dtype=np.int64).astype(np.uint16),
            rng.integers(0, 4096, size=(H // 2, W // 2), dtype=np.int64).astype(np.uint16),
            rng.integers(0, 4096, size=(H // 2, W // 2), dtype=np.int64).astype(np.uint16))


def py_render(rpu, tables, y, u, v, l5):
    import dataclasses
    fr = dataclasses.replace(rpu, active_area=l5)
    return D.render_frame_12bit(y, u, v, fr, tables)


def effective_right_margin(w, right):
    """R07 tail bypass: max(R, min(R + pad, 8)) for widths >= 8."""
    if w < 8:
        return right
    pad = (-w) % 8
    return max(right, min(right + pad, 8))


def independent_render(rpu, tables, y, u, v, l5):
    """Independent model of the R07/L5 row selection (uses the kernels)."""
    y = np.asarray(y, dtype=np.int64)
    u = np.asarray(u, dtype=np.int64)
    v = np.asarray(v, dtype=np.int64)
    h, w = y.shape
    left, right, top, bottom = (0, 0, 0, 0) if l5 is None else tuple(l5)
    reff = effective_right_margin(w, right)
    y16 = (y << 4).astype(np.uint16)
    u16 = D.upsample_chroma_420_to_444_12bit(u)
    v16 = D.upsample_chroma_420_to_444_12bit(v)
    Y = np.empty((h, w), dtype=np.uint16)
    U = np.empty((h, w), dtype=np.uint16)
    V = np.empty((h, w), dtype=np.uint16)
    inside_end = w - reff
    covered = left >= inside_end
    for r in range(h):
        if r < top or r >= h - bottom or covered:
            Y[r], U[r], V[r] = D.color_kernel_row_bypass(
                y16[r], u16[r], v16[r], tables)
        else:
            if left:
                Y[r, :left], U[r, :left], V[r, :left] = D.color_kernel_row_bypass(
                    y16[r, :left], u16[r, :left], v16[r, :left], tables)
            Y[r, left:inside_end], U[r, left:inside_end], V[r, left:inside_end] = (
                D.color_kernel_row(y16[r, left:inside_end], u16[r, left:inside_end],
                                   v16[r, left:inside_end], tables))
            if reff:
                Y[r, inside_end:], U[r, inside_end:], V[r, inside_end:] = (
                    D.color_kernel_row_bypass(
                        y16[r, inside_end:], u16[r, inside_end:],
                        v16[r, inside_end:], tables))
    return (Y, D.downsample_chroma_444_to_420(U), D.downsample_chroma_444_to_420(V))


def main(argv=None):
    ap = argparse.ArgumentParser(description="L5 active-area acceptance test")
    ap.add_argument("fixed_obj", nargs="?")
    ap.add_argument("--fixed-obj", dest="fixed_obj_opt")
    args = ap.parse_args(argv)
    fixed = args.fixed_obj_opt or args.fixed_obj or os.environ.get("DVTRIM_FIXED_OBJ")
    if not fixed or not Path(fixed).is_file():
        raise SystemExit("ERROR: pass cm29_fixed_data.o or set DVTRIM_FIXED_OBJ")
    tmp = Path(tempfile.mkdtemp(prefix="dvt-l5impl-", dir=os.environ.get("DVTRIM_TEST_TMP", "/tmp")))
    exe = compile_harness(tmp, fixed)

    rpu0 = D.load_rpu(RPU_NEUTRAL)[0]
    tables0 = D.KernelTables.from_kobj(KOBJ, rpu=rpu0, check=True)
    assert rpu0.active_area in (None, (0, 0, 0, 0)), rpu0.active_area

    # 1. JSON and binary RPU L5 parsing + rendering (bit-identical).
    W, H = 24, 16
    y, u, v = make_planes(W, H, 1234)
    l5_json = (1, 3, 1, 2)
    dm = {
        "source_min_pq": rpu0.source_min_pq,
        "source_max_pq": rpu0.source_max_pq,
        "source_diagonal": rpu0.source_diagonal,
        "cmv29_metadata": {"ext_metadata_blocks": [
            {"Level1": dict(rpu0.l1)},
            {"Level2": dict(rpu0.l2)},
            {"Level5": {"active_area_left_offset": l5_json[0],
                        "active_area_right_offset": l5_json[1],
                        "active_area_top_offset": l5_json[2],
                        "active_area_bottom_offset": l5_json[3]}},
        ]},
    }
    for k in range(9):
        dm["ycc_to_rgb_coef%d" % k] = rpu0.ycc_to_rgb[k]
        dm["rgb_to_lms_coef%d" % k] = rpu0.rgb_to_lms[k]
    for k in range(3):
        dm["ycc_to_rgb_offset%d" % k] = rpu0.ycc_to_rgb_offset[k]
    jpath = tmp / "rpu_l5.json"
    jpath.write_text(json.dumps([{"vdr_dm_data": dm}]))
    fr_json = D.load_rpu(jpath)[0]
    assert fr_json.active_area == l5_json, fr_json.active_area
    out_json = D.render_frame_12bit(y, u, v, fr_json, tables0)
    out_ref = py_render(rpu0, tables0, y, u, v, l5_json)
    for a, b in zip(out_json, out_ref):
        assert np.array_equal(a, b), "JSON L5 render mismatch"
    # Margins are not black-filled and inside Y equals the no-margin render.
    out0 = py_render(rpu0, tables0, y, u, v, None)
    assert np.array_equal(out_json[0][1:-2, 1:-3], out0[0][1:-2, 1:-3]), "inside Y changed"
    assert not np.array_equal(out_json[0][:1, :], out0[0][:1, :]), "margin Y equals no-L5"
    assert np.any(out_json[0][:1, :] != 0), "margin Y is black-filled"
    assert not np.array_equal(out_json[0][:1, :], y[:1, :] << 2), "margin Y copied input"
    assert not np.array_equal(out_json[1], out0[1]), "margin chroma must bleed through downsample"

    dovi = shutil.which("dovi_tool")
    binary_checked = False
    if dovi:
        cfg = tmp / "l5_cfg.json"
        cfg.write_text(json.dumps({"active_area": {"presets": [{
            "id": 0, "left": l5_json[0], "right": l5_json[1],
            "top": l5_json[2], "bottom": l5_json[3]}], "edits": {"0-0": 0}}}))
        bpath = tmp / "rpu_l5.bin"
        r = subprocess.run([dovi, "editor", "-i", str(RPU_NEUTRAL), "-j", str(cfg),
                            "-o", str(bpath)], capture_output=True, text=True)
        if r.returncode != 0 or not bpath.is_file():
            raise AssertionError("dovi_tool editor failed (rc=%d): %s%s"
                                 % (r.returncode, r.stdout, r.stderr))
        fr_bin = D.load_rpu(bpath)[0]
        assert fr_bin.active_area == l5_json, fr_bin.active_area
        tb = D.KernelTables.from_kobj(KOBJ, rpu=fr_bin, check=True)
        out_bin = D.render_frame_12bit(y, u, v, fr_bin, tb)
        for a, b in zip(out_bin, out_ref):
            assert np.array_equal(a, b), "binary L5 render mismatch"
        binary_checked = True
        print("PASS: binary RPU L5 parse via dovi_tool")
    else:
        print("SKIP: dovi_tool not on PATH; binary RPU L5 parse not exercised")

    # 2. Native vs Python for odd offsets and dynamic per-frame L5.
    cases = []
    for (Wc, Hc, seed) in ((12, 8, 7), (18, 10, 8), (10, 6, 9)):
        seq = [None, (0, 0, 0, 0), (1, 1, 1, 1), (1, 3, 1, 2), (2, 0, 1, 0),
               (Wc - 2, 1, Hc - 2, 1), (0, 0, 0, 0)]
        cases.append((Wc, Hc, seed, seq))
    for Wc, Hc, seed, seq in cases:
        y, u, v = make_planes(Wc, Hc, seed)
        planes = [(y, u, v)] * len(seq)
        req = tmp / ("req_%dx%d.bin" % (Wc, Hc))
        outp = tmp / ("out_%dx%d.bin" % (Wc, Hc))
        req.write_bytes(pack_request(Wc, Hc, rpu0, seq, planes))
        r = subprocess.run([str(exe), str(req), str(outp)], capture_output=True, text=True)
        assert r.returncode == 0, "harness failed (%d): %s" % (r.returncode, r.stderr)
        raw = np.frombuffer(outp.read_bytes(), dtype="<u2")
        n = Wc * Hc
        m = (Wc // 2) * (Hc // 2)
        fsz = n + 2 * m
        assert raw.size == fsz * len(seq)
        out0p = py_render(rpu0, tables0, y, u, v, None)
        for i, l5 in enumerate(seq):
            got = raw[i * fsz:(i + 1) * fsz]
            gy = got[:n].reshape(Hc, Wc)
            gu = got[n:n + m].reshape(Hc // 2, Wc // 2)
            gv = got[n + m:].reshape(Hc // 2, Wc // 2)
            wy, wu, wv = py_render(rpu0, tables0, y, u, v, l5)
            assert np.array_equal(gy, wy.astype(np.uint16) << 6), (Wc, Hc, l5, "Y")
            assert np.array_equal(gu, wu.astype(np.uint16) << 6), (Wc, Hc, l5, "U")
            assert np.array_equal(gv, wv.astype(np.uint16) << 6), (Wc, Hc, l5, "V")
            if l5 is not None and any(l5):
                left, right, top, bottom = l5
                reff = effective_right_margin(Wc, right)
                iy = slice(top, Hc - bottom)
                ix = slice(left, Wc - reff)
                assert np.array_equal(wy[iy, ix], out0p[0][iy, ix]), "inside Y differs"
                margin_mask = np.ones((Hc, Wc), bool)
                margin_mask[iy, ix] = False
                assert np.any(wy[margin_mask] != 0), "margin Y black-filled"
                assert np.any(wy[margin_mask] != out0p[0][margin_mask]), "margin Y unchanged"
        print("PASS: native vs Python L5 %dx%d (%d dynamic frames)" % (Wc, Hc, len(seq)))

    # 2b. R07 right-edge tail: widths 130/132/134/136, R=0/1/3/7/8/12,
    # extreme narrow active areas and no-L5 neutral, against an independent
    # model and the native renderer.
    r07_cases = []
    for Wc in (130, 132, 134, 136):
        r07_cases.append((Wc, None))
        r07_cases.append((Wc, (0, 0, 0, 0)))
        for rc in (0, 1, 3, 7, 8, 12):
            r07_cases.append((Wc, (1, rc, 1, 1)))
    r07_cases += [
        (130, (124, 0, 1, 1)), (130, (125, 0, 1, 1)),
        (130, (122, 6, 1, 1)), (130, (123, 6, 1, 1)),
        (132, (124, 3, 1, 1)), (132, (125, 3, 1, 1)),
        (134, (125, 7, 1, 1)), (134, (126, 7, 1, 1)),
        (136, (123, 12, 1, 1)), (136, (1, 133, 1, 1)),
        (136, (0, 135, 1, 1)),
    ]
    by_w = {}
    for Wc, l5 in r07_cases:
        by_w.setdefault(Wc, []).append(l5)
    for Wc in (130, 132, 134, 136):
        Hc = 8
        y, u, v = make_planes(Wc, Hc, 9000 + Wc)
        seq = by_w[Wc]
        planes = [(y, u, v)] * len(seq)
        req = tmp / ("req_r07_%dx%d.bin" % (Wc, Hc))
        outp = tmp / ("out_r07_%dx%d.bin" % (Wc, Hc))
        req.write_bytes(pack_request(Wc, Hc, rpu0, seq, planes))
        r = subprocess.run([str(exe), str(req), str(outp)], capture_output=True, text=True)
        assert r.returncode == 0, "r07 harness failed (%d): %s" % (r.returncode, r.stderr)
        raw = np.frombuffer(outp.read_bytes(), dtype="<u2")
        n = Wc * Hc
        m = (Wc // 2) * (Hc // 2)
        fsz = n + 2 * m
        assert raw.size == fsz * len(seq)
        u16 = D.upsample_chroma_420_to_444_12bit(u)
        v16 = D.upsample_chroma_420_to_444_12bit(v)
        for i, l5 in enumerate(seq):
            got = raw[i * fsz:(i + 1) * fsz]
            gy = got[:n].reshape(Hc, Wc)
            gu = got[n:n + m].reshape(Hc // 2, Wc // 2)
            gv = got[n + m:].reshape(Hc // 2, Wc // 2)
            wy, wu, wv = independent_render(rpu0, tables0, y, u, v, l5)
            py = py_render(rpu0, tables0, y, u, v, l5)
            for a, b in zip(py, (wy, wu, wv)):
                assert np.array_equal(a, b), ("py vs independent", Wc, l5)
            assert np.array_equal(gy, wy.astype(np.uint16) << 6), (Wc, l5, "Y")
            assert np.array_equal(gu, wu.astype(np.uint16) << 6), (Wc, l5, "U")
            assert np.array_equal(gv, wv.astype(np.uint16) << 6), (Wc, l5, "V")
            if l5 is None or not any(l5):
                reff = effective_right_margin(Wc, 0)
                assert reff == (-Wc) % 8
                if reff:
                    differs = False
                    for rr in range(Hc):
                        y16r = (y[rr].astype(np.int64) << 4).astype(np.uint16)
                        full_y = D.color_kernel_row(
                            y16r, u16[rr], v16[rr], tables0)[0]
                        if not np.array_equal(wy[rr, Wc - reff:], full_y[Wc - reff:]):
                            differs = True
                            break
                    assert differs, "no-L5 tail did not bypass (W=%d)" % Wc
    print("PASS: R07 tail widths 130/132/134/136, R=0/1/3/7/8/12, narrow and no-L5 neutral")

    # 3. Invalid margins: Python ValueError; native rejects without touching input.
    Wc, Hc = 10, 6
    y, u, v = make_planes(Wc, Hc, 55)
    bad = [(5, 5, 0, 0), (10, 0, 0, 0), (0, 10, 0, 0), (0, 0, 3, 3),
           (0, 0, 6, 0), (0, 0, 0, 6), (65535, 0, 0, 0)]
    for l5 in bad:
        try:
            py_render(rpu0, tables0, y, u, v, l5)
            raise AssertionError("Python accepted invalid L5 %r" % (l5,))
        except ValueError:
            pass
    for idx, l5 in enumerate(bad):
        req = tmp / ("req_bad_%d.bin" % idx)
        outp = tmp / ("out_bad_%d.bin" % idx)
        req.write_bytes(pack_request(Wc, Hc, rpu0, [l5], [(y, u, v)]))
        r = subprocess.run([str(exe), str(req), str(outp)], capture_output=True, text=True)
        assert r.returncode == 10, "native did not reject invalid L5 %r (rc=%d)" % (l5, r.returncode)
        assert not outp.exists(), "native wrote output for invalid L5"
    print("PASS: invalid L5 rejected (Python ValueError, native invalid_argument, input unchanged)")
    print("PASS: test_l5 (JSON parse, %s, odd/dynamic native parity, invalid margins)"
          % ("binary parse" if binary_checked else "binary parse SKIPPED"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
