#!/usr/bin/env python3
"""Generate kernel A/B/LUT test vectors and Python expected values."""
from __future__ import annotations
import json
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (P1, ROOT, read_tiff, build_params)  # noqa: E402
sys.path.insert(0, str(ROOT / "cm_offline_reverse/python"))
from cm_offline_input_exact import rgb16_to_ipt  # noqa: E402
from cm_offline_tone_exact import tone_ipt  # noqa: E402
from cm29_lut import load_lut, sample_lut  # noqa: E402

DATA = P1 / "data"
DATA.mkdir(parents=True, exist_ok=True)


def hexbits(a):
    return format(int(np.float32(a).view(np.uint32)), "08x")


def main():
    rng = np.random.default_rng(20261223)
    sets = {}

    def rows(path):
        img = read_tiff(ROOT / "work" / path)
        assert np.array_equal(img, np.broadcast_to(img[:, :1, :], img.shape))
        return img[:, 0, :].copy()

    sets["ramp"] = rows("cmtest/vramp.tif")
    sets["patcolors"] = rows("reverse_lut/patcolors.tif")
    sets["satcolors"] = rows("reverse_lut/satcolors.tif")
    sets["newcases"] = read_tiff(ROOT / "work/v1_2/p0_3b_input/inputs/newcases.tif").reshape(-1, 3)
    sets["review"] = read_tiff(ROOT / "work/v1_2/p0_3b_review/inputs/review_cases.tif").reshape(-1, 3)
    sets["neutral_all"] = np.repeat(np.arange(65536, dtype=np.uint16)[:, None], 3, axis=1)
    boundary = np.array([
        [0, 0, 0], [1, 1, 1], [65535, 65535, 65535], [65534, 65534, 65534],
        [65535, 65535, 0], [0, 65535, 65535], [65535, 0, 65535],
        [65535, 0, 0], [0, 65535, 0], [0, 0, 65535],
        [1, 0, 0], [0, 1, 0], [0, 0, 1],
        [32768, 32768, 32768], [16384, 32768, 49152], [49152, 16384, 32768],
        [6000, 6000, 6000], [45000, 12000, 30000], [1098, 1098, 1098],
        [40000, 10000, 10000], [10000, 40000, 10000], [10000, 10000, 40000],
    ], dtype=np.uint16)
    sets["boundary"] = boundary
    sets["random"] = rng.integers(0, 65536, size=(20000, 3), dtype=np.uint16)

    order = ["ramp", "patcolors", "satcolors", "newcases", "review", "neutral_all",
             "boundary", "random"]
    pixels = np.concatenate([sets[k] for k in order], axis=0)
    ranges = {}
    off = 0
    for k in order:
        ranges[k] = [off, off + len(sets[k])]
        off += len(sets[k])
    meta = {"order": order, "ranges": ranges, "total": int(len(pixels))}

    # Kernel A reference (scalar Python model).
    ipt = np.empty((len(pixels), 3), dtype=np.float32)
    for i, (r, g, b) in enumerate(pixels):
        ipt[i] = rgb16_to_ipt((int(r), int(g), int(b)))
    with open(DATA / "kernel_a_in.txt", "w") as f:
        for r, g, b in pixels:
            f.write(f"{int(r)} {int(g)} {int(b)}\n")
    with open(DATA / "kernel_a_py.txt", "w") as f:
        for I, P, T in ipt:
            f.write(f"{hexbits(I)} {hexbits(P)} {hexbits(T)}\n")
    np.save(DATA / "kernel_a_ipt.npy", ipt)
    json.dump(meta, open(DATA / "kernel_a_sets.json", "w"), indent=1)

    # Kernel B reference for several XMLs; input = all pre-tone IPT values.
    with open(DATA / "kernel_b_in.txt", "w") as f:
        for I, P, T in ipt:
            f.write(f"{hexbits(I)} {hexbits(P)} {hexbits(T)}\n")
    xmls = [
        ("neutral", "cmtest/neutral_cm29_v205.xml"),
        ("field6", "cmtest/field_6.xml"),
        ("field7", "cmtest/field_7.xml"),
        ("field3", "cmtest/field_3.xml"),
        ("lift_gamma", "cmtest/t_lift_gamma.xml"),
        ("lift", "reverse_tone/t3.xml"),
        ("gain", "reverse_tone/t4.xml"),
        ("gamma", "reverse_tone/t5.xml"),
        ("l1_alt", "reverse_meta/meta/xml/cm29_l1_alt.xml"),
        ("l1_alt2", "reverse_meta/meta/xml/cm29_l1_alt2.xml"),
        ("md4000", "reverse_meta/meta/xml/cm29_md4000.xml"),
    ]
    bmeta = {"xmls": [], "n": int(len(pixels))}
    for label, rel in xmls:
        p, _ = build_params(rel)
        Il, Ps, Ts = tone_ipt(ipt, p)
        with open(DATA / f"kernel_b_{label}_py.txt", "w") as f:
            for i in range(len(pixels)):
                f.write(f"{hexbits(Il[i])} {hexbits(Ps[i])} {hexbits(Ts[i])}\n")
        bmeta["xmls"].append({"label": label, "xml": rel, "n": int(len(pixels))})
    json.dump(bmeta, open(DATA / "kernel_b_sets.json", "w"), indent=1)

    # LUT sampler: use tone outputs (neutral + field6) for the ramp/patch/64x64
    # sets, plus a coordinate boundary grid and random coordinates.
    lut, hdr = load_lut()
    p_neu, _ = build_params("cmtest/neutral_cm29_v205.xml")
    p_f6, _ = build_params("cmtest/field_6.xml")
    Il, Ps, Ts = tone_ipt(ipt, p_neu)
    Il6, Ps6, Ts6 = tone_ipt(ipt, p_f6)
    # Take a manageable subset: all sets except neutral_all/random, plus 2000 random.
    idx = np.concatenate([np.arange(ranges[k][0], ranges[k][1]) for k in
                          ["ramp", "patcolors", "satcolors", "newcases", "review", "boundary"]])
    idx = np.concatenate([idx, rng.integers(ranges["random"][0], ranges["random"][1], 2000)])
    coords = np.stack([Il[idx], Ps[idx], Ts[idx]], axis=1)
    coords = np.concatenate([coords,
                             np.stack([Il6[idx], Ps6[idx], Ts6[idx]], axis=1)], axis=0)
    # coordinate boundary grid
    i_vals = [0.0, 0.01, 0.015076143681142613, 0.1, 0.25, 0.5,
              0.5080721457564012, 0.9, 1.0]
    pt_vals = [-100.0, -40.0, -33.0, -32.0, -31.5, -16.0, -1.0, -0.5, 0.0, 0.5, 1.0,
               16.0, 31.5, 32.0, 33.0, 40.0, 100.0]
    grid = []
    for iv in i_vals:
        for pv in pt_vals:
            for tv in pt_vals:
                grid.append((iv, pv, tv))
    grid = np.array(grid, dtype=np.float32)
    coords = np.concatenate([coords, grid], axis=0)
    coords = np.concatenate([coords, rng.uniform(-1.0, 1.0, size=(2000, 3)).astype(np.float32)],
                             axis=0)
    with open(DATA / "lut_in.txt", "w") as f:
        for I, P, T in coords:
            f.write(f"{hexbits(I)} {hexbits(P)} {hexbits(T)}\n")
    with open(DATA / "lut_py.txt", "w") as f:
        for I, P, T in coords:
            rgb = sample_lut(lut, float(I), float(P), float(T))
            f.write(f"{int(rgb[0])} {int(rgb[1])} {int(rgb[2])}\n")
    json.dump({"n": int(len(coords)), "note": "tone outputs (neutral+field6) for ramp/patches/"
               "64x64/boundary + 2000 random, coordinate grid, 2000 random coords"},
              open(DATA / "lut_sets.json", "w"), indent=1)
    print("pixels", len(pixels), "lut coords", len(coords))


if __name__ == "__main__":
    main()
