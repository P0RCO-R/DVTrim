"""DVTrim 1.2.1: Dolby Vision CM 2.9 SDR conversion as a thin VapourSynth wrapper.

The only public entry point is ``DVTrim(clip, rpu="RPU.bin", engine="cm_offline")``;
it is not compatible with the 1.0 interface.  Importing this module neither reads the
RPU, renders a frame, nor calls ``set_output``.  All pixel work and metadata
handling happens in the C++ library (``src/cm29_api.h``) loaded next to this
file.  By default the wrapper loads the native VapourSynth filter from that
library (``VapourSynthPluginInit2``) and calls ``core.dvtrim.DVTrim``, so the
graph is a single native filter.  If the plugin cannot be loaded, or the
running VapourSynth has no ``add_log_handler`` to capture plugin warnings, the
wrapper falls back to the older ctypes + ``ModifyFrame`` path, which passes
plane pointers and per-plane strides through and maps native status codes to
Python exceptions.  It has no NumPy dependency and uses only the standard
library plus VapourSynth.

Engines: ``"cm_offline"`` (default, DVTrim 1.2.1) is the cm_offline CM 2.9
target-1 path with full L2/L8 metadata selection; ``"dee"`` keeps the legacy
1.1.0 DEE math and metadata policy.  Metadata warnings are emitted with
``warnings.warn`` after the native create call returns: the plugin forwards
them to the VapourSynth log, and the wrapper captures ``DVTrim: `` messages
with ``core.add_log_handler`` while the node is created.

Threading: the returned node is an ordinary VapourSynth filter, so VapourSynth
schedules and calls it from as many frame-request threads as it wants.  The
native clip and its tone-table cache are thread-safe, every frame is rendered
from its own zero-based frame number, and concurrent renders are not
serialized by this wrapper.  A module-level lock only serializes node
creation and log capture, because VapourSynth log handlers are global.
"""
import ctypes as ct
import os
import sys
import threading
import warnings
from pathlib import Path

import vapoursynth as vs

__all__ = ["DVTrim"]

__version__ = "1.2.1"
EXPECTED_VERSION = "1.2.1"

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


class _DvtWarningEvent(ct.Structure):
    # dvt_warning_event (72 bytes); message is valid only during the callback.
    _fields_ = [
        ("code", ct.c_uint32),
        ("flags", ct.c_uint32),
        ("frame_index", ct.c_uint64),
        ("frame_end", ct.c_uint64),
        ("tid", ct.c_uint32),
        ("block_count", ct.c_uint32),
        ("count", ct.c_uint64),
        ("value0", ct.c_uint64),
        ("value1", ct.c_uint64),
        ("value2", ct.c_uint64),
        ("message", ct.c_char_p),
    ]


class _DvtCreateOpts(ct.Structure):
    # dvt_create_opts (32 bytes).
    _fields_ = [
        ("struct_size", ct.c_uint32),
        ("engine", ct.c_uint32),
        ("warning_mode", ct.c_uint32),
        ("reserved", ct.c_uint32 * 5),
    ]


DVT_ENGINE_CM_OFFLINE = 0
DVT_ENGINE_DEE = 1
DVT_WARN_MODE_AGGREGATE = 0
DVT_WARN_SHORT_RPU = 1

# Called by the library synchronously inside dvt_create, at most once.  It only
# records the reported figures; the Python warning is emitted after the call
# returns, so a warning filter turned into an exception can never unwind
# through the C ABI.
_WARN_FN = ct.CFUNCTYPE(None, ct.c_void_p, ct.POINTER(_DvtWarning))
_WARN2_FN = ct.CFUNCTYPE(None, ct.c_void_p, ct.POINTER(_DvtWarningEvent))

# Native VapourSynth filter registration (src/dvtrim_vs.cpp).  The plugin is
# loaded from the same shared library as the ctypes C ABI.
_PLUGIN_ID = "com.dvtrim"
_PLUGIN_NAMESPACE = "dvtrim"
_LOG_PREFIX = "DVTrim: "

