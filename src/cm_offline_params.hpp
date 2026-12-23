#pragma once

// DVTrim 1.2.0 offline core: CM 2.9 parameter builder.
//
// Builds the 32-float CM29Params block that the cm_offline CM 2.9 target-1
// pipeline consumes.  The mapping is the one validated by P0-2 / P1-B1:
//   * L1: 12-bit PQ codes -> float32(code / 4095), kept as double for the
//     base-curve solve.
//   * source range: source_min_pq / source_max_pq -> float32(code / 4095).
//   * trims: 12-bit codes -> slope/offset/power/chroma_weight/edge_weight
//     (double formula, written as float32).  The L5-dependent DEE "no L5
//     offset clamp" is NOT applied: cm_offline uses the raw trim codes.
//   * target range: PQ OETF of 0.005 / 100 nits (fixed target 1).
//   * base curve: sourceMid clamp, r/sor/delta, target points, double 3x3
//     rational solve.
//
// Invalid L1 or source ranges throw std::invalid_argument; the caller adds
// the frame number.
//
// The struct layout is the cm_offline CM29Params layout (128 bytes, 32
// float32) from P1_design.md section 4.1.

#include <cstdint>

namespace dvtrim::offline {

struct Cm29Params {
    float target_min = 0.0f, target_mid = 0.0f, target_max = 0.0f;
    float target_min_pq = 0.0f, target_max_pq = 0.0f;
    float source_min = 0.0f, source_mid = 0.0f, source_max = 0.0f;
    float source_min2 = 0.0f, source_mid2 = 0.0f, source_max2 = 0.0f;
    float slope_min = 0.0f, slope_mid = 0.0f, slope_max = 0.0f;
    float sor = 0.0f, c1 = 0.0f, c2 = 0.0f, c3 = 0.0f;
    float slope = 1.0f, offset = 0.0f, power = 1.0f;
    float chroma_weight = 0.0f, edge_weight = 1.0f;
    float field_5c = 4.0f;
    float ms_weight = 0.0f;
    float field_64 = 0.5f;
    float reserved[6] = {};
};
static_assert(sizeof(Cm29Params) == 128, "offline Cm29Params layout");

// Inputs to the builder: raw RPU metadata in 12-bit code form.
struct ParamsInput {
    std::uint16_t l1_min_pq = 0;   // L1 min_pq code
    std::uint16_t l1_avg_pq = 0;   // L1 avg_pq code
    std::uint16_t l1_max_pq = 0;   // L1 max_pq code
    std::uint16_t source_min_pq = 7;
    std::uint16_t source_max_pq = 3079;
    // L2 / L8 trim codes (neutral = 2048).
    std::uint16_t trim_slope = 2048;
    std::uint16_t trim_offset = 2048;
    std::uint16_t trim_power = 2048;
    std::uint16_t trim_chroma_weight = 2048;
    std::uint16_t trim_saturation_gain = 2048;
    std::int32_t ms_weight = 2048;  // L2 13-bit signed / L8 12-bit unsigned
};

// PQ OETF (ST.2084) nits -> code, double precision (cm29_params.pq_oetf_nits).
double pq_oetf_nits(double nits);

// Build CM29Params.  Throws std::invalid_argument on invalid input:
// L1 codes outside 0..4095, non-monotonic L1 (min <= avg <= max), source
// range not 0 <= min < max <= 4095, trim codes outside 0..4095 or ms_weight
// outside [-4096, 4095].
Cm29Params build_cm29_params(const ParamsInput &in);

struct OfflineFrameMeta;  // cm_offline_meta.hpp

// Convenience overload: uses the frame's L1, source PQ range and selected
// trim.  The selected trim is neutral when no usable L2/L8 block was chosen.
Cm29Params build_cm29_params(const OfflineFrameMeta &frame);

// Neutral-trim variant for the L5 bypass: same base curve (L1/source/target)
// as `frame`, but slope=1, offset=0, power=1, chroma_weight=0, edge_weight=1.
Cm29Params build_bypass_params(const OfflineFrameMeta &frame);

}  // namespace dvtrim::offline
