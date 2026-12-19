# DVTrim algorithm notes

This document summarizes what the code does, stage by stage, so that
reviewers and maintainers can follow the pipeline. It describes the existing
behavior only; the Python module `dv_cm29.py` is the reference and the C++
kernel `src/planes.cpp` plus `src/color.hpp` must produce identical pixels.

## 1. Purpose and scope

DVTrim converts an already FEL-baked HDR clip in YUV420P12, BT.2020
primaries, PQ transfer, limited range, into SDR in YUV420P16, BT.709
primaries, BT.709 transfer, limited range, using Dolby Vision CM 2.9 L1/L2
metadata (tone-mapping curves, trims, and a gamut mapping 3D LUT).

It does not decode video, combine BL/EL layers, run Dolby Vision processing,
or extract metadata. The caller supplies a VapourSynth `VideoNode` and JSON
files; `hdr_to_sdr` / `DVTrim` return a new `VideoNode` and never call
`set_output()`.

## 2. Inputs and metadata

- `clip`: fixed-format `YUV420P12`, even width and height, frame numbers
  aligned with the metadata.
- L1 JSON: array of objects with integer `frame`, `min_pq`, `avg_pq`,
  `max_pq` (0..4095, `min_pq <= avg_pq <= max_pq`), frames strictly
  increasing, non-empty, and at least one record inside the clip range.
- L2 JSON (optional): array of objects with integer `frame`,
  `target_max_pq`, and the five trims `trim_slope`, `trim_offset`,
  `trim_power`, `trim_chroma_weight`, `trim_saturation_gain` (0..4095), plus
  optional signed `ms_weight` (default 2048, range -4095..4095). Duplicate
  `(frame, target_max_pq)` pairs are rejected; several targets per frame are
  allowed. Only rows whose `target_max_pq` equals the 12-bit PQ code of
  `tgt_peak` (2081 for 100 nits) are used. If the L2 file is given but has
  no row for that target, graph construction fails; pass `l2_path=None` for
  neutral trims.
- Frame selection: for frame `n`, the last record with `frame <= n` is
  used. Before the first L1 record the defaults `(0, 819, 2081)` apply;
  before the first L2 record for the target, neutral trims apply.
- Parameter validation happens at graph construction: types, ranges, JSON
  structure, and `0 <= md_min < md_peak <= 10000`, `0 <= tgt_min < tgt_peak
  <= 10000`; `diag_m` and `diag_t` are finite numbers greater than 1.
- The embedded LUT images are verified (size and SHA-256) and validated when
  the LUT is first requested, so malformed embedded data fails early.

## 3. Colour model parameters (CM)

For each distinct `(L1 triplet, trim_slope, trim_offset, trim_power)` the
module computes a parameter set once and caches it (up to 128 entries):

1. Normalize L1 codes to `S = code / 4095`. Convert mastering and target
   luminance limits to PQ code values `SPQ0/1` and `TPQ0/1`.
2. `r = sqrt((TPQ0 + TPQ1) / (SPQ0 + SPQ1))`. If `r < 1`, the slope is
   `sqrt(1/r) * viewFactor` and a mid-tone offset `delta` is derived from
   `S[1]` and the mastering range; otherwise slope is `viewFactor` and
   `delta = 0`. `viewFactor = sqrt(log2(diag_t) / log2(diag_m))`. Rolloff
   is `1/3`, `SoR = Slope / Rolloff`.
3. Target anchor points `TMin`, `TMid`, `TMax` are clamped versions of
   `S - delta` within `[TPQ0, TPQ1]`.
4. A rational tone curve `Y = (c1 + c2 * X) / (1 + c3 * X)` with
   `X = t^SoR` is fitted to the three anchor pairs in double precision. If
   the anchors are not strictly increasing, the linear system is ill
   conditioned, a pole would appear, the fit is not monotone, or the
   residual exceeds `1e-9`, a monotone linear fallback (`c3 = 0`) is used.
