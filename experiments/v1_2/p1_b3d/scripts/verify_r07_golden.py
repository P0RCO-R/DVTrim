#!/usr/bin/env python3
"""Verify that the P1-B3d `r07_10x6` golden really exercises the no-L5 R07 rule.

Checks (all against the Python oracle in gen_offline_frame_golden.py):
  * the new golden equals the R07 oracle: columns 0..3 use the full (lift/gamma)
    trim and columns 4..9 use the neutral bypass trim;
  * the new golden differs from a "no R07" oracle (full trim on all columns)
    exactly in columns 4..9;
  * the old (P1-B3a) golden equals the neutral-trim oracle (full == bypass), so
    it could not detect the missing no-L5 R07 rule;
  * the in-file input pattern is unchanged.

The old golden is read from git HEAD (`git show HEAD:...`), so run this from
the DVTrim checkout (or pass --old-golden).  No repository file is modified.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path("/mnt/data/DV")
DATA = ROOT / "DVTrim/tests/native/data"
sys.path.insert(0, str(ROOT / "work/v1_2/p1_b3d/scripts"))

import gen_offline_frame_golden as G  # noqa: E402
from cm29_lut import load_lut  # noqa: E402
from cm_offline_ref import render_rgb16  # noqa: E402


def load_golden(path: Path, w: int, h: int):
    raw = np.frombuffer(path.read_bytes(), dtype="<u2")
    y = raw[: w * h].reshape(h, w)
    u = raw[w * h : w * h + (w // 2) * (h // 2)].reshape(h // 2, w // 2)
    v = raw[w * h + (w // 2) * (h // 2) :].reshape(h // 2, w // 2)
    return y, u, v


def to_yuv(rgb, w, h):
    yo, uo, vo = G.rgb16_to_yuv(rgb, w, h)
    ou, ov = G.downsample(yo, uo, vo, w, h)
    return (
        np.array([[yo[r][c] << 6 for c in range(w)] for r in range(h)], dtype="<u2"),
        np.array(ou, dtype="<u2"),
        np.array(ov, dtype="<u2"),
    )


def planes_equal(a, b):
    return all(np.array_equal(x, y) for x, y in zip(a, b))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--old-golden", type=Path, default=None)
    args = ap.parse_args()

    w, h = 10, 6
    y = [[(64 + r * 100 + c * 7) % 4096 for c in range(w)] for r in range(h)]
    u = [[(512 + (r * 37 + c * 53) % 500) % 4096 for c in range(w // 2)] for r in range(h // 2)]
    v = [[(512 + (r * 61 + c * 29) % 500) % 4096 for c in range(w // 2)] for r in range(h // 2)]

    lut, hdr = load_lut()
    dom = hdr["domain"]
    rgb = G.yuv_to_rgb16(y, u, v, w, h)
    p_full = G.ref_params({"l1_codes": G.L1_CODES, "source_codes": G.SOURCE_CODES,
                           "trim_codes": G.LIFT_GAMMA_TRIM,
                           "target_min_nits": 0.005, "target_max_nits": 100.0})
    p_neutral = G.ref_params({"l1_codes": G.L1_CODES, "source_codes": G.SOURCE_CODES,
                              "trim_codes": G.NEUTRAL_TRIM,
                              "target_min_nits": 0.005, "target_max_nits": 100.0})
    full = render_rgb16(rgb, p_full, lut, dom)
    neutral = render_rgb16(rgb, p_neutral, lut, dom)

    # R07: width 10 -> pad 6, R = 0 (no L5) -> columns 0..3 full, 4..9 bypass.
    r07_rgb = full.copy()
    r07_rgb[:, 4:, :] = neutral[:, 4:, :]
    no_r07_rgb = full.copy()

    r07 = to_yuv(r07_rgb, w, h)
    no_r07 = to_yuv(no_r07_rgb, w, h)
    neutral_old = to_yuv(neutral, w, h)
    full_yuv = no_r07
    neutral_yuv = neutral_old

    new = load_golden(DATA / "offline_frame_r07_10x6_out.bin", w, h)
    in_new = load_golden(DATA / "offline_frame_r07_10x6_in.bin", w, h)

    if args.old_golden is not None:
        old = load_golden(args.old_golden, w, h)
    else:
        blob = subprocess.run(
            ["git", "-C", str(ROOT / "DVTrim"), "show",
             "HEAD:tests/native/data/offline_frame_r07_10x6_out.bin"],
            check=True, capture_output=True).stdout
        tmp = ROOT / "work/v1_2/p1_b3d/out/old_r07_10x6_out.bin"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(blob)
        old = load_golden(tmp, w, h)

    # Input pattern is the deterministic generator pattern (unchanged).
    in_expect = (
        np.array(y, dtype="<u2"), np.array(u, dtype="<u2"), np.array(v, dtype="<u2"))
    checks = []
    checks.append(("input pattern unchanged", planes_equal(in_new, in_expect)))
    checks.append(("new golden == R07 oracle (cols 0..3 full, 4..9 bypass)",
                   planes_equal(new, r07)))
    checks.append(("new golden != no-R07 oracle", not planes_equal(new, no_r07)))
    checks.append(("old golden == neutral oracle (full == bypass)", planes_equal(old, neutral_old)))
    checks.append(("old golden != new golden", not planes_equal(old, new)))

    # Column-wise Y classification: for each column, does the new golden Y
    # equal the full-trim or bypass-trim oracle Y?  (U/V mix columns through
    # the chroma downsampler, so only Y is column-separable.)
    cols = []
    for c in range(w):
        full_col = bool(np.array_equal(new[0][:, c], full_yuv[0][:, c]))
        bypass_col = bool(np.array_equal(new[0][:, c], neutral_yuv[0][:, c]))
        cols.append({"col": c, "full": full_col, "bypass": bypass_col})
    checks.append(("Y columns 0..3 full and 4..9 bypass",
                   all(r["full"] for r in cols[:4]) and
                   all(r["bypass"] for r in cols[4:])))

    # Number of changed Y/U/V samples between the old and new golden.
    diff_samples = sum(int(np.count_nonzero(a != b)) for a, b in zip(old, new))
    # New golden vs no-R07 oracle: differing columns in Y, and all planes.
    diff_cols = [c for c in range(w)
                 if not np.array_equal(new[0][:, c], no_r07[0][:, c])]
    diff_planes = [int(np.count_nonzero(a != b)) for a, b in zip(new, no_r07)]

    ok = all(v for _, v in checks) and diff_cols == [4, 5, 6, 7, 8, 9]
    print("R07 no-L5 golden verification (10x6, pad=6, R=0):")
    for name, val in checks:
        print("  %-58s %s" % (name, "PASS" if val else "FAIL"))
    print("  columns differing from the no-R07 oracle (Y): %s" % diff_cols)
    print("  samples differing from the no-R07 oracle (Y/U/V): %s" % diff_planes)
    print("  samples differing old golden vs new golden (Y/U/V): %d" % diff_samples)
    print("  per-column Y classification (full / bypass):")
    for row in cols:
        print("    col %d: full=%-5s bypass=%-5s" %
              (row["col"], row["full"], row["bypass"]))
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
