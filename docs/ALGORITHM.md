# CM 2.9 display mapping in DVTrim 1.2.2

DVTrim reads the RPU once and builds a timeline of display metadata. When
VapourSynth requests a frame, DVTrim looks up that frame's parameters, maps
the picture to SDR and returns a YUV420P16 frame. Frames can arrive in any
order. This guide describes DVTrim's implementation, not a Dolby specification.

## Choosing an engine

- **cm_offline** (default): the cm_offline 6.0.0-alpha1 CM 2.9 target-1 path
  (100-nit BT.709 / BT.1886, 65³ LUT). It is selected by `dvt_create()`,
  `dvt_create_ex(engine = DVT_ENGINE_CM_OFFLINE)` and
  `DVTrim(clip, rpu, engine="cm_offline")`.
- **DEE** (legacy): use `DVTrim(..., engine="dee")` or select `DVT_ENGINE_DEE`
  in `dvt_create_ex` to reproduce the 1.1.0 behaviour. See [the DEE
  section](#dee-legacy-engine-110) for the differences.

The comparison with external cm_offline output stops at RGB16. DVTrim handles
the final conversion to YUV420 itself. See [validation scope](#validation-scope).

## Native VapourSynth filter and threads

The default path is a native VapourSynth 4 filter in the same shared library
(`src/dvtrim_vs.cpp`, plugin identifier `com.dvtrim`, namespace `dvtrim`,
function `DVTrim`). The Python wrapper loads it with `core.std.LoadPlugin` and
calls `core.dvtrim.DVTrim(clip=..., rpu=..., engine=...)`; the argument
signature is `clip:vnode;rpu:data;engine:data:opt;` and the output is
`clip:vnode;`. The filter reuses the C ABI below and applies the same frame
property policy as the wrapper.

The filter is registered with `fmParallel` and requests only input frame `n`.
`getFrame` calls `dvt_render` directly with plane pointers and byte strides; it
does not call Python and takes no global lock. `dvt_clip` is immutable after
creation, and each frame is rendered independently from its own frame number,
so VapourSynth may run any number of frames concurrently. Warnings are
produced during creation only; the filter forwards them to the VapourSynth log.

The ctypes/`ModifyFrame` path in `DVTrim.py` remains only as a compatibility
fallback when the plugin cannot be loaded or the running core has no
`add_log_handler` to capture plugin warnings. It produces the same frames and
warnings but calls back into Python for each frame.

## One timeline per clip

The RPU is parsed once when the clip is created; rendering is read-only and may
run concurrently. Video frame zero maps to RPU frame zero. The RPU is read
through the libdovi bridge v2 (all L2 and L8 blocks in bitstream order, plus the
per-frame matrices, L1, L5 and source PQ). Only the active prefix
`min(NALs, video_frames)` is parsed; errors in a longer tail are ignored. NALs
are referenced from the file buffer without copying each payload. Bytes before
the first Annex B start code must be zero padding; non-zero data is an
`RPU frame 0` error and never promotes the next record.

- A shorter valid RPU extends the last fully resolved metadata (including L5)
  over the remaining frames and emits one clip-level `SHORT_RPU` warning. It
  does not repeat the last picture.
- A frame without DM inherits the previous fully resolved frame (base fields and
  extension blocks). Compressed DM inherits the preceding base fields and uses
  its own extension blocks. Independent DM and compressed DM require L1.
- First frame without DM, compressed DM without a previous frame, missing L1,
  empty NALs and CRC/parse errors in the used prefix are errors with the 1.1.0
  wording (`RPU frame N: ...`).
- L5 is taken as supplied per frame. The geometry, empty-active-area error and
  the R07 right-edge tail follow 1.1.0, including R07 without an L5 block.

## How cm_offline selects a trim

For each resolved frame:

1. **Any L2 block disables L8 for that frame** (including L2 blocks with
   non-whitelisted targets).
2. L2 recognises only `target_max_pq` **2081, 2851 and 3079** (TID 1, 28 and 49).
   Priority is TID 1 > TID 28 > TID 49; among blocks of the selected TID the
   last one wins. Its six trim fields map 1:1:
   `slope = code/4096 + 0.5`, `offset = code/4096 - 0.5`,
   `power = code/4096 + 0.5`, `chromaWeight = (chroma - 2048)/4096`,
   `edgeWeight = 1 + (saturation - 2048)/4096`; `ms_weight` is inert on the
   CM 2.9 SDR target.
3. **Any non-whitelisted L2 target emits `L2_UNKNOWN_TARGET`**, even when a
   known target wins in the same frame. Non-whitelisted targets are never used
   for trim; if no known L2 exists the frame uses a neutral trim (L8 remains
   disabled). This is an intentional deviation from cm_offline, which may use
   or interpolate non-standard L2 targets.
4. **Without any L2 block**, the first L8 block in RPU bitstream order locks the
   selection: the last block with that TID wins, and its six trim fields are
   used 1:1 for any TID (TID 16/27/37/42/48 included). L8 mid/clip/vectors are
   ignored. L8 blocks are not sorted; bitstream order is authoritative.
5. **Without L2 and L8** the trim is neutral.

Missing, duplicate, fallback and unknown-target conditions are warnings, never
errors; the 1.1.0 "no effective 2081" and "duplicate 2081" errors are removed
from this engine. Warnings never change rendering.

Warning codes 1–16 and their fields are defined in `src/cm29_api.h`
(`dvt_warning_event`, 72 B). Modes are aggregate (default), per-frame, verbose
(adds codes 9, 12, 13, 14 and 15) and none; per-frame and none are mutually
exclusive. Events are delivered synchronously inside `dvt_create_ex`; the
message pointer is valid only during the callback. `dvt_create()` keeps the old
`dvt_warning` callback, which receives the short-RPU warning only (1.1.0 text);
metadata warnings are available only through `dvt_create_ex`. The Python wrapper
uses `dvt_create_ex` in aggregate mode and re-emits the events with
`warnings.warn` after creation returns. On the native plugin path the events are
first forwarded to the VapourSynth log and captured by the wrapper's
`core.add_log_handler`; the fallback emits them directly.

## cm_offline parameters

`CM29Params` (128 B, 32 float32 fields) is built per frame from the 12-bit
metadata codes:

- Raw L1: `float32(code/4095)` for min, average and max.
- `sourceMin` / `sourceMax` are the raw L1 minimum and maximum; `sourceMid` is
  the raw average clamped to the middle 50 % of that range
  (`min + 0.25·range ≤ sourceMid ≤ min + 0.75·range`). Source PQ anchors are
  `source_min_pq/4095` and `source_max_pq/4095`; target PQ anchors are
  `PQ(0.005)` and `PQ(100)`.
- With `r = sqrt((tpq0+tpq1)/(spq0+spq1))`:
  `sor = 3·sqrt(1/r)`, `delta = 2·((sourceMid−spq0)/(spq1−spq0))·(1−r)·sourceMid`
  (both for `r < 1`, otherwise `sor = 3`, `delta = 0`), then
  `targetMin = max(tpq0, sourceMin−delta)`,
  `targetMax = max(tpq0, min(tpq1, sourceMax−delta))`,
  `targetMid = clamp(sourceMid−delta, targetMin, targetMax)`.
- `c1`, `c2`, `c3` solve `(c1 + c2·X)/(1 + c3·X) = T³` with
  `X = S^sor` at the three source anchors, in double precision; results are
  stored as float32.
- The L2/L8 trim gives `slope`, `offset`, `power`, `chromaWeight`, `edgeWeight`.
- The `targetMax` stored in `CM29Params` is **not** the tone P/T scale
  threshold; kernel B uses the LUT tone-domain `pt_max` instead.

## cm_offline pixel pipeline

1. **YUV420P12 → 4:4:4** (1.1.0 integer stages). Luma is shifted left by four.
   Chroma is upsampled vertically with `(3a+b+2)>>2` and horizontally with the
   8-tap filter `[22,94,−524,2456,2456,−524,94,22]`, `+2048 >> 12`, clamped to
   12 bits and left-aligned; edges replicate. This stage is scalar.
2. **4:4:4 → RGB16** (DVTrim input convention). Use the RPU `ycc_to_rgb`
   coefficients (`/8192`) and offsets (`/4096`) as float32; normalise
   `(R − 0)·f32(1/65535)`, clamp to `[0, 1.5]`, then
   `trunc(R·65535 + 0.5)` to RGB16. This is DVTrim's own input convention; it is
   not cm_offline's input stage.
3. **Kernel A: RGB16 → pre-tone IPT.** `r = code/65535`. PQ decode uses LUT0
   (index `v·930.909`, `v > 1.1 → 1024`, `v ≤ floor → 0`, truncate, clamp the
   index to `[0, 930]` and FMA interpolation). The reachable domain
   (`rgb16/65535 ≤ 1.0`) gives `i ≤ 930`; the clamp keeps the defensive
   `v > 1.0` paths inside the 932-entry table. RGB→XYZ→Dolby LMS uses the fixed BT.2020 / Dolby
   matrices (RPU `rgb_to_lms` is **not** used by this engine); the M channel is
   deliberately not fused and the S→L→M accumulation order is fixed. The
   nonlinearity uses LUT1 and LUT2 with the kernel-A `fast_ln`; the
   `frac(u) ≤ 1e-4` or `frac(u) ≥ 0.9999` fallback returns `z0`, otherwise the
   LUT2 inversion branch is selected. The IPT matrix is pre-multiplied by
   `1/930.909`. Kernel A does not clamp P/T.
4. **Kernel B: tone and chroma.** `rad = sqrt(fma(T,T,P·P))`,
   `I_adj = fma(chromaWeight, rad, I)`. The base curve uses
   `clamp(I_adj, 0, 1)`; the chroma gain uses the **unclamped** `I_adj`.
   `x = fast_pow(tone_in, sor)`,
   `rat = fma(c2,x,c1)/fma(c3,x,1)`, `rat = max(rat,0)`, `z = fast_cbrt(rat)`,
   `y = max(fma(z,slope,offset), 0)`, and `If = fast_pow(y, power)` is evaluated
   unconditionally (also when `power == 1`). The chroma gain is
   `s = clamp(num/den, 0.5, 2)·edgeWeight` with
   `num = fma(0.5·I_adj, If, If)`, `den = fma(0.5·If, I_adj, I_adj)` (floored
   at a small epsilon). `Pg = s·P`, `Tg = s·T`, `m = max(|Pg|, |Tg|)`; the P/T
   scale is `62.983181` when `m ≤ pt_max`, otherwise `32/max(m, epsilon)`;
   P/T are clamped to ±32 and `Il = clamp(If, i_min, i_max)`.
5. **65³ LUT.** Layout `[channel][T][P][I]`, 65 samples per axis; T and P are
   clamped to ±32, I to the LUT tone domain. Trilinear interpolation runs
   T→P→I; the R/G and B channels use different FMA operand orders. The output
   is `trunc(max(0,v)·65535 + 0.5)` (two-step rounding, not a fused FMA) to
   RGB16.
6. **RGB16 → 10-bit YUV 4:4:4.** `f32(rgb16)·f32(1023/65535)` (one float32
   multiply), the 1.1.0 BT.709 limited RGB→YUV matrix and offsets (bit-identical
   constants embedded in the offline data), clamp to `[0, 1023]`, then
   `trunc(x + 0.5)`.
7. **4:2:0 chroma downsample** (1.1.0). Horizontal 9-tap
   `[11,47,−262,1228,2048,1228,−262,47,11]` with `>> 12`; vertical 12-tap
   `[2,6,−16,−30,69,225,225,69,−30,−16,6,2]` with `+256 >> 9`. Both clamp to
   10 bits and replicate edges. Downsampling covers the complete frame,
   including L5 active-area boundaries.
8. **Store** `code10 << 6` as YUV420P16. The low six bits are zero; there is no
   dithering or range expansion.

The wrapper tags BT.709 primaries, transfer and matrix, limited range and left
chroma siting, and clears stale HDR/HDR10+/Dolby Vision properties.

## L5

The active rectangle is taken from L5 as supplied; the geometry, empty-area
error and the R07 right-edge tail follow 1.1.0 (`right_eff` widens the bypass
tail to `max(R, min(R + pad, 8))` for widths ≥ 8, `pad = (−W) mod 8`, without
dropping pixels). Inside the active area the full frame parameters are used.
Outside it, the trim is replaced by a **neutral trim** (`slope = 1`, `offset =
0`, `power = 1`, `chromaWeight = 0`, `edgeWeight = 1`) while the base rational
curve and the 65³ LUT still run. This differs from DEE, which bypasses its intensity/radial tone step outside
L5 (colour conversion still runs). The empty-active-area error is raised before any output
is written.

R07 is applied for every frame with width ≥ 8, exactly as in 1.1.0: `R` is the
raw right offset, or 0 when the frame has no L5 block, and the last
`max(R, min(R + pad, 8))` columns are bypassed. `has_l5 == false` therefore
ignores the L5 offsets (top/bottom/left = 0) but still bypasses the R07 tail.
An all-zero L5 block is equivalent to no L5 block under cm_offline because
this engine has no DEE-style clamp of a positive trim offset when L5 is
absent; P0-6's `rv_l2_lift04_l5` and `rv_l2_lift04_nol5` both match the same
reference at 0 LSB. (In DEE, explicit zero margins are not always equivalent to omitting
L5: removing L5 can change positive-offset behaviour; see the DEE section.)
Chroma downsampling still crosses the active-area boundary.

## Kernels and parity

The offline row kernels have AVX2 implementations (kernel A, kernel B, the 65³
LUT sampler with `_mm256_i32gather_ps`, the YUV→RGB16 and RGB16→YUV rows, and a
fused core row): eight pixels per iteration with a scalar tail. They are the
default (`opts == NULL` / `KernelMode::Default`). `opts->kernel == 0`
(`DVT_KERNEL_SCALAR`) selects the scalar reference kernels. Both paths are
bit-exact: 0 ULP per stage and 0 LSB for RGB16 and YUV output. No approximate
instructions are used; all non-FMA operations stay separate
(`-ffp-contract=off`, `-fno-fast-math`; MSVC `/fp:precise`). The offline scalar
translation units also compile with `-mfma`, so `std::fma` is the single-rounding
hardware FMA. L5 row segmentation, the 1.1.0 integer chroma up/downsample stages
and the final `<< 6` remain scalar.

The library is built with AVX2/FMA (`-mavx2 -mfma`; AVX-512 is disabled) and
has no CPUID runtime fallback, so the default path requires an AVX2+FMA CPU.
The offline AVX2 translation unit is compiled with `-mf16c` but emits **no
F16C instructions** (disassembly: 0 `vcvtps2ph`/`vcvtph2ps`); F16C is used only
by the DEE AVX2 translation unit. The 1.1.0 DEE colour row has its own CPUID
check (AVX2+FMA+F16C) with a scalar fallback, but the cm29 scalar translation
units still contain AVX2 instructions, so that is not a non-AVX2 portable path.
`DVT_KERNEL_SCALAR` selects a scalar reference kernel, not a non-AVX2 CPU path.

## DEE legacy engine (1.1.0)

`engine="dee"` / `DVT_ENGINE_DEE` keeps the 1.1.0 math and metadata policy:

- L2 selection recognises only `target_max_pq = 2081`; duplicates and a timeline
  without any 2081 are errors; L8 is ignored. `select_trims` clamps positive
  offsets when no L5 block is present.
- Tone tables T1/T2/T3 are built from the four fixed CM 2.9 tables. The pixel
  path is 1.1.0: integer chroma upsample, RPU `ycc_to_rgb` and `rgb_to_lms`,
  PQ decode, LMS transfer, IPT, DEE tone/colour mapping with a 32 MiB per-clip
  table cache, BT.1886 encoding, BT.709 limited 10-bit quantization, 4:2:0
  downsampling and `<< 6`. Outside L5, DEE bypasses its intensity/radial tone step (not colour
  conversion) rather than using a neutral trim.
- The official color-patches MD5 (`17833e085b47bfb2c5329f8ebd06c5a4`) applies to
  this engine only.
- `dvt_create_ex(engine = DEE)` emits only the short-RPU warning; the old
  `dvt_create()` callback has the same short-RPU-only contract.

## Validation scope

The P0-6 comparison used XML reconstructed from the RPU, so DVTrim and the
reference renderer saw the same quantized parameters. Using the original XML
instead can change the result: writing decimal values into a 12-bit RPU loses
precision. The scalar and AVX2 paths matched the reference RGB16 samples in
all 43 accepted cases. The comparison excluded 26 cases with unsupported L2
targets and does not cover every possible combination of L1 and source levels.

For the final YUV output, the tests compare DVTrim's two kernels and check
frame layout, chroma sampling and active-area handling. Agreement between the
kernels does not establish equivalence with an external YUV renderer. See the
[build guide](BUILD.md) to run the tests or [known limitations](V1_2_ISSUES.md)
for more detail in Chinese.
