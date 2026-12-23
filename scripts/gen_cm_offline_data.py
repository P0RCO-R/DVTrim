#!/usr/bin/env python3
"""Generate the DVTrim 1.2.0 offline (CM 2.9 / cm_offline) data translation unit.

Reads the bundled offline data files from ``cm29_data/`` (or --data-dir):

  offline_lut4.u16   1,647,750 bytes  65^3 gamut LUT, 3 x 65^3 uint16 LE,
                                      layout [channel][T][P][I]
  offline_pq.bin    11,604 bytes       LUT0 (932) + LUT1 (944) + LUT2 (1025)
                                      float32 LE, in that order
  offline_mats.bin       108 bytes     27 float32 LE: rgb2xyz[9], xyz2lms[9],
                                      ipt[9] (column-major, as used by the
                                      reference), in that order

and writes ``cm_offline_data.cpp`` into the build tree.  The generated file
contains the raw arrays plus the fixed output-stage constants that DVTrim 1.1.0
already embeds in its DEE fixed tables (the RGB->YUV matrix and the 10-bit YUV
offsets/clamps).  Those output constants are compile-time data here: the
offline engine must not depend on the DEE ``fixed_tables()`` at run time.

All fixed data is validated by length and SHA-256 before anything is emitted.
The script is data-only: it never executes or imports anything from the data
files.

Distribution note: the 65^3 LUT and the PQ tables are bundled and embedded in
the native library under the project owner's LUT distribution rights, the same
way as the four 1.1.0 fixed tables (see NOTICE.md).  The MIT License does not
apply to this data.
"""
from __future__ import annotations

import argparse
import hashlib
import struct
import sys
from pathlib import Path

# Canonical digests of the bundled data files.
LUT4_SHA256 = "c0ecf235609165ca7593c7f33b324c0f1cf943f260b23de1a27b33406576bdb3"
PQ_SHA256 = "a733db889997860b9383f93f1d72fa056d086d0ffa9130027dd57a8fc79e08e1"
MATS_SHA256 = "3565ea6bda01bd5fc8aec1fed6bec36aca0ac17baadb8e2a892192f01719dc56"

LUT4_BYTES = 3 * 65 * 65 * 65 * 2
PQ_COUNTS = (932, 944, 1025)
PQ_BYTES = sum(PQ_COUNTS) * 4
MATS_BYTES = 27 * 4

# LUT header values (cm_offline block 4, 31-byte header): six int16 / 32767.
# i_min = 494/32767, i_max = 16648/32767; pt_max == i_max == the tone
# reference's TARGET_MAX_DEFAULT after float32 rounding.
LUT_HEADER_SIX = (494, 16648, -16648, 16648, -16648, 16648)

# Output stage constants, identical bit patterns to the 1.1.0 DEE fixed
# tables (scripts/gen_cm29_fixed.py FIXED_MATRICES_DATA["rgb_to_yuv"] and
# FIXED_SCALARS_DATA).  Kept here so the offline engine is self-contained.
RGB_TO_YUV_HEX = "30743a3e69c61c3f8b357d3dc78ccdbddcd4acbe0e38e03e0e38e03e1aa9cbbe9d7724bd"
OUT_SCALARS = (
    ("kOutScale", 0x447FC000),   # 1023.0
    ("kOutOff", 0x00000000),     # 0.0
    ("kOutYOffset", 0x42800000), # 64.0
    ("kOutUOffset", 0x44000000), # 512.0
    ("kOutVOffset", 0x44000000), # 512.0
    ("kOutMin", 0x00000000),     # 0.0
    ("kOutMax", 0x447FC000),     # 1023.0
)
# 1023/65535 rounded once to float32 (RGB16 -> 0..1023 scaling).
RGB_TO_YUV_SCALE_BITS = 0x3C7FC100  # f32(1023/65535)
RGB_TO_YUV_SCALE = 1023.0 / 65535.0

S_IPT_BITS = 0x3A8CCCCD  # 0.00107421877, kernel A IPT pre-scale

VALUES_PER_LINE = 8
HEX64 = set("0123456789abcdef")


class GenerationError(Exception):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def f32_bits(value: float) -> int:
    return struct.unpack("<I", struct.pack("<f", value))[0]


def bits_f32(bits: int) -> float:
    return struct.unpack("<f", struct.pack("<I", bits))[0]


def hex_float(value: float) -> str:
    """Exact float32 value as a C++ hex float literal."""
    f = bits_f32(f32_bits(value))
    return f.hex() + "f"


def load_data(data_dir: Path):
    lut4 = data_dir / "offline_lut4.u16"
    pq = data_dir / "offline_pq.bin"
    mats = data_dir / "offline_mats.bin"
    for p, n in ((lut4, LUT4_BYTES), (pq, PQ_BYTES), (mats, MATS_BYTES)):
        if not p.is_file():
            raise GenerationError(f"missing data file: {p}")
        if p.stat().st_size != n:
            raise GenerationError(f"{p.name}: expected {n} bytes, got {p.stat().st_size}")
    for p, want in ((lut4, LUT4_SHA256), (pq, PQ_SHA256), (mats, MATS_SHA256)):
        got = sha256_file(p)
        if got != want:
            raise GenerationError(f"{p.name}: SHA-256 mismatch: {got} != {want}")
    return lut4.read_bytes(), pq.read_bytes(), mats.read_bytes()


