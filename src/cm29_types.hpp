#pragma once

// DVTrim 1.1 native core, part 1: CM 2.9 dynamic tone mathematics only.
//
// This header is the contract between the future RPU parser, the tone-table
// cache and the colour kernel.  It carries raw, unmodified RPU metadata
// (source PQ endpoints, L1, every CM 2.9 L2 block, L5 active area, matrices
// and input bias) plus the derived CM 2.9 parameter block and the dynamic
// T1/T2/T3 tables.  The four fixed float32 tables (t_pq_in, t_oetf, t_pq_out,
// t_bt1886) are deliberately NOT implemented here; see docs/V1_1_DECISIONS.md
// R08/R13-R15.
//
// Numerical model (matches tests/reference/dee_renderer_cm29.py; the
// binary64 LU solve agrees with numpy to float32 precision on well-conditioned
// inputs, but extreme ill-conditioned systems can differ in the last bits and
// are not claimed bit-exact):
//   * Double-precision CM setup steps reproduce the reference operation order
//     (Python float = binary64).  Products of two binary64 values are rounded
//     once by std::fma(a, b, c) only where the reference writes an explicit
//     multiply-add; elsewhere each operator is rounded separately.  Compile
//     with -ffp-contract=off -fno-fast-math (no FMA contraction, no FTZ/DAZ).
//   * Float32 helpers use std::pow(float, float) (libm powf) and
//     std::pow(double, double) (libm pow) exactly where the reference calls
//     _powf / _powd, including the exact evaluation order of the expressions.
//   * min/max follow the reference _vmin/_vmax (x86 vminps/vmaxps operand
//     order A,B: NaN in either operand yields A) for float32 helpers, and
//     Python's min/max (first argument wins on NaN or signed-zero ties) for
//     the double CM setup.
//   * Python integer powers x**3 and x**2 are evaluated as std::pow(x, 3.0)
//     and std::pow(x, 2.0) (glibc pow), not as x*x*x: the reference result
//     differs from naive multiplication in the last double bit.
//
// All functions report errors by throwing std::invalid_argument (malformed
// or non-finite parameters, invalid source PQ endpoints, degenerate tone
// curve, zero knot spacing, non-finite coefficients).  No silent fallback
// and no epsilon are added anywhere.

#include <array>
#include <cstdint>
#include <string>
#include <vector>

