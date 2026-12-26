#!/usr/bin/env python3
"""Generate the YUV420P12 -> YUV420P16 oracle golden for test_offline_frame.

The oracle implements the DVTrim 1.2.0 offline frame pipeline in Python:
  * the 1.1.0 integer chroma upsampler (vertical 2-tap, horizontal 8-tap),
  * YUV -> RGB (RPU ycc_to_rgb / 8192, offsets / 4096) -> normalize ->
    clamp [0, 1.5] -> RGB16,
  * the validated Python core (cm_offline_ref.render_rgb16) with code-derived
    CM29Params for the full rows and the neutral-trim params for L5 margins,
  * RGB16 -> 10-bit YUV 4:4:4 (single float32 multiply by 1023/65535, the
    1.1.0 RGB->YUV matrix, +64/+512/+512, clamp, +0.5/trunc),
  * the 1.1.0 chroma downsampler (H 9-tap >>12, V 12-tap (+256)>>9),
  * << 6.

The core is the validated P1-B1 Python reference (0 LSB against cm_offline on
its test sets).  Hardware FMA in the input/output stages is modelled with
math.fma on float32 operands, matching C++ std::fma.
"""
from __future__ import annotations

import math
import struct
import sys
from pathlib import Path
import numpy as np

ROOT = Path("/mnt/data/DV")
OUT = ROOT / "DVTrim/tests/native/data"
sys.path.insert(0, str(ROOT / "cm_offline_reverse/python"))
sys.path.insert(0, str(ROOT / "work/v1_2/p1_b3a/scripts"))

from cm29_lut import load_lut  # noqa: E402
from cm_offline_ref import render_rgb16  # noqa: E402
from gen_offline_golden import ref_params  # noqa: E402

F32 = lambda x: float(np.float32(x))


def fma(a, b, c):
    return F32(math.fma(F32(a), F32(b), F32(c)))


# 1.1.0 integer chroma filters.
UP_H = [22, 94, -524, 2456, 2456, -524, 94, 22]
DOWN_H = [11, 47, -262, 1228, 2048, 1228, -262, 47, 11]
DOWN_V = [2, 6, -16, -30, 69, 225, 225, 69, -30, -16, 6, 2]

# RPU matrices/offsets (from the P1 design review probe RPUs).
YCC_TO_RGB = [9574, 0, 13802, 9574, -1540, -5348, 9574, 17610, 0]
YCC_OFFSET = [16777216, 134217728, 134217728]

NORM_SCALE = struct.unpack("<f", struct.pack("<I", 0x37800080))[0]
RGB_TO_YUV = struct.unpack("<9f", bytes.fromhex(
    "30743a3e69c61c3f8b357d3dc78ccdbddcd4acbe0e38e03e0e38e03e1aa9cbbe9d7724bd"))
RGB_TO_YUV_SCALE = struct.unpack("<f", struct.pack("<I", 0x3C7FC100))[0]

L1_CODES = [0, 1229, 3079]
SOURCE_CODES = [7, 3079]
NEUTRAL_TRIM = [2048, 2048, 2048, 2048, 2048, 2048]
# lift=0.4 + gamma=0.4 -> slope=1229, offset=2048, power=1365.
LIFT_GAMMA_TRIM = [1229, 2048, 1365, 2048, 2048, 2048]


def clamp_idx(i, n):
    return 0 if i < 0 else (n - 1 if i > n - 1 else i)


