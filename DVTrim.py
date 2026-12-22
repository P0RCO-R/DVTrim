"""DVTrim 1.1.0: Dolby Vision CM 2.9 SDR conversion as a thin VapourSynth wrapper.

The only public entry point is ``DVTrim(clip, rpu="RPU.bin")``; it is not
compatible with the 1.0 interface.  Importing this module neither reads the
RPU, renders a frame, nor calls ``set_output``.  All pixel work and metadata
handling happens in the C++ CM 2.9 library (``src/cm29_api.h``) loaded next to
this file; this module only passes VapourSynth plane pointers and per-plane
strides through and maps native status codes to Python exceptions.  It has no
NumPy dependency and uses only the standard library plus VapourSynth.

Threading: the returned node is an ordinary VapourSynth filter, so VapourSynth
schedules and calls it from as many frame-request threads as it wants.  The
native clip and its tone-table cache are thread-safe, every frame is rendered
from its own zero-based frame number, and concurrent renders are not
serialized by this wrapper.
"""
import ctypes as ct
import os
import sys
import threading
import warnings
from pathlib import Path

import vapoursynth as vs

__all__ = ["DVTrim"]

__version__ = "1.1.0"
EXPECTED_VERSION = "1.1.0"

DVT_OK = 0
DVT_E_ARG = 1
DVT_E_RPU = 2
DVT_E_FRAME_INDEX = 3
DVT_E_RENDER = 4
DVT_E_NOMEM = 5
DVT_E_INTERNAL = 6

_ERR_CAP = 1024
_P16 = ct.POINTER(ct.c_uint16)


class _DvtWarning(ct.Structure):
    _fields_ = [
        ("video_frames", ct.c_uint64),
        ("rpu_frames", ct.c_uint64),
        ("padded_frames", ct.c_uint64),
        ("message", ct.c_char_p),
    ]


class _DvtFrame(ct.Structure):
    # Same layout for dvt_frame_input and dvt_frame_output: three plane
    # pointers followed by three byte strides (P12 -> P16 keeps 16-bit planes).
    _fields_ = [
        ("y", _P16),
        ("u", _P16),
        ("v", _P16),
        ("y_stride", ct.c_size_t),
        ("u_stride", ct.c_size_t),
        ("v_stride", ct.c_size_t),
    ]


# Called by the library synchronously inside dvt_create, at most once.  It only
# records the reported figures; the Python warning is emitted after the call
# returns, so a warning filter turned into an exception can never unwind
# through the C ABI.
_WARN_FN = ct.CFUNCTYPE(None, ct.c_void_p, ct.POINTER(_DvtWarning))

_lib = None
_load_lock = threading.Lock()


def _load_library():
    """Load libdvtrim.so / dvtrim.dll next to this module and check its version."""
    global _lib
    with _load_lock:
        if _lib is not None:
            return _lib
        here = Path(__file__).resolve().parent
        if sys.platform == "win32":
            candidates = [here / "dvtrim.dll", here / "libdvtrim.dll"]
        elif sys.platform.startswith("linux"):
            candidates = [here / "libdvtrim.so"]
        else:
            raise RuntimeError("DVTrim supports only Windows and Linux x86-64")
        for path in candidates:
            if path.is_file():
                break
        else:
            raise FileNotFoundError(
                "DVTrim native library not found next to %s (expected %s)"
                % (__file__, candidates[0]))
        try:
            lib = ct.CDLL(str(path))
        except OSError as exc:
            raise RuntimeError(
                "cannot load DVTrim native library %s: %s" % (path, exc)) from exc
        try:
            lib.dvt_version.argtypes = []
            lib.dvt_version.restype = ct.c_char_p
            lib.dvt_create.argtypes = [
                ct.c_char_p, ct.c_uint64, _WARN_FN, ct.c_void_p,
                ct.POINTER(ct.c_void_p), ct.c_char_p, ct.c_size_t,
            ]
            lib.dvt_create.restype = ct.c_int
            lib.dvt_destroy.argtypes = [ct.c_void_p]
            lib.dvt_destroy.restype = None
            lib.dvt_render.argtypes = [
                ct.c_void_p, ct.c_uint64, ct.c_uint32, ct.c_uint32,
                ct.POINTER(_DvtFrame), ct.POINTER(_DvtFrame),
                ct.c_void_p, ct.c_char_p, ct.c_size_t,
            ]
            lib.dvt_render.restype = ct.c_int
        except AttributeError as exc:
            raise RuntimeError(
                "DVTrim native library %s does not export the 1.1.0 C ABI" % path) from exc
        version = lib.dvt_version()
        version = version.decode("ascii", "replace") if version is not None else ""
        if version != EXPECTED_VERSION:
            raise RuntimeError(
                "DVTrim native library %s reports version %r, expected %r"
                % (path, version, EXPECTED_VERSION))
        _lib = lib
        return lib


