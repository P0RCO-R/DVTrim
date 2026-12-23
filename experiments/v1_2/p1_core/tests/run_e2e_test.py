#!/usr/bin/env python3
"""End-to-end RGB16->RGB16 tests: C++ vs cm_offline reference and vs Python."""
from __future__ import annotations
import hashlib
import json
import subprocess
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (P1, ROOT, E2E_CASES, read_tiff, write_tiff)  # noqa: E402

BIN = P1 / "build/p1_core"
OUT = P1 / "data" / "e2e"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    results = {}
    for label, xml, inp, ref, note in E2E_CASES:
        cpp_tif = OUT / f"{label}_cpp.tif"
        subprocess.run([str(BIN), "render", "--xml", str(ROOT / "work" / xml),
                        "--input", str(ROOT / "work" / inp), "--output", str(cpp_tif)],
                       check=True)
        cpp = read_tiff(cpp_tif)
        refimg = read_tiff(ROOT / "work" / ref)
        d = np.abs(cpp.astype(np.int32) - refimg.astype(np.int32))
        # Python unique-pixel comparison via the text pipeline
        uniq = np.load(OUT / f"{label}_in.npy")
        pyu = np.load(OUT / f"{label}_py.npy")
        txt_in = OUT / f"{label}_in.txt"
        txt_out = OUT / f"{label}_out.txt"
        with open(txt_in, "w") as f:
            for r, g, b in uniq:
                f.write(f"{int(r)} {int(g)} {int(b)}\n")
        subprocess.run([str(BIN), "pipeline", "--xml", str(ROOT / "work" / xml),
                        "--in", str(txt_in), "--out", str(txt_out)], check=True)
        cppu = np.loadtxt(txt_out, dtype=np.int64).reshape(-1, 3)
        dp = np.abs(cppu - pyu.astype(np.int64))
        # C++ full image reduced to unique pixels: compare with Python too
        if np.array_equal(cpp, np.broadcast_to(cpp[:, :1, :], cpp.shape)):
            cpp_full_u = cpp[:, 0, :]
        else:
            cpp_full_u = cpp.reshape(-1, 3)
        dfull = np.abs(cpp_full_u.astype(np.int64) - pyu.astype(np.int64))
        results[label] = {
            "note": note, "xml": xml, "input": inp, "reference": ref,
            "xml_sha256": sha256_file(ROOT / "work" / xml),
            "input_sha256": sha256_file(ROOT / "work" / inp),
            "reference_sha256": sha256_file(ROOT / "work" / ref),
            "n_pixels": int(cpp.shape[0] * cpp.shape[1]),
            "ref_bad_pixels": int(np.sum(d.reshape(-1, 3).max(1) > 0)),
            "ref_maxdiff": int(d.max()),
            "ref_bad_rows": int(np.sum(d.max(axis=(1, 2)) > 0)),
            "unique_count": int(len(uniq)),
            "py_vs_cpp_bad": int(np.sum(dp.max(1) > 0)),
            "py_vs_cpp_maxdiff": int(dp.max()),
            "py_vs_cpp_full_bad": int(np.sum(dfull.max(1) > 0)),
            "py_vs_cpp_full_maxdiff": int(dfull.max()),
        }
        print(label, "ref_bad", results[label]["ref_bad_pixels"],
              "max", results[label]["ref_maxdiff"],
              "py_bad", results[label]["py_vs_cpp_bad"])
    json.dump(results, open(P1 / "data" / "results_e2e.json", "w"), indent=1)


if __name__ == "__main__":
    main()
