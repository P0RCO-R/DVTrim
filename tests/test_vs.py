#!/usr/bin/env python3
"""Real VapourSynth acceptance test for the DVTrim 1.2.0 Python wrapper.

Usage::

    python3 -B tests/test_vs.py --lib /tmp/dvt-buildfix-XXXX/out/libdvtrim.so \
        --assets ../dee_renderer_cm29/assets

The test never imports the module from the repository root (which may hold a
stale 1.0 library): it creates a fresh ``tempfile.mkdtemp(prefix="dvt-vs-",
dir="/tmp")``, copies ``DVTrim.py`` and the selected native library into it,
and imports the copy.  No file is written into the repository or asset tree.
Only the standard library and VapourSynth are used; NumPy is not required.

If VapourSynth is missing the test reports SKIP and exits with status 77; it
never reports a pass without running.
"""
from __future__ import annotations

import argparse
import array
import ctypes
import hashlib
import os
import pathlib
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import warnings

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SIBLING_ASSETS = ROOT.parent / "dee_renderer_cm29" / "assets"
REPO_RPU_DIR = ROOT / "tests" / "native" / "data" / "rpu"
# Official dee_dv_renderer output for colorpatches.yuv + rpu_l2_neutral.bin
# (10-bit YUV420P, 1920x1080).  This applies to the DEE engine only.
OFFICIAL_COLORPATCHES_NEUTRAL_MD5 = "17833e085b47bfb2c5329f8ebd06c5a4"
# DVTrim 1.2.0 cm_offline output for the same input (10-bit YUV420P).  This is
# a DVTrim regression value, NOT an official reference: the YUV420 path is
# DVTrim's own output convention.
OFFLINE_COLORPATCHES_NEUTRAL_MD5 = "7b1d3e2b4b708c70c562c3716d582313"

try:
    import vapoursynth as vs
except Exception as exc:  # pragma: no cover - environment dependent
    sys.stderr.write("SKIP: VapourSynth is not available: %s\n" % (exc,))
    raise SystemExit(77)


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def load_wrapper(module_dir: pathlib.Path):
    sys.path.insert(0, str(module_dir))
    import DVTrim  # noqa: E402
    check(pathlib.Path(DVTrim.__file__).resolve().parent == module_dir.resolve(),
          "imported DVTrim from %s, expected %s" % (DVTrim.__file__, module_dir))
    return DVTrim


