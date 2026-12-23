#!/usr/bin/env python3
"""P0-5 probe: the horizontal chroma clamp in 1.1.0 is not a no-op."""
import numpy as np


def horizontal_raw(a):
    """Raw horizontal 9-tap accumulator (before clamp) from the 1.1.0 coefficients."""
    h, w = a.shape
    cw = w // 2
    up = np.pad(a, ((0, 0), (8, 8)), mode="edge")
    base = 2 * np.arange(cw) + 8
    acc = np.zeros((h, cw), dtype=np.int64)
    for wt, o in zip([11, 47, -262, 1228, 2048, 1228, -262, 47, 11],
                     [-7, -5, -3, -1, 0, 1, 3, 5, 7]):
        acc += wt * up[:, base + o]
    return acc


def main():
    # A pattern that drives the horizontal 9-tap past the 10-bit limits: a
    # 2-column-wide full-scale spike with values 1023 next to zeros.
    a = np.zeros((8, 64), dtype=np.int64)
    a[:, 10:12] = 1023
    a[:, 50:52] = 1023
    acc = horizontal_raw(a)
    print("pattern: full-scale 2-column spikes")
    print("raw horizontal >>12 min/max:", int((acc >> 12).min()), int((acc >> 12).max()))
    print("samples outside [0,1023]:", int(np.sum((acc >> 12 < 0) | (acc >> 12 > 1023))),
          "of", acc.size)
    rng = np.random.default_rng(1)
    r = rng.integers(0, 1024, size=(64, 64), dtype=np.int64)
    acc2 = horizontal_raw(r)
    print("random plane: min/max", int((acc2 >> 12).min()), int((acc2 >> 12).max()),
          "clamped samples", int(np.sum((acc2 >> 12 < 0) | (acc2 >> 12 > 1023))),
          "of", acc2.size)


if __name__ == "__main__":
    main()
