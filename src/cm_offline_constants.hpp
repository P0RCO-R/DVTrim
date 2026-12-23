#pragma once

// DVTrim 1.2.0 offline core: exact float32 constants (hex float literals with
// their bit patterns in comments) and the FMA helper.
//
// The constants are the validated cm_offline JIT values from the P1-B1
// prototype (work/v1_2/p1_core/src/p1_common.hpp).  Production uses
// single-rounding hardware FMA everywhere (std::fma / fmaf); the P1-B1
// `P1_FMA_HW` variant produced identical results on all kernel vectors and all
// 15 end-to-end cases, so this is the selected production semantics.
//
// Compile with -ffp-contract=off -fno-fast-math.  Do NOT let the compiler
// contract the separate multiplies/adds (the M channel of kernel A, the
// two-rounding LUT output quantization and the base-curve algebra rely on
// explicit operations).

#include <cmath>

namespace dvtrim::offline {

// Single-rounding hardware FMA.
inline float fma_hw(float a, float b, float c) noexcept { return std::fma(a, b, c); }

namespace c {

// ---- kernel A (cm_offline_input_exact.py) ---------------------------------
constexpr float A_SCALE930 = 0x1.d1745c0000000p+9f;   // 0x4468ba2e 930.9090576
constexpr float A_INV65535 = 0x1.0001000000000p-16f;  // 0x37800080
constexpr float A_S_IPT = 0x1.19999a0000000p-10f;     // 0x3a8ccccd
constexpr float A_LN2 = 0x1.62e4300000000p-1f;        // 0x3f317218
constexpr float A_FLOOR_V = 0x1.886dd00000000p-21f;   // 0x354436e8
constexpr float A_LN_C5 = 0x1.a2c5ea0000000p-5f;      // 0x3d5162f5
constexpr float A_LN_C4 = 0x1.32a05e0000000p-3f;      // 0x3e19502f
constexpr float A_LN_C8 = 0x1.e314400000000p-4f;      // 0x3df18a20
constexpr float A_LN_C6 = -0x1.5955780000000p-3f;     // 0xbe2caabc
constexpr float A_LN_C_DEAD = 0x1.99343e0000000p-3f;  // 0x3e4c9a1f
constexpr float A_LN_C4B = -0x1.ffd1ec0000000p-3f;    // 0xbe7fe8f6
constexpr float A_LN_C3 = 0x1.55559a0000000p-2f;      // 0x3eaaaacd
constexpr float A_LN_C2 = -0x1.0000240000000p-1f;     // 0xbf000012
constexpr float A_LN_C1 = 0x1.0000000000000p+0f;      // 0x3f800000
constexpr float A_FB_LO = 0x1.a36e2e0000000p-14f;     // 0x38d1b717 1e-4
constexpr float A_FB_HI = 0x1.fff2e40000000p-1f;      // 0x3f7ff972 0.9999
constexpr float A_SCALE_U = 0x1.4deb220000000p+6f;    // 0x42a6f591 83.4796219
constexpr float A_EIGHT = 0x1.0000000000000p+3f;      // 0x41000000

// ---- kernel B (cm_offline_tone_exact.py) ----------------------------------
constexpr float B_LN2 = 0x1.62e4300000000p-1f;        // 0x3f317218
constexpr float B_LOG2E = 0x1.7154760000000p+0f;      // 0x3fb8aa3b
constexpr float B_INV3 = 0x1.5555560000000p-2f;       // 0x3eaaaaab
constexpr float B_INV3LN2 = 0x1.ec709e0000000p-2f;    // 0x3ef6384f
constexpr float B_LN_C1 = 0x1.a2c5ea0000000p-5f;      // 0x3d5162f5
constexpr float B_LN_C3 = 0x1.32a05e0000000p-3f;      // 0x3e19502f
constexpr float B_LN_C5 = 0x1.99343e0000000p-3f;      // 0x3e4c9a1f
constexpr float B_LN_C7 = 0x1.55559a0000000p-2f;      // 0x3eaaaacd
constexpr float B_LN_C8 = 0x1.e314400000000p-4f;      // 0x3df18a20
constexpr float B_LN_C6 = 0x1.5955780000000p-3f;      // 0x3e2caabc
constexpr float B_LN_C4 = -0x1.ffd1ec0000000p-3f;     // 0xbe7fe8f6
constexpr float B_LN_C2 = -0x1.0000240000000p-1f;     // 0xbf000012
constexpr float B_EXP_E1 = 0x1.385ccc0000000p-10f;    // 0x3a9c2e66
constexpr float B_EXP_E2 = 0x1.54cd780000000p-5f;     // 0x3d2a66bc
constexpr float B_EXP_E3 = 0x1.ffffbc0000000p-2f;     // 0x3effffde
constexpr float B_EXP_O1 = 0x1.4f2fe60000000p-12f;    // 0x39a797f3
constexpr float B_EXP_O2 = 0x1.1632540000000p-7f;     // 0x3c0b192a
constexpr float B_EXP_O3 = 0x1.555c3e0000000p-3f;     // 0x3e2aae1f
constexpr float B_PT_SCALE = 0x1.f7dd8e0000000p+5f;   // 0x427beec7 62.983181
constexpr float B_CHROMA_EPS = 0x1.0010020000000p-12f;// 0x39800801

// ---- 65^3 LUT sampler (cm29_lut.py) ---------------------------------------
// The sampler works in the scaled domain: s = I * L_SCALE, clamped to
// [L_IMIN, L_IMAX]; the interpolation index offset and weights use L_IDIFF.
constexpr float L_SCALE = 0x1.03a3120000000p+7f;  // 0x4301d189 129.818497
constexpr float L_IMIN = 0x1.f508960000000p+0f;   // 0x3ffa844b 1.95716226
constexpr float L_IMAX = 0x1.07d4220000000p+6f;   // 0x4283ea11 65.9571609
constexpr float L_IDIFF = 0x1.7a844c0000000p+1f;  // 0x403d4226 2.95716238

// ---- input normalisation (1.1.0 ycc_to_rgb -> RGB16) -----------------------
// norm_scale = f32(1/65535) (the 1.1.0 fixed table value), norm_off = 0,
// clamp to [rgb_min, rgb_max] = [0, 1.5]; RGB16 saturates to 65535.
constexpr float IN_NORM_SCALE = 0x1.0001000000000p-16f;  // 0x37800080
constexpr float IN_NORM_OFF = 0.0f;
constexpr float IN_RGB_MIN = 0.0f;
constexpr float IN_RGB_MAX = 1.5f;  // 0x3fc00000

}  // namespace c
}  // namespace dvtrim::offline