def _raise_status(rc, msg, frame=None):
    """Map a non-zero dvt_status to an exception; frame errors always name the frame."""
    detail = msg or "native error %d" % rc
    if frame is not None and not detail.startswith("frame %d:" % frame):
        detail = "frame %d: %s" % (frame, detail)
    if rc == DVT_E_ARG:
        raise ValueError("DVTrim native argument/state error: %s" % detail)
    if rc == DVT_E_RPU:
        raise RuntimeError("DVTrim RPU error: %s" % detail)
    if rc == DVT_E_FRAME_INDEX:
        raise IndexError("DVTrim frame index error: %s" % detail)
    if rc == DVT_E_RENDER:
        raise RuntimeError("DVTrim frame render error: %s" % detail)
    if rc == DVT_E_NOMEM:
        raise MemoryError("DVTrim native out of memory: %s" % detail)
    if rc == DVT_E_INTERNAL:
        raise RuntimeError("DVTrim internal error: %s" % detail)
    raise RuntimeError("DVTrim native error %d: %s" % (rc, detail))


class _NativeClip:
    """Independent owner of one dvt_clip and its per-clip native tone cache.

    Renders may run concurrently from several VapourSynth threads.  A short
    lock only protects the active-render count so that release waits for
    in-flight renders before calling dvt_destroy; it is not held while the
    native render runs.
    """

    def __init__(self, lib, rpu_path, video_frames):
        self._render = lib.dvt_render
        self._destroy = lib.dvt_destroy
        self._lock = threading.Lock()
        self._clip = None
        self._active = 0
        self._released = False
        collected = []

        @_WARN_FN
        def on_warning(_user, warning):
            w = warning.contents
            # Copy only; the C message is valid only during the callback.
            message = None
            if w.message:
                message = ct.string_at(w.message).decode("utf-8", "replace")
            collected.append((int(w.video_frames), int(w.rpu_frames),
                              int(w.padded_frames), message))

        path = os.fspath(rpu_path)
        if isinstance(path, str):
            if "\0" in path:
                raise ValueError("DVTrim: RPU path must not contain NUL bytes")
            path = path.encode("utf-8")
        elif b"\0" in path:
            raise ValueError("DVTrim: RPU path must not contain NUL bytes")
        err = ct.create_string_buffer(_ERR_CAP)
        out = ct.c_void_p()
        rc = lib.dvt_create(path, video_frames, on_warning, None,
                            ct.byref(out), err, _ERR_CAP)
        if rc != DVT_OK:
            _raise_status(rc, err.value.decode("utf-8", "replace"))
        if not out.value:
            raise RuntimeError("DVTrim native create returned no clip")
        self._clip = out.value
        if collected:
            video, rpu, padded, message = collected[-1]
            text = message or (
                "RPU shorter than video: video frames=%d, RPU frames=%d, "
                "padded frames=%d" % (video, rpu, padded))
            try:
                warnings.warn(
                    "DVTrim: %s; frames after the last RPU frame repeat its metadata"
                    % text, stacklevel=3)
            except Exception:
                self.release()
                raise

    def render(self, frame_index, width, height, src_frame, dst_frame):
        fin = _DvtFrame(
            ct.cast(src_frame.get_read_ptr(0), _P16),
            ct.cast(src_frame.get_read_ptr(1), _P16),
            ct.cast(src_frame.get_read_ptr(2), _P16),
            src_frame.get_stride(0), src_frame.get_stride(1), src_frame.get_stride(2))
        fout = _DvtFrame(
            ct.cast(dst_frame.get_write_ptr(0), _P16),
            ct.cast(dst_frame.get_write_ptr(1), _P16),
            ct.cast(dst_frame.get_write_ptr(2), _P16),
            dst_frame.get_stride(0), dst_frame.get_stride(1), dst_frame.get_stride(2))
        # Allocate the error buffer before taking an active reference so an
        # allocation failure cannot leave _active incremented.
        err = ct.create_string_buffer(_ERR_CAP)
        with self._lock:
            if self._released or not self._clip:
                raise RuntimeError("DVTrim native clip has been released")
            clip = self._clip
            self._active += 1
        try:
            # ctypes releases the GIL around the C call, so VapourSynth worker
            # threads can render other frames of this same clip concurrently.
            rc = self._render(clip, frame_index, width, height,
                              ct.byref(fin), ct.byref(fout), None, err, _ERR_CAP)
            msg = err.value.decode("utf-8", "replace")
        finally:
            with self._lock:
                self._active -= 1
                if self._released and self._active == 0 and self._clip:
                    native, self._clip = self._clip, None
                    self._destroy(native)
        if rc != DVT_OK:
            _raise_status(rc, msg, frame_index)

    def release(self):
        with self._lock:
            self._released = True
            if self._active == 0 and self._clip:
                native, self._clip = self._clip, None
                self._destroy(native)

    def __del__(self):
        try:
            self.release()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Property handling