def upsample_chroma(u, v, w, h):
    """Return 4:4:4 left-justified 16-bit planes (u16, v16)."""
    cw, ch = w // 2, h // 2
    u16 = [[0] * w for _ in range(h)]
    v16 = [[0] * w for _ in range(h)]

    def vertical(plane, lr):
        k = lr // 2
        if (lr & 1) == 0:
            if k == 0:
                return list(plane[0])
            return [(3 * plane[k][c] + plane[k - 1][c] + 2) >> 2 for c in range(cw)]
        nxt = plane[k + 1] if k + 1 < ch else plane[ch - 1]
        return [(3 * plane[k][c] + nxt[c] + 2) >> 2 for c in range(cw)]

    def horizontal(vrow):
        out = [0] * w
        for k in range(cw):
            out[2 * k] = vrow[k] << 4
            acc = 0
            for t in range(8):
                acc += UP_H[t] * vrow[clamp_idx(k + (t - 3), cw)]
            odd = (acc + 2048) >> 12
            odd = 0 if odd < 0 else (4095 if odd > 4095 else odd)
            out[2 * k + 1] = odd << 4
        return out

    for lr in range(h):
        u16[lr] = horizontal(vertical(u, lr))
        v16[lr] = horizontal(vertical(v, lr))
    return u16, v16


def yuv_to_rgb16(y, u, v, w, h):
    """YUV420P12 planes -> interleaved RGB16 image (h, w, 3) uint16."""
    y16 = [[y[r][c] << 4 for c in range(w)] for r in range(h)]
    u16, v16 = upsample_chroma(u, v, w, h)
    y_off = F32(YCC_OFFSET[0]) / 4096.0
    u_off = F32(YCC_OFFSET[1]) / 4096.0
    v_off = F32(YCC_OFFSET[2]) / 4096.0
    y_off, u_off, v_off = F32(y_off), F32(u_off), F32(v_off)
    M = [[F32(YCC_TO_RGB[3 * r + c]) / 8192.0 for c in range(3)] for r in range(3)]
    M = [[F32(x) for x in row] for row in M]
    out = np.zeros((h, w, 3), dtype=np.uint16)
    for r in range(h):
        for c in range(w):
            yv = F32(F32(y16[r][c]) - y_off)
            uv = F32(F32(u16[r][c]) - u_off)
            vv = F32(F32(v16[r][c]) - v_off)
            R = F32(yv * M[0][0])
            G = F32(yv * M[1][0])
            B = F32(yv * M[2][0])
            R = fma(uv, M[0][1], R)
            G = fma(uv, M[1][1], G)
            B = fma(uv, M[2][1], B)
            R = fma(vv, M[0][2], R)
            G = fma(vv, M[1][2], G)
            B = fma(vv, M[2][2], B)
            R = F32(F32(R - 0.0) * F32(NORM_SCALE))
            G = F32(F32(G - 0.0) * F32(NORM_SCALE))
            B = F32(F32(B - 0.0) * F32(NORM_SCALE))
            R = max(min(R, 1.5), 0.0)
            G = max(min(G, 1.5), 0.0)
            B = max(min(B, 1.5), 0.0)
            for ch, val in enumerate((R, G, B)):
                q = math.trunc(F32(F32(val * 65535.0) + 0.5))
                out[r, c, ch] = max(0, min(65535, q))
    return out


def rgb16_to_yuv(rgb, w, h):
    """Interleaved RGB16 -> 10-bit 4:4:4 Y/U/V rows."""
    yo = [[0] * w for _ in range(h)]
    uo = [[0] * w for _ in range(h)]
    vo = [[0] * w for _ in range(h)]
    for r in range(h):
        for c in range(w):
            Rv = F32(F32(rgb[r, c, 0]) * RGB_TO_YUV_SCALE)
            Gv = F32(F32(rgb[r, c, 1]) * RGB_TO_YUV_SCALE)
            Bv = F32(F32(rgb[r, c, 2]) * RGB_TO_YUV_SCALE)
            Yf = F32(Rv * RGB_TO_YUV[0])
            Uf = F32(Rv * RGB_TO_YUV[3])
            Vf = F32(Rv * RGB_TO_YUV[6])
            Yf = fma(Gv, RGB_TO_YUV[1], Yf)
            Uf = fma(Gv, RGB_TO_YUV[4], Uf)
            Vf = fma(Gv, RGB_TO_YUV[7], Vf)
            Yf = fma(Bv, RGB_TO_YUV[2], Yf)
            Uf = fma(Bv, RGB_TO_YUV[5], Uf)
            Vf = fma(Bv, RGB_TO_YUV[8], Vf)
            Yf = F32(Yf + 64.0)
            Uf = F32(Uf + 512.0)
            Vf = F32(Vf + 512.0)
            Yf = max(min(Yf, 1023.0), 0.0)
            Uf = max(min(Uf, 1023.0), 0.0)
            Vf = max(min(Vf, 1023.0), 0.0)
            yo[r][c] = math.trunc(F32(Yf + 0.5))
            uo[r][c] = math.trunc(F32(Uf + 0.5))
            vo[r][c] = math.trunc(F32(Vf + 0.5))
    return yo, uo, vo


