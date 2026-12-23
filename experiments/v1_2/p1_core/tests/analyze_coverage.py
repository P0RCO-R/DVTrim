#!/usr/bin/env python3
"""Branch-coverage statistics for the kernel A/B/LUT test vectors."""
from __future__ import annotations
import json
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import P1, ROOT, build_params  # noqa: E402
sys.path.insert(0, str(ROOT / "cm_offline_reverse/python"))
from cm_offline_input_exact import rgb16_to_ipt  # noqa: E402
from cm_offline_tone_exact import (F32, _fma, fast_cbrt, fast_pow)  # noqa: E402

D = P1 / "data"


def kernel_a_stats():
    lines = open(D / "kernel_a_in.txt").read().split()
    n = len(lines) // 3
    stats = {"pixels": n, "channels": 3 * n, "fallback_frac": 0, "branch_low": 0,
             "branch_high": 0, "branch_mid": 0, "den_zero": 0, "idx_1024": 0,
             "z_clamped": 0, "u_j0_ge_1024": 0}
    for i in range(n):
        rgb = tuple(int(x) for x in lines[i * 3:i * 3 + 3])
        dbg = {}
        rgb16_to_ipt(rgb, dbg)
        for ch in ("L", "M", "S"):
            d = dbg[ch]
            if d["fallback_frac"]:
                stats["fallback_frac"] += 1
            idx = d["idx"]
            j = d["j"]
            if idx == j - 1:
                stats["branch_low"] += 1
            elif idx == j + 1:
                stats["branch_high"] += 1
            else:
                stats["branch_mid"] += 1
            if d["hi"] == d["lo"]:
                stats["den_zero"] += 1
            if idx == 1024:
                stats["idx_1024"] += 1
            if d["z"] in (0.0, 1024.0):
                stats["z_clamped"] += 1
            if d["j0"] >= 1024:
                stats["u_j0_ge_1024"] += 1
    return stats


def tone_stats(ipt, p):
    a = np.asarray(ipt, dtype=np.float32)
    I, P, T = a[..., 0], a[..., 1], a[..., 2]
    rad = np.sqrt(_fma(T, T, (P * P).astype(np.float32))).astype(np.float32)
    I_adj = _fma(F32(p.chroma_weight), rad, I)
    tone_in = np.clip(I_adj, F32(0.0), F32(1.0)).astype(np.float32)
    x = fast_pow(tone_in, F32(p.sor))
    num = _fma(F32(p.c2), x, F32(p.c1))
    den = _fma(x, F32(p.c3), F32(1.0))
    rat = (num / den).astype(np.float32)
    rat = np.maximum(rat, F32(0.0)).astype(np.float32)
    z = fast_cbrt(rat)
    y = _fma(z, F32(p.slope), F32(p.offset))
    y = np.maximum(y, F32(0.0)).astype(np.float32)
    If = fast_pow(y, F32(p.power))
    half = F32(0.5)
    num_s = _fma((half * I_adj).astype(np.float32), If, If)
    den_s = _fma((half * If).astype(np.float32), I_adj, I_adj)
    den_s = np.maximum(den_s, F32(0.00024420025874860585)).astype(np.float32)
    s = (num_s / den_s).astype(np.float32)
    s = np.minimum(np.maximum(s, F32(0.5)), F32(2.0)).astype(np.float32)
    s = (s * F32(p.edge_weight)).astype(np.float32)
    Pg = (s * P).astype(np.float32)
    Tg = (s * T).astype(np.float32)
    m = np.maximum(np.abs(Pg), np.abs(Tg)).astype(np.float32)
    return {
        "I_adj_gt_1": int(np.sum(I_adj > 1.0)),
        "I_adj_lt_0": int(np.sum(I_adj < 0.0)),
        "rat_zero": int(np.sum(rat == 0.0)),
        "If_gt_i_max": int(np.sum(If > F32(0.5080721457564012))),
        "If_lt_i_min": int(np.sum(If < F32(0.015076143681142613))),
        "pt_scale_32": int(np.sum(m > F32(0.5080721378326416))),
        "chroma_gain_clamped_low": int(np.sum((num_s / den_s) < 0.5)),
        "chroma_gain_clamped_high": int(np.sum((num_s / den_s) > 2.0)),
        "n": int(len(I)),
    }


def main():
    res = {"kernel_a": kernel_a_stats()}
    ipt = np.load(D / "kernel_a_ipt.npy")
    res["kernel_b"] = {}
    xmls = [
        ("neutral", "cmtest/neutral_cm29_v205.xml"),
        ("field6", "cmtest/field_6.xml"),
        ("field7", "cmtest/field_7.xml"),
        ("field3", "cmtest/field_3.xml"),
        ("lift_gamma", "cmtest/t_lift_gamma.xml"),
        ("lift", "reverse_tone/t3.xml"),
        ("gain", "reverse_tone/t4.xml"),
        ("gamma", "reverse_tone/t5.xml"),
        ("l1_alt", "reverse_meta/meta/xml/cm29_l1_alt.xml"),
        ("l1_alt2", "reverse_meta/meta/xml/cm29_l1_alt2.xml"),
        ("md4000", "reverse_meta/meta/xml/cm29_md4000.xml"),
    ]
    for label, rel in xmls:
        p, _ = build_params(rel)
        res["kernel_b"][label] = tone_stats(ipt, p)
    # LUT coordinate clamping
    lines = open(D / "lut_in.txt").read().split()
    n = len(lines) // 3
    vals = np.array([[int(x, 16) for x in lines[i * 3:i * 3 + 3]] for i in range(n)],
                    dtype=np.uint32).view(np.float32)
    I, P, T = vals[:, 0], vals[:, 1], vals[:, 2]
    res["lut"] = {
        "n": n,
        "I_below_i_min": int(np.sum(I < 0.015076143681142613)),
        "I_above_i_max": int(np.sum(I > 0.5080721457564012)),
        "P_clamped_32": int(np.sum(np.abs(P) > 32.0)),
        "T_clamped_32": int(np.sum(np.abs(T) > 32.0)),
        "I_zero_or_negative": int(np.sum(I <= 0.0)),
    }
    json.dump(res, open(D / "coverage.json", "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
