#!/usr/bin/env python3
"""Independent P1-B3 review YUV path oracle (DVTrim's own convention).

The YUV path is not covered by the cm_offline RGB16 references, so this script
re-implements the documented DVTrim YUV stages independently and compares them
with the production C ABI:

  YUV420P12 --(1.1.0 integer upsample)--> 4:4:4
            --(RPU ycc_to_rgb, f32(1/65535), clamp, quantize)--> RGB16
            --(production RGB16 core: dvtrim_render_rgb16 CLI)--> RGB16
            --(f32(rgb16)*f32(1023/65535), 1.1.0 matrix, 10-bit)--> YUV 4:4:4
            --(1.1.0 9-tap H, 12-tap V, <<6)--> YUV420P16

For an RPU with L5, the expected RGB16 is composed from a full-trim core render
and a neutral-trim core render (second RPU with the same L1/source/matrices and
no L2/L8), using the L5 geometry and the R07 right-edge widening.  The
production dvt_render output is then compared with the oracle planes.

Test inputs:
  * full_lr.rpu: 66x64, L5 left/right = 1/1 (R07 widens right to 7), L2 T1 lift
    0.4; tests horizontal margins + R07 + non-multiple-of-8 width.
  * full_tb.rpu: 64x64, L5 top/bottom = 8/8; tests vertical margins.
  * neutral.rpu: 66x64, no L2/L8, L5 zero; tests the neutral full-frame path.
"""
from __future__ import annotations

import ctypes as ct
import math
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path("/mnt/data/DV")
REVIEW = ROOT / "work/v1_2/p1_b3_review"
LIB = REVIEW / "build_full/runtime/libdvtrim.so"
CLI = REVIEW / "build_full/dvtrim_render_rgb16"
L5DIR = REVIEW / "out/l5"
GEN = REVIEW / "build_full/generated/cm_offline_data.cpp"

PASS = 0
FAIL = 0
FAILURES = []


