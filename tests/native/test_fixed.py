#!/usr/bin/env python3
"""Native test for the generated fixed CM 2.9 tables (R08/R14).

Run with::

    python3 -B tests/native/test_fixed.py

Standard library only (plus a C++20 compiler).  The sibling research assets
(``dee_renderer_cm29/assets``) are read-only inputs: the five kernel-object
dumps must all generate byte-identical output, tampered dumps must be
rejected, and the generated ``cm29_fixed_data.cpp`` is compiled with
``src/cm29_fixed.hpp`` and run to compare every fixed value against the
reference values extracted independently from the dump (exact float32 bits,
including NaN payload and zero signs).  All generated files go to a fresh
``mktemp -d /tmp/dvt-fixed-XXXXXX`` directory; nothing is written into the
repository or the asset tree.
"""
from __future__ import annotations

import hashlib
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SCRIPT = ROOT / "scripts" / "gen_cm29_fixed.py"
HEADER = ROOT / "src" / "cm29_fixed.hpp"
KOBJ_NAMES = (
    "kobj_baseline.bin",
    "kobj_l2.bin",
    "kobj_rpu_extra_l1.bin",
    "kobj_rpu_extra_l2.bin",
    "kobj_p3.bin",
)
# R08 table manifest: (member, offset, float32 count, byte length, sha256).
TABLES = (
    ("t_pq_in", 0x56C, 16384, 65536,
     "f22122d0a98bab55a6caecfe6a8b401de4ee421c0b31f4ed3fdba5a6e4bb27ec"),
    ("t_oetf", 0x10574, 32768, 131072,
     "ee56a2ef5382aa9f944b010833d6f3a4872dc6f1c27fc69e2fcc9f498799bf1c"),
    ("t_pq_out", 0x46908, 16384, 65536,
     "8c5c8be6f175fcec77b5f1216185b5a7d65bd67ff7031e21fb313b2dd81577bb"),
    ("t_bt1886", 0x76918, 16384, 65536,
     "3aac1bc9f3f7ba95f46c5d632a09511b0a99b2d10cc72e68e56517becf1be1f1"),
)
MATRICES = (
    ("lms_to_ipt", 0x440),
    ("ipt_to_lms", 0x46380),
    ("lms_to_rgb", 0x464A0),
    ("rgb_to_yuv", 0x46740),
)
SCALARS = (
    ("rgb_min", 0x1C0), ("rgb_max", 0x1E0), ("norm_off", 0x240),
    ("norm_scale", 0x260), ("pq_in_scale", 0x564), ("pq_in_off", 0x568),
    ("lms_scale", 0x1056C), ("tone_prescale", 0x40720),
    ("tone_preoff", 0x40740), ("t1_scale", 0x40FC8), ("t2_scale", 0x41FCC),
    ("t3_scale", 0x42FD0), ("pq_out_scale", 0x46900),
    ("pq_out_off", 0x46904), ("rgb_off", 0x465C0), ("rgb_lo", 0x465E0),
    ("rgb_hi", 0x46600), ("bt1886_scale", 0x76910), ("bt1886_off", 0x76914),
    ("out_scale", 0x46660), ("out_off", 0x46640), ("y_off_out", 0x46860),
    ("u_off_out", 0x46880), ("v_off_out", 0x468A0), ("out_min", 0x468C0),
    ("out_max", 0x468E0),
)
IPT_CLAMPS = (
    ("lms_to_ipt_imin", 0.0), ("lms_to_ipt_imax", 1.0),
    ("lms_to_ipt_pmin", -0.5), ("lms_to_ipt_pmax", 0.5),
)
INTS = (("idx_max", 16382), ("idx1022", 1022), ("idx_max_out", 16382))
FLAGS = (
    (0x20, 0), (0x220, 0), (0x560, 1), (0x40FC0, 0), (0x40C80, 0),
    (0x40CE0, 0), (0x46360, 0), (0x46720, 0), (0x46620, 2),
)
KOBJ_MIN_BYTES = 0x120000