_lib = None
_lib_path = None
_load_lock = threading.Lock()
# VapourSynth log handlers are global, so node creation and warning capture
# are serialized.  Frame rendering is never performed under this lock.
_create_lock = threading.Lock()


def _load_library():
    """Load libdvtrim.so / dvtrim.dll next to this module and check its version."""
    global _lib, _lib_path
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
            if not hasattr(lib, "dvt_create_ex"):
                raise RuntimeError(
                    "DVTrim native library %s does not export the 1.2.0 C ABI "
                    "(dvt_create_ex); a 1.1.0 library cannot be used with this wrapper"
                    % path)
            lib.dvt_create_ex.argtypes = [
                ct.c_char_p, ct.c_uint64, ct.POINTER(_DvtCreateOpts),
                _WARN2_FN, ct.c_void_p, ct.POINTER(ct.c_void_p), ct.c_char_p,
                ct.c_size_t,
            ]
            lib.dvt_create_ex.restype = ct.c_int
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
                "DVTrim native library %s does not export the 1.2.0 C ABI" % path) from exc
        version = lib.dvt_version()
        version = version.decode("ascii", "replace") if version is not None else ""
        if version != EXPECTED_VERSION:
            raise RuntimeError(
                "DVTrim native library %s reports version %r, expected %r"
                % (path, version, EXPECTED_VERSION))
        _lib_path = str(path)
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


def _rpu_path(rpu):
    """Return an RPU path as str/bytes, rejecting embedded NUL bytes.

    The check runs before the native library sees the path, so a NUL can never
    silently truncate it.  ``os.fsencode`` later turns a str into the
    filesystem encoding (UTF-8 on both supported platforms), which is what the
    native library expects for non-ASCII paths.
    """
    path = os.fspath(rpu)
    if isinstance(path, str):
        if "\0" in path:
            raise ValueError("DVTrim: RPU path must not contain NUL bytes")
    elif b"\0" in path:
        raise ValueError("DVTrim: RPU path must not contain NUL bytes")
    return path


class _NativeClip:
    """Independent owner of one dvt_clip and its per-clip native tone cache.

    Renders may run concurrently from several VapourSynth threads.  A short
    lock only protects the active-render count so that release waits for
    in-flight renders before calling dvt_destroy; it is not held while the
    native render runs.
    """

    def __init__(self, lib, rpu_path, video_frames, engine="cm_offline"):
        self._render = lib.dvt_render
        self._destroy = lib.dvt_destroy
        self._lock = threading.Lock()
        self._clip = None
        self._active = 0
        self._released = False
        collected = []

        @_WARN2_FN
        def on_warning(_user, event):
            e = event.contents
            # Copy only; the C message is valid only during the callback.
            message = None
            if e.message:
                message = ct.string_at(e.message).decode("utf-8", "replace")
            collected.append((int(e.code), int(e.frame_index), int(e.frame_end),
                              int(e.tid), int(e.count), message))

        if engine == "cm_offline":
            engine_id = DVT_ENGINE_CM_OFFLINE
        elif engine == "dee":
            engine_id = DVT_ENGINE_DEE
        else:
            raise ValueError(
                "DVTrim: engine must be 'cm_offline' or 'dee' (got %r)" % (engine,))

        path = _rpu_path(rpu_path)
        if isinstance(path, str):
            path = path.encode("utf-8")
        opts = _DvtCreateOpts()
        opts.struct_size = ct.sizeof(_DvtCreateOpts)
        opts.engine = engine_id
        opts.warning_mode = DVT_WARN_MODE_AGGREGATE
        err = ct.create_string_buffer(_ERR_CAP)
        out = ct.c_void_p()
        rc = lib.dvt_create_ex(path, video_frames, ct.byref(opts), on_warning, None,
                               ct.byref(out), err, _ERR_CAP)
        if rc != DVT_OK:
            _raise_status(rc, err.value.decode("utf-8", "replace"))
        if not out.value:
            raise RuntimeError("DVTrim native create returned no clip")
        self._clip = out.value
        if collected:
            try:
                for code, _fi, _fe, _tid, _count, message in collected:
                    text = message or ("warning code %d" % code)
                    if code == DVT_WARN_SHORT_RPU:
                        # Keep the 1.1.0 Python short-RPU wording.
                        text = text + (
                            "; frames after the last RPU frame repeat its metadata")
                    warnings.warn("DVTrim: %s" % text, stacklevel=3)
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
# Native VapourSynth plugin path
# ---------------------------------------------------------------------------
def _plugin_registered(core):
    """True when the core already exposes the DVTrim plugin namespace."""
    plugins = getattr(core, "plugins", None)
    if not callable(plugins):
        return False
    try:
        for plugin in plugins():
            if getattr(plugin, "identifier", None) == _PLUGIN_ID:
                return getattr(plugin, "namespace", None) == _PLUGIN_NAMESPACE
    except Exception:
        return False
    return False