def check(cond, what, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
    else:
        FAIL += 1
        FAILURES.append(f"{what} :: {detail}")
        print(f"FAIL {what} {detail}")


def f32(x):
    return float(np.float32(x))


def fma(a, b, c):
    return f32(math.fma(f32(a), f32(b), f32(c)))


def clamp(x, lo, hi):
    return lo if x < lo else (hi if x > hi else x)


def parse_constants():
    txt = GEN.read_text()
    def arr(name):
        m = re.search(rf"const float {name}\[9\] = \{{(.*?)\}};", txt, re.S)
        assert m, name
        vals = re.findall(r"(-?0x[0-9a-fA-F.]+p[+-]?\d+)f?", m.group(1))
        assert len(vals) == 9, (name, vals)
        return [f32(float.fromhex(v)) for v in vals]
    def scalar(name):
        m = re.search(rf"const float {name} = (-?0x[0-9a-fA-F.]+p[+-]?\d+)f?;", txt)
        assert m, name
        return f32(float.fromhex(m.group(1)))
    return {
        "M": arr("kRgbToYuv"),
        "y_off": scalar("kOutYOffset"),
        "u_off": scalar("kOutUOffset"),
        "v_off": scalar("kOutVOffset"),
        "out_max": scalar("kOutMax"),
        "scale": scalar("kRgbToYuvScale"),
    }


CONST = parse_constants()


class DvtFrame(ct.Structure):
    _fields_ = [("y", ct.POINTER(ct.c_uint16)), ("u", ct.POINTER(ct.c_uint16)),
                ("v", ct.POINTER(ct.c_uint16)), ("y_stride", ct.c_size_t),
                ("u_stride", ct.c_size_t), ("v_stride", ct.c_size_t)]


class CreateOpts(ct.Structure):
    _fields_ = [("struct_size", ct.c_uint32), ("engine", ct.c_uint32),
                ("warning_mode", ct.c_uint32), ("reserved", ct.c_uint32 * 5)]


class RenderOpts(ct.Structure):
    _fields_ = [("kernel", ct.c_uint32), ("reserved", ct.c_uint32 * 3)]


WARN2 = ct.CFUNCTYPE(None, ct.c_void_p, ct.c_void_p)
lib = ct.CDLL(str(LIB))
lib.dvt_create_ex.argtypes = [ct.c_char_p, ct.c_uint64, ct.POINTER(CreateOpts), WARN2,
                              ct.c_void_p, ct.POINTER(ct.c_void_p), ct.c_char_p,
                              ct.c_size_t]
lib.dvt_create_ex.restype = ct.c_int
lib.dvt_render.argtypes = [ct.c_void_p, ct.c_uint64, ct.c_uint32, ct.c_uint32,
                           ct.POINTER(DvtFrame), ct.POINTER(DvtFrame),
                           ct.POINTER(RenderOpts), ct.c_char_p, ct.c_size_t]
lib.dvt_render.restype = ct.c_int
lib.dvt_destroy.argtypes = [ct.c_void_p]


# ---- documented 1.1.0 integer chroma stages (independent implementation) ----
UP_H = [22, 94, -524, 2456, 2456, -524, 94, 22]
DOWN_H = [11, 47, -262, 1228, 2048, 1228, -262, 47, 11]
DOWN_V = [2, 6, -16, -30, 69, 225, 225, 69, -30, -16, 6, 2]


def clamp_idx(i, n):
    return 0 if i < 0 else (n - 1 if i > n - 1 else i)


def upsample(y, u, v):
    """YUV420P12 planes -> 4:4:4 16-bit left-justified planes (documented)."""
    h, w = y.shape
    cw, ch = w // 2, h // 2
    y16 = (y.astype(np.int32) << 4).astype(np.uint16)
    out_u = np.zeros((h, w), dtype=np.uint16)
    out_v = np.zeros((h, w), dtype=np.uint16)
    for lr in range(h):
        k = lr // 2
        for plane, dst in ((u, out_u), (v, out_v)):
            if lr % 2 == 0:
                if k == 0:
                    vrow = plane[0].astype(np.int32)
                else:
                    vrow = (3 * plane[k].astype(np.int32) + plane[k - 1].astype(np.int32) + 2) >> 2
            else:
                nxt = k + 1 if k + 1 < ch else ch - 1
                vrow = (3 * plane[k].astype(np.int32) + plane[nxt].astype(np.int32) + 2) >> 2
            row = np.zeros(w, dtype=np.int32)
            for kk in range(cw):
                row[2 * kk] = vrow[kk] << 4
                acc = 0
                for t in range(8):
                    acc += UP_H[t] * int(vrow[clamp_idx(kk + (t - 3), cw)])
                odd = (acc + 2048) >> 12
                odd = clamp(odd, 0, 4095)
                row[2 * kk + 1] = odd << 4
            dst[lr] = row.astype(np.uint16)
    return y16, out_u, out_v


def yuv_to_rgb16(y16, u16, v16, ycc):
    """Documented DVTrim input convention -> RGB16 (H, W, 3) uint16."""
    h, w = y16.shape
    M = [[f32(ycc["coef"][3 * r + c] / 8192.0) for c in range(3)] for r in range(3)]
    off = [f32(f32(ycc["off"][i]) / 4096.0) for i in range(3)]
    out = np.zeros((h, w, 3), dtype=np.uint16)
    for r in range(h):
        for c in range(w):
            yv = f32(f32(y16[r, c]) - off[0])
            uv = f32(f32(u16[r, c]) - off[1])
            vv = f32(f32(v16[r, c]) - off[2])
            vals = []
            for ch in range(3):
                R = f32(yv * M[ch][0])
                R = fma(uv, M[ch][1], R)
                R = fma(vv, M[ch][2], R)
                R = f32((R - 0.0) * f32(1.0 / 65535.0))
                R = clamp(R, 0.0, 1.5)
                t = f32(R * 65535.0)
                t = f32(t + 0.5)
                q = int(math.trunc(t))
                q = clamp(q, 0, 65535)
                vals.append(q)
            out[r, c] = vals
    return out


def rgb16_to_yuv(rgb16):
    """Documented DVTrim output convention -> YUV420P16 (10-bit << 6)."""
    h, w = rgb16.shape[0], rgb16.shape[1]
    cw, ch = w // 2, h // 2
    M = CONST["M"]
    y_off, u_off, v_off = CONST["y_off"], CONST["u_off"], CONST["v_off"]
    out_max = CONST["out_max"]
    sc = CONST["scale"]
    yo = np.zeros((h, w), dtype=np.int32)
    uo = np.zeros((h, w), dtype=np.int32)
    vo = np.zeros((h, w), dtype=np.int32)
    for r in range(h):
        for c in range(w):
            Rv = f32(f32(rgb16[r, c, 0]) * sc)
            Gv = f32(f32(rgb16[r, c, 1]) * sc)
            Bv = f32(f32(rgb16[r, c, 2]) * sc)
            Yf = f32(Rv * M[0])
            Uf = f32(Rv * M[3])
            Vf = f32(Rv * M[6])
            Yf = fma(Gv, M[1], Yf)
            Uf = fma(Gv, M[4], Uf)
            Vf = fma(Gv, M[7], Vf)
            Yf = fma(Bv, M[2], Yf)
            Uf = fma(Bv, M[5], Uf)
            Vf = fma(Bv, M[8], Vf)
            Yf = f32(Yf + y_off)
            Uf = f32(Uf + u_off)
            Vf = f32(Vf + v_off)
            Yf = clamp(Yf, 0.0, out_max)
            Uf = clamp(Uf, 0.0, out_max)
            Vf = clamp(Vf, 0.0, out_max)
            for val, dst in ((Yf, yo), (Uf, uo), (Vf, vo)):
                q = int(math.trunc(f32(val + 0.5)))
                dst[r, c] = clamp(q, 0, 1023)
    # horizontal 9-tap -> (h, cw)
    hd = {}
    for name, src in (("u", uo), ("v", vo)):
        dst = np.zeros((h, cw), dtype=np.int32)
        for k in range(cw):
            center = 2 * k
            acc = np.zeros(h, dtype=np.int32)
            for t in range(9):
                off = 0 if t == 4 else (-7 + 2 * t if t < 4 else 2 * t - 9)
                idx = clamp_idx(center + off, w)
                acc += DOWN_H[t] * src[:, idx]
            dst[:, k] = np.clip(acc >> 12, 0, 1023)
        hd[name] = dst
    # vertical 12-tap -> (ch, cw)
    out = {}
    for name in ("u", "v"):
        src = hd[name]
        dst = np.zeros((ch, cw), dtype=np.int32)
        for r in range(ch):
            acc = np.zeros(cw, dtype=np.int32)
            for t in range(12):
                rr = clamp_idx(2 * r + (t - 5), h)
                acc += DOWN_V[t] * src[rr, :]
            dst[r, :] = np.clip((acc + 256) >> 9, 0, 1023)
        out[name] = dst
    return yo.astype(np.uint16) << 6, out["u"].astype(np.uint16) << 6, out["v"].astype(np.uint16) << 6


def load_json(name):
    import json
    d = json.load(open(L5DIR / f"{name}.json"))
    fr = d[0] if isinstance(d, list) else d
    dm = fr["vdr_dm_data"]
    bs = []
    for m in ("cmv29_metadata", "cmv40_metadata"):
        if dm.get(m):
            bs.extend(dm[m]["ext_metadata_blocks"])
    l5 = next((b["Level5"] for b in bs if "Level5" in b), None)
    return {
        "coef": [dm[f"ycc_to_rgb_coef{i}"] for i in range(9)],
        "off": [dm[f"ycc_to_rgb_offset{i}"] for i in range(3)],
        "l5": l5,
    }


def make_input(h, w, seed):
    rng = np.random.default_rng(seed)
    y = rng.integers(0, 4096, size=(h, w), dtype=np.uint16)
    u = rng.integers(0, 4096, size=(h // 2, w // 2), dtype=np.uint16)
    v = rng.integers(0, 4096, size=(h // 2, w // 2), dtype=np.uint16)
    return y, u, v


def cli_render(rpu, w, h, rgb16, tag):
    raw_in = L5DIR / f"{tag}_in.raw"
    raw_out = L5DIR / f"{tag}_out.raw"
    rgb16.astype("<u2").tofile(raw_in)
    import subprocess
    p = subprocess.run([str(CLI), "--rpu", str(rpu), "--video-frames", "1", "--frame", "0",
                        "--width", str(w), "--height", str(h), "--in", str(raw_in),
                        "--out", str(raw_out), "--kernel", "default"],
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(p.stderr)
    return np.fromfile(raw_out, dtype="<u2").reshape(h, w, 3)


def render_abi(rpu, y, u, v, w, h, scalar=False):
    opts = CreateOpts()
    opts.struct_size = ct.sizeof(CreateOpts)
    opts.engine = 0
    opts.warning_mode = 0
    err = ct.create_string_buffer(1024)
    clip = ct.c_void_p()
    rc = lib.dvt_create_ex(str(rpu).encode(), 1, ct.byref(opts), WARN2(0), None,
                           ct.byref(clip), err, 1024)
    if rc != 0:
        raise RuntimeError(f"create failed: {err.value.decode()}")
    cw, ch = w // 2, h // 2
    ys, cs = w * 2 + 16, cw * 2 + 16
    SENT = 0xABCD
    in_y = np.full((h, ys // 2), SENT, dtype=np.uint16)
    in_u = np.full((ch, cs // 2), SENT, dtype=np.uint16)
    in_v = np.full((ch, cs // 2), SENT, dtype=np.uint16)
    in_y[:, :w] = y
    in_u[:, :cw] = u
    in_v[:, :cw] = v
    out_y = np.full((h, ys // 2), 0x5555, dtype=np.uint16)
    out_u = np.full((ch, cs // 2), 0x5555, dtype=np.uint16)
    out_v = np.full((ch, cs // 2), 0x5555, dtype=np.uint16)
    fin = DvtFrame(in_y.ctypes.data_as(ct.POINTER(ct.c_uint16)),
                   in_u.ctypes.data_as(ct.POINTER(ct.c_uint16)),
                   in_v.ctypes.data_as(ct.POINTER(ct.c_uint16)), ys, cs, cs)
    fout = DvtFrame(out_y.ctypes.data_as(ct.POINTER(ct.c_uint16)),
                    out_u.ctypes.data_as(ct.POINTER(ct.c_uint16)),
                    out_v.ctypes.data_as(ct.POINTER(ct.c_uint16)), ys, cs, cs)
    if scalar:
        ro = RenderOpts()
        ro.kernel = 0
        rc = lib.dvt_render(clip, 0, w, h, ct.byref(fin), ct.byref(fout),
                            ct.byref(ro), err, 1024)
    else:
        rc = lib.dvt_render(clip, 0, w, h, ct.byref(fin), ct.byref(fout), None,
                            err, 1024)
    lib.dvt_destroy(clip)
    if rc != 0:
        raise RuntimeError(f"render failed: {err.value.decode()}")
    # padding untouched?
    pad_ok = (np.all(in_y[:, w:] == SENT) and np.all(out_y[:, w:] == 0x5555) and
              np.all(out_u[:, cw:] == 0x5555) and np.all(out_v[:, cw:] == 0x5555))
    return (out_y[:, :w].copy(), out_u[:, :cw].copy(), out_v[:, :cw].copy(), pad_ok)


def compose_l5(full, neutral, l5, w, h):
    """Expected RGB16 with L5 geometry + R07 (documented)."""
    top = l5["active_area_top_offset"]
    bottom = l5["active_area_bottom_offset"]
    left = l5["active_area_left_offset"]
    right = l5["active_area_right_offset"]
    if w >= 8:
        pad = (8 - (w & 7)) & 7
        capped = min(right + pad, 8)
        if capped > right:
            right = capped
    exp = neutral.copy()
    rows = slice(top, h - bottom)
    cols = slice(left, w - right)
    exp[rows, cols] = full[rows, cols]
    return exp


def main():
    import json
    cases = [
        ("full_lr", "full_lr.rpu", "neutral.rpu", 66, 64),
        ("full_tb", "full_tb.rpu", "neutral.rpu", 64, 64),
        ("neutral", "neutral.rpu", "neutral.rpu", 66, 64),
    ]
    for name, full_rpu, neutral_rpu, w, h in cases:
        meta = load_json(name)
        for seed in (1, 2):
            y, u, v = make_input(h, w, seed)
            y16, u16, v16 = upsample(y, u, v)
            rgb = yuv_to_rgb16(y16, u16, v16, meta)
            full_rgb = cli_render(L5DIR / full_rpu, w, h, rgb, f"{name}_{seed}_full")
            neutral_rgb = cli_render(L5DIR / neutral_rpu, w, h, rgb, f"{name}_{seed}_neutral")
            if meta["l5"] and any(meta["l5"].values()):
                exp_rgb = compose_l5(full_rgb, neutral_rgb, meta["l5"], w, h)
            else:
                exp_rgb = neutral_rgb
            exp_y, exp_u, exp_v = rgb16_to_yuv(exp_rgb)
            for scalar in (False, True):
                got_y, got_u, got_v, pad_ok = render_abi(L5DIR / full_rpu, y, u, v, w, h,
                                                         scalar=scalar)
                tag = f"{name} seed={seed} kernel={'scalar' if scalar else 'avx2'}"
                check(pad_ok, f"{tag}: padding untouched")
                check(np.array_equal(got_y, exp_y) and np.array_equal(got_u, exp_u) and
                      np.array_equal(got_v, exp_v), f"{tag}: YUV matches oracle",
                      f"badY={int((got_y != exp_y).sum())} badU={int((got_u != exp_u).sum())} "
                      f"badV={int((got_v != exp_v).sum())} maxY={int(np.abs(got_y.astype(int)-exp_y.astype(int)).max())} "
                      f"maxU={int(np.abs(got_u.astype(int)-exp_u.astype(int)).max())} "
                      f"maxV={int(np.abs(got_v.astype(int)-exp_v.astype(int)).max())}")
                check(np.all((got_y & 0x3F) == 0) and np.all((got_u & 0x3F) == 0) and
                      np.all((got_v & 0x3F) == 0), f"{tag}: low 6 bits zero")
                # AVX2 vs scalar
                if not scalar:
                    avx = (got_y, got_u, got_v)
                else:
                    check(all(np.array_equal(a, b) for a, b in zip(avx, (got_y, got_u, got_v))),
                          f"{tag}: AVX2 == scalar")

    print(f"yuv_oracle: {PASS} passed, {FAIL} failed")
    for f in FAILURES:
        print("  failed:", f)
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
