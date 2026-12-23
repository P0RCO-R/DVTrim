#!/usr/bin/env python3
"""Independent GDB cross-check: C++ kernel-B raw If vs P0-3c review captures.

The P0-3c review captured the kernel-B If for every row of rampnew.tif
(inputs/rampnew_map.json + data/fullif_rampnew.json, 0 ULP vs the Python model).
This test runs C++ kernel A on the same codes, then C++ kernel B (--raw) with
the neutral XML, and compares the raw If bit-exactly with the captures.
"""
from __future__ import annotations
import json
import subprocess
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import P1, ROOT, build_params  # noqa: E402
sys.path.insert(0, str(ROOT / "cm_offline_reverse/python"))
from cm_offline_input_exact import rgb16_to_ipt  # noqa: E402
from cm_offline_tone_exact import (F32, _fma, fast_cbrt, fast_pow)  # noqa: E402

BIN = P1 / "build/p1_core"


def hexbits(x):
    return format(int(np.float32(x).view(np.uint32)), "08x")


def raw_if(ipt, p):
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
    return fast_pow(y, F32(p.power)), I_adj


def main():
    d = P1 / "data"
    mapnew = json.load(open(ROOT / "work/v1_2/p0_3c_review/inputs/rampnew_map.json"))
    codes = np.array(mapnew["codes"], dtype=np.uint16)
    pixels = np.repeat(codes[:, None], 3, axis=1)
    with open(d / "gdb_ramp_in.txt", "w") as f:
        for r, g, b in pixels:
            f.write(f"{int(r)} {int(g)} {int(b)}\n")
    subprocess.run([str(BIN), "kernel-a", "--in", str(d / "gdb_ramp_in.txt"),
                    "--out", str(d / "gdb_ramp_ipt.txt")], check=True)
    subprocess.run([str(BIN), "kernel-b", "--xml", str(ROOT / "work/cmtest/neutral_cm29_v205.xml"),
                    "--in", str(d / "gdb_ramp_ipt.txt"), "--raw",
                    "--out", str(d / "gdb_ramp_if.txt")], check=True)
    ipt_lines = open(d / "gdb_ramp_ipt.txt").read().split()
    ipt = np.array([[int(x, 16) for x in ipt_lines[i * 3:i * 3 + 3]]
                    for i in range(len(codes))], dtype=np.uint32).view(np.float32)
    p, _ = build_params("cmtest/neutral_cm29_v205.xml")
    py_if, py_iadj = raw_if(ipt, p)
    cpp = [l.split() for l in open(d / "gdb_ramp_if.txt") if l.strip()]
    cap = json.load(open(ROOT / "work/v1_2/p0_3c_review/data/fullif_rampnew.json"))
    rows = {}
    for tag in ("A", "B"):
        for r, v in cap[tag]:
            r = int(r)
            if 0 <= r < 1080 and r not in rows:
                rows[r] = v
    bad_cap = 0
    bad_py = 0
    maxulp_cap = 0
    maxulp_py = 0
    for r in range(1080):
        cb = cpp[r][0]
        pb = hexbits(py_if[r])
        if cb != pb:
            bad_py += 1
        if r in rows:
            gb = hexbits(rows[r])
            if cb != gb:
                bad_cap += 1
            u = abs(int(cb, 16) - int(gb, 16))
            maxulp_cap = max(maxulp_cap, u)
        u2 = abs(int(cb, 16) - int(pb, 16))
        maxulp_py = max(maxulp_py, u2)
    res = {"rows": 1080, "captured_rows": len(rows),
           "cpp_vs_gdb_if_bad": bad_cap, "cpp_vs_gdb_if_max_ulp": maxulp_cap,
           "cpp_vs_python_raw_if_bad": bad_py, "cpp_vs_python_raw_if_max_ulp": maxulp_py}
    json.dump(res, open(d / "results_gdb_if.json", "w"), indent=1)
    print(res)


if __name__ == "__main__":
    main()
