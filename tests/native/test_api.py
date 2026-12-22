#!/usr/bin/env python3
"""Independent ctypes acceptance test for the DVTrim 1.1.0 native C ABI.

Usage::

    python3 -B tests/native/test_api.py --lib /path/to/libdvtrim.so \
        --assets /path/to/dee_renderer_cm29/assets

``--lib`` (or ``DVTRIM_LIB``) selects the shared library built from the
repository (default: ``<repo>/libdvtrim.so``).  ``--assets`` (or
``DVTRIM_ASSETS``) selects the external research asset directory containing
``rpu_l2_neutral.bin``, ``rpu_l2.bin``, ``rpu_p3.bin``, ``rpu_extra_l1.bin``
and ``colorpatches.yuv`` (default: sibling ``../dee_renderer_cm29/assets``).
Nothing is written into the repository or the asset tree: every generated
file goes into a fresh ``tempfile.mkdtemp(prefix="dvt-apiqa-", dir="/tmp")``.

Covered: version/exports, short-RPU single warning, out-of-range frames and
ignored RPU tail, CRC errors naming the frame, create/render error paths,
per-clip isolation, destroy/NULL handling, low-6-bit zero output, the
official neutral color-patches MD5, padded strides and random concurrency.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.dont_write_bytecode = True

try:
    import numpy as np
except ImportError as exc:  # pragma: no cover
    sys.stderr.write("ERROR: test_api.py requires numpy: %s\n" % (exc,))
    raise SystemExit(2)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SIBLING_ASSETS = ROOT.parent / "dee_renderer_cm29" / "assets"

DVT_OK, DVT_E_ARG, DVT_E_RPU, DVT_E_FRAME_INDEX, DVT_E_RENDER, DVT_E_NOMEM, DVT_E_INTERNAL = range(7)
EXPECTED_VERSION = b"1.1.0"
# Official dee_dv_renderer output for colorpatches.yuv + rpu_l2_neutral.bin
# (10-bit YUV420P, 1920x1080), from dee_renderer_cm29/out/parity_results.json.
OFFICIAL_COLORPATCHES_NEUTRAL_MD5 = "17833e085b47bfb2c5329f8ebd06c5a4"
REQUIRED_ASSETS = ("rpu_l2_neutral.bin", "rpu_l2.bin", "rpu_p3.bin",
                   "rpu_extra_l1.bin", "colorpatches.yuv")

PU16 = ctypes.POINTER(ctypes.c_uint16)


class Warning(ctypes.Structure):
    _fields_ = [
        ("video_frames", ctypes.c_uint64),
        ("rpu_frames", ctypes.c_uint64),
        ("padded_frames", ctypes.c_uint64),
        ("message", ctypes.c_char_p),
    ]


class FrameInput(ctypes.Structure):
    _fields_ = [
        ("y", PU16), ("u", PU16), ("v", PU16),
        ("y_stride", ctypes.c_size_t),
        ("u_stride", ctypes.c_size_t),
        ("v_stride", ctypes.c_size_t),
    ]


class FrameOutput(ctypes.Structure):
    _fields_ = [
        ("y", PU16), ("u", PU16), ("v", PU16),
        ("y_stride", ctypes.c_size_t),
        ("u_stride", ctypes.c_size_t),
        ("v_stride", ctypes.c_size_t),
    ]


class RenderOpts(ctypes.Structure):
    _fields_ = [
        ("kernel", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32 * 3),
    ]


WARN_FN = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.POINTER(Warning))


class Ctx:
    pass


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def load_lib(path: Path):
    lib = ctypes.CDLL(str(path))
    lib.dvt_version.argtypes = []
    lib.dvt_version.restype = ctypes.c_char_p
    lib.dvt_create.argtypes = [
        ctypes.c_char_p, ctypes.c_uint64, WARN_FN, ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p), ctypes.c_char_p, ctypes.c_size_t,
    ]
    lib.dvt_create.restype = ctypes.c_int
    lib.dvt_destroy.argtypes = [ctypes.c_void_p]
    lib.dvt_destroy.restype = None
    lib.dvt_render.argtypes = [
        ctypes.c_void_p, ctypes.c_uint64, ctypes.c_uint32, ctypes.c_uint32,
        ctypes.POINTER(FrameInput), ctypes.POINTER(FrameOutput),
        ctypes.POINTER(RenderOpts), ctypes.c_char_p, ctypes.c_size_t,
    ]
    lib.dvt_render.restype = ctypes.c_int
    return lib


def do_create(ctx, rpu_path, frames, warn=None, user=None, err_cap=1024):
    err = ctypes.create_string_buffer(max(err_cap, 1))
    clip = ctypes.c_void_p(0xDEAD)
    if rpu_path is None:
        p = None
    elif isinstance(rpu_path, bytes):
        p = rpu_path
    else:
        p = str(rpu_path).encode("utf-8")
    # ctypes rejects None for a CFUNCTYPE parameter; WARN_FN() is a NULL pointer.
    warn_arg = warn if warn is not None else WARN_FN()
    rc = ctx.lib.dvt_create(p, frames, warn_arg, user, ctypes.byref(clip), err, err_cap)
    msg = err.value.decode("utf-8", "replace") if err_cap > 0 else ""
    return rc, msg, clip.value


def make_warn(records):
    @WARN_FN
    def cb(user, w):
        ww = w.contents
        msg = ctypes.string_at(ww.message).decode("utf-8", "replace") if ww.message else None
        records.append({
            "user": user, "video": ww.video_frames, "rpu": ww.rpu_frames,
            "padded": ww.padded_frames, "message": msg,
        })
    return cb


def split_nals(data: bytes):
    starts = []
    i, n = 0, len(data)
    while i + 2 < n:
        if data[i] == 0 and data[i + 1] == 0 and data[i + 2] == 1:
            if i > 0 and data[i - 1] == 0:
                starts.append((i - 1, 4))
                i += 3
            else:
                starts.append((i, 3))
                i += 3
        else:
            i += 1
    out = []
    for k, (pos, ln) in enumerate(starts):
        begin = pos + ln
        end = starts[k + 1][0] if k + 1 < len(starts) else n
        out.append((begin, end))
    return out


def _u16(a):
    a = np.asarray(a)
    if a.dtype != np.uint16:
        a = a.astype(np.uint16)
    return a


def render_np(ctx, clip, idx, Y, U, V, opts=None):
    """Render contiguous 2-D uint16 planes; return (rc, msg, (OY, OU, OV))."""
    Y, U, V = _u16(Y), _u16(U), _u16(V)
    h, w = Y.shape
    ch, cw = U.shape
    check(U.shape == V.shape == (h // 2, w // 2), "bad test plane shapes")
    OY = np.zeros((h, w), np.uint16)
    OU = np.zeros((ch, cw), np.uint16)
    OV = np.zeros((ch, cw), np.uint16)
    fin = FrameInput(Y.ctypes.data_as(PU16), U.ctypes.data_as(PU16), V.ctypes.data_as(PU16),
                     Y.strides[0], U.strides[0], V.strides[0])
    fout = FrameOutput(OY.ctypes.data_as(PU16), OU.ctypes.data_as(PU16), OV.ctypes.data_as(PU16),
                       OY.strides[0], OU.strides[0], OV.strides[0])
    err = ctypes.create_string_buffer(1024)
    op = ctypes.byref(opts) if opts is not None else None
    rc = ctx.lib.dvt_render(clip, idx, w, h, ctypes.byref(fin), ctypes.byref(fout), op, err, 1024)
    return rc, err.value.decode("utf-8", "replace"), (OY, OU, OV)


def low6_ok(planes):
    return all(int(p.max()) < 0x10000 and not np.any(p & np.uint16(0x3F)) for p in planes)


def make_pattern(w, h, seed):
    rng = np.random.default_rng(seed)
    return (rng.integers(0, 4096, size=(h, w), dtype=np.uint16),
            rng.integers(0, 4096, size=(h // 2, w // 2), dtype=np.uint16),
            rng.integers(0, 4096, size=(h // 2, w // 2), dtype=np.uint16))


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_version_and_exports(ctx):
    notes = []
    v = ctx.lib.dvt_version()
    check(v == EXPECTED_VERSION, "dvt_version() = %r, expected %r" % (v, EXPECTED_VERSION))
    nm = shutil.which("nm")
    if nm is None:
        return ["nm not found; export table check skipped"]
    r = subprocess.run([nm, "-D", "--defined-only", str(ctx.lib_path)],
                       capture_output=True, text=True)
    check(r.returncode == 0, "nm failed: %s" % r.stderr)
    syms = {}
    for line in r.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3:
            syms[parts[2]] = parts[1]
    for name in ("dvt_version", "dvt_create", "dvt_destroy", "dvt_render"):
        check(syms.get(name) == "T", "missing exported symbol %s (got %r)" % (name, syms.get(name)))
    for old in ("convert", "dvtrim_verify_embedded", "dvtrim_lut65_data", "dvtrim_ranges_data"):
        check(old not in syms, "stale 1.0.0 export still present: %s" % old)
    leaked = sorted(n for n in syms if n.startswith("_Z") or n.startswith("_R"))
    if leaked:
        notes.append("ABI-WARN: %d mangled C++/Rust symbols exported despite "
                     "-fvisibility=hidden (e.g. %s)" % (len(leaked), ", ".join(leaked[:3])))
    if "dvt_rpu_parse_nal" in syms:
        notes.append("ABI-NOTE: internal bridge symbol dvt_rpu_parse_nal is exported")
    return notes


def test_create_errors(ctx):
    assets = ctx.assets
    tmp = ctx.tmp
    empty = tmp / "empty.bin"
    empty.write_bytes(b"")
    garbage = tmp / "garbage.bin"
    garbage.write_bytes(b"\xaa" * 64)
    good = (assets / "rpu_l2_neutral.bin").read_bytes()
    trunc = tmp / "trunc.bin"
    trunc.write_bytes(good[:100])
    subdir = tmp / "adir"
    subdir.mkdir(exist_ok=True)

    cases = [
        ("null path", None, 1, DVT_E_ARG, "RPU path"),
        ("empty path", b"", 1, DVT_E_ARG, "RPU path"),
        ("frames=0", assets / "rpu_l2_neutral.bin", 0, DVT_E_ARG, "video_frames"),
        ("frames=2^32", assets / "rpu_l2_neutral.bin", 1 << 32, DVT_E_ARG, "video_frames"),
        ("frames=2^64-1", assets / "rpu_l2_neutral.bin", (1 << 64) - 1, DVT_E_ARG, "video_frames"),
        ("missing file", tmp / "nope.bin", 1, DVT_E_RPU, "cannot open"),
        ("empty file", empty, 1, DVT_E_RPU, "empty"),
        ("directory", subdir, 1, DVT_E_RPU, ""),
        ("garbage", garbage, 1, DVT_E_RPU, "RPU frame 0"),
        ("truncated", trunc, 1, DVT_E_RPU, "RPU frame 0"),
    ]
    for name, path, frames, want_rc, needle in cases:
        rc, msg, clip = do_create(ctx, path, frames)
        check(rc == want_rc, "%s: rc=%d msg=%r, expected %d" % (name, rc, msg, want_rc))
        check(clip is None, "%s: *out_clip not cleared on failure (%r)" % (name, clip))
        check(needle in msg, "%s: message %r lacks %r" % (name, msg, needle))

    # out_clip == NULL
    err = ctypes.create_string_buffer(256)
    rc = ctx.lib.dvt_create(str(assets / "rpu_l2_neutral.bin").encode(), 1, WARN_FN(), None,
                            None, err, 256)
    check(rc == DVT_E_ARG and b"out_clip" in err.value, "out_clip NULL: rc=%d msg=%r" % (rc, err.value))

    # err_buf NULL / cap 0 must not crash; cap 1 yields an empty string.
    clip = ctypes.c_void_p(0xDEAD)
    rc = ctx.lib.dvt_create(None, 1, WARN_FN(), None, ctypes.byref(clip), None, 0)
    check(rc == DVT_E_ARG, "NULL err_buf: rc=%d" % rc)
    rc, msg, clipv = do_create(ctx, None, 1, err_cap=1)
    check(rc == DVT_E_ARG and msg == "", "err_cap=1: rc=%d msg=%r" % (rc, msg))
    rc, msg, clipv = do_create(ctx, None, 1, err_cap=16)
    check(rc == DVT_E_ARG and 0 < len(msg) <= 15, "err_cap=16: rc=%d msg=%r" % (rc, msg))


def test_short_rpu_warning(ctx):
    assets = ctx.assets
    rpu = assets / "rpu_l2_neutral.bin"
    rpu_frames = len(split_nals(rpu.read_bytes()))
    check(rpu_frames >= 2, "expected >= 2 RPU frames, got %d" % rpu_frames)
    video_frames = rpu_frames + 3

    records = []
    cb = make_warn(records)
    rc, msg, clip = do_create(ctx, rpu, video_frames, cb, ctypes.c_void_p(0x1234))
    check(rc == DVT_OK and clip, "create with short RPU failed: rc=%d msg=%r" % (rc, msg))
    check(len(records) == 1, "warning callback called %d times, expected 1" % len(records))
    rec = records[0]
    check(rec["user"] == 0x1234, "warn_user not passed through: %r" % rec["user"])
    check((rec["video"], rec["rpu"], rec["padded"]) == (video_frames, rpu_frames, 3),
          "warning payload wrong: %r" % rec)
    check(rec["message"] and all(str(n) in rec["message"] for n in (video_frames, rpu_frames, 3)),
          "warning message missing counts: %r" % rec["message"])

    Y, U, V = make_pattern(16, 12, 101)
    last_rc, last_msg, last_out = render_np(ctx, clip, rpu_frames - 1, Y, U, V)
    check(last_rc == DVT_OK, "render of last RPU frame failed: %s" % last_msg)
    for idx in range(rpu_frames, video_frames):
        rc, msg, out = render_np(ctx, clip, idx, Y, U, V)
        check(rc == DVT_OK, "padded frame %d failed: %s" % (idx, msg))
        check(all(np.array_equal(a, b) for a, b in zip(out, last_out)),
              "padded frame %d does not repeat the last RPU frame" % idx)
        check(low6_ok(out), "low 6 bits nonzero on padded frame %d" % idx)
    ctx.lib.dvt_destroy(clip)

    # Exact length and longer RPU: no warning.  NULL callback: accepted.
    for frames, want in ((rpu_frames, 0), (1, 0)):
        recs = []
        cb2 = make_warn(recs)
        rc, msg, c = do_create(ctx, rpu, frames, cb2)
        check(rc == DVT_OK and c, "create frames=%d failed: %s" % (frames, msg))
        check(len(recs) == want, "frames=%d: %d warnings, expected %d" % (frames, len(recs), want))
        ctx.lib.dvt_destroy(c)
    rc, msg, c = do_create(ctx, rpu, video_frames, None)
    check(rc == DVT_OK and c, "create with NULL warn callback failed: %s" % msg)
    ctx.lib.dvt_destroy(c)


def test_out_of_range_and_tail(ctx):
    assets = ctx.assets
    rpu = assets / "rpu_l2_neutral.bin"
    data = rpu.read_bytes()
    nals = split_nals(data)
    rpu_frames = len(nals)
    check(rpu_frames >= 2, "expected >= 2 NALs")
    rc, msg, clip = do_create(ctx, rpu, rpu_frames)
    check(rc == DVT_OK and clip, "create failed: %s" % msg)
    Y, U, V = make_pattern(16, 12, 202)
    for bad_idx in (rpu_frames, rpu_frames + 100, 1 << 63, (1 << 64) - 1):
        rc, msg, _ = render_np(ctx, clip, bad_idx, Y, U, V)
        check(rc == DVT_E_FRAME_INDEX, "idx=%d: rc=%d msg=%r" % (bad_idx, rc, msg))
        check(("frame %d:" % bad_idx) in msg and "out of range" in msg,
              "idx=%d: message %r" % (bad_idx, msg))
    ctx.lib.dvt_destroy(clip)

    # Corrupt frame 1 payload: ignored when video_frames=1 (longer RPU),
    # reported with frame number when video_frames=2.
    b1, e1 = nals[1]
    check(e1 - b1 > 8, "frame 1 NAL too short")
    bad = bytearray(data)
    bad[b1 + 5] ^= 0x01
    corrupt = ctx.tmp / "tail_corrupt.bin"
    corrupt.write_bytes(bytes(bad))
    rc, msg, c1 = do_create(ctx, corrupt, 1)
    check(rc == DVT_OK and c1, "corrupted RPU tail not ignored for video_frames=1: rc=%d msg=%r" % (rc, msg))
    rc, msg, c2 = do_create(ctx, corrupt, 2)
    check(rc == DVT_E_RPU and c2 is None, "corrupted tail accepted for video_frames=2: rc=%d msg=%r" % (rc, msg))
    check("RPU frame 1" in msg and "CRC" in msg, "frame-1 CRC message wrong: %r" % msg)
    rc, msg, cgood = do_create(ctx, rpu, 1)
    check(rc == DVT_OK, "create good failed")
    _, _, o1 = render_np(ctx, c1, 0, Y, U, V)
    _, _, o2 = render_np(ctx, cgood, 0, Y, U, V)
    check(all(np.array_equal(a, b) for a, b in zip(o1, o2)),
          "frame 0 output changed by corrupted tail")
    for c in (c1, cgood):
        ctx.lib.dvt_destroy(c)


def test_crc_errors(ctx):
    rpu = ctx.assets / "rpu_l2_neutral.bin"
    data = rpu.read_bytes()
    nals = split_nals(data)
    check(len(nals) >= 2, "expected >= 2 NALs")
    for frame_idx, flip in ((0, 12), (1, 5)):
        begin, end = nals[frame_idx]
        check(end - begin > flip + 1, "frame %d NAL too short" % frame_idx)
        bad = bytearray(data)
        bad[begin + flip] ^= 0x01
        path = ctx.tmp / ("crc_bad_f%d.bin" % frame_idx)
        path.write_bytes(bytes(bad))
        rc, msg, clip = do_create(ctx, path, len(nals))
        check(rc == DVT_E_RPU and clip is None,
              "CRC flip frame %d: rc=%d clip=%r msg=%r" % (frame_idx, rc, clip, msg))
        check(("RPU frame %d" % frame_idx) in msg and "CRC" in msg,
              "CRC flip frame %d: message lacks frame index/CRC: %r" % (frame_idx, msg))


def test_render_error_paths(ctx):
    assets = ctx.assets
    rpu = assets / "rpu_l2_neutral.bin"
    rpu_frames = len(split_nals(rpu.read_bytes()))
    rc, msg, clip = do_create(ctx, rpu, rpu_frames)
    check(rc == DVT_OK and clip, "create failed: %s" % msg)
    W, H = 8, 6
    Y, U, V = make_pattern(W, H, 303)
    Y0, U0, V0 = Y.copy(), U.copy(), V.copy()
    rc, msg, base = render_np(ctx, clip, 0, Y, U, V)
    check(rc == DVT_OK, "baseline render failed: %s" % msg)
    check(low6_ok(base), "baseline low 6 bits nonzero")
    check(all(np.array_equal(a, b) for a, b in zip((Y, U, V), (Y0, U0, V0))),
          "input planes were modified by render")

    err = ctypes.create_string_buffer(1024)
    OY = np.zeros((H, W), np.uint16)
    OU = np.zeros((H // 2, W // 2), np.uint16)
    OV = np.zeros((H // 2, W // 2), np.uint16)

    def call(clip_arg, idx, w, h, fin, fout, opts=None):
        err.value = b""
        op = ctypes.byref(opts) if opts is not None else None
        return ctx.lib.dvt_render(clip_arg, idx, w, h, ctypes.byref(fin), ctypes.byref(fout),
                                  op, err, 1024), err.value.decode("utf-8", "replace")

    def fin_of(Ya, Ua, Va, ys=None, us=None, vs=None, yptr=None, uptr=None, vptr=None):
        return FrameInput(yptr if yptr is not None else Ya.ctypes.data_as(PU16),
                          uptr if uptr is not None else Ua.ctypes.data_as(PU16),
                          vptr if vptr is not None else Va.ctypes.data_as(PU16),
                          ys if ys is not None else Ya.strides[0],
                          us if us is not None else Ua.strides[0],
                          vs if vs is not None else Va.strides[0])

    def fout_of(ys=None, us=None, vs=None, uptr=None):
        return FrameOutput(OY.ctypes.data_as(PU16),
                           uptr if uptr is not None else OU.ctypes.data_as(PU16),
                           OV.ctypes.data_as(PU16),
                           ys if ys is not None else OY.strides[0],
                           us if us is not None else OU.strides[0],
                           vs if vs is not None else OV.strides[0])

    fin = fin_of(Y, U, V)
    fout = fout_of()

    r, m = call(None, 0, W, H, fin, fout)
    check(r == DVT_E_ARG and "clip is null" in m, "NULL clip: %d %r" % (r, m))
    r, m = call(clip, 0, W, H, fin, fout)
    check(r == DVT_OK, "plain call failed: %s" % m)

    # NULL plane structs
    r = ctx.lib.dvt_render(clip, 0, W, H, None, ctypes.byref(fout), None, err, 1024)
    check(r == DVT_E_ARG and b"frame 0:" in err.value, "NULL in: %d %r" % (r, err.value))
    r = ctx.lib.dvt_render(clip, 0, W, H, ctypes.byref(fin), None, None, err, 1024)
    check(r == DVT_E_ARG and b"frame 0:" in err.value, "NULL out: %d %r" % (r, err.value))

    # Options
    for k, res in ((1, 0), (0xFFFFFFFF, 0), (0, 1), (0, 2), (0, 3)):
        o = RenderOpts()
        o.kernel = k
        if res:
            o.reserved[res - 1] = 1
        r, m = call(clip, 0, W, H, fin, fout, o)
        check(r == DVT_E_ARG and m.startswith("frame 0:"), "opts k=%d res=%d: %d %r" % (k, res, r, m))
    o = RenderOpts()
    o.kernel = 0
    r, m = call(clip, 0, W, H, fin, fout, o)
    check(r == DVT_OK, "explicit scalar opts rejected: %s" % m)

    # Dimensions
    for w, h in ((0, H), (W, 0), (3, H), (W, 5), (1, 1), (1 << 31, H), (W, 1 << 31)):
        r, m = call(clip, 0, w, h, fin, fout)
        check(r == DVT_E_RENDER and m.startswith("frame 0:"),
              "dims %dx%d: rc=%d msg=%r" % (w, h, r, m))
    r, m = call(clip, 1, 3, H, fin, fout)
    check(r == DVT_E_RENDER and m.startswith("frame 1:"), "frame prefix on render error: %d %r" % (r, m))

    # Plane pointers and strides
    r, m = call(clip, 0, W, H, fin_of(Y, U, V, yptr=PU16()), fout)
    check(r == DVT_E_RENDER and "input Y" in m and "null" in m, "NULL input Y: %d %r" % (r, m))
    r, m = call(clip, 0, W, H, fin, fout_of(uptr=PU16()))
    check(r == DVT_E_RENDER and "output U" in m and "null" in m, "NULL output U: %d %r" % (r, m))

    raw = ctypes.create_string_buffer(W * H * 2 + 8)
    odd_ptr = ctypes.cast(ctypes.c_void_p(ctypes.addressof(raw) + 1), PU16)
    r, m = call(clip, 0, W, H, fin_of(Y, U, V, yptr=odd_ptr), fout)
    check(r == DVT_E_RENDER and "aligned" in m, "misaligned Y: %d %r" % (r, m))

    r, m = call(clip, 0, W, H, fin_of(Y, U, V, ys=W * 2 + 1), fout)
    check(r == DVT_E_RENDER and "even" in m, "odd stride: %d %r" % (r, m))
    r, m = call(clip, 0, W, H, fin_of(Y, U, V, ys=W * 2 - 2), fout)
    check(r == DVT_E_RENDER and "smaller" in m, "small stride: %d %r" % (r, m))
    r, m = call(clip, 0, W, H, fin_of(Y, U, V, ys=1 << 62), fout)
    check(r == DVT_E_RENDER and "overflows" in m, "overflow stride: %d %r" % (r, m))
    r, m = call(clip, 0, W, H, fin, fout_of(us=1))
    check(r == DVT_E_RENDER and "output U" in m, "output odd stride: %d %r" % (r, m))

    Ybad = Y.copy()
    Ybad[1, 3] = 4096
    r, m = call(clip, 0, W, H, fin_of(Ybad, U, V), fout)
    check(r == DVT_E_RENDER and "exceeds 4095" in m, "sample 4096: %d %r" % (r, m))
    Ubad = U.copy()
    Ubad[0, 0] = 65535
    r, m = call(clip, 0, W, H, fin_of(Y, Ubad, V), fout)
    check(r == DVT_E_RENDER and "input U" in m, "sample 65535: %d %r" % (r, m))

    # err_buf NULL / cap 0
    r = ctx.lib.dvt_render(None, 0, W, H, ctypes.byref(fin), ctypes.byref(fout), None, None, 0)
    check(r == DVT_E_ARG, "NULL err_buf render: %d" % r)

    # Minimum 2x2 frame renders, with low 6 bits zero.
    Y2 = np.array([[0, 4095], [2048, 77]], np.uint16)
    U2 = np.array([[512]], np.uint16)
    V2 = np.array([[3500]], np.uint16)
    r, m, out2 = render_np(ctx, clip, 0, Y2, U2, V2)
    check(r == DVT_OK and low6_ok(out2), "2x2 render failed: %d %r" % (r, m))

    # Independent padded strides: padding is never read (filled with 0xFFFF)
    # and never written (output padding keeps 0xAAAA).
    pad = 3
    Yp = np.full((H, W + pad), 0xFFFF, np.uint16)
    Up = np.full((H // 2, W // 2 + pad), 0xFFFF, np.uint16)
    Vp = np.full((H // 2, W // 2 + pad), 0xFFFF, np.uint16)
    Yp[:, :W] = Y
    Up[:, :W // 2] = U
    Vp[:, :W // 2] = V
    OYp = np.full((H, W + pad), 0xAAAA, np.uint16)
    OUp = np.full((H // 2, W // 2 + pad), 0xAAAA, np.uint16)
    OVp = np.full((H // 2, W // 2 + pad), 0xAAAA, np.uint16)
    fin_p = fin_of(Yp, Up, Vp, yptr=Yp[:, :W].ctypes.data_as(PU16),
                   uptr=Up[:, :W // 2].ctypes.data_as(PU16),
                   vptr=Vp[:, :W // 2].ctypes.data_as(PU16))
    fout_p = FrameOutput(OYp[:, :W].ctypes.data_as(PU16), OUp[:, :W // 2].ctypes.data_as(PU16),
                         OVp[:, :W // 2].ctypes.data_as(PU16),
                         OYp.strides[0], OUp.strides[0], OVp.strides[0])
    r, m = call(clip, 0, W, H, fin_p, fout_p)
    check(r == DVT_OK, "padded-stride render failed: %d %r" % (r, m))
    check(np.array_equal(OYp[:, :W], base[0]) and np.array_equal(OUp[:, :W // 2], base[1]) and
          np.array_equal(OVp[:, :W // 2], base[2]), "padded-stride output differs from tight output")
    check(np.all(OYp[:, W:] == 0xAAAA) and np.all(OUp[:, W // 2:] == 0xAAAA) and
          np.all(OVp[:, W // 2:] == 0xAAAA), "render wrote into output row padding")
    check(np.all(Yp[:, W:] == 0xFFFF) and np.all(Up[:, W // 2:] == 0xFFFF) and
          np.all(Vp[:, W // 2:] == 0xFFFF), "render modified input padding")

    ctx.lib.dvt_destroy(clip)


def test_destroy_and_lifecycle(ctx):
    rpu = ctx.assets / "rpu_l2_neutral.bin"
    ctx.lib.dvt_destroy(None)  # NULL accepted
    rc1, m1, a = do_create(ctx, rpu, 1)
    rc2, m2, b = do_create(ctx, rpu, 1)
    check(rc1 == DVT_OK and rc2 == DVT_OK and a and b and a != b, "create failed: %s %s" % (m1, m2))
    Y, U, V = make_pattern(16, 12, 404)
    _, _, oa = render_np(ctx, a, 0, Y, U, V)
    ctx.lib.dvt_destroy(a)
    rc, msg, ob = render_np(ctx, b, 0, Y, U, V)
    check(rc == DVT_OK, "render after destroying another clip failed: %s" % msg)
    check(all(np.array_equal(x, y) for x, y in zip(oa, ob)), "clip outputs differ")
    ctx.lib.dvt_destroy(b)
    rc, msg, _ = render_np(ctx, None, 0, Y, U, V)
    check(rc == DVT_E_ARG and "clip is null" in msg, "render after destroy: %d %r" % (rc, msg))
    for _ in range(32):
        rc, msg, c = do_create(ctx, rpu, 1)
        check(rc == DVT_OK and c, "repeated create failed: %s" % msg)
        ctx.lib.dvt_destroy(c)


def test_clip_isolation(ctx):
    assets = ctx.assets
    names = ("rpu_l2_neutral.bin", "rpu_l2.bin", "rpu_p3.bin", "rpu_extra_l1.bin")
    Y, U, V = make_pattern(64, 48, 505)
    # A smoother, non-random frame as well (random noise can hide matrix-only changes).
    ys = np.linspace(64, 960, 64).astype(np.uint16)[None, :].repeat(48, 0)
    us = np.linspace(200, 800, 32).astype(np.uint16)[None, :].repeat(24, 0)
    vs = np.linspace(800, 200, 32).astype(np.uint16)[None, :].repeat(24, 0)
    for tag, planes in (("random", (Y, U, V)), ("ramp", (ys, us, vs))):
        outs = {}
        for name in names:
            rpu = assets / name
            rc, msg, clip = do_create(ctx, rpu, len(split_nals(rpu.read_bytes())))
            check(rc == DVT_OK and clip, "create %s failed: %s" % (name, msg))
            rc, msg, out = render_np(ctx, clip, 0, *planes)
            check(rc == DVT_OK, "render %s failed: %s" % (name, msg))
            check(low6_ok(out), "%s low 6 bits nonzero" % name)
            outs[name] = tuple(a.tobytes() for a in out)
            ctx.lib.dvt_destroy(clip)
        check(outs[names[0]] != outs[names[1]], "%s: neutral and non-neutral L2 outputs identical" % tag)
        check(outs[names[0]] != outs[names[2]], "%s: neutral and P3 outputs identical" % tag)
        check(outs[names[0]] != outs[names[3]], "%s: neutral and extra-L1 outputs identical" % tag)
        check(outs[names[1]] != outs[names[2]], "%s: non-neutral L2 and P3 outputs identical" % tag)


def test_official_neutral_colorpatches_digest(ctx):
    path = ctx.assets / "colorpatches.yuv"
    W, H = 1920, 1080
    raw = path.read_bytes()
    check(len(raw) == W * H * 3, "colorpatches.yuv size %d != %d" % (len(raw), W * H * 3))
    a = np.frombuffer(raw, dtype="<u2")
    check(int(a.max()) <= 1023, "colorpatches input is not 10-bit (max=%d)" % int(a.max()))
    n = W * H
    m = (W // 2) * (H // 2)
    Y10 = a[:n].reshape(H, W)
    U10 = a[n:n + m].reshape(H // 2, W // 2)
    V10 = a[n + m:].reshape(H // 2, W // 2)
    # 10-bit codes enter the 12-bit API shifted left by 2.
    Y = (Y10.astype(np.uint16) << 2)
    U = (U10.astype(np.uint16) << 2)
    V = (V10.astype(np.uint16) << 2)
    rpu = ctx.assets / "rpu_l2_neutral.bin"
    rc, msg, clip = do_create(ctx, rpu, 1)
    check(rc == DVT_OK and clip, "create failed: %s" % msg)
    rc, msg, out = render_np(ctx, clip, 0, Y, U, V)
    ctx.lib.dvt_destroy(clip)
    check(rc == DVT_OK, "colorpatches render failed: %s" % msg)
    for name, p in zip(("Y", "U", "V"), out):
        check(p.shape == ((H, W) if name == "Y" else (H // 2, W // 2)), "plane %s shape" % name)
        check(not np.any(p & np.uint16(0x3F)), "low 6 bits nonzero in plane %s" % name)
    h = hashlib.md5()
    for p in out:
        h.update((p >> 6).astype("<u2").tobytes())
    digest = h.hexdigest()
    check(digest == OFFICIAL_COLORPATCHES_NEUTRAL_MD5,
          "neutral colorpatches MD5 %s != official %s" % (digest, OFFICIAL_COLORPATCHES_NEUTRAL_MD5))
    return ["colorpatches_neutral md5=%s (matches official)" % digest]


def test_random_concurrency(ctx):
    assets = ctx.assets
    clip_files = {
        "neutral": "rpu_l2_neutral.bin",
        "l2": "rpu_l2.bin",
        "p3": "rpu_p3.bin",
        "extra_l1": "rpu_extra_l1.bin",
    }
    clips, clip_frames = {}, {}
    for name, fn in clip_files.items():
        rpu = assets / fn
        nf = len(split_nals(rpu.read_bytes()))
        rc, msg, c = do_create(ctx, rpu, nf)
        check(rc == DVT_OK and c, "create %s failed: %s" % (name, msg))
        clips[name] = c
        clip_frames[name] = nf
    W, H = 32, 20
    patterns = [make_pattern(W, H, 900 + i) for i in range(4)]
    expected = {}
    for name in clip_files:
        for fi in range(clip_frames[name]):
            for pi, (Y, U, V) in enumerate(patterns):
                rc, msg, out = render_np(ctx, clips[name], fi, Y, U, V)
                check(rc == DVT_OK, "sequential render %s/%d/%d failed: %s" % (name, fi, pi, msg))
                check(low6_ok(out), "low 6 bits nonzero %s/%d/%d" % (name, fi, pi))
                expected[(name, fi, pi)] = tuple(a.tobytes() for a in out)
    check(expected[("neutral", 0, 0)] != expected[("l2", 0, 0)],
          "neutral and l2 expected outputs are identical")
    check(expected[("neutral", 0, 0)] != expected[("p3", 0, 0)],
          "neutral and p3 expected outputs are identical")

    n_threads = 8
    iters = 60
    errors = []
    lock = threading.Lock()
    names = sorted(clip_files)
    barrier = threading.Barrier(n_threads)

    def worker(tid):
        rng = random.Random(0xC0FFEE + tid)
        local = []
        barrier.wait()
        for i in range(iters):
            name = rng.choice(names)
            fi = rng.randrange(clip_frames[name])
            pi = rng.randrange(len(patterns))
            Y, U, V = patterns[pi]
            rc, msg, out = render_np(ctx, clips[name], fi, Y, U, V)
            if rc != DVT_OK:
                local.append("t%d: render rc=%d msg=%s" % (tid, rc, msg))
                continue
            if tuple(a.tobytes() for a in out) != expected[(name, fi, pi)]:
                local.append("t%d: mismatch clip=%s frame=%d pat=%d" % (tid, name, fi, pi))
            if i % 20 == 0:
                # Private clip per thread, independent cache, destroyed locally.
                pn = rng.choice(names)
                rc2, msg2, c2 = do_create(ctx, assets / clip_files[pn], clip_frames[pn])
                if rc2 != DVT_OK or not c2:
                    local.append("t%d: private create rc=%d msg=%s" % (tid, rc2, msg2))
                    continue
                f2 = rng.randrange(clip_frames[pn])
                p2 = rng.randrange(len(patterns))
                Y2, U2, V2 = patterns[p2]
                rc3, msg3, out3 = render_np(ctx, c2, f2, Y2, U2, V2)
                ctx.lib.dvt_destroy(c2)
                if rc3 != DVT_OK:
                    local.append("t%d: private render rc=%d msg=%s" % (tid, rc3, msg3))
                elif tuple(a.tobytes() for a in out3) != expected[(pn, f2, p2)]:
                    local.append("t%d: private clip mismatch %s/%d/%d" % (tid, pn, f2, p2))
        with lock:
            errors.extend(local)

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(n_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for c in clips.values():
        ctx.lib.dvt_destroy(c)
    check(not errors, "concurrency failures (%d): %s" % (len(errors), "; ".join(errors[:5])))
    return ["%d threads x %d random renders across %d clips, all identical to sequential" %
            (n_threads, iters, len(clips))]


TESTS = [
    ("version_and_exports", test_version_and_exports),
    ("create_errors", test_create_errors),
    ("short_rpu_warning_once", test_short_rpu_warning),
    ("out_of_range_and_tail", test_out_of_range_and_tail),
    ("crc_errors_with_frame", test_crc_errors),
    ("render_error_paths_and_strides", test_render_error_paths),
    ("destroy_lifecycle", test_destroy_and_lifecycle),
    ("clip_isolation", test_clip_isolation),
    ("official_neutral_colorpatches_md5", test_official_neutral_colorpatches_digest),
    ("random_concurrency", test_random_concurrency),
]


def main(argv=None):
    ap = argparse.ArgumentParser(description="DVTrim 1.1.0 ctypes C ABI acceptance test")
    ap.add_argument("--lib", default=os.environ.get("DVTRIM_LIB") or str(ROOT / "libdvtrim.so"),
                    help="path to libdvtrim.so built from this repo")
    ap.add_argument("--assets", default=os.environ.get("DVTRIM_ASSETS") or str(SIBLING_ASSETS),
                    help="path to the external dee_renderer_cm29/assets directory")
    ap.add_argument("--only", default=None, help="comma-separated test name filter")
    args = ap.parse_args(argv)

    lib_path = Path(args.lib).resolve()
    assets = Path(args.assets).resolve()
    if not lib_path.is_file():
        sys.stderr.write("ERROR: library not found: %s (use --lib or DVTRIM_LIB)\n" % lib_path)
        return 2
    for name in REQUIRED_ASSETS:
        if not (assets / name).is_file():
            sys.stderr.write("ERROR: missing asset %s in %s (use --assets or DVTRIM_ASSETS)\n"
                             % (name, assets))
            return 2

    ctx = Ctx()
    ctx.lib_path = lib_path
    ctx.assets = assets
    try:
        ctx.lib = load_lib(lib_path)
    except AttributeError as exc:
        sys.stderr.write("ERROR: %s does not export the DVTrim 1.1.0 C ABI (%s); "
                         "build it from this repo (CMake target dvtrim)\n" % (lib_path, exc))
        return 2
    ctx.tmp = Path(tempfile.mkdtemp(prefix="dvt-apiqa-", dir="/tmp"))

    print("info: lib=%s" % lib_path)
    print("info: assets=%s" % assets)
    print("info: tmp=%s" % ctx.tmp)
    print("info: dvt_version=%s" % ctx.lib.dvt_version().decode("ascii", "replace"))

    selected = TESTS
    if args.only:
        wanted = {s.strip() for s in args.only.split(",") if s.strip()}
        selected = [t for t in TESTS if t[0] in wanted]

    passed = failed = 0
    for name, fn in selected:
        try:
            notes = fn(ctx) or []
            passed += 1
            print("PASS %s" % name)
            for n in notes:
                print("  note: %s" % n)
        except AssertionError as exc:
            failed += 1
            print("FAIL %s: %s" % (name, exc))
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print("FAIL %s: unexpected %s: %s" % (name, type(exc).__name__, exc))
    print("SUMMARY: %d passed, %d failed, %d selected" % (passed, failed, len(selected)))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