def downsample(yo, uo, vo, w, h):
    cw, ch = w // 2, h // 2
    hd_u = [[0] * cw for _ in range(h)]
    hd_v = [[0] * cw for _ in range(h)]
    for r in range(h):
        for k in range(cw):
            center = 2 * k
            au = av = 0
            for t in range(9):
                off = 0 if t == 4 else (-7 + 2 * t if t < 4 else 2 * t - 9)
                idx = clamp_idx(center + off, w)
                au += DOWN_H[t] * uo[r][idx]
                av += DOWN_H[t] * vo[r][idx]
            hd_u[r][k] = max(0, min(1023, au >> 12))
            hd_v[r][k] = max(0, min(1023, av >> 12))
    out_u = [[0] * cw for _ in range(ch)]
    out_v = [[0] * cw for _ in range(ch)]
    for r in range(ch):
        base = 2 * r
        for k in range(cw):
            au = av = 0
            for t in range(12):
                rr = clamp_idx(base + (t - 5), h)
                au += DOWN_V[t] * hd_u[rr][k]
                av += DOWN_V[t] * hd_v[rr][k]
            out_u[r][k] = max(0, min(1023, (au + 256) >> 9)) << 6
            out_v[r][k] = max(0, min(1023, (av + 256) >> 9)) << 6
    return out_u, out_v


def right_eff(width, has_l5, right):
    if not has_l5:
        return 0
    eff = right
    if width >= 8:
        pad = (8 - (width & 7)) & 7
        widened = right + pad
        capped = min(widened, 8)
        if capped > eff:
            eff = capped
    return eff


def render_oracle(y, u, v, w, h, has_l5, l5, trim, lut, dom):
    rgb = yuv_to_rgb16(y, u, v, w, h)
    p_full = ref_params({"l1_codes": L1_CODES, "source_codes": SOURCE_CODES,
                         "trim_codes": trim, "target_min_nits": 0.005,
                         "target_max_nits": 100.0})
    p_bypass = ref_params({"l1_codes": L1_CODES, "source_codes": SOURCE_CODES,
                           "trim_codes": NEUTRAL_TRIM, "target_min_nits": 0.005,
                           "target_max_nits": 100.0})
    full = render_rgb16(rgb, p_full, lut, dom)
    bypass = render_rgb16(rgb, p_bypass, lut, dom)
    top, bottom, left, right = l5 if has_l5 else (0, 0, 0, 0)
    reff = right_eff(w, has_l5, right)
    out = np.zeros_like(rgb)
    for r in range(h):
        for c in range(w):
            if not has_l5:
                use_full = True
            elif r < top or r >= h - bottom:
                use_full = False
            elif left >= w - reff:
                use_full = False
            else:
                use_full = left <= c < w - reff
            out[r, c, :] = full[r, c, :] if use_full else bypass[r, c, :]
    yo, uo, vo = rgb16_to_yuv(out, w, h)
    out_u, out_v = downsample(yo, uo, vo, w, h)
    out_y = [[yo[r][c] << 6 for c in range(w)] for r in range(h)]
    return out_y, out_u, out_v


