#!/usr/bin/env python3
"""Acceptance test: native CM 2.9 scalar colour kernel vs Python reference.

DEE/1.1.0 legacy: compares the DEE colour kernel with the 1.1.0 Python
reference.  The default DVTrim 1.2.0 engine is cm_offline.


Run with::

    python3 -B tests/native/test_color.py [FIXED_DATA_OBJECT] [--kobj KOBJ]

The fixed-data object (normally ``cm29_fixed_data.o`` generated from a
kernel-object dump) may be passed positionally, with ``--fixed-obj``, or via
``DVTRIM_FIXED_OBJ``.  The kernel-object dump for the reference tables is
located relative to the repository (or via ``DVTRIM_KOBJ`` / ``--kobj``); no
machine-specific path is hard-coded.

The test compiles ``src/cm29_color.cpp`` + ``src/cm29_tables.cpp`` + the
supplied fixed-data object + ``tests/native/test_color.cpp`` with
``g++ -std=c++20 -O3 -mavx2 -fno-fast-math -ffp-contract=off`` into a fresh
temporary directory (``tempfile.mkdtemp(prefix="dvt-color-")``) and compares
every output pixel of ``color_row_scalar`` with ``color_kernel_row`` from the
repository ``tests/reference/dee_renderer_cm29.py``.  Nothing is written into
the repository and temporary artifacts are not deleted.
"""
from __future__ import annotations

import argparse
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

try:
    import numpy as np
except ImportError as exc:  # pragma: no cover - dependency diagnostic
    sys.stderr.write("ERROR: tests/native/test_color.py requires numpy: %s\n" % (exc,))
    raise SystemExit(2)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
REFERENCE_DIR = ROOT / "tests" / "reference"
REFERENCE_PY = REFERENCE_DIR / "dee_renderer_cm29.py"

if str(REFERENCE_DIR) not in sys.path:
    sys.path.insert(0, str(REFERENCE_DIR))
import dee_renderer_cm29 as D  # noqa: E402

if Path(D.__file__).resolve() != REFERENCE_PY.resolve():
    raise SystemExit("ERROR: imported wrong reference module: %s" % (D.__file__,))
if not hasattr(D, "color_kernel_row"):
    raise SystemExit("ERROR: reference module lacks color_kernel_row")

REQUEST_MAGIC = 0x43544D32
N_RANDOM = 50000

# Raw matrices from the repository's reference assets (RPU CM 2.9).
YCC_DEFAULT = [9574, 0, 13802, 9574, -1540, -5348, 9574, 17610, 0]
OFF_DEFAULT = [16777216, 134217728, 134217728]
LMS_BT2020 = [7222, 8771, 390, 2654, 12430, 1300, 0, 422, 15962]
LMS_P3 = [5845, 9702, 837, 2568, 12256, 1561, 0, 679, 15705]


class FrameSpec:
    """One synthetic RPU frame description shared by native and reference."""

    def __init__(self, l1=(0, 1229, 3079), l2=None, ycc=None, off=None, lms=None,
                 source=(7, 3079, 42)):
        # l1 is (min_pq, avg_pq, max_pq)
        self.l1_min, self.l1_avg, self.l1_max = (int(v) for v in l1)
        self.l2 = None if l2 is None else dict(l2)
        self.ycc = list(YCC_DEFAULT if ycc is None else ycc)
        self.off = list(OFF_DEFAULT if off is None else off)
        self.lms = list(LMS_BT2020 if lms is None else lms)
        self.source_min, self.source_max, self.source_diag = (int(v) for v in source)

    def rpu(self):
        l1 = {"min_pq": self.l1_min, "max_pq": self.l1_max, "avg_pq": self.l1_avg}
        l2 = None if self.l2 is None else dict(self.l2)
        return D.RpuFrame(
            frame=0,
            l1=l1,
            l2=l2,
            ycc_to_rgb=list(self.ycc),
            rgb_to_lms=list(self.lms),
            blocks=[],
            source_min_pq=self.source_min,
            source_max_pq=self.source_max,
            source_diagonal=self.source_diag,
            ycc_to_rgb_offset=list(self.off),
            # Explicit all-zero L5 keeps positive L2 trim offsets raw, matching
            # the native harness frame.has_l5 = true.
            active_area=(0, 0, 0, 0),
        )


