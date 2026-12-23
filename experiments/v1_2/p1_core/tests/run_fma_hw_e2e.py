#!/usr/bin/env python3
"""End-to-end check of the -DP1_FMA_HW scalar variant (single-rounding FMA).

This is evidence that the scalar kernels can use hardware FMA semantics (which
AVX2 must use) without changing any RGB16 output on the test set.
"""
from __future__ import annotations
import json
import subprocess
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import P1, ROOT, E2E_CASES, read_tiff  # noqa: E402

BIN = P1 / "build/p1_core_fmahw"
D = P1 / "data"


def main():
    res = {}
    tmp = D / "e2e" / "_fmahw_tmp.tif"
    for label, xml, inp, ref, note in E2E_CASES:
        subprocess.run([str(BIN), "render", "--xml", str(ROOT / "work" / xml),
                        "--input", str(ROOT / "work" / inp), "--output", str(tmp)], check=True)
        a = read_tiff(tmp)
        b = read_tiff(ROOT / "work" / ref)
        d = np.abs(a.astype(np.int32) - b.astype(np.int32))
        res[label] = {"bad_pixels": int(np.sum(d.reshape(-1, 3).max(1) > 0)),
                      "maxdiff": int(d.max())}
    if tmp.exists():
        tmp.unlink()
    json.dump(res, open(D / "results_fmahw_e2e.json", "w"), indent=1)
    print({k: v["bad_pixels"] for k, v in res.items()})


if __name__ == "__main__":
    main()
