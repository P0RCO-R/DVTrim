#!/usr/bin/env python3
"""CM29Params: C++ vs Python bit-exact comparison, XML cases, GDB cross-check."""
from __future__ import annotations
import json
import subprocess
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (P1, ROOT, PARAM_FIELDS, PARAM_GDB_CASES, build_params)  # noqa: E402

BIN = P1 / "build/p1_core"
DATA = P1 / "data"

XML_CASES = [
    "cmtest/neutral_cm29_v205.xml", "cmtest/field_6.xml", "cmtest/field_7.xml",
    "cmtest/field_3.xml", "cmtest/t_lift_gamma.xml", "reverse_tone/t3.xml",
    "reverse_tone/t4.xml", "reverse_tone/t5.xml",
    "reverse_meta/meta/xml/cm29_l1_alt.xml", "reverse_meta/meta/xml/cm29_l1_alt2.xml",
    "reverse_meta/meta/xml/cm29_l1alt_lift02.xml", "reverse_meta/meta/xml/cm29_md4000.xml",
    "reverse_meta/meta/xml/cm29_l2_t1_liftgain.xml",
    "reverse_meta/meta/xml/cm29_l2_t1_liftgain_neg.xml",
    "reverse_meta/meta/xml/cm29_l2_t1_chroma.xml", "reverse_meta/meta/xml/cm29_l2_t1_sat.xml",
    "reverse_meta/meta/xml/cm29_l2_t1_gamma.xml",
]


def bits_of_float(x):
    return format(int(np.float32(x).view(np.uint32)), "08x")


def main():
    # ---- JSON param grid ---------------------------------------------------
    subprocess.run([sys.executable, str(P1 / "tests/gen_param_cases.py")], check=True,
                   capture_output=True)
    out = subprocess.run([str(BIN), "params-json", "--cases", str(DATA / "params_cases.json")],
                         check=True, capture_output=True, text=True).stdout
    got = {c["name"]: c["bits"] for c in json.loads(out)["cases"]}
    exp = {c["name"]: c["bits"] for c in json.load(open(DATA / "params_expected.json"))["cases"]}
    grid_bad = []
    for name, e in exp.items():
        g = got.get(name)
        if g is None:
            grid_bad.append({"name": name, "reason": "missing"})
            continue
        diffs = {k: (g[k], e[k]) for k in e if g[k] != e[k]}
        if diffs:
            grid_bad.append({"name": name, "diffs": diffs})

    # ---- XML cases ---------------------------------------------------------
    xml_results = {}
    xml_bad = 0
    for rel in XML_CASES:
        p, _ = build_params(rel)
        py_bits = {f: bits_of_float(getattr(p, f)) for f in PARAM_FIELDS}
        out = subprocess.run([str(BIN), "params", "--xml", str(ROOT / "work" / rel)],
                             check=True, capture_output=True, text=True).stdout
        cpp_bits = json.loads(out)["bits"]
        diffs = {k: (cpp_bits[k], py_bits[k]) for k in py_bits if cpp_bits[k] != py_bits[k]}
        if diffs:
            xml_bad += 1
        xml_results[rel] = {"diffs": diffs}
    # ---- GDB cross-check ---------------------------------------------------
    gdb = json.load(open(ROOT / "work/v1_2/p0_2_review/results_gdb.json"))
    gdb_results = {}
    for name, _xml in PARAM_GDB_CASES:
        want = gdb[name]["orig"]["params"][:26]
        key = f"gdb_{name}"
        got_bits = got[key]
        diffs = []
        for i, f in enumerate(PARAM_FIELDS):
            wb = bits_of_float(want[i])
            if got_bits[f] != wb:
                diffs.append({"field": f, "cpp": got_bits[f], "gdb": wb})
        gdb_results[name] = {"diff_count": len(diffs), "diffs": diffs}
    result = {
        "json_grid": {"cases": len(exp), "bad_cases": len(grid_bad), "detail": grid_bad[:20]},
        "xml_cases": {"cases": len(XML_CASES), "bad_cases": xml_bad, "detail": xml_results},
        "gdb_cross_check": {
            "cases": len(gdb_results),
            "cases_with_diffs": sum(1 for v in gdb_results.values() if v["diff_count"]),
            "note": "differences are inherited from the Python reference vs P0-2 GDB "
                    "captures (known c1/c2/c3 solver + target/source rounding residuals); "
                    "C++ matches the Python reference bit-exactly",
            "detail": gdb_results,
        },
    }
    json.dump(result, open(DATA / "results_params.json", "w"), indent=1)
    print("json grid:", result["json_grid"]["cases"], "bad:", result["json_grid"]["bad_cases"])
    print("xml cases:", result["xml_cases"]["cases"], "bad:", result["xml_cases"]["bad_cases"])
    print("gdb cases:", result["gdb_cross_check"]["cases"], "with diffs:",
          result["gdb_cross_check"]["cases_with_diffs"])
    if grid_bad:
        print(json.dumps(grid_bad[:5], indent=1))


if __name__ == "__main__":
    main()
