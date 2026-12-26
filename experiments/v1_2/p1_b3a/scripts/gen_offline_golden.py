#!/usr/bin/env python3
"""Generate the DVTrim 1.2.0 offline native-test golden data.

Writes into DVTrim/tests/native/data/:
  params_golden.h           17 XML-derived metadata sets encoded as 12-bit
                            RPU codes, with the expected 26 CM29Params float32
                            bit patterns computed by the validated Python
                            reference from the code-decoded trim values.
  core_cases.h              metadata for the RGB16 -> RGB16 core cases.
  core_<NN>_in.bin / _out.bin
                            interleaved RGB16 input and the Python reference
                            output (code-derived CM29Params).

The metadata is encoded exactly as dovi_tool/libdovi would encode the XML
values into 12-bit RPU fields (P0-2): L1 = round(x*4095), source = round(PQ
OETF(nits)*4095), trims via the inverse of the CM29Params trim formulas.  The
expected params are then built from the decoded trim values with the reference
`cm29_params.CM29Params.from_l1_l2` (the same path a reconstructed reference
XML takes).  This is the RPU path that cm_offline sees; it is intentionally
NOT the original-XML direct path (P0-2: raw XML vs RPU-reconstructed XML can
differ by up to 107 LSB).

Run from anywhere; paths are absolute to this workspace.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
import numpy as np

ROOT = Path("/mnt/data/DV")
P1 = ROOT / "work/v1_2/p1_core"
PYREF = ROOT / "cm_offline_reverse/python"
OUT = ROOT / "DVTrim/tests/native/data"

sys.path.insert(0, str(PYREF))
sys.path.insert(0, str(P1 / "tests"))
from cm29_params import CM29Params, pq_oetf_nits  # noqa: E402
from cm29_lut import load_lut  # noqa: E402
from cm_offline_ref import render_rgb16  # noqa: E402
from common import build_params, read_tiff, unique_rows  # noqa: E402

PARAM_FIELDS = [
    "target_min", "target_mid", "target_max", "target_min_pq", "target_max_pq",
    "source_min", "source_mid", "source_max", "source_min2", "source_mid2",
    "source_max2", "slope_min", "slope_mid", "slope_max", "sor", "c1", "c2", "c3",
    "slope", "offset", "power", "chroma_weight", "edge_weight", "field_5c",
    "ms_weight", "field_64",
]

XML_CASES = [
    "cmtest/neutral_cm29_v205.xml", "cmtest/field_6.xml", "cmtest/field_7.xml",
    "cmtest/field_3.xml", "cmtest/t_lift_gamma.xml", "reverse_tone/t3.xml",
    "reverse_tone/t4.xml", "reverse_tone/t5.xml",
    "reverse_meta/meta/xml/cm29_l1_alt.xml", "reverse_meta/meta/xml/cm29_l1_alt2.xml",
    "reverse_meta/meta/xml/cm29_l1alt_lift02.xml", "reverse_meta/meta/xml/cm29_md4000.xml",
    "reverse_meta/meta/xml/cm29_l2_t1_liftgain.xml",
    "reverse_meta/meta/xml/cm29_l2_t1_liftgain_neg.xml",
    "reverse_meta/meta/xml/cm29_l2_t1_chroma.xml", "reverse_meta/meta/xml/cm29_l2_t1_sat.xml",
    "reverse_meta/meta/xml/cm29_l2_t1_gamma.xml",
]


def round_half_away(x: float) -> int:
    return int(math.floor(x + 0.5)) if x >= 0 else int(math.ceil(x - 0.5))


def clamp12(v: int) -> int:
    return max(0, min(4095, v))


def encode_metadata(meta: dict) -> dict:
    l1 = meta["l1"]
    trim = meta["trim"]
    lift, gain, gamma, chroma, sat, ms = trim[3:9]
    l1_codes = [clamp12(round_half_away(float(x) * 4095.0)) for x in l1]
    src_codes = [clamp12(round_half_away(pq_oetf_nits(meta["source_min_nits"]) * 4095.0)),
                 clamp12(round_half_away(pq_oetf_nits(meta["source_max_nits"]) * 4095.0))]
    trim_slope = clamp12(round_half_away(((gain + 2.0) * (1.0 - lift / 2.0) - 2.0) * 2048.0 + 2048.0))
    trim_offset = clamp12(round_half_away(((gain + 2.0) * (lift / 2.0)) * 2048.0 + 2048.0))
    trim_power = clamp12(round_half_away((2.0 / (1.0 + gamma / 2.0) - 2.0) * 2048.0 + 2048.0))
    trim_chroma = clamp12(round_half_away(chroma * 2048.0 + 2048.0))
    trim_sat = clamp12(round_half_away(sat * 2048.0 + 2048.0))
    trim_ms = clamp12(round_half_away(ms * 2048.0 + 2048.0))
    return {
        "l1_codes": l1_codes,
        "source_codes": src_codes,
        "trim_codes": [trim_slope, trim_offset, trim_power, trim_chroma, trim_sat, trim_ms],
        "target_min_nits": meta["target_min_nits"],
        "target_max_nits": meta["target_max_nits"],
    }


def decoded_trim(trim_codes) -> list[float]:
    """Inverse of the CM29Params trim formulas (P0-2), full precision."""
    ts, to, tp, tc, tsa, tm = [float(x) for x in trim_codes]
    S = ts / 2048.0 - 1.0
    O = to / 2048.0 - 1.0
    P = tp / 2048.0 - 1.0
    gain = S + O
    lift = 2.0 * O / (S + 2.0 + O)
    gamma = 2.0 * (2.0 / (P + 2.0) - 1.0)
    chroma = (tc - 2048.0) / 2048.0
    sat = (tsa - 2048.0) / 2048.0
    ms = (tm - 2048.0) / 2048.0
    return [0.0, 0.0, 0.0, lift, gain, gamma, chroma, sat, ms]


def direct_params(codes: dict) -> CM29Params:
    """Independent implementation of the production code->params formulas."""
    l1 = [float(np.float32(c / 4095.0)) for c in codes["l1_codes"]]
    raw_min, raw_mid, raw_max = l1
    rng = raw_max - raw_min
    smin, smax = raw_min, raw_max
    smid = min(max(raw_mid, raw_min + 0.25 * rng), raw_min + 0.75 * rng)
    spq0 = float(np.float32(codes["source_codes"][0] / 4095.0))
    spq1 = float(np.float32(codes["source_codes"][1] / 4095.0))
    tpq0 = pq_oetf_nits(codes["target_min_nits"])
    tpq1 = pq_oetf_nits(codes["target_max_nits"])
    r = math.sqrt((tpq0 + tpq1) / (spq0 + spq1))
    slope_base = math.sqrt(1.0 / r) if r < 1.0 else 1.0
    sor = slope_base * 3.0
    delta = 2.0 * ((smid - spq0) / (spq1 - spq0)) * (1.0 - r) * smid if r < 1.0 else 0.0
    tmin = max(tpq0, smin - delta)
    tmax = max(tpq0, min(tpq1, smax - delta))
    tmid = min(max(smid - delta, tmin), tmax)
    S = [smin, smid, smax]
    T = [tmin, tmid, tmax]
    X = [s ** sor for s in S]
    Y = [t ** 3 for t in T]
    A = np.array([[1.0, X[i], -X[i] * Y[i]] for i in range(3)], dtype=np.float64)
    c = np.linalg.solve(A, np.array(Y, dtype=np.float64))
    ts, to, tp, tc, tsa, tm = [float(x) for x in codes["trim_codes"]]
    f = lambda x: float(np.float32(x))
    return CM29Params(
        target_min=f(tmin), target_mid=f(tmid), target_max=f(tmax),
        target_min_pq=f(tpq0), target_max_pq=f(tpq1),
        source_min=f(smin), source_mid=f(smid), source_max=f(smax),
        source_min2=f(raw_min), source_mid2=f(raw_mid), source_max2=f(raw_max),
        slope_min=0.0, slope_mid=0.0, slope_max=0.0,
        sor=f(sor), c1=f(c[0]), c2=f(c[1]), c3=f(c[2]),
        slope=f((ts / 2048.0 + 1.0) / 2.0), offset=f((to / 2048.0 - 1.0) / 2.0),
        power=f((tp / 2048.0 + 1.0) / 2.0),
        chroma_weight=f((tc - 2048.0) / 4096.0),
        edge_weight=f(1.0 + (tsa - 2048.0) / 4096.0),
        ms_weight=f((tm - 2048.0) / 2048.0),
    )


def bits_of(x: float) -> str:
    return format(int(np.float32(x).view(np.uint32)), "08x")


def ref_params(codes: dict) -> CM29Params:
    return CM29Params.from_l1_l2(
        codes["l1_codes"], l1_is_codes=True,
        source_min_pq=codes["source_codes"][0], source_max_pq=codes["source_codes"][1],
        target_min_nits=codes["target_min_nits"], target_max_nits=codes["target_max_nits"],
        trim=decoded_trim(codes["trim_codes"]))


def cxx_case_name(rel: str) -> str:
    return rel.replace("/", "_").replace(".xml", "").replace("-", "_")


def emit_params_header(cases: list[dict]) -> None:
    lines = []
    lines.append("// Generated by work/v1_2/p1_b3a/scripts/gen_offline_golden.py.")
    lines.append("// Do not edit by hand.")
    lines.append("//")
    lines.append("// 17 P1-B1 XML metadata sets encoded as 12-bit RPU codes (L1, source PQ,")
    lines.append("// trim), with the expected CM29Params float32 bit patterns from the")
    lines.append("// validated Python reference (code-decoded trim values).")
    lines.append("#pragma once")
    lines.append("")
    lines.append("#include <cstdint>")
    lines.append("")
    lines.append("namespace dvtrim::offline::testdata {")
    lines.append("")
    lines.append("struct ParamsGoldenCase {")
    lines.append("    const char *name;")
    lines.append("    std::uint16_t l1_min_pq, l1_avg_pq, l1_max_pq;")
    lines.append("    std::uint16_t source_min_pq, source_max_pq;")
    lines.append("    std::uint16_t trim_slope, trim_offset, trim_power;")
    lines.append("    std::uint16_t trim_chroma_weight, trim_saturation_gain;")
    lines.append("    std::int32_t ms_weight;")
    lines.append("    std::uint32_t expected[26];")
    lines.append("};")
    lines.append("")
    lines.append("inline constexpr ParamsGoldenCase kParamsGolden[] = {")
    for c in cases:
        codes = c["codes"]
        bits = [c["bits"][f] for f in PARAM_FIELDS]
        lines.append("    {")
        lines.append(f'        "{c["name"]}",')
        lines.append(f'        {codes["l1_codes"][0]}, {codes["l1_codes"][1]}, {codes["l1_codes"][2]},')
        lines.append(f'        {codes["source_codes"][0]}, {codes["source_codes"][1]},')
        lines.append(f'        {codes["trim_codes"][0]}, {codes["trim_codes"][1]}, {codes["trim_codes"][2]},')
        lines.append(f'        {codes["trim_codes"][3]}, {codes["trim_codes"][4]},')
        lines.append(f'        {codes["trim_codes"][5]},')
        lines.append("        {")
        for i in range(0, 26, 6):
            lines.append("            " + ", ".join("0x" + b + "u" for b in bits[i:i + 6]) + ",")
        lines.append("        },")
        lines.append("    },")
    lines.append("};")
    lines.append("")
    lines.append("inline constexpr int kParamsGoldenCount = "
                 f"{len(cases)};")
    lines.append("")
    lines.append("}  // namespace dvtrim::offline::testdata")
    lines.append("")
    (OUT / "params_golden.h").write_text("\n".join(lines), encoding="utf-8")


def emit_core_header(cases: list[dict]) -> None:
    lines = []
    lines.append("// Generated by work/v1_2/p1_b3a/scripts/gen_offline_golden.py.")
    lines.append("// Do not edit by hand.")
    lines.append("#pragma once")
    lines.append("")
    lines.append("#include <cstdint>")
    lines.append("")
    lines.append("namespace dvtrim::offline::testdata {")
    lines.append("")
    lines.append("struct CoreGoldenCase {")
    lines.append("    const char *name;")
    lines.append("    const char *in_file;")
    lines.append("    const char *out_file;")
    lines.append("    std::uint32_t width;")
    lines.append("    std::uint32_t height;")
    lines.append("    std::uint16_t l1_min_pq, l1_avg_pq, l1_max_pq;")
    lines.append("    std::uint16_t source_min_pq, source_max_pq;")
    lines.append("    std::uint16_t trim_slope, trim_offset, trim_power;")
    lines.append("    std::uint16_t trim_chroma_weight, trim_saturation_gain;")
    lines.append("    std::int32_t ms_weight;")
    lines.append("};")
    lines.append("")
    lines.append("inline constexpr CoreGoldenCase kCoreGolden[] = {")
    for c in cases:
        codes = c["codes"]
        lines.append("    {")
        lines.append(f'        "{c["name"]}", "{c["in_file"]}", "{c["out_file"]}",')
        lines.append(f'        {c["width"]}, {c["height"]},')
        lines.append(f'        {codes["l1_codes"][0]}, {codes["l1_codes"][1]}, {codes["l1_codes"][2]},')
        lines.append(f'        {codes["source_codes"][0]}, {codes["source_codes"][1]},')
        lines.append(f'        {codes["trim_codes"][0]}, {codes["trim_codes"][1]}, {codes["trim_codes"][2]},')
        lines.append(f'        {codes["trim_codes"][3]}, {codes["trim_codes"][4]},')
        lines.append(f'        {codes["trim_codes"][5]},')
        lines.append("    },")
    lines.append("};")
    lines.append("")
    lines.append("inline constexpr int kCoreGoldenCount = "
                 f"{len(cases)};")
    lines.append("")
    lines.append("}  // namespace dvtrim::offline::testdata")
    lines.append("")
    (OUT / "core_cases.h").write_text("\n".join(lines), encoding="utf-8")


# (case name, xml, input tif, unique-rows only)
CORE_CASES = [
    ("ramp_neutral", "cmtest/neutral_cm29_v205.xml", "cmtest/vramp.tif", True),
    ("pat_field6", "cmtest/field_6.xml", "reverse_lut/patcolors.tif", False),
    ("sat_field6", "cmtest/field_6.xml", "reverse_lut/satcolors.tif", False),
    ("newcases_lift_gamma", "cmtest/t_lift_gamma.xml",
     "v1_2/p0_3b_input/inputs/newcases.tif", False),
    ("review_lift", "cmtest/t_lift_gamma.xml",
     "v1_2/p0_3b_review/inputs/review_cases.tif", False),
]

# Neutral file base for each core case (the case names stay in the header).
CORE_FILE_BASE = {
    "ramp_neutral": "core_03",
    "pat_field6": "core_02",
    "sat_field6": "core_05",
    "newcases_lift_gamma": "core_01",
    "review_lift": "core_04",
}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    lut, hdr = load_lut()
    dom = hdr["domain"]

    # ---- params golden ----------------------------------------------------
    params_cases = []
    inverse_direct_diffs = 0
    for rel in XML_CASES:
        _p, meta = build_params(rel)
        codes = encode_metadata(meta)
        p_ref = ref_params(codes)
        p_dir = direct_params(codes)
        bits = {f: bits_of(getattr(p_ref, f)) for f in PARAM_FIELDS}
        for f in PARAM_FIELDS:
            if bits[f] != bits_of(getattr(p_dir, f)):
                inverse_direct_diffs += 1
                print(f"WARN {rel}: {f} inverse={bits[f]} direct={bits_of(getattr(p_dir, f))}")
        params_cases.append({"name": cxx_case_name(rel), "codes": codes, "bits": bits})
    emit_params_header(params_cases)
    print(f"params golden: {len(params_cases)} cases, inverse-vs-direct field diffs: "
          f"{inverse_direct_diffs}")

    # ---- core golden ------------------------------------------------------
    core_cases = []
    for name, rel, inp, row_only in CORE_CASES:
        _p, meta = build_params(rel)
        codes = encode_metadata(meta)
        p = ref_params(codes)
        img = read_tiff(ROOT / "work" / inp)
        if row_only:
            img = img[:, :1, :]
        else:
            # Reduce row-constant images (patches, ramps) to unique rows; for
            # non-row-constant images unique_rows returns every pixel.
            uniq, _kind = unique_rows(img)
            img = uniq.reshape(-1, 1, 3)
        out = render_rgb16(img, p, lut, dom)
        base = CORE_FILE_BASE[name]
        in_file = f"{base}_in.bin"
        out_file = f"{base}_out.bin"
        (OUT / in_file).write_bytes(np.ascontiguousarray(img, dtype="<u2").tobytes())
        (OUT / out_file).write_bytes(np.ascontiguousarray(out, dtype="<u2").tobytes())
        core_cases.append({
            "name": name, "codes": codes, "width": img.shape[1], "height": img.shape[0],
            "in_file": in_file, "out_file": out_file,
        })
        print(f"core golden: {name} {img.shape[1]}x{img.shape[0]} "
              f"({img.size // 3} pixels)")
    emit_core_header(core_cases)
    return 0


if __name__ == "__main__":
    sys.exit(main())
