#!/usr/bin/env python3
"""CM29Params validation / error-path checks (P1 test matrix P8)."""
from __future__ import annotations
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import P1  # noqa: E402

D = P1 / "data"
BIN = P1 / "build/p1_core"

CASES = {
    "l1_decreasing": {"l1": [0.5, 0.3, 0.2], "l1_is_codes": False,
                      "source_min_nits": 0.0001, "source_max_nits": 1000.0,
                      "trim": [0] * 9},
    "l1_code_range": {"l1": [0, 2000, 5000], "l1_is_codes": True,
                      "source_min_nits": 0.0001, "source_max_nits": 1000.0,
                      "trim": [0] * 9},
    "source_pq_equal": {"l1": [0, 0.3, 0.7], "l1_is_codes": False,
                        "source_min_pq": 100, "source_max_pq": 100, "trim": [0] * 9},
    "source_pq_reversed": {"l1": [0, 0.3, 0.7], "l1_is_codes": False,
                           "source_min_pq": 3000, "source_max_pq": 100, "trim": [0] * 9},
    "singular_zero_range": {"l1": [0.2, 0.2, 0.2], "l1_is_codes": False,
                            "source_min_nits": 0.0001, "source_max_nits": 1000.0,
                            "trim": [0] * 9},
}


def main():
    (D / "negative").mkdir(exist_ok=True)
    res = {}
    for name, c in CASES.items():
        p = D / "negative" / f"{name}.json"
        json.dump({"cases": [c]}, open(p, "w"))
        r = subprocess.run([str(BIN), "params-json", "--cases", str(p)],
                           capture_output=True, text=True)
        res[name] = {"rc": r.returncode, "stderr": r.stderr.strip()[:200],
                     "expected_error": r.returncode != 0}
    json.dump(res, open(D / "results_negative.json", "w"), indent=1)
    print(res)


if __name__ == "__main__":
    main()