def neutral_l2():
    return {
        "target_max_pq": 2081,
        "trim_slope": 2048,
        "trim_offset": 2048,
        "trim_power": 2048,
        "trim_chroma_weight": 2048,
        "trim_saturation_gain": 2048,
        "ms_weight": 2048,
    }


def non_neutral_l2():
    return {
        "target_max_pq": 2081,
        "trim_slope": 3000,
        "trim_offset": 2500,
        "trim_power": 2000,
        "trim_chroma_weight": 2500,
        "trim_saturation_gain": 2500,
        "ms_weight": 2048,
    }


def extra_l2():
    return {
        "target_max_pq": 2081,
        "trim_slope": 2600,
        "trim_offset": 2300,
        "trim_power": 2100,
        "trim_chroma_weight": 2000,
        "trim_saturation_gain": 2700,
        "ms_weight": 2048,
    }


def find_kobj(explicit):
    if explicit:
        p = Path(explicit)
        if not p.is_file():
            raise SystemExit("ERROR: kobj file does not exist: %s" % (p,))
        return p
    env = os.environ.get("DVTRIM_KOBJ")
    if env:
        p = Path(env)
        if not p.is_file():
            raise SystemExit("ERROR: DVTRIM_KOBJ does not name a file: %s" % (p,))
        return p
    for base in (HERE, *HERE.parents):
        for cand in (
            base / "dee_renderer_cm29" / "assets" / "kobj_baseline.bin",
            base / "DVTrim" / "dee_renderer_cm29" / "assets" / "kobj_baseline.bin",
        ):
            if cand.is_file():
                return cand
    raise SystemExit(
        "ERROR: cannot locate dee_renderer_cm29/assets/kobj_baseline.bin; "
        "set DVTRIM_KOBJ or pass --kobj"
    )


def find_fixed_obj(explicit):
    if explicit:
        p = Path(explicit)
        if not p.is_file():
            raise SystemExit("ERROR: fixed-data object does not exist: %s" % (p,))
        return p
    env = os.environ.get("DVTRIM_FIXED_OBJ")
    if env:
        p = Path(env)
        if not p.is_file():
            raise SystemExit("ERROR: DVTRIM_FIXED_OBJ does not name a file: %s" % (p,))
        return p
    raise SystemExit(
        "ERROR: pass the fixed-data object file (cm29_fixed_data.o) as the "
        "first argument, with --fixed-obj, or in DVTRIM_FIXED_OBJ"
    )


