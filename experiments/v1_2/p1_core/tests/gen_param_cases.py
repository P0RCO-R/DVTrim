#!/usr/bin/env python3
"""Generate the CM29Params test cases (JSON) and Python expected values."""
from __future__ import annotations
import json
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import P1, PARAM_FIELDS, params_to_list  # noqa: E402
sys.path.insert(0, "/mnt/data/DV/cm_offline_reverse/python")
from cm29_params import CM29Params  # noqa: E402

OUT = P1 / "data"
OUT.mkdir(parents=True, exist_ok=True)


def main():
    rng = np.random.default_rng(20261223)
    cases = []
    # Hand-picked non-neutral L1 / source-code cases (P1 test matrix P1-P4/P8).
    l1_sets = [
        ("neutral_codes", [0, 1229, 3079], True),
        ("revL1A_codes", [12, 1638, 2867], True),
        ("revL1B_codes", [12, 2457, 2662], True),
        ("revL1C_codes", [12, 2252, 2457], True),
        ("revL1D_codes", [12, 2867, 3276], True),
        ("revL1E_codes", [12, 2088, 2867], True),
        ("revL1F_codes", [12, 2170, 2867], True),
        ("l1_alt2_norm", [0.1, 0.2, 0.3], False),
        ("l1_alt_norm", [0.00293, 0.45899, 0.520394], False),
        ("l1_clamp_low", [0.4, 0.42, 0.9], False),
        ("l1_clamp_high", [0.05, 0.85, 0.9], False),
        ("l1_zero_range", [0.2, 0.2, 0.2], False),
        ("l1_min_max", [0.0, 0.5, 1.0], False),
        ("l1_high", [0.6, 0.8, 0.95], False),
        ("l1_low", [0.0001, 0.05, 0.1], False),
    ]
    source_sets = [
        ("src_7_3079", 7, 3079),
        ("src_0_4095", 0, 4095),
        ("src_26_3696", 26, 3696),
        ("src_100_3000", 100, 3000),
        ("src_7_2081", 7, 2081),
        ("src_500_2500", 500, 2500),
    ]
    trim_sets = [
        ("trim_neutral", [0, 0, 0, 0, 0, 0, 0, 0, 0]),
        ("trim_lift04", [0, 0, 0, 0.4, 0, 0, 0, 0, 0]),
        ("trim_gain04", [0, 0, 0, 0, 0.4, 0, 0, 0, 0]),
        ("trim_gamma04", [0, 0, 0, 0, 0, 0.4, 0, 0, 0]),
        ("trim_lift_gamma", [0, 0, 0, 0.4, 0, 0.4, 0, 0, 0]),
        ("trim_chroma02", [0, 0, 0, 0, 0, 0, 0.2, 0, 0]),
        ("trim_sat04", [0, 0, 0, 0, 0, 0, 0, 0.4, 0]),
        ("trim_neg", [0, 0, 0, -0.4, 0.25, -0.2, 0.3, -0.1, 0.05]),
        ("trim_ms", [0, 0, 0, 0, 0, 0, 0, 0, 0.3]),
        ("trim_all", [0, 0, 0, 0.2, 0.1, 0.4, 0.3, 0.2, 0.1]),
    ]
    for ln, l1, is_codes in l1_sets:
        for sn, smin, smax in source_sets:
            for tn, trim in trim_sets:
                cases.append(dict(name=f"{ln}__{sn}__{tn}", l1=l1, l1_is_codes=is_codes,
                                  source_min_pq=smin, source_max_pq=smax,
                                  target_min_nits=0.005, target_max_nits=100.0, trim=trim))
    # Random grid (codes and normalized), random trims.
    for i in range(160):
        codes = np.sort(rng.integers(0, 4096, size=3))
        if i % 3 == 0:
            l1 = [int(x) for x in codes]
            is_codes = True
        else:
            l1 = [float(x) for x in codes / 4095.0]
            is_codes = False
        a, b = sorted(int(x) for x in rng.integers(0, 4096, size=2))
        if a == b:
            b = min(4095, a + 1)
        trim = [0.0, 0.0, 0.0] + [float(round(x, 3)) for x in
                                  rng.uniform(-0.4, 0.4, size=6)]
        cases.append(dict(name=f"random_{i}", l1=l1, l1_is_codes=is_codes,
                          source_min_pq=a, source_max_pq=b,
                          target_min_nits=0.005, target_max_nits=100.0, trim=trim))
    # Nits-derived source range (no source codes) cases.
    for i, (smin, smax) in enumerate([(0.0001, 1000.0), (0.001, 4000.0), (0.005, 100.0),
                                      (0.0001, 4000.0), (0.01, 600.0)]):
        for ln, l1, is_codes in [("neutral_codes", [0, 1229, 3079], True),
                                 ("l1_alt_norm", [0.00293, 0.45899, 0.520394], False)]:
            cases.append(dict(name=f"nits_{i}_{ln}", l1=l1, l1_is_codes=is_codes,
                              source_min_nits=smin, source_max_nits=smax,
                              target_min_nits=0.005, target_max_nits=100.0,
                              trim=[0.0] * 9))

    # P0-2 review GDB-captured cases (authored L1/L2/MD values from the review
    # JSON; the older v5.1 XMLs are not parseable by the v2.0.5 reference).
    rev = json.load(open("/mnt/data/DV/work/v1_2/p0_2_review/results_p0_2_review.json"))
    for name, _xml in __import__("common").PARAM_GDB_CASES:
        a = rev["cases"][name]["authored"]
        cases.append(dict(name=f"gdb_{name}", l1=[float(x) for x in a["l1"]],
                          l1_is_codes=False, source_min_nits=float(a["md"][0]),
                          source_max_nits=float(a["md"][1]),
                          target_min_nits=0.005, target_max_nits=100.0,
                          trim=[float(x) for x in a["l2"]]))

    expected = []
    kept = []
    for c in cases:
        kw = dict(source_min_nits=c.get("source_min_nits", 0.0001),
                  source_max_nits=c.get("source_max_nits", 1000.0),
                  target_min_nits=c.get("target_min_nits", 0.005),
                  target_max_nits=c.get("target_max_nits", 100.0),
                  trim=c["trim"], l1_is_codes=c["l1_is_codes"])
        if "source_min_pq" in c and c["source_min_pq"] is not None:
            kw["source_min_pq"] = c["source_min_pq"]
            kw["source_max_pq"] = c["source_max_pq"]
        try:
            p = CM29Params.from_l1_l2(c["l1"], **kw)
        except Exception as exc:  # singular rational system / invalid input
            print("skip", c["name"], type(exc).__name__, exc)
            continue
        kept.append(c)
        expected.append(dict(name=c["name"], bits={
            f: format(int(np.float32(getattr(p, f)).view(np.uint32)), "08x") for f in PARAM_FIELDS
        }))
    cases = kept
    json.dump(dict(cases=cases), open(OUT / "params_cases.json", "w"), indent=1)
    json.dump(dict(cases=expected), open(OUT / "params_expected.json", "w"), indent=1)
    print("cases:", len(cases))


if __name__ == "__main__":
    main()
