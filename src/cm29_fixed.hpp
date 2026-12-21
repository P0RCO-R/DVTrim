#pragma once

// DVTrim 1.1 native core: fixed CM 2.9 sdr_100_10 kernel data (R08/R14).
//
// FixedTables carries only the values that are identical for every RPU of the
// target path (all five captured kernel objects agree bit-for-bit):
//   * the four fixed float32 tables t_pq_in, t_oetf, t_pq_out, t_bt1886
//     (verified at generation time by length and SHA-256, R08);
//   * the four fixed 3x3 matrices lms_to_ipt, ipt_to_lms, lms_to_rgb,
//     rgb_to_yuv (row-major, reference KernelTables.from_kobj layout);
//   * the fixed scalar constants of the colour kernel.
//
// Deliberately absent (dynamic, per frame / per RPU):
//   * ycc_to_rgb, rgb_to_lms and the ycc_to_rgb input offsets y_off/u_off/v_off
//     (R11: matrices and bias must follow the frame);
//   * the tone-map constants regenerated with T1/T2/T3 (sat_gain, luma_*,
//     chroma_*, tone_mul*, pq_tmin, c4095, tone_s_off, tone_s_slope): those
//     live in ToneTables::constants (cm29_types.hpp) and are never duplicated
//     here;
//   * the dynamic T1/T2/T3 tables.
//
// The implementation (cm29_fixed_data.cpp) is generated at build time by
// scripts/gen_cm29_fixed.py from a user-supplied kernel-object dump; no table
// image is stored in the repository.  Member names, types and shapes match
// the Python reference KernelTables members (c dict keys become Scalars
// fields, the four integer constants are compile-time fields).

#include <array>
#include <cstddef>
#include <cstdint>

namespace dvtrim::cm29 {

inline constexpr std::size_t kFixedPqInSize = 16384;
inline constexpr std::size_t kFixedOetfSize = 32768;
inline constexpr std::size_t kFixedPqOutSize = 16384;
inline constexpr std::size_t kFixedBt1886Size = 16384;

struct FixedTables {
    // Fixed 1024-entry / 16384-entry / 32768-entry float32 lookup tables.
    // Bit patterns are preserved exactly (including the t_oetf NaN at index
    // 15872 and the zero segments of OETF; never compared with ==).
    std::array<float, kFixedPqInSize> t_pq_in;
    std::array<float, kFixedOetfSize> t_oetf;
    std::array<float, kFixedPqOutSize> t_pq_out;
    std::array<float, kFixedBt1886Size> t_bt1886;

    // Fixed 3x3 float32 matrices, row-major [row][col].
    std::array<std::array<float, 3>, 3> lms_to_ipt;
    std::array<std::array<float, 3>, 3> ipt_to_lms;
    std::array<std::array<float, 3>, 3> lms_to_rgb;
    std::array<std::array<float, 3>, 3> rgb_to_yuv;

    // Fixed scalar constants, same names as the reference KernelTables.c keys.
    struct Scalars {
        // YUV->RGB input offsets/scales and clamps
        float rgb_min;
        float rgb_max;
        float norm_off;
        float norm_scale;
        // PQ EOTF input
        float pq_in_scale;
        float pq_in_off;
        // LMS*0.3
        float lms_scale;
        // Tone-map fixed constants (the RPU-derived tone constants are in
        // ToneTables::constants and intentionally not repeated here)
        float tone_prescale;
        float tone_preoff;
        float t1_scale;
        float t2_scale;
        float t3_scale;
        // PQ EOTF output
        float pq_out_scale;
        float pq_out_off;
        // LMS->RGB clamp
        float rgb_off;
        float rgb_lo;
        float rgb_hi;
        // BT.1886
        float bt1886_scale;
        float bt1886_off;
        // Final YUV
        float out_scale;
        float out_off;
        float y_off_out;
        float u_off_out;
        float v_off_out;
        float out_min;
        float out_max;
        // IPT clamps: I in [0,1], P/T in [-0.5,0.5] (compile-time constants
        // of the reference, not dump data)
        float lms_to_ipt_imin;
        float lms_to_ipt_imax;
        float lms_to_ipt_pmin;
        float lms_to_ipt_pmax;
        // Integer LUT index limits (compile-time constants of the reference)
        std::int32_t idx_max;
        std::int32_t idx1022;
        std::int32_t idx_max_out;
    } c;
};

// Read-only access to the single immutable FixedTables instance.
// Thread-safe; never returns null.  The returned reference stays valid for
// the lifetime of the program.
const FixedTables &fixed_tables() noexcept;

}  // namespace dvtrim::cm29