def emit_array(name: str, values, fmt: str, out: list[str]) -> None:
    out.append(f"const {fmt} {name}[{len(values)}] = {{")
    for i in range(0, len(values), VALUES_PER_LINE):
        chunk = values[i:i + VALUES_PER_LINE]
        out.append("    " + ", ".join(chunk) + ",")
    out.append("};")
    out.append("")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-dir", default=None,
                    help="directory with offline_lut4.u16 / offline_pq.bin / offline_mats.bin")
    ap.add_argument("--output", required=True, help="output cm_offline_data.cpp")
    args = ap.parse_args()

    here = Path(__file__).resolve().parent
    data_dir = Path(args.data_dir) if args.data_dir else here.parent / "cm29_data"

    try:
        lut4_raw, pq_raw, mats_raw = load_data(data_dir)

        lut4 = struct.unpack(f"<{3 * 65 * 65 * 65}H", lut4_raw)
        pq_vals = struct.unpack(f"<{sum(PQ_COUNTS)}f", pq_raw)
        mats = struct.unpack("<27f", mats_raw)

        # Verify the output matrix bit pattern and the RGB16->YUV scale.
        rgb_to_yuv = struct.unpack("<9f", bytes.fromhex(RGB_TO_YUV_HEX))
        scale_bits = f32_bits(RGB_TO_YUV_SCALE)
        if scale_bits != RGB_TO_YUV_SCALE_BITS:
            raise GenerationError(
                f"1023/65535 float32 bits changed: {scale_bits:#010x}")
        for name, bits in OUT_SCALARS:
            if f32_bits(bits_f32(bits)) != bits:
                raise GenerationError(f"bad output scalar bits for {name}")
        s_ipt = bits_f32(S_IPT_BITS)
        # The pre-scale is a double product rounded once to float32 (same as
        # the 1.1.0 prototype): compute in double, then round.
        ipt_scaled = [f32_bits(s_ipt * x) for x in mats[18:27]]
        ipt_scaled_f = [bits_f32(b) for b in ipt_scaled]
    except GenerationError as e:
        print(f"gen_cm_offline_data: {e}", file=sys.stderr)
        return 1

    out: list[str] = []
    out.append("// Generated by scripts/gen_cm_offline_data.py.  Do not edit.")
    out.append("//")
    out.append("// Offline CM 2.9 data for DVTrim 1.2.0: 65^3 gamut LUT, PQ tables,")
    out.append("// kernel A matrices and the fixed output-stage constants.")
    out.append("//")
    out.append(f"//   offline_lut4.u16  {LUT4_BYTES} bytes  sha256 {LUT4_SHA256}")
    out.append(f"//   offline_pq.bin    {PQ_BYTES} bytes  sha256 {PQ_SHA256}")
    out.append(f"//   offline_mats.bin  {MATS_BYTES} bytes  sha256 {MATS_SHA256}")
    out.append("//")
    out.append("// The 65^3 LUT and PQ tables are distributed under the project owner's")
    out.append("// LUT distribution rights (see NOTICE.md); the MIT License does not apply.")
    out.append("")
    out.append('#include "cm_offline_data.hpp"')
    out.append("")
    out.append("namespace dvtrim::offline::data {")
    out.append("")
    out.append(f"const std::uint16_t kLut4[kLut4Count] = {{")
    for i in range(0, len(lut4), VALUES_PER_LINE):
        out.append("    " + ", ".join(str(v) for v in lut4[i:i + VALUES_PER_LINE]) + ",")
    out.append("};")
    out.append("")
    off = 0
    for name, count in (("kPqLut0", PQ_COUNTS[0]), ("kPqLut1", PQ_COUNTS[1]),
                        ("kPqLut2", PQ_COUNTS[2])):
        vals = [hex_float(v) for v in pq_vals[off:off + count]]
        emit_array(name, vals, "float", out)
        off += count
    emit_array("kRgb2Xyz", [hex_float(v) for v in mats[0:9]], "float", out)
    emit_array("kXyz2Lms", [hex_float(v) for v in mats[9:18]], "float", out)
    emit_array("kIptScaled", [hex_float(v) for v in ipt_scaled_f], "float", out)
    emit_array("kRgbToYuv", [hex_float(v) for v in rgb_to_yuv], "float", out)
    for name, bits in OUT_SCALARS:
        out.append(f"const float {name} = {hex_float(bits_f32(bits))};")
    out.append(f"const float kRgbToYuvScale = {hex_float(bits_f32(RGB_TO_YUV_SCALE_BITS))};")
    out.append("")
    out.append("}  // namespace dvtrim::offline::data")
    out.append("")

    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(out), encoding="utf-8")
    print(f"gen_cm_offline_data: wrote {target} ({len(lut4)} LUT entries, "
          f"{sum(PQ_COUNTS)} PQ floats, 27 matrix floats)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
