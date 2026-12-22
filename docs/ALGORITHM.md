# CM 2.9 display mapping in DVTrim 1.1.0

This is a description of DVTrim, not a Dolby specification. The comparison target is `dee_dv_renderer --target sdr_100_10`. See [experimental decisions](V1_1_DECISIONS.md) and [open discrepancies](V1_1_ISSUES.md).

## One timeline per clip

The Rust bridge decodes a NAL at a time using `dolby_vision`. C++ resolves metadata before frame requests. Without DM it uses the previous resolved frame. Compressed DM takes the preceding base fields but supplies its own extension blocks. Independent or compressed DM requires L1. The clip and RPU start at index zero. Only the used prefix is validated. A shorter valid RPU extends the final resolved state and produces one warning. This is distinct from a present frame without L2.

For each resolved frame choose exactly one CM 2.9 block with `target_max_pq=2081`. Ignore other targets and L8. Reject duplicates and a used timeline with no 2081 anywhere. A local gap uses neutral trims, not the previous scene's. Without an L5 block clamp positive Offset to neutral; explicit zero margins preserve the raw trim. This distinction does not modify the RPU. No BL/EL reconstruction or reshaping occurs here.

## Tone tables

Normalize source and L1 PQ codes by 4095. The rational base curve is constrained at L1 min, average and max. For its output `p`, the trimmed curve is `max(0, p*slope+offset)^power`, where slope, power and saturation use `code/4096+0.5`, and offset uses `code/4096-0.5`. These are not nit adjustments. The upper spline bound comes from the domain end at 1, not the L1 maximum. When all control points hit the top and the raw black mapping is already at or above it, use that unbounded black mapping for T1 and recompute radial constants. Other unsupported degeneracies return errors.

The corresponding lower bound uses `trimmed(0)`, not `trimmed(L1.min)`. L1 min and max still determine the base curve. `cm29_tables.cpp` builds three 1024-entry float tables and radial constants. A 32 MiB per-clip LRU bounds retained table payload, not total memory. The key includes source PQ endpoints, L1 and effective slope, offset, power and saturation. Concurrent callers share a pending computation. Input matrices, fractional biases and geometry remain per-frame. `ms_weight` and `trim_chroma_weight` are not applied on this path.

## Pixel pipeline

1. Shift Y12 left by four. Upsample U12 and V12 vertically using `(3a+b+2)>>2`; even columns pass through, odd columns use `[22,94,-524,2456,2456,-524,94,22]`, add 2048, shift right 12, clamp to 12 bits and left-align. Extend by edge replication.
2. Use RPU YCC→RGB coefficients divided by 8192 and component biases divided by 4096 **as floats**. Decode PQ, transform RGB→LMS with the RPU coefficients divided by 16384 and the fixed mixing matrix. Use rounded half-precision indices for the LMS transfer table. Transform to IPT and clamp.
3. In the active area, apply the intensity and radial colour mapping. Outside, bypass just this step, not colour conversion. Use full luma coordinates for L5. For width `W >= 8`, right margin `R` becomes `max(R,min(R+((-W) mod 8),8))` for this decision only. This matches the observed trailing vector behaviour; no image pixels are dropped.
4. Convert IPT→LMS′→linear LMS→RGB, clamp to the target, encode BT.1886, convert to limited BT.709 YUV and quantize to 10 bits. The four fixed tables are verified at build time. Explicit fused operations, index truncation and rounding order matter.
5. Downsample chroma across the complete frame, including active-area boundaries. At offsets `-7,-5,-3,-1,0,1,3,5,7` use weights `[11,47,-262,1228,2048,1228,-262,47,11]`, arithmetic shift right 12 and clamp to 0–1023. For rows `2r-5…2r+6` use `[2,6,-16,-30,69,225,225,69,-30,-16,6,2]`, add 256, shift right 9 and clamp. A 12-row ring keeps scratch memory proportional to width.
6. Store all samples as `code10 << 6`. The wrapper tags BT.709 primaries, transfer and matrix, limited range and left chroma siting. It does not dither.

VapourSynth schedules frames. AVX2 processes eight pixels per iteration, with explicit FMA/F16C where available and scalar tails. A scoped guard restores the caller's floating-point environment. Native 12-bit low bits are intentionally used; only inputs representable as 10-bit codes shifted left by two can be compared directly to the 10-bit CLI.
