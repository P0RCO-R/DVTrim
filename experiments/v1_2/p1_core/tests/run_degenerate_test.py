#!/usr/bin/env python3
"""Degenerate CM29Params case (target == source) e2e equivalence check.

When the target points equal the source points the rational curve is exactly
c1=0, c2=1, c3=0; the double solver returns only round-off noise.  The C++ and
Python solvers can differ in those noise bits.  This test shows the float32
curve and the end-to-end RGB16 output are unaffected.
"""
from __future__ import annotations
import json
import subprocess
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import P1, ROOT, read_tiff  # noqa: E402
sys.path.insert(0, str(ROOT / "cm_offline_reverse/python"))
from cm29_params import CM29Params  # noqa: E402
from cm_offline_ref import render_rgb16  # noqa: E402
from cm29_lut import load_lut  # noqa: E402

D = P1 / "data"
BIN = P1 / "build/p1_core"


def main():
    case_file = D / "degenerate_case.json"
    subprocess.run([str(BIN), "params-json", "--cases", str(case_file),
                    "--out", str(D / "degenerate_params.json")], check=True)
    cpp = json.load(open(D / "degenerate_params.json"))["cases"][0]["bits"]
    p = CM29Params.from_l1_l2([0.1, 0.2, 0.3], source_min_pq=7, source_max_pq=2081,
                              trim=[0.0] * 9)
    py = {f: format(int(np.float32(getattr(p, f)).view(np.uint32)), "08x")
          for f in ["c1", "c2", "c3", "sor", "target_min", "target_mid", "target_max"]}
    fields = ["c1", "c2", "c3", "sor", "target_min", "target_mid", "target_max"]
    cpp_vals = np.array([int(cpp[f], 16) for f in ["c1", "c2", "c3"]],
                        dtype=np.uint32).view(np.float32)
    py_vals = np.array([int(py[f], 16) for f in ["c1", "c2", "c3"]],
                       dtype=np.uint32).view(np.float32)
    I = np.linspace(0.0, 1.0, 100001)
    X = I ** 3.0
    yc = (cpp_vals[0].astype(np.float64) + cpp_vals[1].astype(np.float64) * X) / \
         (1.0 + cpp_vals[2].astype(np.float64) * X)
    yp = (py_vals[0].astype(np.float64) + py_vals[1].astype(np.float64) * X) / \
         (1.0 + py_vals[2].astype(np.float64) * X)

    img = read_tiff(ROOT / "work/cmtest/vramp.tif")
    rows = img[:, 0, :]
    with open(D / "degenerate_in.txt", "w") as f:
        for r, g, b in rows:
            f.write(f"{int(r)} {int(g)} {int(b)}\n")
    subprocess.run([str(BIN), "pipeline", "--params-json", str(case_file),
                    "--in", str(D / "degenerate_in.txt"),
                    "--out", str(D / "degenerate_cpp.txt")], check=True)
    cpp_out = np.loadtxt(D / "degenerate_cpp.txt", dtype=np.int64).reshape(-1, 3)
    lut, hdr = load_lut()
    py_out = render_rgb16(rows.reshape(-1, 1, 3), p, lut, hdr["domain"])[:, 0, :].astype(np.int64)
    d = np.abs(cpp_out - py_out)
    res = {
        "case": "l1=[0.1,0.2,0.3], source_pq=7/2081, neutral trim",
        "target_equals_source": all(cpp["target_" + k] == cpp["source_" + k]
                                    for k in ["min", "mid", "max"]),
        "cpp_c1_c2_c3": [cpp["c1"], cpp["c2"], cpp["c3"]],
        "py_c1_c2_c3": [py["c1"], py["c2"], py["c3"]],
        "bit_equal_fields": [f for f in fields if cpp[f] == py[f]],
        "bit_diff_fields": [f for f in fields if cpp[f] != py[f]],
        "max_abs_base_curve_diff": float(np.abs(yc - yp).max()),
        "e2e_ramp_rows": int(len(rows)),
        "e2e_bad": int(np.sum(d.max(1) > 0)),
        "e2e_maxdiff": int(d.max()),
    }
    json.dump(res, open(D / "results_degenerate.json", "w"), indent=1)
    print(res)


if __name__ == "__main__":
    main()