5. The user trims map from L2 codes as `slope/4096 + 0.5`, `offset/4096 -
   0.5`, `power/4096 + 0.5`, `chroma_weight/4096 - 0.5`,
   `saturation_gain/4096 + 0.5`. `PreScale = 1`, `PreOff = 0`, clamps
   `[0, 1]`, `HuntGain = 0.5`, `HuntOffset = 1`.
6. A 4096-entry float32 tone table is built by evaluating the curve for
   `t = i / 4095` with the rolloff power, the pre-scale/offset, the user
   slope, offset, and power, and the clamps. `ms_weight` is parsed and
   validated but CM 2.9 multi-scale detail enhancement is not implemented;
   it does not change pixels.

`ChromaWeight` and `SaturationGain` are applied per frame and are excluded
from the cache key, as is `ms_weight`.

## 4. Pixel pipeline

The input frame has three 12-bit planes: full-resolution Y, and U and V at
half resolution in each direction. Out-of-range uint16 samples in these
planes are clamped to 4095.

1. **Chroma upsampling (420 to 444).** U and V are left-justified to 16
   bits (`x16`, folded into the coefficients) and filtered: a 6-tap vertical
   filter produces two output rows per source row, then an 8-tap horizontal
   half-band filter produces two output columns per source column. Edges
   replicate the nearest sample. Results are rounded to uint16.
2. **YUV to RGB.** Limited-range BT.2020 YCbCr (16..235 / 16..240 scaled to
   16 bits) is converted to normalized R, G, B with float32 arithmetic in
   the exact operation order of the reference. Each channel is rounded to
   uint16 (clamp, add 0.5, truncate).
3. **RGB to IPT-like intensity, P, T.** Each RGB code indexes a 65536-entry
   EOTF table (PQ EOTF in nits for code/65535). A 3x3 LMS matrix is applied
   in float32 row order, then the PQ OETF is evaluated by the reference's
   exact bit-level table lookup (`encode` in `color.hpp`, the `dee_pq_oetf_f32`
   replica in Python). The intensity `I`, `P`, and `T` are linear
   combinations of L, M, S in double precision, rounded to float32, and P
   and T receive a `+0.5` then `-0.5` float32 round trip.
4. **Chroma weighting and tone mapping.** `intensity = I + ChromaWeight *
   sqrt(P^2 + T^2)` (float32). The 4096-entry tone table is sampled with
   clamp to `[0, 1]` and linear interpolation. The Hunt adjustment is
   `num/den` with `num = (HuntGain * intensity + HuntOffset) * (mapped /
   intensity)` and `den = HuntGain * mapped + HuntOffset` when `intensity >
   0`; when `intensity <= 0` the right-hand limit is used: gain 2 if mapped
   is positive, otherwise 0. Gain is clamped to `[0.5, 2]` and multiplied by
   `SaturationGain`; P and T are scaled by it. P and T are then limited to
   the LUT range `|c1max|` and mapped into `[0, 64]` cube coordinates using
   the nine range values from the LUT header.
5. **3D LUT gamut mapping.** The cube `(3, 65, 65, 65)` stores output R, G,
   B per channel as `[channel][z][y][x]`. Each channel is trilinearly
   interpolated in float32 with x = tone-mapped intensity (fastest varying
   in memory), y = P, and z = T (slowest varying). The result is clamped to
   `[0, 1]`, multiplied by 65535, and rounded to the nearest even uint16.
6. **RGB to YUV.** BT.709 limited-range Y, Cb, Cr are formed from the uint16
   RGB values in float32 with fixed constants, scaled to Q6 fixed point. A
   9-tap horizontal filter on the even columns and a 12-tap vertical filter
   produce the 4:2:0 chroma planes; the output is YUV420P16, limited range.
   The six fractional bits of the chroma filters are kept in the 16-bit
   output.