def _ensure_plugin(core):
    """Load the native plugin from the ctypes library path if needed."""
    if _plugin_registered(core):
        return True
    path = _lib_path
    if not path:
        return False
    std = getattr(core, "std", None)
    load = getattr(std, "LoadPlugin", None) if std is not None else None
    if not callable(load):
        return False
    try:
        load(str(path))
    except Exception:
        # A plugin with the same identifier may already be registered (for
        # example from another path); only the namespace check decides.
        return _plugin_registered(core)
    return _plugin_registered(core)


def _create_with_plugin(core, clip, rpu_path, engine):
    """Create the DVTrim node through the native plugin.

    Returns ``None`` when the native path is unavailable and the caller should
    fall back to the ctypes/ModifyFrame implementation.  Once the plugin is
    loaded, a real create error (bad RPU, ...) is raised as ``RuntimeError``;
    it is not a reason to fall back.
    """
    with _create_lock:
        add = getattr(core, "add_log_handler", None)
        remove = getattr(core, "remove_log_handler", None)
        if not callable(add) or not callable(remove):
            # Without log handlers the plugin's short-RPU warning could not be
            # turned into a Python warning.  Keep the old path's warning
            # semantics instead of running the plugin silently.
            return None
        if not _ensure_plugin(core):
            return None
        namespace = getattr(core, _PLUGIN_NAMESPACE, None)
        func = getattr(namespace, "DVTrim", None) if namespace is not None else None
        if not callable(func):
            return None

        messages = []
        capturing = True

        def on_log(_message_type, message):
            if not capturing:
                return
            try:
                text = str(message)
            except Exception:
                return
            if text.startswith(_LOG_PREFIX):
                messages.append(text)

        try:
            handler = add(on_log)
        except Exception:
            # The runtime advertises log handlers but cannot install one; fall
            # back rather than losing the plugin's warnings.
            capturing = False
            return None
        try:
            try:
                node = func(clip=clip, rpu=os.fsencode(rpu_path),
                            engine=engine.encode("ascii"))
            except vs.Error as exc:
                # Keep the native error text; never leak vs.Error from create.
                raise RuntimeError(
                    str(exc) or "DVTrim: native plugin create failed") from exc
        finally:
            # Stop capturing before removal; if removal itself fails, the
            # handler is inert instead of collecting messages forever.
            capturing = False
            try:
                remove(handler)
            except Exception:
                pass
        if node is None:
            raise RuntimeError("DVTrim: native plugin returned no node")

    # Emit warnings after the handler is gone and the lock is released.  A
    # warning filter turned into an exception can therefore never unwind
    # through the native plugin call or leave the global handler installed.
    for text in messages:
        warnings.warn(text, stacklevel=3)
    return node