def write_planes(path, y, u, v):
    data = []
    for row in y:
        data += row
    for row in u:
        data += row
    for row in v:
        data += row
    Path(path).write_bytes(np.array(data, dtype="<u2").tobytes())


# (name, width, height, has_l5, (top, bottom, left, right), trim)
CASES = [
    ("small_neutral_16x8", 16, 8, False, (0, 0, 0, 0), NEUTRAL_TRIM),
    ("l5_16x8", 16, 8, True, (1, 1, 2, 3), LIFT_GAMMA_TRIM),
    ("r07_10x6", 10, 6, False, (0, 0, 0, 0), NEUTRAL_TRIM),
    ("l5_r07_12x8", 12, 8, True, (0, 0, 0, 1), LIFT_GAMMA_TRIM),
]

# Neutral file base for each frame case (the case names stay in the header).
FRAME_FILE_BASE = {
    "small_neutral_16x8": "frame_04",
    "l5_16x8": "frame_01",
    "r07_10x6": "frame_03",
    "l5_r07_12x8": "frame_02",
}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    lut, hdr = load_lut()
    dom = hdr["domain"]
    lines = []
    lines.append("// Generated by work/v1_2/p1_b3a/scripts/gen_offline_frame_golden.py.")
    lines.append("// Do not edit by hand.")
    lines.append("#pragma once")
    lines.append("")
    lines.append("#include <cstdint>")
    lines.append("")
    lines.append("namespace dvtrim::offline::testdata {")
    lines.append("")
    lines.append("struct FrameGoldenCase {")
    lines.append("    const char *name;")
    lines.append("    std::uint32_t width, height;")
    lines.append("    std::uint8_t has_l5;")
    lines.append("    std::uint16_t l5_top, l5_bottom, l5_left, l5_right;")
    lines.append("    std::uint16_t trim_slope, trim_offset, trim_power;")
    lines.append("    std::uint16_t trim_chroma_weight, trim_saturation_gain;")
    lines.append("    std::int32_t ms_weight;")
    lines.append("    const char *in_file;")
    lines.append("    const char *out_file;")
    lines.append("};")
    lines.append("")
    lines.append("inline constexpr FrameGoldenCase kFrameGolden[] = {")
    for name, w, h, has_l5, l5, trim in CASES:
        # deterministic YUV420P12 pattern
        y = [[(64 + r * 100 + c * 7) % 4096 for c in range(w)] for r in range(h)]
        u = [[(512 + (r * 37 + c * 53) % 500) % 4096 for c in range(w // 2)]
             for r in range(h // 2)]
        v = [[(512 + (r * 61 + c * 29) % 500) % 4096 for c in range(w // 2)]
             for r in range(h // 2)]
        out_y, out_u, out_v = render_oracle(y, u, v, w, h, has_l5, l5, trim, lut, dom)
        base = FRAME_FILE_BASE[name]
        in_file = f"{base}_in.bin"
        out_file = f"{base}_out.bin"
        write_planes(OUT / in_file, y, u, v)
        write_planes(OUT / out_file, out_y, out_u, out_v)
        lines.append("    {")
        lines.append(f'        "{name}", {w}, {h}, {1 if has_l5 else 0},')
        lines.append(f'        {l5[0]}, {l5[1]}, {l5[2]}, {l5[3]},')
        lines.append(f'        {trim[0]}, {trim[1]}, {trim[2]}, {trim[3]}, {trim[4]}, {trim[5]},')
        lines.append(f'        "{in_file}", "{out_file}",')
        lines.append("    },")
        print(f"frame golden: {name} {w}x{h} l5={has_l5} l5={l5} trim={trim}")
    lines.append("};")
    lines.append("")
    lines.append(f"inline constexpr int kFrameGoldenCount = {len(CASES)};")
    lines.append("")
    lines.append("}  // namespace dvtrim::offline::testdata")
    lines.append("")
    (OUT / "frame_golden.h").write_text("\n".join(lines), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