def _find_assets():
    env = os.environ.get("DVTRIM_KOBJ")
    candidates = []
    if env:
        candidates.append(Path(env).parent)
    for base in (HERE, *HERE.parents):
        candidates.append(base / "dee_renderer_cm29" / "assets")
        candidates.append(base / "DVTrim" / "dee_renderer_cm29" / "assets")
    for cand in candidates:
        if all((cand / name).is_file() for name in KOBJ_NAMES):
            return cand
    return None


ASSETS = _find_assets()
COMPILER = os.environ.get("CXX", "g++")


def _make_tempdir():
    return Path(tempfile.mkdtemp(prefix="dvt-fixed-", dir="/tmp"))


def _run_generator(kobj, output):
    return subprocess.run(
        [sys.executable, "-I", "-B", str(SCRIPT), "--kobj", str(kobj),
         "--output", str(output)],
        capture_output=True, text=True)


def _expected_values(raw):
    """Independently extract the fixed float32 bit patterns from a dump."""
    tables = {}
    for name, offset, count, length, digest in TABLES:
        data = raw[offset:offset + length]
        assert len(data) == length and hashlib.sha256(data).hexdigest() == digest
        tables[name] = list(struct.unpack("<%dI" % count, data))
    matrices = {}
    for name, base in MATRICES:
        words = [struct.unpack_from("<I", raw, base + 0x20 * i)[0] for i in range(9)]
        matrices[name] = words
    scalars = {name: struct.unpack_from("<I", raw, offset)[0]
               for name, offset in SCALARS}
    return tables, matrices, scalars


_HARNESS = r'''
#include "cm29_fixed.hpp"

#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>

using dvtrim::cm29::FixedTables;

int main() {
    const FixedTables &t = dvtrim::cm29::fixed_tables();
    const FixedTables &t2 = dvtrim::cm29::fixed_tables();
    if (&t != &t2) { std::printf("NOT_SINGLETON\n"); return 1; }

    auto emit_table = [](const char *name, const auto &a) {
        std::printf("T %s %zu", name, a.size());
        for (float v : a) std::printf(" %08x", std::bit_cast<std::uint32_t>(v));
        std::printf("\n");
    };
    emit_table("t_pq_in", t.t_pq_in);
    emit_table("t_oetf", t.t_oetf);
    emit_table("t_pq_out", t.t_pq_out);
    emit_table("t_bt1886", t.t_bt1886);

    auto emit_matrix = [](const char *name, const auto &m) {
        std::printf("M %s", name);
        for (const auto &row : m)
            for (float v : row)
                std::printf(" %08x", std::bit_cast<std::uint32_t>(v));
        std::printf("\n");
    };
    emit_matrix("lms_to_ipt", t.lms_to_ipt);
    emit_matrix("ipt_to_lms", t.ipt_to_lms);
    emit_matrix("lms_to_rgb", t.lms_to_rgb);
    emit_matrix("rgb_to_yuv", t.rgb_to_yuv);

    auto emit_f = [](const char *name, float v) {
        std::printf("S %s %08x\n", name, std::bit_cast<std::uint32_t>(v));
    };
    emit_f("rgb_min", t.c.rgb_min); emit_f("rgb_max", t.c.rgb_max);
    emit_f("norm_off", t.c.norm_off); emit_f("norm_scale", t.c.norm_scale);
    emit_f("pq_in_scale", t.c.pq_in_scale); emit_f("pq_in_off", t.c.pq_in_off);
    emit_f("lms_scale", t.c.lms_scale);
    emit_f("tone_prescale", t.c.tone_prescale); emit_f("tone_preoff", t.c.tone_preoff);
    emit_f("t1_scale", t.c.t1_scale); emit_f("t2_scale", t.c.t2_scale);
    emit_f("t3_scale", t.c.t3_scale);
    emit_f("pq_out_scale", t.c.pq_out_scale); emit_f("pq_out_off", t.c.pq_out_off);
    emit_f("rgb_off", t.c.rgb_off); emit_f("rgb_lo", t.c.rgb_lo);
    emit_f("rgb_hi", t.c.rgb_hi);
    emit_f("bt1886_scale", t.c.bt1886_scale); emit_f("bt1886_off", t.c.bt1886_off);
    emit_f("out_scale", t.c.out_scale); emit_f("out_off", t.c.out_off);
    emit_f("y_off_out", t.c.y_off_out); emit_f("u_off_out", t.c.u_off_out);
    emit_f("v_off_out", t.c.v_off_out); emit_f("out_min", t.c.out_min);
    emit_f("out_max", t.c.out_max);
    emit_f("lms_to_ipt_imin", t.c.lms_to_ipt_imin);
    emit_f("lms_to_ipt_imax", t.c.lms_to_ipt_imax);
    emit_f("lms_to_ipt_pmin", t.c.lms_to_ipt_pmin);
    emit_f("lms_to_ipt_pmax", t.c.lms_to_ipt_pmax);

    std::printf("I idx_max %d\nI idx1022 %d\nI idx_max_out %d\n",
                t.c.idx_max, t.c.idx1022, t.c.idx_max_out);
    return 0;
}
'''