namespace dvtrim::cm29 {

inline constexpr int kToneTableSize = 1024;
inline constexpr std::uint16_t kTargetMaxPq100Nit = 2081;
inline constexpr double kDefaultTminNits = 0.005;
inline constexpr double kDefaultTmaxNits = 100.0;

// ---------------------------------------------------------------------------
// Raw RPU metadata (filled by the RPU parser, never altered by this layer)
// ---------------------------------------------------------------------------

// One CM 2.9 L2 trim block as carried in the bitstream (level 2, 85 bits
// payload for the standard block; reserved bits are consumed by the parser).
struct L2Block {
    std::uint16_t target_max_pq = 0;
    std::uint16_t trim_slope = 2048;
    std::uint16_t trim_offset = 2048;
    std::uint16_t trim_power = 2048;
    std::uint16_t trim_chroma_weight = 2048;
    std::uint16_t trim_saturation_gain = 2048;
    // ms_weight is a 13-bit signed field in the reference parser
    // (values above 4095 are read as value - 8192); inert in CM 2.9 sdr_100_10.
    std::int32_t ms_weight = 2048;
};

// Level 5 active area: offset/top/bottom/left/right in the source luma
// raster (4:2:0).  Per-frame dynamic L5 is used as-is, never auto-cropped
// or clamped (docs/V1_1_DECISIONS.md R01).
struct L5ActiveArea {
    std::uint16_t offset_top = 0;
    std::uint16_t offset_bottom = 0;
    std::uint16_t offset_left = 0;
    std::uint16_t offset_right = 0;
};

// One fully resolved RPU frame.  Everything the colour kernel and the tone
// table builder need from the RPU is here; nothing is derived or cached yet.
struct FrameMetadata {
    std::uint32_t frame_index = 0;              // zero-based, no offset
    bool has_dm = false;                        // vdr_dm_metadata_present_flag
    bool has_l1 = false;                        // Level 1 present in this frame
    bool has_l5 = false;                        // Level 5 present in this frame
    std::uint16_t l1_min_pq = 0;
    std::uint16_t l1_max_pq = 0;
    std::uint16_t l1_avg_pq = 0;
    std::vector<L2Block> l2_blocks;             // raw L2 list in RPU order
    L5ActiveArea l5{};                          // raw L5 geometry (when has_l5)
    std::uint16_t source_min_pq = 7;
    std::uint16_t source_max_pq = 3079;
    std::uint16_t source_diagonal = 42;
    std::array<std::int16_t, 9> ycc_to_rgb_coef{};   // 9 x int16
    std::array<std::uint32_t, 3> ycc_to_rgb_offset{}; // 3 x uint32, /4096 bias
    std::array<std::int16_t, 9> rgb_to_lms_coef{};    // 9 x int16
};

// ---------------------------------------------------------------------------
// Derived CM 2.9 parameter block and tone tables
// ---------------------------------------------------------------------------

// The 13 float32 coefficients of a piecewise cubic (reference _curve_a):
// x0, x1, x2, c0, c1, c2, lin1, lin2, lin3, quad1, cubic1, quad2, cubic2.
using CurveCoefficients = std::array<float, 13>;

// The 0xE8-byte CM tone-parameter block (renderer+0x120cb8).  Field order
// and meaning follow CM29Params in the reference.
struct Cm29Params {
    CurveCoefficients t1_coef{};
    float t2_gamma = 1.0f;
    float t2_tmin = 0.0f;
    float t2_tmax = 0.0f;
    float t2_sc = 0.0f;    // [S+0x0c] b378c0 threshold, 0 on tested configs
    float t2_s10 = 0.0f;   // [S+0x10]
    float t2_s18 = 0.0f;   // [S+0x18] b378c0 early-out threshold
    float t2_sub = 0.0f;   // [S+0x1c]
    CurveCoefficients curve2{};
    float sat_gain = 1.0f;
    float luma_max = 1.0f;
    float luma_min = 1.0f;
    float luma_slope = 0.0f;
    float tone_mul0 = 0.0f;
    float tone_mul1 = 1.0f;
    float chroma_min = 1.0f;
    float chroma_slope = 0.0f;
    float tone_mul2 = 0.0f;
    float pq_tmin = 0.0f;
    float c4095 = 4095.0f;
    float tone_s_off = 0.0f;
    float tone_s_slope = 0.0f;
};

// Dynamic constants regenerated together with T1/T2/T3.
struct ToneConstants {
    float sat_gain = 1.0f;
    float luma_max = 1.0f;
    float luma_min = 1.0f;
    float luma_slope = 0.0f;
    float tone_mul0 = 0.0f;
    float tone_mul1 = 1.0f;
    float chroma_min = 1.0f;
    float chroma_slope = 0.0f;
    float tone_mul2 = 0.0f;
    float pq_tmin = 0.0f;
    float c4095 = 4095.0f;
    float tone_s_off = 0.0f;
    float tone_s_slope = 0.0f;
};

struct ToneTables {
    std::array<float, kToneTableSize> t1{};
    std::array<float, kToneTableSize> t2{};
    std::array<float, kToneTableSize> t3{};
    ToneConstants constants{};
};

// Inputs to the CM setup.  Defaults reproduce the neutral L2 values of the
// reference (all trims 2048) so a frame without an L2 block uses them as-is.
struct TrimInputs {
    std::uint16_t trim_slope = 2048;
    std::uint16_t trim_offset = 2048;
    std::uint16_t trim_power = 2048;
    std::uint16_t trim_chroma_weight = 2048;
    std::uint16_t trim_saturation_gain = 2048;
    std::int32_t ms_weight = 2048;
};

// Select the trim block used for CM 2.9 sdr_100_10: the L2 block whose
// target_max_pq is 2081.  If the local L2 list contains no 2081 block
// (including an empty list), neutral defaults are returned; duplicate 2081
// blocks are rejected.  Frame-level L2 policy checks are left to the upper
// layer; there is no fixed limit on the number of L2 blocks.
//
// Effective trim_offset policy (matches the official renderer):
//   * with an L5 block (frame.has_l5 == true, even if all four L5 offsets
//     are zero) the raw trim_offset is used unchanged;
//   * without an L5 block (frame.has_l5 == false) the effective offset is
//     min(raw trim_offset, 2048): negative offsets (raw < 2048) are unchanged
//     and positive offsets above 2048 clamp to the neutral 2048.
// The raw L2 block and FrameMetadata are never modified; the returned
// TrimInputs carries the effective value so compute_cm_params() and the tone
// cache share the same selection.
TrimInputs select_trims(const FrameMetadata &frame);

// Raw L1 codes as (min, avg, max), the order used by compute_cm_params.
std::array<double, 3> l1_codes(const FrameMetadata &frame);

// L1/L2 -> CM 2.9 parameter block (reference compute_cm_params).
//   l1_codes:   (min_pq, avg_pq, max_pq) in 12-bit PQ codes.
//   source_min_pq / source_max_pq: 0 <= min < max <= 4095.
//   trims:      L2 trim values (neutral defaults when absent).
Cm29Params compute_cm_params(const std::array<double, 3> &l1_codes, double source_min_pq,
                             double source_max_pq, const TrimInputs &trims,
                             double tmin_nits = kDefaultTminNits,
                             double tmax_nits = kDefaultTmaxNits);

// Convenience wrapper using the raw fields of a parsed frame.
Cm29Params compute_cm_params(const FrameMetadata &frame);

// T1/T2/T3 builders from a CM parameter block (reference build_tone_tables).
// T1/T2 validate their parameters once (all finite, t2_tmin < t2_tmax) and
// throw std::invalid_argument rather than emitting non-finite table entries.
std::array<float, kToneTableSize> build_t1(const Cm29Params &params);
std::array<float, kToneTableSize> build_t2(const Cm29Params &params);
std::array<float, kToneTableSize> build_t3();

// Full dynamic table set plus the dynamic tone constants.
ToneTables build_tone_tables(const Cm29Params &params);

// One-call path from raw frame metadata to tables.
ToneTables build_tone_tables(const FrameMetadata &frame);

// The reference CM 2.9 sdr_100_10 constants (exposed for tests and the
// future kernel cache key).
inline constexpr float kInv4095 = 0.00024420026f;  // 0x39800801, _C_INV4095
inline constexpr float kB37X0 = 0.006105006f;      // 0x3bc80c81, _CM_B37_X0
inline constexpr float kB37K = 4.68f;              // 0x4095c28f, _CM_B37_K

}  // namespace dvtrim::cm29
