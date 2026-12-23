#!/usr/bin/env python3
"""Generate Python reference outputs for the P1-B1 e2e test sets.

For each (xml, input, cm_offline reference) case, reduce the input to its
unique rows (row-constant images) or all pixels (64x64 images), run the
validated Python reference (cm_offline_ref.render_rgb16), compare it with the
cm_offline reference output, and store the Python unique outputs for the C++
comparison.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (ROOT, P1, E2E_CASES, build_params, unique_rows, read_tiff)  # noqa: E402
sys.path.insert(0, str(ROOT / "cm_offline_reverse/python"))
from cm_offline_ref import render_rgb16  # noqa: E402
from cm29_lut import load_lut  # noqa: E402

OUT = P1 / "data" / "e2e"
OUT.mkdir(parents=True, exist_ok=True)


def main():
    lut, hdr = load_lut()
    dom = hdr["domain"]
    summary = {}
    for label, xml, inp, ref, note in E2E_CASES:
        p, meta = build_params(xml)
        img = read_tiff(ROOT / "work" / inp)
        refimg = read_tiff(ROOT / "work" / ref)
        uniq, kind = unique_rows(img)
        py = render_rgb16(uniq.reshape(-1, 1, 3), p, lut, dom)[:, 0, :]
        np.save(OUT / f"{label}_py.npy", py)
        np.save(OUT / f"{label}_in.npy", uniq)
        # expand Python unique output to the full image for comparison
        if kind == "rows":
            expanded = np.broadcast_to(py[:, None, :], img.shape)
        else:
            expanded = py.reshape(img.shape)
        d = np.abs(expanded.astype(np.int32) - refimg.astype(np.int32))
        bad = int(np.sum(d.reshape(-1, 3).max(1) > 0))
        summary[label] = {
            "note": note, "xml": xml, "input": inp, "reference": ref,
            "input_shape": list(img.shape), "unique_kind": kind,
            "unique_count": int(uniq.shape[0]),
            "ref_vs_py_bad_pixels": bad,
            "ref_vs_py_maxdiff": int(d.max()),
            "ref_vs_py_bad_rows": int(np.sum(d.max(axis=(1, 2)) > 0)),
        }
        print(label, summary[label]["ref_vs_py_bad_pixels"],
              summary[label]["ref_vs_py_maxdiff"])
    json.dump(summary, open(OUT / "summary_py_vs_ref.json", "w"), indent=1)


if __name__ == "__main__":
    main()
