#!/usr/bin/env python3
"""Kernel A / kernel B / LUT sampler bit-exact tests (C++ vs Python reference).

Also runs the -DP1_FMA_HW variant to show that single-rounding hardware FMA
gives identical results on this test set.
"""
from __future__ import annotations
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import P1  # noqa: E402

BIN = P1 / "build/p1_core"
BIN_HW = P1 / "build/p1_core_fmahw"
D = P1 / "data"


def compare(a, b, n):
    la = open(a).read().split("\n")
    lb = open(b).read().split("\n")
    bad = 0
    first = None
    for i in range(n):
        if la[i] != lb[i]:
            bad += 1
            if first is None:
                first = {"line": i, "a": la[i], "b": lb[i]}
    return bad, first


def main():
    out = {}
    # ---- kernel A ----------------------------------------------------------
    meta = json.load(open(D / "kernel_a_sets.json"))
    subprocess.run([str(BIN), "kernel-a", "--in", str(D / "kernel_a_in.txt"),
                    "--out", str(D / "kernel_a_cpp.txt")], check=True)
    bad, first = compare(D / "kernel_a_py.txt", D / "kernel_a_cpp.txt", meta["total"])
    per_set = {}
    for k, (lo, hi) in meta["ranges"].items():
        a = open(D / "kernel_a_py.txt").read().split("\n")
        b = open(D / "kernel_a_cpp.txt").read().split("\n")
        per_set[k] = {"n": hi - lo, "bad": sum(1 for i in range(lo, hi) if a[i] != b[i])}
    out["kernel_a"] = {"n": meta["total"], "bad": bad, "first": first, "per_set": per_set}

    # ---- kernel B ----------------------------------------------------------
    bmeta = json.load(open(D / "kernel_b_sets.json"))
    kb = {}
    for x in bmeta["xmls"]:
        label = x["label"]
        xml = "/mnt/data/DV/work/" + x["xml"]
        subprocess.run([str(BIN), "kernel-b", "--xml", xml, "--in", str(D / "kernel_b_in.txt"),
                        "--out", str(D / f"kernel_b_{label}_cpp.txt")], check=True)
        bad, first = compare(D / f"kernel_b_{label}_py.txt", D / f"kernel_b_{label}_cpp.txt",
                             x["n"])
        kb[label] = {"n": x["n"], "bad": bad, "first": first}
    out["kernel_b"] = kb

    # ---- LUT sampler -------------------------------------------------------
    lmeta = json.load(open(D / "lut_sets.json"))
    subprocess.run([str(BIN), "lut", "--in", str(D / "lut_in.txt"),
                    "--out", str(D / "lut_cpp.txt")], check=True)
    bad, first = compare(D / "lut_py.txt", D / "lut_cpp.txt", lmeta["n"])
    out["lut"] = {"n": lmeta["n"], "bad": bad, "first": first}

    # ---- FMA_HW variant ----------------------------------------------------
    hw = {}
    subprocess.run([str(BIN_HW), "kernel-a", "--in", str(D / "kernel_a_in.txt"),
                    "--out", str(D / "kernel_a_fmahw.txt")], check=True)
    bad, _ = compare(D / "kernel_a_py.txt", D / "kernel_a_fmahw.txt", meta["total"])
    hw["kernel_a"] = {"n": meta["total"], "bad": bad}
    hw_b = {}
    for x in bmeta["xmls"]:
        label = x["label"]
        xml = "/mnt/data/DV/work/" + x["xml"]
        subprocess.run([str(BIN_HW), "kernel-b", "--xml", xml, "--in", str(D / "kernel_b_in.txt"),
                        "--out", str(D / f"kernel_b_{label}_fmahw.txt")], check=True)
        bad, _ = compare(D / f"kernel_b_{label}_py.txt", D / f"kernel_b_{label}_fmahw.txt", x["n"])
        hw_b[label] = {"n": x["n"], "bad": bad}
    hw["kernel_b"] = hw_b
    subprocess.run([str(BIN_HW), "lut", "--in", str(D / "lut_in.txt"),
                    "--out", str(D / "lut_fmahw.txt")], check=True)
    bad, _ = compare(D / "lut_py.txt", D / "lut_fmahw.txt", lmeta["n"])
    hw["lut"] = {"n": lmeta["n"], "bad": bad}
    out["fma_hw_variant"] = hw

    json.dump(out, open(D / "results_kernel.json", "w"), indent=1)
    print("kernel_a bad", out["kernel_a"]["bad"], "of", meta["total"])
    print("kernel_b bad", sum(v["bad"] for v in kb.values()), "of",
          sum(v["n"] for v in kb.values()))
    print("lut bad", out["lut"]["bad"], "of", lmeta["n"])
    print("fma_hw bad", hw["kernel_a"]["bad"] + sum(v["bad"] for v in hw_b.values())
          + hw["lut"]["bad"])


if __name__ == "__main__":
    main()
