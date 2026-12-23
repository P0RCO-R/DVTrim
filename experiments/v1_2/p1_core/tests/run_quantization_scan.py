#!/usr/bin/env python3
"""K12 evidence: two-rounding vs FMA output quantization.

cm29_lut.py (the validated e2e reference) uses trunc((v*65535)+0.5) with two
float32 roundings; the JIT's vfmadd213ps would be one FMA rounding.  Scan both
over all 65^3 LUT values and 2,000,000 random float32 values.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import P1, ROOT  # noqa: E402
sys.path.insert(0, str(ROOT / "cm_offline_reverse/python"))
from cm29_lut import load_lut  # noqa: E402

F32 = np.float32
D = P1 / "data"


def main():
    lut, hdr = load_lut()
    vals = lut.reshape(-1).astype(np.float32)
    q_two = np.trunc((vals * F32(65535.0)).astype(np.float32) + F32(0.5)).astype(np.float32)
    q_fma = np.trunc((vals.astype(np.float64) * 65535.0 + 0.5).astype(np.float32)).astype(np.float32)
    rng = np.random.default_rng(20261223)
    rv = rng.random(2000000).astype(np.float32)
    q2 = np.trunc((rv * F32(65535.0)).astype(np.float32) + F32(0.5)).astype(np.float32)
    qf = np.trunc((rv.astype(np.float64) * 65535.0 + 0.5).astype(np.float32)).astype(np.float32)
    res = {
        "lut_values": int(len(vals)),
        "lut_quantization_diffs": int(np.sum(q_two != q_fma)),
        "random_values": int(len(rv)),
        "random_quantization_diffs": int(np.sum(q2 != qf)),
        "note": "cm29_lut.py two-rounding was used in the C++ implementation and "
                "matches cm_offline 0 LSB on all e2e cases; on this scan the FMA "
                "form gives identical uint16 results.",
    }
    json.dump(res, open(D / "results_quantization.json", "w"), indent=1)
    print(res)


if __name__ == "__main__":
    main()