# ---------------------------------------------------------------------------
_OUTPUT_FORMAT = vs.YUV420P16
_CLEARED_PREFIXES = (
    "DolbyVision",          # DolbyVisionRPU, DolbyVisionConfig, ...
    "HDR10Plus",            # HDR10Plus metadata payloads
    "HDR10",                # HDR10 metadata payloads
    "_MasteringDisplay",    # _MasteringDisplayPrimariesX/Y, ...MaxLuminance, ...
    "_ContentLightLevel",   # _ContentLightLevelMax, _ContentLightLevelAverage
    "_MaxCLL",
    "_MaxFALL",
    "_HDR10Plus",
    "_DolbyVision",
    "_ColorRange",          # obsolete range key; never emit beside _Range
)


def _is_cleared_prop(key):
    return key.startswith(_CLEARED_PREFIXES)


def _output_props(src_props):
    """Copy source properties minus HDR/DV/HDR10+ ones, then tag SDR BT.709.

    Timing, SAR and all other unrelated source properties are preserved.
    """
    props = {}
    for key, value in src_props.items():
        if not _is_cleared_prop(key):
            props[key] = value
    props["_Matrix"] = vs.MATRIX_BT709
    props["_Transfer"] = vs.TRANSFER_BT709
    props["_Primaries"] = vs.PRIMARIES_BT709
    props["_Range"] = vs.RANGE_LIMITED
    props["_ChromaLocation"] = vs.CHROMA_LEFT
    return props


def DVTrim(clip, rpu="RPU.bin"):
    """Convert a VapourSynth YUV420P12 clip to SDR YUV420P16 with Dolby Vision CM 2.9.

    Only this signature is supported (the 1.0 ``DVTrim(clip, l1_path, ...)``
    interface is removed).  ``clip`` must be a VapourSynth VideoNode in
    YUV420P12 with even dimensions of at least 2x2; other formats, including
    10-bit, are rejected.  ``rpu`` is a str, bytes or PathLike path to the RPU
    file.

    Returns a new VideoNode: YUV420P16, BT.709 matrix/transfer/primaries,
    limited range, chroma left, with HDR/Dolby Vision/HDR10+ properties removed
    and timing (fps, duration), SAR and other unrelated properties preserved.
    The graph is not evaluated here.  The RPU is parsed once when the clip is
    created; a short RPU emits a single ``warnings.warn`` after creation.
    """
    if not isinstance(clip, vs.VideoNode):
        raise TypeError("DVTrim: clip must be a VapourSynth VideoNode")
    if not isinstance(rpu, (str, bytes, os.PathLike)):
        raise TypeError("DVTrim: rpu must be a str, bytes or path-like object")

    fmt = clip.format
    if fmt is None or fmt.id != vs.YUV420P12:
        raise ValueError("DVTrim: clip must be YUV420P12 (got %r)"
                         % (fmt.name if fmt is not None else None))
    width, height = int(clip.width), int(clip.height)
    if width < 2 or height < 2 or width % 2 or height % 2:
        raise ValueError(
            "DVTrim: clip dimensions must be even and at least 2x2 (got %dx%d)"
            % (width, height))
    num_frames = int(clip.num_frames)
    if num_frames <= 0:
        raise ValueError("DVTrim: clip has no frames")

    lib = _load_library()
    # Parse the RPU now (once, for this clip) so RPU errors surface at graph
    # construction and each DVTrim call owns an independent native clip and
    # tone-table cache.
    state = _NativeClip(lib, rpu, num_frames)

    core = vs.core

    def select(n, f):
        # ModifyFrame passes [template_frame, source_frame] for a clips list.
        # Copy the pre-built template and never create nodes or call get_frame
        # inside the callback: older VapourSynth cores can deadlock when a
        # filter callback evaluates another part of the graph.
        template_frame, src = f
        dst = template_frame.copy()
        dst.props = _output_props(src.props)
        # A copied template or a VS release may still expose cleared/legacy
        # properties (notably _ColorRange beside _Range); drop them all.
        for key in list(dst.props.keys()):
            if _is_cleared_prop(key):
                try:
                    del dst.props[key]
                except (KeyError, ValueError):
                    pass
        # Native render: zero-copy through the VS read/write pointers, each
        # plane with its own byte stride.
        state.render(n, width, height, src, dst)
        return dst

    # BlankClip(clip=clip, ...) inherits geometry, length and timing from the
    # source clip.  The template is never rendered itself; ModifyFrame only
    # uses it as the writable frame to copy for each output frame.
    template = core.std.BlankClip(
        clip=clip, format=_OUTPUT_FORMAT, keep=True)
    out = core.std.ModifyFrame(clip=template, clips=[template, clip],
                               selector=select)
    if (out.format is None or out.format.id != vs.YUV420P16
            or out.width != width or out.height != height
            or out.num_frames != num_frames):
        raise RuntimeError("DVTrim: internal error building the output graph")
    return out