def _plane_array(frame, plane):
    w = frame.width if plane == 0 else frame.width // 2
    h = frame.height if plane == 0 else frame.height // 2
    stride = frame.get_stride(plane)
    ptr = frame.get_read_ptr(plane).value
    buf = (ctypes.c_uint16 * (stride // 2 * h)).from_address(ptr)
    rows = []
    for r in range(h):
        rows.append(list(buf[r * (stride // 2): r * (stride // 2) + w]))
    return rows


def _tight_bytes(frame, plane):
    w = frame.width if plane == 0 else frame.width // 2
    h = frame.height if plane == 0 else frame.height // 2
    stride = frame.get_stride(plane)
    ptr = frame.get_read_ptr(plane).value
    out = bytearray()
    for r in range(h):
        out += (ctypes.c_uint8 * (w * 2)).from_address(ptr + r * stride)
    return bytes(out)


def _write_plane(frame, plane, rows):
    w = frame.width if plane == 0 else frame.width // 2
    h = frame.height if plane == 0 else frame.height // 2
    stride = frame.get_stride(plane)
    ptr = frame.get_write_ptr(plane).value
    for r in range(h):
        row = rows[r]
        check(len(row) == w, "test row width mismatch")
        (ctypes.c_uint16 * w).from_address(ptr + r * stride)[:] = row


def make_src_clip(width, height, data_fn, length, fps=(24000, 1001), props=None):
    core = vs.core
    blank = core.std.BlankClip(width=width, height=height, format=vs.YUV420P12,
                               length=length, fpsnum=fps[0], fpsden=fps[1], keep=True)

    def fill(n, f):
        out = core.create_video_frame(vs.YUV420P12, width, height)
        y, u, v = data_fn(n)
        _write_plane(out, 0, y)
        _write_plane(out, 1, u)
        _write_plane(out, 2, v)
        return out

    clip = core.std.ModifyFrame(blank, blank, fill)
    if props:
        with warnings.catch_warnings():
            # Setting the legacy _ColorRange key is deliberate in property tests.
            warnings.simplefilter("ignore", DeprecationWarning)
            clip = core.std.SetFrameProps(clip, **props)
    return clip


def read_colorpatches(assets: pathlib.Path, width=1920, height=1080):
    raw = (assets / "colorpatches.yuv").read_bytes()
    check(len(raw) == width * height * 3,
          "colorpatches.yuv size %d != %d" % (len(raw), width * height * 3))
    a = array.array("H")
    a.frombytes(raw)
    if sys.byteorder != "little":
        a.byteswap()
    n = width * height
    m = (width // 2) * (height // 2)
    y = [[a[r * width + c] << 2 for c in range(width)] for r in range(height)]
    u = [[a[n + r * (width // 2) + c] << 2 for c in range(width // 2)]
         for r in range(height // 2)]
    v = [[a[n + m + r * (width // 2) + c] << 2 for c in range(width // 2)]
         for r in range(height // 2)]
    return y, u, v


def md5_from_frame(frame):
    h = hashlib.md5()
    for plane in range(3):
        w = frame.width if plane == 0 else frame.width // 2
        hgt = frame.height if plane == 0 else frame.height // 2
        stride = frame.get_stride(plane)
        ptr = frame.get_read_ptr(plane).value
        buf = (ctypes.c_uint16 * (stride // 2 * hgt)).from_address(ptr)
        out = array.array("H")
        for r in range(hgt):
            out.extend((v >> 6) for v in buf[r * (stride // 2): r * (stride // 2) + w])
        if sys.byteorder != "little":
            out.byteswap()
        h.update(out.tobytes())
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_import_without_numpy(ctx):
    """The wrapper must import and run with NumPy blocked."""
    rpu = REPO_RPU_DIR / "rv_l2_allfields.rpu"
    code = (
        "import sys, pathlib\n"
        "sys.modules['numpy'] = None\n"
        "sys.path.insert(0, %r)\n"
        "import vapoursynth as vs\n"
        "import DVTrim\n"
        "c = vs.core.std.BlankClip(width=4, height=4, format=vs.YUV420P12, length=1)\n"
        "o = DVTrim.DVTrim(c, %r)\n"
        "f = o.get_frame(0)\n"
        "assert f.format.id == vs.YUV420P16\n"
        "print('OK', DVTrim.__version__)\n"
    ) % (str(ctx.module_dir), str(rpu))
    r = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True)
    check(r.returncode == 0, "no-numpy subprocess failed: %s" % (r.stderr or r.stdout))
    check(("OK %s" % ctx.module.__version__) in r.stdout,
          "unexpected subprocess output: %r" % r.stdout)
    return ["wrapper imported and rendered with numpy blocked"]


def test_input_validation(ctx):
    D = ctx.module
    rpu = REPO_RPU_DIR / "rv_l2_allfields.rpu"
    good = ctx.src16
    for bad in (
        vs.core.std.BlankClip(width=16, height=12, format=vs.YUV420P10, length=1),
        vs.core.std.BlankClip(width=16, height=12, format=vs.YUV420P16, length=1),
        vs.core.std.BlankClip(width=16, height=12, format=vs.YUV420P8, length=1),
        vs.core.std.BlankClip(width=16, height=12, format=vs.YUV444P12, length=1),
        vs.core.std.BlankClip(width=16, height=12, format=vs.YUV422P12, length=1),
        vs.core.std.BlankClip(width=16, height=12, format=vs.GRAY12, length=1),
    ):
        try:
            D.DVTrim(bad, rpu)
            raise AssertionError("accepted format %s" % bad.format.name)
        except ValueError:
            pass
    for badclip in (None, object(), "clip", 1):
        try:
            D.DVTrim(badclip, rpu)
            raise AssertionError("accepted non-VideoNode %r" % (badclip,))
        except TypeError:
            pass
    for badrpu in (None, 123, ["x"], object()):
        try:
            D.DVTrim(good, badrpu)
            raise AssertionError("accepted rpu %r" % (badrpu,))
        except TypeError:
            pass
    # A NUL byte would truncate the C path; reject it before native creation.
    class _NulPath:
        def __fspath__(self):
            return "nul\0path.bin"

    for badpath in (str(rpu) + "\0x", os.fsencode(str(rpu)) + b"\0x",
                    _NulPath()):
        try:
            D.DVTrim(good, badpath)
            raise AssertionError("accepted embedded NUL in RPU path %r" %
                                 (badpath,))
        except ValueError as exc:
            check("NUL" in str(exc), "NUL path error unclear: %s" % exc)
    try:
        D.DVTrim(good, ctx.tmp / "missing.bin")
        raise AssertionError("accepted missing RPU")
    except RuntimeError as exc:
        check("RPU" in str(exc) or "open" in str(exc), "missing RPU error unclear: %s" % exc)
    empty = ctx.tmp / "empty.bin"
    empty.write_bytes(b"")
    try:
        D.DVTrim(good, empty)
        raise AssertionError("accepted empty RPU")
    except RuntimeError as exc:
        check("empty" in str(exc).lower(), "empty RPU error unclear: %s" % exc)
    garbage = ctx.tmp / "garbage.bin"
    garbage.write_bytes(b"\xaa" * 64)
    try:
        D.DVTrim(good, garbage)
        raise AssertionError("accepted garbage RPU")
    except RuntimeError as exc:
        check("RPU frame 0" in str(exc), "garbage RPU error lacks frame: %s" % exc)
    # 1.0 keyword arguments must be rejected by the only supported signature.
    try:
        D.DVTrim(good, str(rpu), l2_path=None)
        raise AssertionError("accepted legacy l2_path argument")
    except TypeError:
        pass
    # Only the two documented engine names are accepted.
    for bad_engine in ("offline", "DEE", "", None, 0):
        try:
            D.DVTrim(good, rpu, engine=bad_engine)
            raise AssertionError("accepted engine %r" % (bad_engine,))
        except ValueError as exc:
            check("engine" in str(exc), "engine error unclear: %s" % exc)
    # Odd/too-small dimensions: VS may itself refuse to build such clips.
    for w, h in ((3, 2), (2, 3), (1, 1)):
        try:
            odd = vs.core.std.BlankClip(width=w, height=h, format=vs.YUV420P12, length=1)
        except Exception:
            continue
        try:
            D.DVTrim(odd, rpu)
            raise AssertionError("accepted %dx%d" % (w, h))
        except ValueError:
            pass


def test_pathlike_rpu(ctx):
    D = ctx.module
    rpu = REPO_RPU_DIR / "rv_l2_allfields.rpu"

    class CustomPath:
        def __fspath__(self):
            return str(rpu)

    expected = None
    for rp in (str(rpu), pathlib.Path(rpu), CustomPath(), os.fsencode(str(rpu))):
        out = D.DVTrim(ctx.src16, rp)
        frame = out.get_frame(0)
        data = tuple(_tight_bytes(frame, p) for p in range(3))
        if expected is None:
            expected = data
        else:
            check(data == expected, "PathLike/bytes RPU gave different output")
    return ["str, Path, custom PathLike and bytes accepted"]


def _low6_zero(frame):
    """Check every output sample has its low six bits clear (no dithering)."""
    for plane in range(3):
        w = frame.width if plane == 0 else frame.width // 2
        h = frame.height if plane == 0 else frame.height // 2
        stride = frame.get_stride(plane)
        ptr = frame.get_read_ptr(plane).value
        buf = (ctypes.c_uint16 * (stride // 2 * h)).from_address(ptr)
        for r in range(h):
            base = r * (stride // 2)
            if any(buf[base + c] & 0x3F for c in range(w)):
                return False
    return True


def _colorpatches_frame(ctx, engine):
    D = ctx.module
    W, H = 1920, 1080
    y, u, v = ctx.colorpatches
    src = make_src_clip(W, H, lambda n: (y, u, v), 1)
    out = D.DVTrim(src, ctx.assets / "rpu_l2_neutral.bin", engine=engine)
    check(out.format.id == vs.YUV420P16, "output format %s" % out.format.name)
    check(out.width == W and out.height == H, "output dimensions changed")
    frame = out.get_frame(0)
    check(_low6_zero(frame), "low 6 bits nonzero in the %s colorpatches output" % engine)
    return frame


def test_dee_official_colorpatches_md5(ctx):
    """The official dee_dv_renderer MD5 still applies to the legacy DEE engine."""
    frame = _colorpatches_frame(ctx, "dee")
    digest = md5_from_frame(frame)
    check(digest == OFFICIAL_COLORPATCHES_NEUTRAL_MD5,
          "DEE neutral colorpatches MD5 %s != official %s" %
          (digest, OFFICIAL_COLORPATCHES_NEUTRAL_MD5))
    return ["DEE colorpatches_neutral md5=%s (matches official)" % digest]


def test_offline_colorpatches_digest(ctx):
    """Default cm_offline: deterministic DVTrim regression value, not official."""
    f1 = _colorpatches_frame(ctx, "cm_offline")
    f2 = _colorpatches_frame(ctx, "cm_offline")
    d1 = md5_from_frame(f1)
    d2 = md5_from_frame(f2)
    check(d1 == d2, "offline colorpatches output is not deterministic")
    check(d1 == OFFLINE_COLORPATCHES_NEUTRAL_MD5,
          "offline neutral colorpatches MD5 %s != recorded %s (DVTrim convention, not official)" %
          (d1, OFFLINE_COLORPATCHES_NEUTRAL_MD5))
    dee = _colorpatches_frame(ctx, "dee")
    check(md5_from_frame(dee) == OFFICIAL_COLORPATCHES_NEUTRAL_MD5,
          "DEE official MD5 changed while checking the offline digest")
    check(d1 != OFFICIAL_COLORPATCHES_NEUTRAL_MD5,
          "offline and DEE outputs are identical (engine selection did not take effect)")
    return ["offline colorpatches md5=%s (DVTrim regression, not official)" % d1]


def test_properties(ctx):
    D = ctx.module
    W, H = 32, 20
    extra = {
        "_Matrix": vs.MATRIX_BT2020_NCL,
        "_Transfer": vs.TRANSFER_ST2084,
        "_Primaries": vs.PRIMARIES_BT2020,
        "_Range": vs.RANGE_LIMITED,
        "_ColorRange": 0,
        "_ChromaLocation": vs.CHROMA_TOP_LEFT,
        "_SARNum": 4,
        "_SARDen": 3,
        "_FieldBased": vs.FIELD_TOP,
        "_DurationNum": 100,
        "_DurationDen": 1001,
        "DolbyVisionRPU": b"\x01\x02",
        "_DolbyVisionRPU": b"\x03\x04",
        "DolbyVisionConfig": b"cfg",
        "HDR10Plus": b"hdr10plus-payload",
        "_HDR10Plus": b"hdr10plus-payload-underscore",
        "HDR10": b"hdr10-payload",
        "_HDR10": b"hdr10-payload-underscore",
        "_MasteringDisplayMaxLuminance": 1000,
        "_MasteringDisplayMinLuminance": 0,
        "_MasteringDisplayPrimariesX": [0.1, 0.2, 0.3],
        "_ContentLightLevelMax": 1000,
        "_ContentLightLevelAverage": 400,
        "_MaxCLL": 1000,
        "_MaxFALL": 400,
        "MasteringDisplayMaxLuminance": 1000,
        "MasteringDisplayMinLuminance": 0,
        "MasteringDisplayPrimariesX": [0.1, 0.2, 0.3],
        "ContentLightLevelMax": 1000,
        "ContentLightLevelAverage": 400,
        "MaxCLL": 1000,
        "MaxFALL": 400,
        "KeepMe": "custom-value",
        "KeepMeInt": 7,
        "HDRNote": "not-a-metadata-key",
        "_KeepUnderscore": "not-a-metadata-key",
    }
    src = make_src_clip(W, H, lambda n: (
        [[(r * 37 + c * 11) % 4096 for c in range(W)] for r in range(H)],
        [[(r * 17 + c * 5) % 4096 for c in range(W // 2)] for r in range(H // 2)],
        [[(r * 29 + c * 7) % 4096 for c in range(W // 2)] for r in range(H // 2)],
    ), 1, fps=(30000, 1001), props=extra)
    rpu = REPO_RPU_DIR / "rv_l2_allfields.rpu"
    stale = (
        "DolbyVisionRPU", "_DolbyVisionRPU", "DolbyVisionConfig",
        "HDR10Plus", "_HDR10Plus", "HDR10", "_HDR10",
        "_MasteringDisplayMaxLuminance", "_MasteringDisplayMinLuminance",
        "_MasteringDisplayPrimariesX", "_ContentLightLevelMax",
        "_ContentLightLevelAverage", "_MaxCLL", "_MaxFALL",
        "MasteringDisplayMaxLuminance", "MasteringDisplayMinLuminance",
        "MasteringDisplayPrimariesX", "ContentLightLevelMax",
        "ContentLightLevelAverage", "MaxCLL", "MaxFALL",
    )
    for engine in ("cm_offline", "dee"):
        out = D.DVTrim(src, rpu, engine=engine)
        check(out.format.id == vs.YUV420P16, "%s: output format %s" % (engine, out.format.name))
        check((out.width, out.height, out.num_frames) == (W, H, 1),
              "%s: geometry/length changed" % engine)
        check((out.fps_num, out.fps_den) == (30000, 1001), "%s: fps not preserved" % engine)
        for n in range(1):
            frame = out.get_frame(n)
            check(frame.format.id == vs.YUV420P16,
                  "%s: frame format %s" % (engine, frame.format.name))
            p = frame.props
            check(p["_Matrix"] == vs.MATRIX_BT709, "%s: _Matrix=%r" % (engine, p.get("_Matrix")))
            check(p["_Transfer"] == vs.TRANSFER_BT709,
                  "%s: _Transfer=%r" % (engine, p.get("_Transfer")))
            check(p["_Primaries"] == vs.PRIMARIES_BT709,
                  "%s: _Primaries=%r" % (engine, p.get("_Primaries")))
            check(p["_Range"] == vs.RANGE_LIMITED, "%s: _Range=%r" % (engine, p.get("_Range")))
            check(p["_ChromaLocation"] == vs.CHROMA_LEFT,
                  "%s: _ChromaLocation=%r" % (engine, p.get("_ChromaLocation")))
            for key in stale:
                check(key not in p, "%s: stale HDR/DV property survived: %s" % (engine, key))
            # On R55+ _ColorRange is an alias for _Range, so ``in`` cannot tell
            # them apart; inspect the stored key set instead.
            stored_keys = tuple(p.keys())
            check("_ColorRange" not in stored_keys,
                  "%s: obsolete _ColorRange key survived beside _Range: %r" %
                  (engine, stored_keys))
            check("_Range" in stored_keys and p["_Range"] == vs.RANGE_LIMITED,
                  "%s: _Range missing or wrong in stored keys %r" % (engine, stored_keys))
            check(p.get("_SARNum") == 4 and p.get("_SARDen") == 3,
                  "%s: SAR not preserved" % engine)
            check(p.get("_FieldBased") == vs.FIELD_TOP,
                  "%s: field order not preserved" % engine)
            check(p.get("_DurationNum") == 100 and p.get("_DurationDen") == 1001,
                  "%s: duration not preserved: %r" % (engine, dict(p)))
            check(p.get("KeepMe") == "custom-value" and p.get("KeepMeInt") == 7,
                  "%s: unrelated properties not preserved" % engine)
            check(p.get("HDRNote") == "not-a-metadata-key" and
                  p.get("_KeepUnderscore") == "not-a-metadata-key",
                  "%s: over-broad property clearing" % engine)
    return ["both engines: BT.709/limited/ChromaLeft set; prefixed and unprefixed "
            "HDR/DV cleared; timing/SAR/unrelated kept"]


def test_short_rpu_warning(ctx):
    D = ctx.module
    rpu = ctx.assets / "rpu_l2_neutral.bin"
    # rpu_l2_neutral.bin has two frames.
    def ctx_short_data(n):
        return (
            [[(n * 10 + r * 3 + c) % 4096 for c in range(16)] for r in range(12)],
            [[(n * 20 + r * 5 + c) % 4096 for c in range(8)] for r in range(6)],
            [[(n * 30 + r * 7 + c) % 4096 for c in range(8)] for r in range(6)],
        )

    src = make_src_clip(16, 12, ctx_short_data, 5)
    with warnings.catch_warnings(record=True) as rec:
        warnings.simplefilter("always")
        out = D.DVTrim(src, rpu)
        check(len(rec) == 1, "warning fired %d times at DVTrim(), expected 1" % len(rec))
        msg = str(rec[0].message)
        for number in ("5", "2", "3"):
            check(number in msg, "warning message lacks count %s: %r" % (number, msg))
        frames = [out.get_frame(n) for n in range(5)]
        check(len(rec) == 1, "warning fired again during frame access (%d)" % len(rec))
    check(_tight_bytes(frames[0], 0) != _tight_bytes(frames[1], 0),
          "test pattern did not distinguish frames")
    # Padding repeats the last RPU frame's metadata, not the last picture: each
    # padded frame renders its own input pixels with RPU frame 1's metadata.
    for n in range(2, 5):
        data = ctx_short_data(n)
        single = make_src_clip(16, 12, lambda _n, d=data: d, 1)
        ref = D.DVTrim(single, rpu)
        # Build a 2-frame clip whose frame 1 has exactly this padded frame's
        # pixels; its frame 1 uses RPU frame 1's metadata.
        pair = make_src_clip(16, 12, lambda i, d=data: (
            ctx_short_data(0) if i == 0 else d), 2)
        ref_pair = D.DVTrim(pair, rpu)
        ref_frame = ref_pair.get_frame(1)
        for plane in range(3):
            check(_tight_bytes(frames[n], plane) == _tight_bytes(ref_frame, plane),
                  "padded frame %d plane %d does not match RPU frame 1 metadata "
                  "applied to its own pixels" % (n, plane))
        del ref, ref_pair, single, pair
    check(_tight_bytes(frames[2], 0) != _tight_bytes(frames[1], 0),
          "padded frame unexpectedly copied the previous picture")
    # Warning filters that turn warnings into exceptions must not corrupt the ABI.
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        try:
            D.DVTrim(src, rpu)
            raise AssertionError("expected UserWarning as error")
        except UserWarning:
            pass
    # Exact length and longer RPU: no warning; RPU tail beyond video is ignored.
    with warnings.catch_warnings(record=True) as rec2:
        warnings.simplefilter("always")
        exact = D.DVTrim(make_src_clip(16, 12, lambda n: ([[0] * 16] * 12,
                                                          [[0] * 8] * 6,
                                                          [[0] * 8] * 6), 2), rpu)
        short_video = D.DVTrim(make_src_clip(16, 12, lambda n: ([[0] * 16] * 12,
                                                                [[0] * 8] * 6,
                                                                [[0] * 8] * 6), 1), rpu)
        check(len(rec2) == 0, "unexpected warning for exact/longer RPU: %s" %
              [str(w.message) for w in rec2])
    exact.get_frame(0)
    short_video.get_frame(0)
    return ["single warning lists video=5, RPU=2, padded=3; padded frames repeat last metadata"]


def test_per_frame_errors(ctx):
    D = ctx.module
    rpu = REPO_RPU_DIR / "rv_shot2_l8_t28.rpu"

    def data(n):
        if n == 2:
            return [[4096] + [0] * 15] + [[0] * 16] * 11, [[0] * 8] * 6, [[0] * 8] * 6
        return [[(r + c) % 4096 for c in range(16)] for r in range(12)], \
               [[(r + c) % 4096 for c in range(8)] for r in range(6)], \
               [[(r + c + 3) % 4096 for c in range(8)] for r in range(6)]

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        out = D.DVTrim(make_src_clip(16, 12, data, 4), rpu)
    for n in (0, 1, 3):
        frame = out.get_frame(n)
        check(frame.format.id == vs.YUV420P16, "frame %d format" % n)
    try:
        out.get_frame(2)
        raise AssertionError("frame with sample 4096 rendered")
    except Exception as exc:
        text = str(exc)
        check("frame 2" in text, "error lacks frame number: %r" % text[-300:])
        check("4095" in text, "error lacks sample detail: %r" % text[-300:])
    # Bad stride/pointer validation is covered natively; a second bad frame
    # check confirms errors stay per frame and do not poison later requests.
    frame3 = out.get_frame(3)
    check(frame3.format.id == vs.YUV420P16, "frame after error failed")


def test_sizes_strides_low6(ctx):
    D = ctx.module
    rpu = REPO_RPU_DIR / "rv_l2_allfields.rpu"
    results = []
    for w, h in ((2, 2), (6, 10), (18, 14), (32, 20), (64, 48)):
        src = make_src_clip(w, h, lambda n, w=w, h=h: (
            [[(r * w + c) % 4096 for c in range(w)] for r in range(h)],
            [[(r * (w // 2) + c + 7) % 4096 for c in range(w // 2)] for r in range(h // 2)],
            [[(r * (w // 2) + c + 19) % 4096 for c in range(w // 2)] for r in range(h // 2)],
        ), 1)
        src_frame = src.get_frame(0)
        out = D.DVTrim(src, rpu)
        frame = out.get_frame(0)
        check(frame.width == w and frame.height == h, "size changed")
        for plane in range(3):
            pw = w if plane == 0 else w // 2
            ph = h if plane == 0 else h // 2
            in_stride = src_frame.get_stride(plane)
            out_stride = frame.get_stride(plane)
            check(in_stride >= pw * 2 and in_stride % 2 == 0,
                  "input stride %d too small for %dx%d" % (in_stride, w, h))
            check(out_stride >= pw * 2 and out_stride % 2 == 0,
                  "output stride %d too small for %dx%d" % (out_stride, w, h))
            buf = (ctypes.c_uint16 * (out_stride // 2 * ph)).from_address(
                frame.get_read_ptr(plane).value)
            for r in range(ph):
                for c in range(pw):
                    v = buf[r * (out_stride // 2) + c]
                    check(v & 0x3F == 0,
                          "low 6 bits nonzero %dx%d plane %d r%d c%d" % (w, h, plane, r, c))
        results.append("%dx%d strides=%s" % (w, h, [frame.get_stride(p) for p in range(3)]))
    return results


def test_concurrency_and_isolation(ctx):
    D = ctx.module
    assets = ctx.assets
    names = {
        "neutral": "rpu_l2_neutral.bin",
        "l2": "rpu_l2.bin",
        "p3": "rpu_p3.bin",
        "extra_l1": "rpu_extra_l1.bin",
    }
    W, H = 32, 20

    def make_data(seed):
        rng = random.Random(seed)
        return (
            [[rng.randrange(4096) for _ in range(W)] for _ in range(H)],
            [[rng.randrange(4096) for _ in range(W // 2)] for _ in range(H // 2)],
            [[rng.randrange(4096) for _ in range(W // 2)] for _ in range(H // 2)],
        )

    patterns = [make_data(900 + i) for i in range(3)]
    srcs = [make_src_clip(W, H, lambda n, p=p: p, 2) for p in patterns]
    # One node per (pattern, RPU) pair; shared across threads below.
    per_pattern = {name: [D.DVTrim(s, assets / names[name]) for s in srcs]
                   for name in names}
    expected = {}
    for name, lst in per_pattern.items():
        for pi, node in enumerate(lst):
            for n in range(2):
                frame = node.get_frame(n)
                expected[(name, n, pi)] = tuple(_tight_bytes(frame, p) for p in range(3))
    check(expected[("neutral", 0, 0)] != expected[("l2", 0, 0)],
          "neutral and l2 outputs identical")
    # The cm_offline engine uses fixed BT.2020/Dolby matrices and ignores the
    # RPU rgb_to_lms; rpu_p3.bin differs from rpu_l2_neutral.bin only there.
    check(expected[("neutral", 0, 0)] == expected[("p3", 0, 0)],
          "offline: P3-primaries RPU changed the output (rgb_to_lms should be ignored)")
    check(expected[("neutral", 0, 0)] != expected[("extra_l1", 0, 0)],
          "neutral and extra_l1 outputs identical")
    for pi in range(1, len(patterns)):
        check(expected[("neutral", 0, pi)] != expected[("neutral", 0, 0)],
              "pattern %d did not change the output" % pi)
    nodes = {name: per_pattern[name][0] for name in names}

    errors = []
    lock = threading.Lock()
    n_threads = 8
    barrier = threading.Barrier(n_threads)

    def worker(tid):
        rng = random.Random(0xC0FFEE + tid)
        local = []
        barrier.wait()
        for _ in range(40):
            name = rng.choice(sorted(names))
            pi = rng.randrange(len(patterns))
            node = per_pattern[name][pi]
            n = rng.randrange(2)
            try:
                frame = node.get_frame(n)
                got = tuple(_tight_bytes(frame, p) for p in range(3))
                if got != expected[(name, n, pi)]:
                    local.append("t%d mismatch %s/%d/%d" % (tid, name, n, pi))
                # Private node created and released inside the thread.
                if rng.randrange(8) == 0:
                    private = D.DVTrim(srcs[pi], assets / names[name])
                    pf = private.get_frame(n)
                    pgot = tuple(_tight_bytes(pf, p) for p in range(3))
                    if pgot != expected[(name, n, pi)]:
                        local.append("t%d private mismatch %s/%d/%d" % (tid, name, n, pi))
                    del private, pf
            except Exception as exc:  # noqa: BLE001
                local.append("t%d %s/%d/%d: %r" % (tid, name, n, pi, exc))
        with lock:
            errors.extend(local)

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(n_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    check(not errors, "concurrency failures (%d): %s" % (len(errors), "; ".join(errors[:5])))
    return ["%d threads x 40 random out-of-order renders across %d clips, identical to sequential" %
            (n_threads, len(names))]


def test_lifecycle_and_version(ctx):
    D = ctx.module
    rpu = REPO_RPU_DIR / "rv_l2_allfields.rpu"
    lib = D._load_library()
    version = lib.dvt_version()
    check(version == D.EXPECTED_VERSION.encode("ascii"), "dvt_version=%r" % (version,))
    # Repeated create/release and independent clip destruction.
    src = make_src_clip(16, 12, lambda n: ([[1] * 16] * 12, [[2] * 8] * 6,
                                           [[3] * 8] * 6), 1)
    for _ in range(32):
        out = D.DVTrim(src, rpu)
        check(out.get_frame(0).format.id == vs.YUV420P16, "render failed")
        del out
    # Destroying one node must not affect another node's clip/cache.
    a = D.DVTrim(src, rpu)
    b = D.DVTrim(src, rpu)
    fa = a.get_frame(0)
    data_a = tuple(_tight_bytes(fa, p) for p in range(3))
    del a
    fb = b.get_frame(0)
    data_b = tuple(_tight_bytes(fb, p) for p in range(3))
    check(data_a == data_b, "independent clips differ after destroying one")
    # Version check rejects a mismatched library version.
    saved_version, saved_lib = D.EXPECTED_VERSION, D._lib
    try:
        D.EXPECTED_VERSION = "1.0.0"
        D._lib = None
        try:
            D.DVTrim(src, rpu)
            raise AssertionError("version mismatch was accepted")
        except RuntimeError as exc:
            check("version" in str(exc).lower(), "unclear version error: %s" % exc)
    finally:
        D.EXPECTED_VERSION = saved_version
        D._lib = saved_lib
    return ["version %s checked; 32 create/release cycles; independent clip lifetime"
            % D.EXPECTED_VERSION]


def test_engine_selection_and_warnings(ctx):
    """Default cm_offline vs legacy DEE, and aggregate metadata warnings."""
    D = ctx.module
    rpu = REPO_RPU_DIR / "rv_l2_allfields.rpu"
    src = make_src_clip(16, 12, lambda n: ([[2000] * 16] * 12, [[1900] * 8] * 6,
                                           [[2100] * 8] * 6), 1)
    off = D.DVTrim(src, rpu)
    off2 = D.DVTrim(src, rpu, engine="cm_offline")
    dee = D.DVTrim(src, rpu, engine="dee")
    fo, fo2, fd = off.get_frame(0), off2.get_frame(0), dee.get_frame(0)
    check(all(_tight_bytes(fo, p) == _tight_bytes(fo2, p) for p in range(3)),
          "default and engine='cm_offline' outputs differ")
    check(not all(_tight_bytes(fo, p) == _tight_bytes(fd, p) for p in range(3)),
          "default cm_offline output equals engine='dee' output")
    del off, off2, dee, fo, fo2, fd

    def frame_data(n):
        return ([[(n * 7 + r * 3 + c) % 4096 for c in range(16)] for r in range(12)],
                [[(n * 11 + r * 5 + c) % 4096 for c in range(8)] for r in range(6)],
                [[(n * 13 + r * 7 + c) % 4096 for c in range(8)] for r in range(6)])

    # The 1.1.0 DEE metadata policy is kept: only L2 target 2081 is accepted,
    # so these repository RPUs raise for DEE but work for cm_offline.
    cases = (
        ("rv_l2_t42_l8_t1.rpu", 1, 1, "unknown target_max_pq=2112"),
        ("rv_l8_order_t49_t28_t1.rpu", 1, 2, "L8 TID1"),
        ("rv_shot2_l8_t28.rpu", 2, 2, "L8 TID28"),
    )
    for name, frames, nwarn, needle in cases:
        path = REPO_RPU_DIR / name
        clip = make_src_clip(16, 12, frame_data, frames)
        try:
            D.DVTrim(clip, path, engine="dee")
            raise AssertionError("DEE accepted %s (expected no-2081 error)" % name)
        except RuntimeError as exc:
            check("no effective L2 block with target_max_pq 2081" in str(exc),
                  "DEE %s error unclear: %s" % (name, exc))
        with warnings.catch_warnings(record=True) as rec:
            warnings.simplefilter("always")
            node = D.DVTrim(clip, path)
            check(len(rec) == nwarn, "%s: %d warnings, expected %d: %s" %
                  (name, len(rec), nwarn, [str(w.message) for w in rec]))
            check(all(issubclass(w.category, UserWarning) for w in rec),
                  "%s: warnings are not UserWarning" % name)
            messages = " | ".join(str(w.message) for w in rec)
            check(needle in messages, "%s: warning text lacks %r: %s" % (name, needle, messages))
            check(all(str(w.message).startswith("DVTrim: ") for w in rec),
                  "%s: warning text lacks the DVTrim prefix: %s" % (name, messages))
        node.get_frame(0)
        del node, rec

    # Turning a metadata warning into an exception must not corrupt the ABI or
    # poison later graph construction.
    clip = make_src_clip(16, 12, frame_data, 1)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        try:
            D.DVTrim(clip, REPO_RPU_DIR / "rv_l2_t42_l8_t1.rpu")
            raise AssertionError("expected the metadata warning as an error")
        except UserWarning:
            pass
    with warnings.catch_warnings(record=True) as rec:
        warnings.simplefilter("always")
        node = D.DVTrim(clip, REPO_RPU_DIR / "rv_l2_t42_l8_t1.rpu")
    check(len(rec) == 1, "warning count after a warning-as-error call: %d" % len(rec))
    check(node.get_frame(0).format.id == vs.YUV420P16, "render after warning-as-error failed")
    return ["default == cm_offline != DEE; DEE rejects non-2081 RPUs; aggregate warnings via warnings.warn"]


def test_builtin_two_line_smoke(ctx):
    """The documented two-line call works from a package directory and another cwd."""
    D = ctx.module
    work = ctx.tmp / "workdir"
    work.mkdir(exist_ok=True)
    rpu_src = REPO_RPU_DIR / "rv_l2_allfields.rpu"
    shutil.copy2(rpu_src, work / "RPU.bin")
    shutil.copy2(rpu_src, work / "RPU 中文.bin")
    src = vs.core.std.BlankClip(width=32, height=20, format=vs.YUV420P12,
                                length=1, fpsnum=30000, fpsden=1001)
    old_cwd = os.getcwd()
    os.chdir(work)
    try:
        # The README example: DVTrim(clip, "./RPU.bin") with the RPU beside the
        # script's working directory, not beside the module.
        sdr = D.DVTrim(src, "./RPU.bin")
        frame = sdr.get_frame(0)
        check(sdr.format.id == vs.YUV420P16, "two-line: output format %s" % sdr.format.name)
        check((sdr.width, sdr.height, sdr.num_frames) == (32, 20, 1),
              "two-line: geometry/length changed")
        check((sdr.fps_num, sdr.fps_den) == (30000, 1001), "two-line: fps not preserved")
        p = frame.props
        check(p["_Matrix"] == vs.MATRIX_BT709 and p["_Transfer"] == vs.TRANSFER_BT709 and
              p["_Primaries"] == vs.PRIMARIES_BT709 and p["_Range"] == vs.RANGE_LIMITED and
              p["_ChromaLocation"] == vs.CHROMA_LEFT,
              "two-line: colour properties wrong: %r" % dict(p))
        check(pathlib.Path(D.__file__).resolve().parent == ctx.module_dir.resolve(),
              "imported DVTrim from %s, expected %s" % (D.__file__, ctx.module_dir))
        check(D.__version__ == D.EXPECTED_VERSION,
              "wrapper version %r != %r" % (D.__version__, D.EXPECTED_VERSION))
        base = tuple(_tight_bytes(frame, pl) for pl in range(3))

        # Explicit keyword form and the default rpu path must match.
        explicit = D.DVTrim(src, rpu="./RPU.bin", engine="cm_offline").get_frame(0)
        check(tuple(_tight_bytes(explicit, pl) for pl in range(3)) == base,
              "explicit rpu/engine differs from the two-line call")
        default = D.DVTrim(src).get_frame(0)
        check(tuple(_tight_bytes(default, pl) for pl in range(3)) == base,
              "default rpu path differs from ./RPU.bin")
        pathlike = D.DVTrim(src, pathlib.Path("RPU.bin")).get_frame(0)
        check(tuple(_tight_bytes(pathlike, pl) for pl in range(3)) == base,
              "PathLike rpu differs from ./RPU.bin")
        dee = D.DVTrim(src, "./RPU.bin", engine="dee").get_frame(0)
        check(dee.format.id == vs.YUV420P16, "DEE engine failed")
        chinese = D.DVTrim(src, "./RPU 中文.bin").get_frame(0)
        check(tuple(_tight_bytes(chinese, pl) for pl in range(3)) == base,
              "Chinese RPU path differs from the ASCII path")

        # A long RPU with a one-frame video parses only the active prefix and
        # renders exactly like the single record.
        (work / "long.bin").write_bytes(rpu_src.read_bytes() * 500)
        long_frame = D.DVTrim(src, "./long.bin").get_frame(0)
        check(tuple(_tight_bytes(long_frame, pl) for pl in range(3)) == base,
              "long RPU with a short video changed the rendered frame")

        # Missing file: the message must name the actual lookup path.
        try:
            D.DVTrim(src, "./missing-rpu.bin")
            raise AssertionError("missing RPU was accepted")
        except RuntimeError as exc:
            text = str(exc)
            check("missing-rpu.bin" in text and "cannot open" in text,
                  "missing-RPU error lacks the looked-up path: %r" % text)

        # A damaged first start code must fail at frame 0, not pad a short RPU.
        a = rpu_src.read_bytes()
        b = (REPO_RPU_DIR / "rv_l8_order_t49_t28_t1.rpu").read_bytes()
        bad = bytearray(a + b)
        for i in range(len(bad) - 2):
            if bad[i] == 0 and bad[i + 1] == 0 and bad[i + 2] == 1:
                bad[i + 2] = 2
                break
        (work / "bad.bin").write_bytes(bytes(bad))
        try:
            D.DVTrim(src, "./bad.bin")
            raise AssertionError("damaged first start code was accepted")
        except RuntimeError as exc:
            text = str(exc)
            check("RPU frame 0" in text and "non-zero data" in text,
                  "damaged first start code error unclear: %r" % text)
    finally:
        os.chdir(old_cwd)
    return ["two-line call from a package dir; default/explicit/PathLike/Chinese path/DEE agree; "
            "missing path named; damaged first start code is frame 0"]


def test_builtin_concurrency_and_release(ctx):
    """Out-of-order concurrent frames and resource release after a warning error."""
    D = ctx.module
    rpu = REPO_RPU_DIR / "rv_shot2_l8_t28.rpu"
    W, H = 32, 20

    def data(n):
        return (
            [[(n * 17 + r * 3 + c * 5) % 4096 for c in range(W)] for r in range(H)],
            [[(n * 11 + r * 5 + c * 7) % 4096 for c in range(W // 2)] for r in range(H // 2)],
            [[(n * 13 + r * 7 + c * 3) % 4096 for c in range(W // 2)] for r in range(H // 2)],
        )

    src = make_src_clip(W, H, data, 2)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        node = D.DVTrim(src, rpu)
    expected = {}
    for n in range(2):
        expected[n] = tuple(_tight_bytes(node.get_frame(n), p) for p in range(3))
    check(expected[0] != expected[1], "test frames are identical")

    errors = []
    lock = threading.Lock()
    n_threads = 4
    barrier = threading.Barrier(n_threads)

    def worker(tid):
        rng = random.Random(0x5EED + tid)
        local = []
        barrier.wait()
        for _ in range(20):
            n = rng.randrange(2)
            try:
                got = tuple(_tight_bytes(node.get_frame(n), p) for p in range(3))
                if got != expected[n]:
                    local.append("t%d frame %d mismatch" % (tid, n))
            except Exception as exc:  # noqa: BLE001
                local.append("t%d frame %d: %r" % (tid, n, exc))
        with lock:
            errors.extend(local)

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(n_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    check(not errors, "concurrency failures (%d): %s" % (len(errors), "; ".join(errors[:5])))
    del node

    # Turning the short-RPU warning into an exception must release the native
    # clip created inside _NativeClip.__init__ and leave later calls usable.
    short_rpu = REPO_RPU_DIR / "rv_l2_allfields.rpu"  # one frame, no metadata warnings
    short_src = make_src_clip(16, 12, lambda n: ([[1] * 16] * 12, [[2] * 8] * 6,
                                                 [[3] * 8] * 6), 2)
    original_release = D._NativeClip.release
    original_del = D._NativeClip.__del__
    released = []

    def counted_release(self):
        released.append(1)
        return original_release(self)

    D._NativeClip.release = counted_release
    # Make the explicit release in __init__'s warning handler observable:
    # without it the object would only be cleaned up by __del__.
    D._NativeClip.__del__ = lambda self: None
    released.clear()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            try:
                D.DVTrim(short_src, short_rpu)
                raise AssertionError("expected the short-RPU warning as an error")
            except UserWarning:
                pass
        check(len(released) >= 1, "warning-as-error did not release the native clip")
        with warnings.catch_warnings(record=True) as rec:
            warnings.simplefilter("always")
            ok = D.DVTrim(short_src, short_rpu)
        check(len(rec) == 1 and issubclass(rec[0].category, UserWarning),
              "warning count after warning-as-error: %d" % len(rec))
        check(ok.get_frame(0).format.id == vs.YUV420P16, "render after warning-as-error failed")
    finally:
        D._NativeClip.release = original_release
        D._NativeClip.__del__ = original_del
    return ["4 threads x 20 out-of-order frames match; warning-as-error releases the native clip"]


TESTS = [
    ("import_without_numpy", test_import_without_numpy),
    ("input_validation", test_input_validation),
    ("pathlike_rpu", test_pathlike_rpu),
    ("builtin_two_line_smoke", test_builtin_two_line_smoke),
    ("builtin_concurrency_and_release", test_builtin_concurrency_and_release),
    ("dee_official_colorpatches_md5", test_dee_official_colorpatches_md5),
    ("offline_colorpatches_digest", test_offline_colorpatches_digest),
    ("properties", test_properties),
    ("short_rpu_warning_once", test_short_rpu_warning),
    ("per_frame_errors", test_per_frame_errors),
    ("sizes_strides_low6", test_sizes_strides_low6),
    ("concurrency_and_isolation", test_concurrency_and_isolation),
    ("engine_selection_and_warnings", test_engine_selection_and_warnings),
    ("lifecycle_and_version", test_lifecycle_and_version),
]

# Tests that still need the external research asset directory.  Everything
# else runs from the repository RPUs and synthetic clips, so a missing asset
# tree only skips these cases instead of aborting the whole suite.
ASSET_TESTS = {
    "dee_official_colorpatches_md5",
    "offline_colorpatches_digest",
    "short_rpu_warning_once",
    "concurrency_and_isolation",
}


class Ctx:
    pass


def main(argv=None):
    ap = argparse.ArgumentParser(description="DVTrim 1.2.0 real VapourSynth wrapper test")
    ap.add_argument("--lib", default=os.environ.get("DVTRIM_LIB"),
                    help="path to the libdvtrim.so built from this repo (required)")
    ap.add_argument("--assets", default=os.environ.get("DVTRIM_ASSETS") or str(SIBLING_ASSETS),
                    help="path to the dee_renderer_cm29/assets directory")
    ap.add_argument("--only", default=None, help="comma-separated test name filter")
    args = ap.parse_args(argv)
    if not args.lib:
        sys.stderr.write("ERROR: --lib (or DVTRIM_LIB) must name the freshly built libdvtrim.so\n")
        return 2
    lib_path = pathlib.Path(args.lib).resolve()
    assets = pathlib.Path(args.assets).resolve()
    if not lib_path.is_file():
        sys.stderr.write("ERROR: library not found: %s\n" % lib_path)
        return 2
    for name in ("rv_l2_allfields.rpu", "rv_l8_order_t49_t28_t1.rpu",
                 "rv_l2_t42_l8_t1.rpu", "rv_shot2_l8_t28.rpu"):
        if not (REPO_RPU_DIR / name).is_file():
            sys.stderr.write("ERROR: missing repository RPU %s\n" % (REPO_RPU_DIR / name))
            return 2
    if not (ROOT / "DVTrim.py").is_file():
        sys.stderr.write("ERROR: DVTrim.py not found in %s\n" % ROOT)
        return 2
    missing_assets = [name for name in ("rpu_l2_neutral.bin", "rpu_l2.bin", "rpu_p3.bin",
                                        "rpu_extra_l1.bin", "colorpatches.yuv")
                      if not (assets / name).is_file()]

    ctx = Ctx()
    ctx.assets = assets
    ctx.assets_ok = not missing_assets
    ctx.tmp = pathlib.Path(tempfile.mkdtemp(prefix="dvt-vs-", dir="/tmp"))
    ctx.module_dir = ctx.tmp / "module"
    ctx.module_dir.mkdir()
    shutil.copy2(ROOT / "DVTrim.py", ctx.module_dir / "DVTrim.py")
    shutil.copy2(lib_path, ctx.module_dir / "libdvtrim.so")
    ctx.module = load_wrapper(ctx.module_dir)
    ctx.colorpatches = read_colorpatches(assets) if ctx.assets_ok else None
    ctx.src16 = make_src_clip(16, 12, lambda n: ([[1] * 16] * 12, [[2] * 8] * 6,
                                                 [[3] * 8] * 6), 1)

    print("info: module=%s" % ctx.module.__file__)
    print("info: lib=%s" % (ctx.module_dir / "libdvtrim.so"))
    print("info: assets=%s" % assets)
    if missing_assets:
        print("info: external assets missing (%s); asset tests will be skipped"
              % ", ".join(missing_assets))
    print("info: tmp=%s" % ctx.tmp)
    print("info: vapoursynth=%s core=%s" % (vs.__version__, vs.core.core_version))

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
            for note in notes:
                print("  note: %s" % note)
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