# ---------------------------------------------------------------------------
# Property handling
# ---------------------------------------------------------------------------
_OUTPUT_FORMAT = vs.YUV420P16
# HDR/DV keys are matched after stripping at most one leading underscore, so
# both "MasteringDisplayMaxLuminance" and "_MasteringDisplayMaxLuminance" are
# cleared.  The match stays anchored: unrelated keys that merely contain
# "HDR" or start with another underscore are preserved.
_CLEARED_PREFIXES = (
    "DolbyVision",          # DolbyVisionRPU, DolbyVisionConfig, ...
    "HDR10",                # HDR10, HDR10Plus and HDR10Plus* payloads
    "MasteringDisplay",     # MasteringDisplayPrimariesX/Y, ...MaxLuminance, ...
    "ContentLightLevel",    # ContentLightLevelMax, ContentLightLevelAverage
)
_CLEARED_EXACT = (
    "MaxCLL",
    "MaxFALL",
)
# Obsolete range key; never emit beside _Range.  Only the underscore spelling
# is legacy here, so ColorRange is not swept up by the generic rule.
_LEGACY_CLEARED = ("_ColorRange",)


def _is_cleared_prop(key):
    if key in _LEGACY_CLEARED:
        return True
    base = key[1:] if key.startswith("_") else key
    return base in _CLEARED_EXACT or base.startswith(_CLEARED_PREFIXES)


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


def DVTrim(clip, rpu="RPU.bin", engine="cm_offline"):
    """Convert a VapourSynth YUV420P12 clip to SDR YUV420P16 with Dolby Vision CM 2.9.

    Only this signature is supported (the 1.0 ``DVTrim(clip, l1_path, ...)``
    interface is removed).  ``clip`` must be a VapourSynth VideoNode in
    YUV420P12 with even dimensions of at least 2x2; other formats, including
    10-bit, are rejected.  ``rpu`` is a str, bytes or PathLike path to the RPU
    file.

    Returns a new VideoNode: YUV420P16, BT.709 matrix/transfer/primaries,
    limited range, chroma left, with HDR/Dolby Vision/HDR10+ properties removed
    and timing (fps, duration), SAR and other unrelated properties preserved.
    ``engine`` selects the native engine: ``"cm_offline"`` (default, DVTrim
    1.2.1 CM 2.9 target-1 path with full L2/L8 metadata selection) or ``"dee"``
    (legacy 1.1.0 DEE math and metadata policy).

    The node is created by the native ``core.dvtrim.DVTrim`` filter when the
    plugin can be loaded and VapourSynth supports ``add_log_handler``;
    otherwise the wrapper falls back to the ctypes ``ModifyFrame``
    implementation.  The graph is not evaluated here.  The RPU is parsed once
    when the clip is created; metadata warnings (aggregate mode) are emitted
    with ``warnings.warn`` after creation.  The short-RPU wording is unchanged
    from 1.1.0.
    """
    if not isinstance(clip, vs.VideoNode):
        raise TypeError("DVTrim: clip must be a VapourSynth VideoNode")
    if not isinstance(rpu, (str, bytes, os.PathLike)):
        raise TypeError("DVTrim: rpu must be a str, bytes or path-like object")
    if engine not in ("cm_offline", "dee"):
        raise ValueError(
            "DVTrim: engine must be 'cm_offline' or 'dee' (got %r)" % (engine,))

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

    rpu_path = _rpu_path(rpu)
    lib = _load_library()
    core = vs.core

    # Default: one native VapourSynth filter.  _create_with_plugin returns None
    # only when the plugin or its log-handler support is unavailable; real
    # create errors (bad RPU, ...) raise RuntimeError and never fall back.
    out = _create_with_plugin(core, clip, rpu_path, engine)
    if out is not None:
        if (out.format is None or out.format.id != vs.YUV420P16
                or out.width != width or out.height != height
                or out.num_frames != num_frames):
            raise RuntimeError("DVTrim: internal error building the output graph")
        return out

    # Fallback: parse the RPU now (once, for this clip) so RPU errors surface
    # at graph construction and each DVTrim call owns an independent native
    # clip and tone-table cache.
    state = _NativeClip(lib, rpu_path, num_frames, engine=engine)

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