@unittest.skipIf(ASSETS is None, "sibling dee_renderer_cm29/assets with five kobj dumps not found")
class FixedTablesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = _make_tempdir()
        cls.raws = {name: (ASSETS / name).read_bytes() for name in KOBJ_NAMES}
        cls.outputs = {}
        for name in KOBJ_NAMES:
            out = cls.tmp / (name + ".cpp")
            result = _run_generator(ASSETS / name, out)
            if result.returncode != 0:
                raise AssertionError("generator failed for %s: %s" % (name, result.stderr))
            cls.outputs[name] = out.read_bytes()
        cls.baseline = cls.raws["kobj_baseline.bin"]

    def test_01_assets_are_fixed_manifest(self):
        self.assertEqual(len(self.raws), 5)
        for name, raw in self.raws.items():
            self.assertGreaterEqual(len(raw), KOBJ_MIN_BYTES, name)
            for member, offset, count, length, digest in TABLES:
                frag = raw[offset:offset + length]
                self.assertEqual(len(frag), count * 4, (name, member))
                self.assertEqual(hashlib.sha256(frag).hexdigest(), digest, (name, member))
            for offset, expected in FLAGS:
                self.assertEqual(struct.unpack_from("<i", raw, offset)[0], expected,
                                 (name, hex(offset)))

    def test_02_five_kobj_generate_identical_output(self):
        baseline = self.outputs[KOBJ_NAMES[0]]
        self.assertIn(b"namespace dvtrim::cm29", baseline)
        self.assertIn(b"const FixedTables &fixed_tables() noexcept", baseline)
        self.assertNotIn(b"ycc_to_rgb", baseline)
        self.assertNotIn(b"rgb_to_lms", baseline)
        self.assertNotIn(b"y_off ", baseline)
        for name in KOBJ_NAMES[1:]:
            self.assertEqual(self.outputs[name], baseline, name)
        # Dynamic fields differ between the dumps (sanity: not all identical).
        self.assertNotEqual(self.raws["kobj_baseline.bin"], self.raws["kobj_l2.bin"])

    def test_03_dynamic_bytes_ignored_and_other_size_accepted(self):
        # Mutate dynamic regions (tone tables, tone constants, matrices, bias)
        # and shrink/grow the dump: the fixed output must not change.
        raw = bytearray(self.baseline)
        for offset in (0x160, 0x180, 0x1A0, 0x40, 0x320, 0x40B60, 0x40BA0,
                       0x40FCC, 0x41FD0, 0x42FD4, 0x40C20):
            raw[offset] ^= 0xFF
        variant = self.tmp / "kobj_dynamic_variant.bin"
        variant.write_bytes(bytes(raw[:KOBJ_MIN_BYTES + 64]))
        out = self.tmp / "variant.cpp"
        result = _run_generator(variant, out)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(out.read_bytes(), self.outputs[KOBJ_NAMES[0]])

    def test_04_tampered_kobj_rejected(self):
        cases = {}
        # Flip one bit in each fixed table.
        for member, offset, _count, _length, _digest in TABLES:
            raw = bytearray(self.baseline)
            raw[offset + 1000] ^= 0x01
            cases["table_" + member] = bytes(raw)
        # Flip one bit in each fixed matrix entry.
        for name, base in MATRICES:
            raw = bytearray(self.baseline)
            raw[base + 0x20 * 4] ^= 0x01
            cases["matrix_" + name] = bytes(raw)
        # Flip one bit in a fixed scalar.
        for name, offset in SCALARS:
            raw = bytearray(self.baseline)
            raw[offset] ^= 0x01
            cases["scalar_" + name] = bytes(raw)
        # Wrong target flag.
        for offset, expected in FLAGS:
            raw = bytearray(self.baseline)
            struct.pack_into("<i", raw, offset, expected ^ 1)
            cases["flag_%x" % offset] = bytes(raw)
        # Truncated dump.
        cases["truncated"] = self.baseline[:KOBJ_MIN_BYTES - 4]
        for label, data in cases.items():
            path = self.tmp / ("bad_%s.bin" % label)
            path.write_bytes(data)
            out = self.tmp / ("bad_%s.cpp" % label)
            result = _run_generator(path, out)
            self.assertNotEqual(result.returncode, 0, label)
            self.assertFalse(out.exists(), label)
            self.assertIn("error", result.stderr, label)

    def test_05_missing_input_rejected(self):
        out = self.tmp / "missing.cpp"
        result = _run_generator(self.tmp / "does_not_exist.bin", out)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(out.exists())

    def test_06_compile_and_run_matches_reference_bits(self):
        gen_cpp = self.tmp / "cm29_fixed_data.cpp"
        gen_cpp.write_bytes(self.outputs[KOBJ_NAMES[0]])
        harness = self.tmp / "harness.cpp"
        harness.write_text(_HARNESS, encoding="utf-8")
        exe = self.tmp / "test_fixed"
        compile_cmd = [
            COMPILER, "-std=c++20", "-O2", "-mavx2", "-fno-fast-math",
            "-ffp-contract=off", "-Wall", "-Wextra", "-Werror",
            "-I", str(ROOT / "src"),
            str(harness), str(gen_cpp), "-o", str(exe),
        ]
        result = subprocess.run(compile_cmd, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        run = subprocess.run([str(exe)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)

        tables, matrices, scalars = _expected_values(self.baseline)
        got_tables, got_matrices, got_scalars, got_ints = {}, {}, {}, {}
        for line in run.stdout.splitlines():
            parts = line.split()
            if not parts:
                continue
            kind = parts[0]
            if kind == "T":
                got_tables[parts[1]] = [int(x, 16) for x in parts[3:]]
                self.assertEqual(int(parts[2]), len(got_tables[parts[1]]), parts[1])
            elif kind == "M":
                got_matrices[parts[1]] = [int(x, 16) for x in parts[2:]]
            elif kind == "S":
                got_scalars[parts[1]] = int(parts[2], 16)
            elif kind == "I":
                got_ints[parts[1]] = int(parts[2])
            else:
                self.fail("unexpected harness line: %r" % line)

        self.assertEqual(set(got_tables), set(tables))
        for name, expected in tables.items():
            self.assertEqual(got_tables[name], expected, name)
        self.assertEqual(set(got_matrices), set(matrices))
        for name, expected in matrices.items():
            self.assertEqual(got_matrices[name], expected, name)
        self.assertEqual(set(got_scalars), set(scalars) | {n for n, _ in IPT_CLAMPS})
        for name, expected in scalars.items():
            self.assertEqual(got_scalars[name], expected, name)
        for name, value in IPT_CLAMPS:
            self.assertEqual(got_scalars[name],
                             struct.unpack("<I", struct.pack("<f", value))[0], name)
        for name, value in INTS:
            self.assertEqual(got_ints[name], value, name)
        # Exact bit preservation of special values in the OETF table.
        oetf = got_tables["t_oetf"]
        self.assertEqual(oetf[15872], 0xFFC00000)
        self.assertEqual(oetf[15873], 0x00000000)
        self.assertEqual(oetf[16383], 0x00000000)
        self.assertNotEqual(oetf[32256], 0x00000000)
        self.assertEqual(oetf[32257], 0x00000000)
        self.assertEqual(oetf[32767], 0x00000000)
        # The header exposes the single accessor with the expected type.
        self.assertTrue(HEADER.is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