The output frame copies timing, SAR, and other source properties, removes
stale `_MasteringDisplay*`, `_ContentLightLevel*`, and `DolbyVision*`
properties, and sets `_Matrix`, `_Transfer`, `_Primaries` to BT.709,
`_Range` to limited, and `_ChromaLocation` to left.

## 5. Native kernel

`src/planes.cpp` exports `convert(w, h, src, dst, strides, tables)` returning
0 on success, -1 for invalid arguments (null pointers, odd or non-positive
size, too-small strides, null tables, unrepresentable width), and -2 for
memory or thread allocation failure. Strides are in uint16 samples, source
Y/U/V followed by destination Y/U/V. `tables` holds nine pointers: EOTF
table, PQ breakpoints, PQ values, slopes, LMS matrix, 3D cube, range values,
tone table, and four per-frame gains (ChromaWeight, HuntGain, HuntOffset,
SaturationGain).

- Work is split into horizontal stripes of chroma rows. Each stripe
  independently upsamples, maps, and horizontally filters the rows it needs,
  including the halo required by its first vertical filter output, then runs
  the vertical chroma filter for its own output rows.
- Per-request scratch memory is one padded row per plane, one scratch row,
  and two 12-row rings. The padded-row size is checked for size_t overflow.
- Worker threads are optional. Under VapourSynth, the default is no extra
  workers because VapourSynth already uses the CPU cores; outside
  VapourSynth the default is `min(8, hardware_concurrency)` total workers.
  `DVTRIM_THREADS` (or `OMP_NUM_THREADS` if the former is unset) overrides
  the count; parsing is strict decimal, invalid text is ignored, values
  above 8 saturate to 8. Extra workers are reserved from a shared quota
  only for frames at least 256 rows high and are returned on every exit
  path, including allocation failure. This keeps concurrent frame requests
  from oversubscribing the machine.
- `DVTrim.py` passes frame pointers and keeps every array owner alive while
  `ctypes` releases the GIL. `rc = -1` raises `ValueError`, `-2` raises
  `MemoryError`, other non-zero codes raise `RuntimeError`.

The kernel is built for AVX2 only, with strict floating point (no fast-math,
no contraction) so that its float32 operation order matches NumPy. See
`docs/BUILD.md`.

## 6. Numerical rules

- All per-pixel arithmetic is float32 in a fixed operation order unless
  double precision is explicitly noted (LMS-to-IPT matrix, tone curve fit).
- Non-finite inputs collapse deterministically through `fmin`/`fmax`; a
  non-finite parameter cannot index out of bounds.
- Division-by-zero cases in the Hunt gain are handled by the right-hand
  limit rule, not by floating-point exceptions.
- Small frames are supported down to 2x2; the first four horizontal chroma
  filter outputs use zero-filled right padding when the width is below 14,
  matching the reference.

## 7. LUT data formats

- `builtin_lut_65.bin`: exactly `3 * 65 * 65 * 65` little-endian float32
  values (3,295,500 bytes), finite, indexed as `[channel][z][y][x]`.
- `lutobj_0x300.bin`: at least 164 bytes (`0x80 + 9 * 4`); nine
  little-endian float32 values at offset `0x80`: `ymin, ymax, yrng, c1min,
  c1max, c1rng, c2min, c2max, c2rng`. All must be finite and the three span
  values (`yrng`, `c1rng`, `c2rng`) positive.

Both files are fixed data embedded into the native library at build time
(see `docs/BUILD.md`); the runtime reads them from read-only memory after
verifying their size and SHA-256, never from disk. They are tracked in git
and included in the source package; compiling the project or having L1/L2
metadata cannot regenerate them. The tone LUT is different: it is a
4096-entry table built in memory at runtime by `build_tone_lut` in
`dv_cm29.py` from the CM parameters and is not a file. See `NOTICE.md` for
the separate LUT authorization notice and the project status statement (this
is an unofficial, independent project, developed with AI, not validated
against official reference output, with no certification claim).
