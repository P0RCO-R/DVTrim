#!/usr/bin/env python3
"""Independent ctypes acceptance test for the DVTrim 1.2.0 native C ABI.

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

Covered (1.2.0): version/exports and ABI struct sizes, `dvt_create` default
cm_offline + old short-RPU callback, `dvt_create_ex` engine selection
(cm_offline/DEE), warning modes (aggregate/per-frame/verbose/none) and event
fields, short-RPU events, the DEE legacy metadata policy, the official DEE
color-patches MD5 through `engine="dee"`, an offline determinism/regression
MD5 (DVTrim convention, not an official reference), create/render error paths,
per-clip isolation, destroy/NULL handling, low-6-bit zero output, padded
strides, default-vs-scalar kernel parity and random concurrency.

The small RPU files under ``tests/native/data/rpu/`` are used for the engine
and warning tests; they are part of the repository, not external assets.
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
REPO_RPU_DIR = HERE / "data" / "rpu"

DVT_OK, DVT_E_ARG, DVT_E_RPU, DVT_E_FRAME_INDEX, DVT_E_RENDER, DVT_E_NOMEM, DVT_E_INTERNAL = range(7)
EXPECTED_VERSION = b"1.2.0"

# Official dee_dv_renderer output for colorpatches.yuv + rpu_l2_neutral.bin
# (10-bit YUV420P, 1920x1080), from dee_renderer_cm29/out/parity_results.json.
# This applies to the DEE engine only (engine="dee" / DVT_ENGINE_DEE).
OFFICIAL_COLORPATCHES_NEUTRAL_MD5 = "17833e085b47bfb2c5329f8ebd06c5a4"
# DVTrim 1.2.0 cm_offline output for the same input, 10-bit YUV420P.  This is
# a DVTrim regression value, NOT an official reference: the YUV420 path is
# DVTrim's own output convention.  The 0-LSB acceptance target is RGB16 against
# the P0-6 cm_offline reference.
OFFLINE_COLORPATCHES_NEUTRAL_MD5 = "7b1d3e2b4b708c70c562c3716d582313"

REQUIRED_ASSETS = ("rpu_l2_neutral.bin", "rpu_l2.bin", "rpu_p3.bin",
                   "rpu_extra_l1.bin", "colorpatches.yuv")
REQUIRED_REPO_RPUS = ("rv_l2_allfields.rpu", "rv_l8_order_t49_t28_t1.rpu",
                      "rv_l2_t42_l8_t1.rpu", "rv_shot2_l8_t28.rpu")

DVT_ENGINE_CM_OFFLINE = 0
DVT_ENGINE_DEE = 1
DVT_WARN_MODE_AGGREGATE = 0
DVT_WARN_MODE_PER_FRAME = 1
DVT_WARN_MODE_VERBOSE = 2
DVT_WARN_MODE_NONE = 4
DVT_WARN_SHORT_RPU = 1
DVT_WARN_L8_TID_FALLBACK = 3
DVT_WARN_L8_FALLBACK = 6
DVT_WARN_L8_MULTIPLE = 8
DVT_WARN_L2_UNKNOWN_TARGET = 10
DVT_WARN_L8_IGNORED_BY_L2 = 12

PU16 = ctypes.POINTER(ctypes.c_uint16)


class Warning(ctypes.Structure):
    _fields_ = [
        ("video_frames", ctypes.c_uint64),
        ("rpu_frames", ctypes.c_uint64),
        ("padded_frames", ctypes.c_uint64),
        ("message", ctypes.c_char_p),
    ]


class WarningEvent(ctypes.Structure):
    _fields_ = [
        ("code", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("frame_index", ctypes.c_uint64),
        ("frame_end", ctypes.c_uint64),
        ("tid", ctypes.c_uint32),
        ("block_count", ctypes.c_uint32),
        ("count", ctypes.c_uint64),
        ("value0", ctypes.c_uint64),
        ("value1", ctypes.c_uint64),
        ("value2", ctypes.c_uint64),
        ("message", ctypes.c_char_p),
    ]


class CreateOpts(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("engine", ctypes.c_uint32),
        ("warning_mode", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32 * 5),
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
WARN2_FN = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.POINTER(WarningEvent))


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
    lib.dvt_create_ex.argtypes = [
        ctypes.c_char_p, ctypes.c_uint64, ctypes.POINTER(CreateOpts), WARN2_FN,
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_char_p,
        ctypes.c_size_t,
    ]
    lib.dvt_create_ex.restype = ctypes.c_int
    lib.dvt_destroy.argtypes = [ctypes.c_void_p]
    lib.dvt_destroy.restype = None
    lib.dvt_render.argtypes = [
        ctypes.c_void_p, ctypes.c_uint64, ctypes.c_uint32, ctypes.c_uint32,
        ctypes.POINTER(FrameInput), ctypes.POINTER(FrameOutput),
        ctypes.POINTER(RenderOpts), ctypes.c_char_p, ctypes.c_size_t,
    ]
    lib.dvt_render.restype = ctypes.c_int
    return lib


def _path_bytes(rpu_path):
    if rpu_path is None:
        return None
    if isinstance(rpu_path, bytes):
        return rpu_path
    return str(rpu_path).encode("utf-8")


def do_create(ctx, rpu_path, frames, warn=None, user=None, err_cap=1024):
    """Create through the legacy dvt_create entry (default cm_offline)."""
    err = ctypes.create_string_buffer(max(err_cap, 1))
    clip = ctypes.c_void_p(0xDEAD)
    # ctypes rejects None for a CFUNCTYPE parameter; WARN_FN() is a NULL pointer.
    warn_arg = warn if warn is not None else WARN_FN()
    rc = ctx.lib.dvt_create(_path_bytes(rpu_path), frames, warn_arg, user,
                            ctypes.byref(clip), err, err_cap)
    msg = err.value.decode("utf-8", "replace") if err_cap > 0 else ""
    return rc, msg, clip.value


def do_create_ex(ctx, rpu_path, frames, engine=DVT_ENGINE_CM_OFFLINE,
                 warning_mode=DVT_WARN_MODE_AGGREGATE, warn=None, user=None,
                 opts=None, err_cap=1024):
    """Create through dvt_create_ex; ``opts`` overrides engine/warning_mode."""
    err = ctypes.create_string_buffer(max(err_cap, 1))
    clip = ctypes.c_void_p(0xDEAD)
    if opts is None:
        opts = CreateOpts()
        opts.struct_size = ctypes.sizeof(CreateOpts)
        opts.engine = engine
        opts.warning_mode = warning_mode
    warn_arg = warn if warn is not None else WARN2_FN()
    rc = ctx.lib.dvt_create_ex(_path_bytes(rpu_path), frames, ctypes.byref(opts),
                               warn_arg, user, ctypes.byref(clip), err, err_cap)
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


def make_warn2(records):
    @WARN2_FN
    def cb(user, event):
        e = event.contents
        msg = ctypes.string_at(e.message).decode("utf-8", "replace") if e.message else None
        records.append({
            "user": user, "code": e.code, "flags": e.flags,
            "frame_index": e.frame_index, "frame_end": e.frame_end,
            "tid": e.tid, "block_count": e.block_count, "count": e.count,
            "value0": e.value0, "value1": e.value1, "value2": e.value2,
            "message": msg,
        })
    return cb


def codes(records):
    return [r["code"] for r in records]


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


def digest_planes(planes):
    h = hashlib.md5()
    for p in planes:
        h.update((p >> 6).astype("<u2").tobytes())
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_version_and_exports(ctx):
    notes = []
    v = ctx.lib.dvt_version()
    check(v == EXPECTED_VERSION, "dvt_version() = %r, expected %r" % (v, EXPECTED_VERSION))
    check(ctypes.sizeof(WarningEvent) == 72, "dvt_warning_event size %d != 72"
          % ctypes.sizeof(WarningEvent))
    check(ctypes.sizeof(CreateOpts) == 32, "dvt_create_opts size %d != 32"
          % ctypes.sizeof(CreateOpts))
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
    for name in ("dvt_version", "dvt_create", "dvt_create_ex", "dvt_destroy", "dvt_render"):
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
    tmp = ctx.tmp
    repo_rpu = REPO_RPU_DIR / "rv_l2_allfields.rpu"
    empty = tmp / "empty.bin"
    empty.write_bytes(b"")
    garbage = tmp / "garbage.bin"
    garbage.write_bytes(b"\xaa" * 64)
    good = repo_rpu.read_bytes()
    trunc = tmp / "trunc.bin"
    trunc.write_bytes(good[:100])
    subdir = tmp / "adir"
    subdir.mkdir(exist_ok=True)

    cases = [
        ("null path", None, 1, DVT_E_ARG, "RPU path"),
        ("empty path", b"", 1, DVT_E_ARG, "RPU path"),
        ("frames=0", repo_rpu, 0, DVT_E_ARG, "video_frames"),
        ("frames=2^32", repo_rpu, 1 << 32, DVT_E_ARG, "video_frames"),
        ("frames=2^64-1", repo_rpu, (1 << 64) - 1, DVT_E_ARG, "video_frames"),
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

    # The same validation through dvt_create_ex (offline default).
    rc, msg, clip = do_create_ex(ctx, None, 1)
    check(rc == DVT_E_ARG and "dvt_create_ex" in msg and "RPU path" in msg,
          "create_ex null path: rc=%d msg=%r" % (rc, msg))
    rc, msg, clip = do_create_ex(ctx, repo_rpu, 0)
    check(rc == DVT_E_ARG and "video_frames" in msg, "create_ex frames=0: rc=%d msg=%r" % (rc, msg))
    rc, msg, clip = do_create_ex(ctx, tmp / "nope.bin", 1)
    check(rc == DVT_E_RPU and "cannot open" in msg, "create_ex missing: rc=%d msg=%r" % (rc, msg))

    # out_clip == NULL
    err = ctypes.create_string_buffer(256)
    rc = ctx.lib.dvt_create(str(repo_rpu).encode(), 1, WARN_FN(), None,
                            None, err, 256)
    check(rc == DVT_E_ARG and b"out_clip" in err.value, "out_clip NULL: rc=%d msg=%r" % (rc, err.value))
    err2 = ctypes.create_string_buffer(256)
    rc = ctx.lib.dvt_create_ex(str(repo_rpu).encode(), 1, None,
                               WARN2_FN(), None, None, err2, 256)
    check(rc == DVT_E_ARG and b"out_clip" in err2.value,
          "create_ex out_clip NULL: rc=%d msg=%r" % (rc, err2.value))

    # err_buf NULL / cap 0 must not crash; cap 1 yields an empty string.
    clip = ctypes.c_void_p(0xDEAD)
    rc = ctx.lib.dvt_create(None, 1, WARN_FN(), None, ctypes.byref(clip), None, 0)
    check(rc == DVT_E_ARG, "NULL err_buf: rc=%d" % rc)
    rc, msg, clipv = do_create(ctx, None, 1, err_cap=1)
    check(rc == DVT_E_ARG and msg == "", "err_cap=1: rc=%d msg=%r" % (rc, msg))
    rc, msg, clipv = do_create(ctx, None, 1, err_cap=16)
    check(rc == DVT_E_ARG and 0 < len(msg) <= 15, "err_cap=16: rc=%d msg=%r" % (rc, msg))


def test_create_opts_validation(ctx):
    rpu = REPO_RPU_DIR / "rv_l2_allfields.rpu"

    def try_opts(mutate):
        o = CreateOpts()
        o.struct_size = ctypes.sizeof(CreateOpts)
        mutate(o)
        return do_create_ex(ctx, rpu, 1, opts=o)

    rc, msg, clip = try_opts(lambda o: setattr(o, "struct_size", 4))
    check(rc == DVT_E_ARG and "struct_size" in msg, "small struct_size: %d %r" % (rc, msg))
    rc, msg, clip = try_opts(lambda o: setattr(o, "engine", 2))
    check(rc == DVT_E_ARG and "unknown engine" in msg, "unknown engine: %d %r" % (rc, msg))
    rc, msg, clip = try_opts(lambda o: setattr(o, "warning_mode", 8))
    check(rc == DVT_E_ARG and "warning_mode" in msg, "unknown mode bits: %d %r" % (rc, msg))
    rc, msg, clip = try_opts(lambda o: setattr(o, "warning_mode", 5))
    check(rc == DVT_E_ARG and "mutually exclusive" in msg, "per_frame+none: %d %r" % (rc, msg))
    rc, msg, clip = try_opts(lambda o: o.reserved.__setitem__(0, 1))
    check(rc == DVT_E_ARG and "reserved" in msg, "reserved: %d %r" % (rc, msg))

    # opts == NULL selects cm_offline + aggregate.
    err = ctypes.create_string_buffer(1024)
    clip = ctypes.c_void_p()
    rc = ctx.lib.dvt_create_ex(str(rpu).encode(), 1, None, WARN2_FN(), None,
                               ctypes.byref(clip), err, 1024)
    check(rc == DVT_OK and clip.value, "opts==NULL create failed: %d %r" % (rc, err.value))
    ctx.lib.dvt_destroy(clip)


def test_short_rpu_warning(ctx):
    rpu = REPO_RPU_DIR / "rv_l2_allfields.rpu"
    rpu_frames = len(split_nals(rpu.read_bytes()))
    check(rpu_frames >= 1, "expected >= 1 RPU frames, got %d" % rpu_frames)
    video_frames = rpu_frames + 3

    # Legacy dvt_create: old callback receives the short-RPU warning only.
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

    # dvt_create_ex: the SHORT_RPU event carries the structured fields.
    events = []
    cb2 = make_warn2(events)
    rc, msg, clip = do_create_ex(ctx, rpu, video_frames, warn=cb2, user=ctypes.c_void_p(0x55))
    check(rc == DVT_OK and clip, "create_ex short RPU failed: %s" % msg)
    short = [e for e in events if e["code"] == DVT_WARN_SHORT_RPU]
    check(len(short) == 1, "expected one SHORT_RPU event, got %r" % codes(events))
    ev = short[0]
    check(ev["user"] == 0x55, "warn2 user not passed through: %r" % ev["user"])
    check((ev["frame_index"], ev["frame_end"], ev["count"]) == (rpu_frames, video_frames - 1, 3),
          "SHORT_RPU frame/count fields wrong: %r" % ev)
    check((ev["value0"], ev["value1"], ev["value2"]) == (video_frames, rpu_frames, 3),
          "SHORT_RPU value fields wrong: %r" % ev)
    check(ev["message"] and all(str(n) in ev["message"] for n in (video_frames, rpu_frames, 3)),
          "SHORT_RPU message missing counts: %r" % ev["message"])
    ctx.lib.dvt_destroy(clip)

    # DEE short RPU: only SHORT_RPU, and none mode suppresses it.
    for mode, want in ((DVT_WARN_MODE_AGGREGATE, 1), (DVT_WARN_MODE_NONE, 0)):
        evs = []
        rc, msg, c = do_create_ex(ctx, rpu, video_frames, engine=DVT_ENGINE_DEE,
                                  warning_mode=mode, warn=make_warn2(evs))
        check(rc == DVT_OK and c, "DEE create_ex short RPU failed: %s" % msg)
        check(len(evs) == want and all(e["code"] == DVT_WARN_SHORT_RPU for e in evs),
              "DEE mode=%d events: %r" % (mode, codes(evs)))
        ctx.lib.dvt_destroy(c)


def test_out_of_range_and_tail(ctx):
    rpu = REPO_RPU_DIR / "rv_shot2_l8_t28.rpu"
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
    rpu = REPO_RPU_DIR / "rv_shot2_l8_t28.rpu"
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
    rpu = REPO_RPU_DIR / "rv_shot2_l8_t28.rpu"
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

    # Default (AVX2) and scalar kernels must agree exactly.
    _, _, dflt = render_np(ctx, clip, 0, Y, U, V)
    sc = RenderOpts()
    sc.kernel = 0
    _, _, scal = render_np(ctx, clip, 0, Y, U, V, opts=sc)
    check(all(np.array_equal(a, b) for a, b in zip(dflt, scal)),
          "default (AVX2) and scalar outputs differ on the offline engine")

    ctx.lib.dvt_destroy(clip)


def test_destroy_and_lifecycle(ctx):
    rpu = REPO_RPU_DIR / "rv_l2_allfields.rpu"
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

    def hashes(engine):
        outs = {}
        for name in names:
            rpu = assets / name
            rc, msg, clip = do_create_ex(ctx, rpu, len(split_nals(rpu.read_bytes())), engine=engine)
            check(rc == DVT_OK and clip, "create %s (engine=%d) failed: %s" % (name, engine, msg))
            rc, msg, out = render_np(ctx, clip, 0, ys, us, vs)
            check(rc == DVT_OK, "render %s failed: %s" % (name, msg))
            check(low6_ok(out), "%s low 6 bits nonzero" % name)
            outs[name] = tuple(a.tobytes() for a in out)
            ctx.lib.dvt_destroy(clip)
        return outs

    off = hashes(DVT_ENGINE_CM_OFFLINE)
    check(off[names[0]] != off[names[1]], "offline: neutral and non-neutral L2 outputs identical")
    check(off[names[0]] != off[names[3]], "offline: neutral and extra-L1 outputs identical")
    # rpu_p3.bin differs from rpu_l2_neutral.bin only in rgb_to_lms; the
    # cm_offline engine uses fixed BT.2020/Dolby matrices and ignores it.
    check(off[names[0]] == off[names[2]],
          "offline: P3-primaries RPU changed the output (rgb_to_lms should be ignored)")
    check(off[names[1]] != off[names[2]], "offline: non-neutral L2 and P3 outputs identical")
    check(off[names[3]] != off[names[2]], "offline: extra-L1 and P3 outputs identical")

    dee = hashes(DVT_ENGINE_DEE)
    check(dee[names[0]] != dee[names[1]], "DEE: neutral and non-neutral L2 outputs identical")
    check(dee[names[0]] != dee[names[2]],
          "DEE: neutral and P3 outputs identical (rgb_to_lms is used by DEE)")
    check(dee[names[0]] != dee[names[3]], "DEE: neutral and extra-L1 outputs identical")
    check(dee[names[1]] != dee[names[2]], "DEE: non-neutral L2 and P3 outputs identical")
    return ["offline ignores rgb_to_lms (P3 == neutral); DEE uses it (P3 != neutral)"]


def test_official_and_offline_colorpatches(ctx):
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

    def render_digest(engine):
        rc, msg, clip = do_create_ex(ctx, rpu, 1, engine=engine)
        check(rc == DVT_OK and clip, "create engine=%d failed: %s" % (engine, msg))
        rc, msg, out = render_np(ctx, clip, 0, Y, U, V)
        ctx.lib.dvt_destroy(clip)
        check(rc == DVT_OK, "colorpatches render (engine=%d) failed: %s" % (engine, msg))
        for name, p in zip(("Y", "U", "V"), out):
            check(p.shape == ((H, W) if name == "Y" else (H // 2, W // 2)), "plane %s shape" % name)
            check(not np.any(p & np.uint16(0x3F)), "low 6 bits nonzero in plane %s" % name)
        return digest_planes(out)

    # DEE legacy: the official dee_dv_renderer MD5 still applies.
    dee = render_digest(DVT_ENGINE_DEE)
    check(dee == OFFICIAL_COLORPATCHES_NEUTRAL_MD5,
          "DEE neutral colorpatches MD5 %s != official %s" % (dee, OFFICIAL_COLORPATCHES_NEUTRAL_MD5))

    # Offline: deterministic, distinct from DEE, and a DVTrim-only regression value.
    off1 = render_digest(DVT_ENGINE_CM_OFFLINE)
    off2 = render_digest(DVT_ENGINE_CM_OFFLINE)
    check(off1 == off2, "offline colorpatches output is not deterministic")
    check(off1 == OFFLINE_COLORPATCHES_NEUTRAL_MD5,
          "offline neutral colorpatches MD5 %s != recorded %s (DVTrim convention, not official)"
          % (off1, OFFLINE_COLORPATCHES_NEUTRAL_MD5))
    check(off1 != dee, "offline and DEE outputs are identical (engine selection did not take effect)")
    return ["DEE md5=%s (official); offline md5=%s (DVTrim regression, not official)" % (dee, off1)]


def test_engine_selection_and_dee_policy(ctx):
    neutral = REPO_RPU_DIR / "rv_l2_allfields.rpu"
    Y, U, V = make_pattern(24, 16, 606)

    # dvt_create uses cm_offline; compare it with an explicit offline clip and
    # with a DEE clip.
    rc, msg, legacy = do_create(ctx, neutral, 1)
    check(rc == DVT_OK and legacy, "legacy create failed: %s" % msg)
    rc, msg, off = do_create_ex(ctx, neutral, 1, engine=DVT_ENGINE_CM_OFFLINE)
    check(rc == DVT_OK and off, "offline create failed: %s" % msg)
    rc, msg, dee = do_create_ex(ctx, neutral, 1, engine=DVT_ENGINE_DEE)
    check(rc == DVT_OK and dee, "DEE create failed: %s" % msg)
    _, _, a = render_np(ctx, legacy, 0, Y, U, V)
    _, _, b = render_np(ctx, off, 0, Y, U, V)
    _, _, c = render_np(ctx, dee, 0, Y, U, V)
    check(all(np.array_equal(x, y) for x, y in zip(a, b)),
          "dvt_create output differs from dvt_create_ex(cm_offline)")
    check(not all(np.array_equal(x, y) for x, y in zip(a, c)),
          "dvt_create output equals DEE output (default engine is not cm_offline)")
    for clip in (legacy, off, dee):
        ctx.lib.dvt_destroy(clip)

    # DEE keeps the 1.1.0 metadata policy: only L2 target 2081, no 2081 -> error.
    # These repository RPUs are accepted by cm_offline (decision C) and rejected
    # by DEE.
    for name in ("rv_l2_t42_l8_t1.rpu", "rv_l8_order_t49_t28_t1.rpu", "rv_shot2_l8_t28.rpu"):
        rpu = REPO_RPU_DIR / name
        frames = 2 if name == "rv_shot2_l8_t28.rpu" else 1
        rc, msg, clip = do_create_ex(ctx, rpu, frames, engine=DVT_ENGINE_DEE)
        check(rc == DVT_E_RPU and clip is None,
              "DEE accepted %s (expected no-2081 error): rc=%d msg=%r" % (name, rc, msg))
        check("no effective L2 block with target_max_pq 2081" in msg,
              "DEE %s error text: %r" % (name, msg))
        rc, msg, clip = do_create_ex(ctx, rpu, frames, engine=DVT_ENGINE_CM_OFFLINE)
        check(rc == DVT_OK and clip, "offline rejected %s: rc=%d msg=%r" % (name, rc, msg))
        ctx.lib.dvt_destroy(clip)

    # A target-1 L2 RPU is accepted by both engines.
    allfields = REPO_RPU_DIR / "rv_l2_allfields.rpu"
    for engine in (DVT_ENGINE_CM_OFFLINE, DVT_ENGINE_DEE):
        rc, msg, clip = do_create_ex(ctx, allfields, 1, engine=engine)
        check(rc == DVT_OK and clip, "engine=%d rejected rv_l2_allfields: %r" % (engine, msg))
        ctx.lib.dvt_destroy(clip)
    return ["dvt_create == cm_offline; DEE rejects non-2081 RPUs, cm_offline accepts them"]


def test_warning_modes(ctx):
    # rv_l8_order_t49_t28_t1: one frame, no L2, three L8 blocks (TID 1, 28, 49).
    rpu = REPO_RPU_DIR / "rv_l8_order_t49_t28_t1.rpu"
    expect = {
        DVT_WARN_MODE_AGGREGATE: [DVT_WARN_L8_FALLBACK, DVT_WARN_L8_MULTIPLE],
        DVT_WARN_MODE_PER_FRAME: [DVT_WARN_L8_FALLBACK, DVT_WARN_L8_MULTIPLE],
        DVT_WARN_MODE_VERBOSE: [DVT_WARN_L8_FALLBACK, DVT_WARN_L8_MULTIPLE],
        DVT_WARN_MODE_NONE: [],
    }
    for mode, want in expect.items():
        evs = []
        rc, msg, clip = do_create_ex(ctx, rpu, 1, warning_mode=mode, warn=make_warn2(evs))
        check(rc == DVT_OK and clip, "mode %d create failed: %s" % (mode, msg))
        check(codes(evs) == want, "rv_l8_order mode %d: %r, expected %r" % (mode, codes(evs), want))
        if mode != DVT_WARN_MODE_NONE:
            by_code = {e["code"]: e for e in evs}
            check(by_code[DVT_WARN_L8_MULTIPLE]["tid"] == 1
                  and by_code[DVT_WARN_L8_MULTIPLE]["block_count"] == 3,
                  "L8_MULTIPLE fields: %r" % by_code[DVT_WARN_L8_MULTIPLE])
            check(by_code[DVT_WARN_L8_FALLBACK]["tid"] == 1
                  and by_code[DVT_WARN_L8_FALLBACK]["count"] == 1,
                  "L8_FALLBACK fields: %r" % by_code[DVT_WARN_L8_FALLBACK])
            check(all(e["message"] for e in evs), "empty warning message: %r" % evs)
        ctx.lib.dvt_destroy(clip)

    # rv_shot2_l8_t28: two frames, L8 TID 28 only -> TID fallback + L8 fallback.
    rpu = REPO_RPU_DIR / "rv_shot2_l8_t28.rpu"
    evs = []
    rc, msg, clip = do_create_ex(ctx, rpu, 2, warning_mode=DVT_WARN_MODE_AGGREGATE,
                                 warn=make_warn2(evs))
    check(rc == DVT_OK and clip, "shot2 create failed: %s" % msg)
    check(codes(evs) == [DVT_WARN_L8_TID_FALLBACK, DVT_WARN_L8_FALLBACK],
          "shot2 aggregate codes: %r" % codes(evs))
    check(all((e["frame_index"], e["frame_end"], e["count"]) == (0, 1, 2) for e in evs),
          "shot2 aggregate frames/counts: %r" % evs)
    check(all(e["tid"] == 28 for e in evs), "shot2 tid: %r" % evs)
    ctx.lib.dvt_destroy(clip)

    evs = []
    rc, msg, clip = do_create_ex(ctx, rpu, 2, warning_mode=DVT_WARN_MODE_PER_FRAME,
                                 warn=make_warn2(evs))
    check(rc == DVT_OK and clip, "shot2 per-frame create failed: %s" % msg)
    check(codes(evs) == [DVT_WARN_L8_TID_FALLBACK, DVT_WARN_L8_FALLBACK,
                         DVT_WARN_L8_TID_FALLBACK, DVT_WARN_L8_FALLBACK],
          "shot2 per-frame codes: %r" % codes(evs))
    check(all(e["count"] == 1 for e in evs), "shot2 per-frame count: %r" % evs)
    check([e["frame_index"] for e in evs] == [0, 0, 1, 1],
          "shot2 per-frame frame_index: %r" % evs)
    ctx.lib.dvt_destroy(clip)

    # rv_l2_t42_l8_t1: L2 target 2112 + L8 T1.  Any L2 disables L8 and no known
    # L2 exists -> neutral + L2_UNKNOWN_TARGET; verbose adds L8_IGNORED_BY_L2.
    rpu = REPO_RPU_DIR / "rv_l2_t42_l8_t1.rpu"
    evs = []
    rc, msg, clip = do_create_ex(ctx, rpu, 1, warning_mode=DVT_WARN_MODE_AGGREGATE,
                                 warn=make_warn2(evs))
    check(rc == DVT_OK and clip, "t42 create failed: %s" % msg)
    check(codes(evs) == [DVT_WARN_L2_UNKNOWN_TARGET], "t42 aggregate codes: %r" % codes(evs))
    ev = evs[0]
    check((ev["tid"], ev["block_count"], ev["value0"]) == (0, 1, 2112),
          "L2_UNKNOWN_TARGET fields: %r" % ev)
    ctx.lib.dvt_destroy(clip)

    evs = []
    rc, msg, clip = do_create_ex(ctx, rpu, 1, warning_mode=DVT_WARN_MODE_VERBOSE,
                                 warn=make_warn2(evs))
    check(rc == DVT_OK and clip, "t42 verbose create failed: %s" % msg)
    check(codes(evs) == [DVT_WARN_L2_UNKNOWN_TARGET, DVT_WARN_L8_IGNORED_BY_L2],
          "t42 verbose codes: %r" % codes(evs))
    ctx.lib.dvt_destroy(clip)

    # rv_l2_allfields: known target 1, no warnings in any mode.
    rpu = REPO_RPU_DIR / "rv_l2_allfields.rpu"
    for mode in (DVT_WARN_MODE_AGGREGATE, DVT_WARN_MODE_PER_FRAME, DVT_WARN_MODE_VERBOSE):
        evs = []
        rc, msg, clip = do_create_ex(ctx, rpu, 1, warning_mode=mode, warn=make_warn2(evs))
        check(rc == DVT_OK and clip, "allfields create failed: %s" % msg)
        check(evs == [], "allfields mode %d emitted %r" % (mode, codes(evs)))
        ctx.lib.dvt_destroy(clip)

    # Short RPU in aggregate mode: metadata events are aggregated over the two
    # RPU frames and the clip-level SHORT_RPU event follows.
    rpu = REPO_RPU_DIR / "rv_shot2_l8_t28.rpu"
    evs = []
    rc, msg, clip = do_create_ex(ctx, rpu, 5, warning_mode=DVT_WARN_MODE_AGGREGATE,
                                 warn=make_warn2(evs))
    check(rc == DVT_OK and clip, "short aggregate create failed: %s" % msg)
    check(codes(evs) == [DVT_WARN_L8_TID_FALLBACK, DVT_WARN_L8_FALLBACK, DVT_WARN_SHORT_RPU],
          "short aggregate codes: %r" % codes(evs))
    short = evs[-1]
    check((short["frame_index"], short["frame_end"], short["count"]) == (2, 4, 3),
          "SHORT_RPU aggregate frame/count: %r" % short)
    check((short["value0"], short["value1"], short["value2"]) == (5, 2, 3),
          "SHORT_RPU aggregate values: %r" % short)
    # Warning mode must not change rendering.
    _, _, out_agg = render_np(ctx, clip, 2, *make_pattern(16, 12, 707))
    ctx.lib.dvt_destroy(clip)
    evs = []
    rc, msg, clip = do_create_ex(ctx, rpu, 5, warning_mode=DVT_WARN_MODE_NONE,
                                 warn=make_warn2(evs))
    check(rc == DVT_OK and clip and evs == [], "none-mode create failed: %s" % msg)
    _, _, out_none = render_np(ctx, clip, 2, *make_pattern(16, 12, 707))
    ctx.lib.dvt_destroy(clip)
    check(all(np.array_equal(a, b) for a, b in zip(out_agg, out_none)),
          "warning mode changed the rendered output")

    # The old dvt_create callback receives no metadata warnings, only short RPU.
    recs = []
    cb = make_warn(recs)
    rc, msg, clip = do_create(ctx, REPO_RPU_DIR / "rv_l8_order_t49_t28_t1.rpu", 1, cb)
    check(rc == DVT_OK and clip, "old create on L8-only failed: %s" % msg)
    check(recs == [], "old callback received metadata warnings: %r" % recs)
    ctx.lib.dvt_destroy(clip)
    recs.clear()
    rc, msg, clip = do_create(ctx, REPO_RPU_DIR / "rv_shot2_l8_t28.rpu", 5, cb)
    check(rc == DVT_OK and clip, "old create short RPU failed: %s" % msg)
    check(len(recs) == 1 and (recs[0]["video"], recs[0]["rpu"], recs[0]["padded"]) == (5, 2, 3),
          "old callback short RPU records: %r" % recs)
    ctx.lib.dvt_destroy(clip)
    return ["aggregate/per-frame/verbose/none codes and fields; old callback is short-RPU only"]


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
    check(expected[("neutral", 0, 0)] == expected[("p3", 0, 0)],
          "offline: neutral and P3 outputs differ (rgb_to_lms should be ignored)")
    check(expected[("neutral", 0, 0)] != expected[("extra_l1", 0, 0)],
          "neutral and extra_l1 expected outputs are identical")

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


def test_builtin_smoke(ctx):
    """Asset-free smoke test using only repository RPUs and synthetic frames."""
    tmp = ctx.tmp
    rpu = tmp / "RPU.bin"
    rpu.write_bytes((REPO_RPU_DIR / "rv_shot2_l8_t28.rpu").read_bytes())
    Y, U, V = make_pattern(16, 12, 700)

    rc, msg, clip = do_create(ctx, rpu, 2)
    check(rc == DVT_OK and clip, "builtin: dvt_create failed: rc=%d msg=%r" % (rc, msg))
    rc0, msg0, o0 = render_np(ctx, clip, 0, Y, U, V)
    rc1, msg1, o1 = render_np(ctx, clip, 1, Y, U, V)
    check(rc0 == DVT_OK and rc1 == DVT_OK,
          "builtin: render failed: %r %r" % (msg0, msg1))
    check(low6_ok(o0) and low6_ok(o1), "builtin: low 6 bits nonzero")
    rc1b, msg1b, o1b = render_np(ctx, clip, 1, Y, U, V)
    check(rc1b == DVT_OK and all(np.array_equal(a, b) for a, b in zip(o1, o1b)),
          "builtin: repeated out-of-order render changed: %s" % msg1b)
    ctx.lib.dvt_destroy(clip)

    rc, msg, clip2 = do_create_ex(ctx, rpu, 2)
    check(rc == DVT_OK and clip2, "builtin: dvt_create_ex failed: rc=%d msg=%r" % (rc, msg))
    rc2, msg2, o2 = render_np(ctx, clip2, 0, Y, U, V)
    check(rc2 == DVT_OK and all(np.array_equal(a, b) for a, b in zip(o0, o2)),
          "builtin: default create_ex differs from dvt_create: %s" % msg2)
    ctx.lib.dvt_destroy(clip2)

    # Short RPU warning through the legacy callback.
    short = tmp / "short.bin"
    short.write_bytes((REPO_RPU_DIR / "rv_l2_allfields.rpu").read_bytes())
    recs = []
    cb = make_warn(recs)
    rc, msg, c = do_create(ctx, short, 3, cb)
    check(rc == DVT_OK and c, "builtin: short RPU create failed: %s" % msg)
    check(len(recs) == 1 and
          (recs[0]["video"], recs[0]["rpu"], recs[0]["padded"]) == (3, 1, 2),
          "builtin: short RPU warning payload: %r" % (recs,))
    ctx.lib.dvt_destroy(c)

    # Corrupted first start code: frame 0 error, never a promoted second record.
    a = (REPO_RPU_DIR / "rv_l2_allfields.rpu").read_bytes()
    b = (REPO_RPU_DIR / "rv_l8_order_t49_t28_t1.rpu").read_bytes()
    bad = bytearray(a + b)
    for i in range(len(bad) - 2):
        if bad[i] == 0 and bad[i + 1] == 0 and bad[i + 2] == 1:
            bad[i + 2] = 2
            break
    bad_path = tmp / "bad-first-start.bin"
    bad_path.write_bytes(bytes(bad))
    rc, msg, c = do_create(ctx, bad_path, 3)
    check(rc == DVT_E_RPU and c is None,
          "builtin: damaged first start code rc=%d clip=%r" % (rc, c))
    check("RPU frame 0" in msg and "non-zero data" in msg,
          "builtin: damaged first start code message: %r" % msg)

    # Missing file names the actual lookup path.
    missing = tmp / "missing-rpu.bin"
    rc, msg, c = do_create(ctx, missing, 1)
    check(rc == DVT_E_RPU and c is None and "missing-rpu.bin" in msg and "cannot open" in msg,
          "builtin: missing path message: rc=%d msg=%r" % (rc, msg))

    # Metadata warnings through dvt_create_ex; NONE suppresses them.
    warn_rpu = REPO_RPU_DIR / "rv_l2_t42_l8_t1.rpu"
    evs = []
    cb2 = make_warn2(evs)
    rc, msg, c = do_create_ex(ctx, warn_rpu, 1, warn=cb2)
    check(rc == DVT_OK and c, "builtin: warning RPU create failed: %s" % msg)
    check(any(e["code"] == DVT_WARN_L2_UNKNOWN_TARGET for e in evs),
          "builtin: expected L2 unknown-target warning, got %r" % codes(evs))
    ctx.lib.dvt_destroy(c)
    evs2 = []
    cb3 = make_warn2(evs2)
    rc, msg, c = do_create_ex(ctx, warn_rpu, 1, warning_mode=DVT_WARN_MODE_NONE, warn=cb3)
    check(rc == DVT_OK and c and not evs2,
          "builtin: NONE emitted events %r" % codes(evs2))
    ctx.lib.dvt_destroy(c)

    # Concurrent out-of-order renders on one shared clip.
    rc, msg, clip = do_create(ctx, rpu, 2)
    check(rc == DVT_OK and clip, "builtin: concurrency create failed: %s" % msg)
    expected = {}
    for n in range(2):
        r, m, planes = render_np(ctx, clip, n, Y, U, V)
        check(r == DVT_OK, "builtin: sequential render %d failed: %s" % (n, m))
        expected[n] = tuple(p.tobytes() for p in planes)
    errors = []
    lock = threading.Lock()
    barrier = threading.Barrier(4)

    def worker(tid):
        rng = random.Random(0xBEEF + tid)
        local = []
        barrier.wait()
        for _ in range(20):
            n = rng.randrange(2)
            r, m, planes = render_np(ctx, clip, n, Y, U, V)
            if r != DVT_OK:
                local.append("t%d frame %d rc=%d %s" % (tid, n, r, m))
            elif tuple(p.tobytes() for p in planes) != expected[n]:
                local.append("t%d frame %d mismatch" % (tid, n))
        with lock:
            errors.extend(local)

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    check(not errors, "builtin: concurrency failures (%d): %s"
          % (len(errors), "; ".join(errors[:5])))
    ctx.lib.dvt_destroy(clip)
    return ["repo RPU smoke: create/render, short warning, frame-0 leading error, "
            "missing path, warning modes, concurrency"]


TESTS = [
    ("version_and_exports", test_version_and_exports),
    ("create_errors", test_create_errors),
    ("create_opts_validation", test_create_opts_validation),
    ("builtin_smoke", test_builtin_smoke),
    ("short_rpu_warning_once", test_short_rpu_warning),
    ("out_of_range_and_tail", test_out_of_range_and_tail),
    ("crc_errors_with_frame", test_crc_errors),
    ("render_error_paths_and_strides", test_render_error_paths),
    ("destroy_lifecycle", test_destroy_and_lifecycle),
    ("clip_isolation", test_clip_isolation),
    ("official_and_offline_colorpatches_md5", test_official_and_offline_colorpatches),
    ("engine_selection_and_dee_policy", test_engine_selection_and_dee_policy),
    ("warning_modes_and_events", test_warning_modes),
    ("random_concurrency", test_random_concurrency),
]

# Tests that still need the external research asset directory.  The remaining
# tests use only repository RPUs and synthetic frames, so a missing asset tree
# skips these cases instead of aborting the whole suite.
ASSET_TESTS = {
    "clip_isolation",
    "official_and_offline_colorpatches_md5",
    "random_concurrency",
}


def main(argv=None):
    ap = argparse.ArgumentParser(description="DVTrim 1.2.0 ctypes C ABI acceptance test")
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
    for name in REQUIRED_REPO_RPUS:
        if not (REPO_RPU_DIR / name).is_file():
            sys.stderr.write("ERROR: missing repository RPU %s\n" % (REPO_RPU_DIR / name))
            return 2
    missing_assets = [name for name in REQUIRED_ASSETS if not (assets / name).is_file()]

    ctx = Ctx()
    ctx.lib_path = lib_path
    ctx.assets = assets
    ctx.assets_ok = not missing_assets
    try:
        ctx.lib = load_lib(lib_path)
    except AttributeError as exc:
        sys.stderr.write("ERROR: %s does not export the DVTrim 1.2.0 C ABI (%s); "
                         "build it from this repo (CMake target dvtrim)\n" % (lib_path, exc))
        return 2
    ctx.tmp = Path(tempfile.mkdtemp(prefix="dvt-apiqa-", dir="/tmp"))

    print("info: lib=%s" % lib_path)
    print("info: assets=%s" % assets)
    if missing_assets:
        print("info: external assets missing (%s); asset tests will be skipped"
              % ", ".join(missing_assets))
    print("info: repo_rpu=%s" % REPO_RPU_DIR)
    print("info: tmp=%s" % ctx.tmp)
    print("info: dvt_version=%s" % ctx.lib.dvt_version().decode("ascii", "replace"))

    selected = TESTS
    if args.only:
        wanted = {s.strip() for s in args.only.split(",") if s.strip()}
        selected = [t for t in TESTS if t[0] in wanted]

    passed = failed = skipped = 0
    for name, fn in selected:
        if name in ASSET_TESTS and not ctx.assets_ok:
            skipped += 1
            print("SKIP %s: external assets missing" % name)
            continue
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
    print("SUMMARY: %d passed, %d skipped, %d failed, %d selected"
          % (passed, skipped, failed, len(selected)))
    if failed:
        return 1
    if passed == 0 and skipped > 0:
        return 77  # only skipped asset tests ran; never report that as a pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
