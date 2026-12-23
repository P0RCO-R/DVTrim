#!/usr/bin/env python3
"""Independent GDB cross-check: C++ kernel-A IPT vs P0-3b / P0-3b-review captures.

The P0-3b reviews captured the kernel-A output planes (3 x 4096 float32) for
newcases.tif and review_cases.tif.  This compares the C++ kernel-A output
(already proven 0 ULP vs Python on the same pixels) bit-exactly with those
captures.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import P1, ROOT  # noqa: E402

D = P1 / "data"


def main():
    ipt = np.load(D / "kernel_a_ipt.npy")
    meta = json.load(open(D / "kernel_a_sets.json"))
    res = {}
    for name, path, key in [
        ("p0_3b_newcases", ROOT / "work/v1_2/p0_3b_input/data/cap_new/a_full_planes.npy",
         "newcases"),
        ("p0_3b_review", ROOT / "work/v1_2/p0_3b_review/data/cap_a/a_full_planes.npy",
         "review"),
    ]:
        lo, hi = meta["ranges"][key]
        ours = ipt[lo:hi]
        cap = np.load(path)  # (3, N) planes [I, P, T]
        d = np.abs(cap.T.astype(np.float32) - ours)
        res[name] = {"n": int(len(ours)), "bad_pixels": int(np.sum(d.max(1) > 0)),
                     "max_abs_diff": float(d.max())}
    json.dump(res, open(D / "results_gdb_a.json", "w"), indent=1)
    print(res)


if __name__ == "__main__":
    main()
