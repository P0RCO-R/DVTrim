#!/usr/bin/env python3
"""Manual throughput benchmark: native VapourSynth plugin vs ctypes fallback.

This is a manual verification tool, not part of CTest and not a pass/fail
test: it never asserts a speedup.  It copies ``DVTrim.py`` and the selected
native library into a temporary directory, builds a synthetic YUV420P12 clip,
and reports frames/second for 1, 2, 4 and 8 Python caller threads.

By default the legacy ctypes/ModifyFrame path is measured first and then the
native ``core.dvtrim.DVTrim`` plugin.  A VapourSynth core can register the
plugin but never unregister it, so the fallback must run before the plugin in
the same process; that ordering is what lets this tool select both paths
honestly.  Use ``--fallback`` to measure only the legacy path.

Example::

    python3 -B tests/bench_plugin.py \
        --lib build/rename-check/runtime/libdvtrim.so \
        --rpu tests/native/data/rpu/rec_01.rpu \
        --width 1920 --height 1080 --frames 16 --threads 1,2,4,8

Only the standard library and VapourSynth are used; NumPy is not required.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import random
import shutil
import sys
import tempfile
import threading
import time
import warnings

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
DEFAULT_RPU = ROOT / "tests" / "native" / "data" / "rpu" / "rec_01.rpu"
DEFAULT_THREADS = "1,2,4,8"


def load_wrapper(lib_path: pathlib.Path):
    """Copy DVTrim.py and the library into a fresh temp dir and import it."""
    lib_path = lib_path.resolve()
    if not lib_path.is_file():
        raise SystemExit("ERROR: library not found: %s" % lib_path)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="dvt-bench-"))
    shutil.copy2(ROOT / "DVTrim.py", tmp / "DVTrim.py")
    if sys.platform == "win32":
        # The wrapper looks for dvtrim.dll first, then libdvtrim.dll.
        shutil.copy2(lib_path, tmp / "dvtrim.dll")
    elif sys.platform.startswith("linux"):
        shutil.copy2(lib_path, tmp / "libdvtrim.so")
    else:
        shutil.rmtree(tmp, ignore_errors=True)
        raise SystemExit("ERROR: DVTrim supports only Windows and Linux x86-64")
    sys.path.insert(0, str(tmp))
    import DVTrim  # noqa: E402

    if pathlib.Path(DVTrim.__file__).resolve().parent != tmp.resolve():
        raise SystemExit("ERROR: imported DVTrim from %s, expected %s"
                         % (DVTrim.__file__, tmp))
    return DVTrim, tmp


def _measure(node, frames: int, nthreads: int):
    """Render frames 1..frames-1 once each; return (timed_frames, seconds).

    Frame 0 is fetched outside the timed region as a warm-up, so RPU parsing
    and per-clip tone-table setup are not counted.  Each caller thread gets a
    disjoint random bucket of frames, and all threads start at a barrier.
    """
    node.get_frame(0)
    order = list(range(1, frames))
    random.Random(0x5EED).shuffle(order)
    buckets = [order[i::nthreads] for i in range(nthreads)]
    errors = []
    barrier = threading.Barrier(nthreads)

    def worker(index):
        try:
            barrier.wait()
            for n in buckets[index]:
                node.get_frame(n)
        except Exception as exc:  # noqa: BLE001 - reported after join
            errors.append("t%d: %r" % (index, exc))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(nthreads)]
    start = time.perf_counter()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    elapsed = time.perf_counter() - start
    if errors:
        raise RuntimeError("benchmark render failed: %s" % "; ".join(errors[:5]))
    return len(order), elapsed


def _bench_mode(D, src, rpu, engine, frames, thread_counts):
    rows = []
    for nthreads in thread_counts:
        with warnings.catch_warnings():
            # A short RPU is fine for a benchmark; the warning is not useful here.
            warnings.simplefilter("ignore")
            node = D.DVTrim(src, rpu, engine=engine)
        try:
            timed, elapsed = _measure(node, frames, nthreads)
        finally:
            del node
        fps = timed / elapsed if elapsed > 0 else float("inf")
        rows.append((nthreads, timed, elapsed, fps))
    return rows


def _print_rows(rows, label):
    print("%-10s %7s %8s %9s %10s" % ("path", "threads", "frames", "seconds", "fps"))
    for nthreads, timed, elapsed, fps in rows:
        print("%-10s %7d %8d %9.3f %10.2f" % (label, nthreads, timed, elapsed, fps))


def _parse_threads(text):
    try:
        counts = sorted({int(part.strip()) for part in text.split(",") if part.strip()})
    except ValueError:
        raise SystemExit("ERROR: --threads must be a comma-separated list of integers")
    if not counts or any(count < 1 for count in counts):
        raise SystemExit("ERROR: --threads values must be positive integers")
    return counts


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Manual throughput benchmark for the DVTrim native plugin "
                    "and the legacy ctypes/ModifyFrame fallback")
    ap.add_argument("--lib", default=os.environ.get("DVTRIM_LIB"),
                    help="path to the freshly built libdvtrim.so/dvtrim.dll (required)")
    ap.add_argument("--rpu", default=str(DEFAULT_RPU),
                    help="RPU file used for every measurement (default: %s)" % DEFAULT_RPU)
    ap.add_argument("--width", type=int, default=1920, help="clip width (default: 1920)")
    ap.add_argument("--height", type=int, default=1080, help="clip height (default: 1080)")
    ap.add_argument("--frames", type=int, default=16,
                    help="unique frames to render per measurement; frame 0 is warm-up "
                         "(default: 16, minimum: 2)")
    ap.add_argument("--threads", default=DEFAULT_THREADS,
                    help="comma-separated caller thread counts (default: %s)" % DEFAULT_THREADS)
    ap.add_argument("--engine", default="cm_offline", choices=("cm_offline", "dee"),
                    help="native engine (default: cm_offline)")
    ap.add_argument("--fallback", action="store_true",
                    help="benchmark only the legacy ctypes/ModifyFrame path "
                         "(default: fallback first, then plugin, for comparison)")
    args = ap.parse_args(argv)

    if not args.lib:
        sys.stderr.write("ERROR: --lib (or DVTRIM_LIB) must name the built native library\n")
        return 2
    if args.width < 2 or args.height < 2 or args.width % 2 or args.height % 2:
        sys.stderr.write("ERROR: --width/--height must be even and at least 2\n")
        return 2
    if args.frames < 2:
        sys.stderr.write("ERROR: --frames must be at least 2 (frame 0 is warm-up)\n")
        return 2
    thread_counts = _parse_threads(args.threads)
    rpu_path = pathlib.Path(args.rpu).resolve()
    if not rpu_path.is_file():
        sys.stderr.write("ERROR: RPU not found: %s\n" % rpu_path)
        return 2
    lib_path = pathlib.Path(args.lib).resolve()
    D, tmp = load_wrapper(lib_path)
    try:
        import vapoursynth as vs

        try:
            # Let the core pool cover the largest requested caller count; the
            # filter itself is scheduled by VapourSynth, not by this script.
            if vs.core.num_threads < max(thread_counts):
                vs.core.num_threads = max(thread_counts)
        except Exception:  # pragma: no cover - runtime dependent
            pass
        src = vs.core.std.BlankClip(width=args.width, height=args.height,
                                    format=vs.YUV420P12, length=args.frames)
        print("info: lib=%s" % lib_path)
        print("info: rpu=%s" % rpu_path)
        print("info: clip=%dx%d frames=%d engine=%s" % (args.width, args.height,
                                                       args.frames, args.engine))
        print("info: vapoursynth=%s core=%s core.num_threads=%d"
              % (vs.__version__, vs.core.core_version, vs.core.num_threads))
        print("info: timed frames per measurement=%d (frame 0 is warm-up); "
              "metadata warnings suppressed" % (args.frames - 1))

        D._load_library()
        real_lib_path = D._lib_path
        if not real_lib_path:
            raise SystemExit("ERROR: DVTrim did not load %s" % lib_path)
        if D._plugin_registered(vs.core):
            raise SystemExit("ERROR: the DVTrim plugin is already registered; "
                             "run this benchmark in a fresh process")

        # Fallback first: _lib_path=None keeps _create_with_plugin() from
        # loading the plugin, and once registered it could not be unloaded.
        D._lib_path = None
        fallback_rows = _bench_mode(D, src, rpu_path, args.engine, args.frames,
                                    thread_counts)
        if D._plugin_registered(vs.core):
            print("warning: the plugin became registered during fallback; "
                  "fallback numbers may not be the legacy path")

        if args.fallback:
            print("\nlegacy ctypes/ModifyFrame fallback:")
            _print_rows(fallback_rows, "fallback")
            return 0

        D._lib_path = real_lib_path
        saved_clip = D._NativeClip

        class _NoFallback:
            def __init__(self, *args, **kwargs):
                raise RuntimeError("plugin path unavailable; refusing to report "
                                   "fallback numbers as plugin numbers")

        D._NativeClip = _NoFallback
        try:
            plugin_rows = _bench_mode(D, src, rpu_path, args.engine, args.frames,
                                      thread_counts)
        finally:
            D._NativeClip = saved_clip
        if not D._plugin_registered(vs.core):
            raise SystemExit("ERROR: the plugin did not register; refusing to report "
                             "plugin numbers")

        print("\nlegacy ctypes/ModifyFrame fallback:")
        _print_rows(fallback_rows, "fallback")
        print("\nnative VapourSynth plugin (core.dvtrim.DVTrim):")
        _print_rows(plugin_rows, "plugin")

        fallback_fps = {row[0]: row[3] for row in fallback_rows}
        plugin_fps = {row[0]: row[3] for row in plugin_rows}
        print("\ncomparison (plugin / fallback):")
        print("%-8s %14s %14s %10s" % ("threads", "fallback_fps", "plugin_fps", "speedup"))
        for nthreads in thread_counts:
            base = fallback_fps[nthreads]
            speedup = plugin_fps[nthreads] / base if base else float("inf")
            print("%-8d %14.2f %14.2f %9.2fx"
                  % (nthreads, base, plugin_fps[nthreads], speedup))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