def compile_harness(tmp, fixed_obj):
    exe = tmp / "test_color"
    compiler = os.environ.get("CXX", "g++")
    cmd = [
        compiler, "-std=c++20", "-O3", "-mavx2", "-fno-fast-math",
        "-ffp-contract=off", "-I", str(ROOT / "src"),
        str(HERE / "test_color.cpp"),
        str(ROOT / "src" / "cm29_color.cpp"),
        str(ROOT / "src" / "cm29_tables.cpp"),
        str(fixed_obj),
        "-o", str(exe),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(
            "ERROR: compilation failed (exit %d)\ncommand: %s\n%s%s"
            % (result.returncode, " ".join(cmd), result.stdout, result.stderr)
        )
    return exe


def pack_request(width, y, u, v, frame):
    parts = [
        struct.pack("<II", REQUEST_MAGIC, width),
        struct.pack(
            "<HHHHHH",
            frame.l1_min, frame.l1_avg, frame.l1_max,
            frame.source_min, frame.source_max, frame.source_diag,
        ),
        struct.pack("<9h", *frame.ycc),
        struct.pack("<3I", *frame.off),
        struct.pack("<9h", *frame.lms),
    ]
    if frame.l2 is None:
        parts.append(struct.pack("<B", 0))
    else:
        l2 = frame.l2
        parts.append(
            struct.pack(
                "<BHHHHHHI",
                1,
                l2["target_max_pq"],
                l2["trim_slope"],
                l2["trim_offset"],
                l2["trim_power"],
                l2["trim_chroma_weight"],
                l2["trim_saturation_gain"],
                l2["ms_weight"] & 0xFFFFFFFF,
            )
        )
    for plane in (y, u, v):
        arr = np.ascontiguousarray(plane, dtype="<u2")
        if arr.size != width:
            raise ValueError("plane length %d != width %d" % (arr.size, width))
        parts.append(arr.tobytes())
    return b"".join(parts)


def random_left_justified(rng, n):
    """n random 10-bit codes stored left-justified in 16 bits (code << 6)."""
    codes = rng.integers(0, 1024, size=n, dtype=np.int64)
    return ((codes << 6) & 0xFFFF).astype(np.uint16)


def run_case(name, exe, tmp, index, y, u, v, frame, base_tables):
    y = np.ascontiguousarray(y, dtype=np.uint16)
    u = np.ascontiguousarray(u, dtype=np.uint16)
    v = np.ascontiguousarray(v, dtype=np.uint16)
    if not (y.size == u.size == v.size):
        raise ValueError("case %s: plane lengths differ" % name)
    width = int(y.size)

    req = tmp / ("req_%02d.bin" % index)
    out = tmp / ("out_%02d.bin" % index)
    req.write_bytes(pack_request(width, y, u, v, frame))
    result = subprocess.run([str(exe), str(req), str(out)], capture_output=True, text=True)
    if result.returncode != 0:
        print("FAIL: %s: native harness exited %d: %s" % (name, result.returncode, result.stderr.strip()))
        return False
    raw = out.read_bytes()
    want_bytes = width * 3 * 2
    if len(raw) != want_bytes:
        print("FAIL: %s: native output size %d != %d" % (name, len(raw), want_bytes))
        return False
    got = np.frombuffer(raw, dtype="<u2").reshape(3, width).astype(np.int64)

    tables = base_tables.with_rpu(frame.rpu(), check=False)
    ref_y, ref_u, ref_v = D.color_kernel_row(y, u, v, tables)
    ref = np.stack([
        np.asarray(ref_y).astype(np.int64),
        np.asarray(ref_u).astype(np.int64),
        np.asarray(ref_v).astype(np.int64),
    ])

    ok = True
    for plane_index, plane_name in enumerate(("Y", "U", "V")):
        diff = got[plane_index] != ref[plane_index]
        if np.any(diff):
            ok = False
            first = int(np.flatnonzero(diff)[0])
            count = int(diff.sum())
            print(
                "FAIL: %s: plane %s first mismatch at pixel %d/%d: "
                "input Y=%d U=%d V=%d expected=%d got=%d "
                "(total mismatches in plane=%d)"
                % (
                    name, plane_name, first, width,
                    int(y[first]), int(u[first]), int(v[first]),
                    int(ref[plane_index, first]), int(got[plane_index, first]),
                    count,
                )
            )
    if ok:
        print("PASS: %s (%d pixels, 3 planes exact)" % (name, width))
    return ok


def main(argv=None):
    parser = argparse.ArgumentParser(description="Native CM 2.9 colour kernel acceptance test")
    parser.add_argument("fixed_obj", nargs="?", help="path to cm29_fixed_data.o")
    parser.add_argument("--fixed-obj", dest="fixed_obj_opt", help="path to cm29_fixed_data.o")
    parser.add_argument("--kobj", help="path to kobj_baseline.bin for the reference tables")
    args = parser.parse_args(argv)

    fixed_obj = find_fixed_obj(args.fixed_obj_opt or args.fixed_obj)
    kobj = find_kobj(args.kobj)

    base_tables = D.KernelTables.from_kobj(kobj, rpu=None, check=True)
    tmp = Path(tempfile.mkdtemp(prefix="dvt-color-"))
    exe = compile_harness(tmp, fixed_obj)
    print("info: temp directory: %s" % tmp)

    rng = np.random.default_rng(0xC0292026)
    cases = []

    # 50,000 random 16-bit left-justified 4:4:4 pixels, neutral L1/L2.
    cases.append((
        "random_left_justified_50k_neutral",
        random_left_justified(rng, N_RANDOM),
        random_left_justified(rng, N_RANDOM),
        random_left_justified(rng, N_RANDOM),
        FrameSpec(l1=(0, 1229, 3079), l2=neutral_l2()),
    ))

    # P3 source matrix (BT.2020-style L1/L2, P3 RGB->LMS), 50,000 random pixels.
    cases.append((
        "random_left_justified_50k_p3",
        random_left_justified(rng, N_RANDOM),
        random_left_justified(rng, N_RANDOM),
        random_left_justified(rng, N_RANDOM),
        FrameSpec(l1=(0, 1229, 3079), l2=neutral_l2(), lms=LMS_P3),
    ))

    # Different L1 (0,1000,2500) with neutral L2, 50,000 random pixels.
    cases.append((
        "random_left_justified_50k_extra_l1",
        random_left_justified(rng, N_RANDOM),
        random_left_justified(rng, N_RANDOM),
        random_left_justified(rng, N_RANDOM),
        FrameSpec(l1=(0, 1000, 2500), l2=neutral_l2()),
    ))

    # Non-neutral L2 trims with neutral L1, 50,000 random pixels.
    cases.append((
        "random_left_justified_50k_non_neutral_l2",
        random_left_justified(rng, N_RANDOM),
        random_left_justified(rng, N_RANDOM),
        random_left_justified(rng, N_RANDOM),
        FrameSpec(l1=(0, 1229, 3079), l2=non_neutral_l2()),
    ))

    # Combined extra L1 + extra L2 + P3 + different source PQ endpoints and
    # input offsets, 50,000 random pixels.
    cases.append((
        "random_left_justified_50k_extra_l1_l2_p3_offsets",
        random_left_justified(rng, N_RANDOM),
        random_left_justified(rng, N_RANDOM),
        random_left_justified(rng, N_RANDOM),
        FrameSpec(
            l1=(0, 1200, 2800),
            l2=extra_l2(),
            lms=LMS_P3,
            off=[123456, 234567, 345678],
            source=(62, 3696, 60),
        ),
    ))

    # No L2 block at all (neutral defaults) with a different L1.
    cases.append((
        "random_left_justified_8k_no_l2",
        random_left_justified(rng, 8192),
        random_left_justified(rng, 8192),
        random_left_justified(rng, 8192),
        FrameSpec(l1=(10, 1100, 2900), l2=None),
    ))

    # Full-range random 16-bit stress (not restricted to left-justified codes).
    cases.append((
        "random_full16_8k",
        rng.integers(0, 65536, size=8192, dtype=np.int64).astype(np.uint16),
        rng.integers(0, 65536, size=8192, dtype=np.int64).astype(np.uint16),
        rng.integers(0, 65536, size=8192, dtype=np.int64).astype(np.uint16),
        FrameSpec(l1=(0, 1229, 3079), l2=neutral_l2()),
    ))

    # Black / white patterns: all-zero, full-16 white, left-justified white,
    # and alternating black/white with extreme chroma.
    cases.append((
        "black_zero_1024",
        np.zeros(1024, dtype=np.uint16),
        np.zeros(1024, dtype=np.uint16),
        np.zeros(1024, dtype=np.uint16),
        FrameSpec(l1=(0, 1229, 3079), l2=neutral_l2()),
    ))
    cases.append((
        "white_full16_1024",
        np.full(1024, 65535, dtype=np.uint16),
        np.full(1024, 65535, dtype=np.uint16),
        np.full(1024, 65535, dtype=np.uint16),
        FrameSpec(l1=(0, 1229, 3079), l2=neutral_l2()),
    ))
    cases.append((
        "white_left_justified_1024",
        np.full(1024, 1023 << 6, dtype=np.uint16),
        np.full(1024, 1023 << 6, dtype=np.uint16),
        np.full(1024, 1023 << 6, dtype=np.uint16),
        FrameSpec(l1=(0, 1229, 3079), l2=neutral_l2()),
    ))
    n = 4096
    bw_y = np.where((np.arange(n) & 1) == 0, 0, 65535).astype(np.uint16)
    bw_u = np.where((np.arange(n) & 1) == 0, 65535, 0).astype(np.uint16)
    bw_v = np.where((np.arange(n) & 1) == 0, 0, 1023 << 6).astype(np.uint16)
    cases.append((
        "black_white_checker_4096",
        bw_y, bw_u, bw_v,
        FrameSpec(l1=(0, 1229, 3079), l2=neutral_l2()),
    ))

    failures = 0
    for index, (name, y, u, v, frame) in enumerate(cases):
        if not run_case(name, exe, tmp, index, y, u, v, frame, base_tables):
            failures += 1

    print("%d cases, %d failures" % (len(cases), failures))
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
