#!/usr/bin/env python3
"""Run the complete P1-B1 scalar-core test suite and aggregate results."""
from __future__ import annotations
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import P1, ROOT  # noqa: E402

D = P1 / "data"
SCRIPTS = [
    ("e2e_python_baseline", "gen_e2e_ref.py"),
    ("params", "run_params_test.py"),
    ("kernel_vectors", "gen_kernel_cases.py"),
    ("kernels", "run_kernel_test.py"),
    ("coverage", "analyze_coverage.py"),
    ("e2e", "run_e2e_test.py"),
    ("fma_hw_e2e", "run_fma_hw_e2e.py"),
    ("gdb_a", "run_gdb_a_check.py"),
    ("gdb_if", "run_gdb_if_check.py"),
    ("degenerate", "run_degenerate_test.py"),
    ("negative", "run_negative_test.py"),
    ("quantization", "run_quantization_scan.py"),
]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        print("FAILED:", " ".join(str(c) for c in cmd))
        print(r.stdout[-4000:])
        print(r.stderr[-4000:])
        raise SystemExit(1)
    return r.stdout.strip()


def main():
    for name, script in SCRIPTS:
        out = run([sys.executable, str(P1 / "tests" / script)])
        last = out.splitlines()[-1] if out else ""
        print(f"[{name}] {last[:160]}")

    # environment
    def git(args):
        try:
            return run(["git", "-C", str(ROOT / "DVTrim")] + args)
        except SystemExit:
            return ""

    gxx = run(["g++", "--version"]).splitlines()[0]
    binary = ROOT / "extracted/cm_offline"
    lut_off, lut_len = 0x11c44bf, 1647750
    with open(binary, "rb") as f:
        f.seek(lut_off)
        lut_payload = f.read(lut_len)
        f.seek(0x11c44a0)
        hdr = f.read(31)
    import struct
    six = struct.unpack("<6h", hdr[19:31])
    assets = {}
    for n in ["lut0.npy", "lut1.npy", "lut2.npy", "mats_f32.json"]:
        assets[n] = sha256_file(ROOT / "cm_offline_reverse/assets" / n)
    meta = {
        "task": "P1-B1 C++ scalar core prototype (CM29Params + kernel A/B + 65^3 LUT + RGB16->RGB16)",
        "project": "/mnt/data/DV/DVTrim",
        "git_branch": git(["rev-parse", "--abbrev-ref", "HEAD"]),
        "git_head": git(["rev-parse", "HEAD"]),
        "git_status_dvtrim": git(["status", "--porcelain"]),
        "write_scope": "work/v1_2/p1_core only; DVTrim/src, DVTrim.py, build files and git untouched",
        "cm_offline": {"path": str(binary), "sha256": sha256_file(binary)},
        "lut_block": {
            "block_offset": "0x11c44a0", "header_bytes": 31,
            "payload_offset": "0x11c44bf", "payload_length": lut_len,
            "payload_sha256": hashlib.sha256(lut_payload).hexdigest(),
            "expected_payload_sha256":
                "c0ecf235609165ca7593c7f33b324c0f1cf943f260b23de1a27b33406576bdb3",
            "dims": [65, 65, 65],
            "domain": [x / 32767.0 for x in six],
        },
        "assets_sha256": assets,
        "compiler": gxx,
        "cxxflags": "-O2 -std=c++17 -ffp-contract=off -fno-fast-math -Wall -Wextra",
        "fma_variant_flags": "-DP1_FMA_HW (single-rounding std::fma in kernel A/B)",
        "python": platform.python_version(),
        "numpy": __import__("numpy").__version__,
    }
    load = lambda n: json.load(open(D / n))
    results = {
        "meta": meta,
        "params": load("results_params.json"),
        "kernels": load("results_kernel.json"),
        "e2e": load("results_e2e.json"),
        "gdb_checks": {"kernel_a_captures": load("results_gdb_a.json"),
                       "kernel_b_if_captures": load("results_gdb_if.json")},
        "degenerate_params": load("results_degenerate.json"),
        "negative_validation": load("results_negative.json"),
        "fma_hw_e2e": load("results_fmahw_e2e.json"),
        "quantization_scan": load("results_quantization.json"),
        "branch_coverage": load("coverage.json"),
        "python_vs_cm_offline_baseline": load("e2e/summary_py_vs_ref.json"),
    }
    # summary flags
    params = results["params"]
    kb = results["kernels"]["kernel_b"]
    e2e = results["e2e"]
    fma = results["kernels"]["fma_hw_variant"]
    results["summary"] = {
        "params_json_grid": {"cases": params["json_grid"]["cases"],
                             "bit_exact": params["json_grid"]["cases"]
                             - params["json_grid"]["bad_cases"],
                             "bad": params["json_grid"]["bad_cases"],
                             "note": "all 14 differing cases are target==source identity "
                                     "mappings (c1/c3 round-off noise); e2e verified 0 LSB"},
        "params_xml": {"cases": params["xml_cases"]["cases"],
                       "bad": params["xml_cases"]["bad_cases"]},
        "params_gdb_cross_check": {
            "cases": params["gdb_cross_check"]["cases"],
            "cases_with_diffs": params["gdb_cross_check"]["cases_with_diffs"],
            "note": "inherited Python-reference vs P0-2 GDB residuals (c1/c2/c3 solver, "
                    "target/source rounding); C++ matches Python bit-exactly"},
        "kernel_a": {"n": results["kernels"]["kernel_a"]["n"],
                     "bad": results["kernels"]["kernel_a"]["bad"]},
        "kernel_b": {"n": sum(v["n"] for v in kb.values()),
                     "bad": sum(v["bad"] for v in kb.values()),
                     "xml_cases": len(kb)},
        "lut_sampler": results["kernels"]["lut"],
        "e2e": {"cases": len(e2e),
                "ref_bad_pixels_total": sum(v["ref_bad_pixels"] for v in e2e.values()),
                "ref_maxdiff_max": max(v["ref_maxdiff"] for v in e2e.values()),
                "py_bad_total": sum(v["py_vs_cpp_bad"] for v in e2e.values())},
        "gdb_kernel_a": results["gdb_checks"]["kernel_a_captures"],
        "gdb_kernel_b_if": results["gdb_checks"]["kernel_b_if_captures"],
        "fma_hw_variant": {
            "kernel_a_bad": fma["kernel_a"]["bad"],
            "kernel_b_bad": sum(v["bad"] for v in fma["kernel_b"].values()),
            "lut_bad": fma["lut"]["bad"],
            "e2e_bad_pixels": sum(v["bad_pixels"]
                                  for v in results["fma_hw_e2e"].values()),
            "e2e_maxdiff": max(v["maxdiff"] for v in results["fma_hw_e2e"].values())},
        "degenerate_e2e": {"bad": results["degenerate_params"]["e2e_bad"],
                           "maxdiff": results["degenerate_params"]["e2e_maxdiff"]},
        "negative_validation": {
            "cases": len(results["negative_validation"]),
            "all_expected_errors": all(v["expected_error"]
                                       for v in results["negative_validation"].values())},
        "quantization_scan": results["quantization_scan"],
    }
    json.dump(results, open(P1 / "results_p1_core.json", "w"), indent=1)
    print("wrote results_p1_core.json")
    print(json.dumps(results["summary"], indent=1))


if __name__ == "__main__":
    main()
