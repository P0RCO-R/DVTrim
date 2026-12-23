// DVTrim 1.2.0 P1-B1 scalar core prototype.
// Common float32 bit helpers and the two FMA flavours used by the validated
// Python reference:
//   * fma_py: round((double)a*(double)b + (double)c) to float32.  This is what
//     cm_offline_input_exact.py / cm_offline_tone_exact.py do; it reproduces
//     the JIT's vfmadd sequences to 0 ULP on the tested domain.
//   * fma_hw: single-rounding hardware FMA (std::fma / libm fmaf).  The LUT
//     sampler reference (cm29_lut.py) uses libm fmaf, so the LUT path must use
//     this one.
#pragma once

#include <cmath>
#include <cstdint>
#include <cstring>

namespace p1 {

inline std::uint32_t fbits(float x) {
    std::uint32_t u;
    std::memcpy(&u, &x, 4);
    return u;
}
inline float ffrom(std::uint32_t u) {
    float x;
    std::memcpy(&x, &u, 4);
    return x;
}
// Build with -DP1_FMA_HW to use single-rounding hardware FMA in kernel A/B as
// well (the default matches the Python reference's double-rounded fma).
#ifdef P1_FMA_HW
inline float fma_py(float a, float b, float c) { return std::fma(a, b, c); }
#else
inline float fma_py(float a, float b, float c) {
    const double p = static_cast<double>(a) * static_cast<double>(b);
    return static_cast<float>(p + static_cast<double>(c));
}
#endif
inline float fma_hw(float a, float b, float c) { return std::fma(a, b, c); }

// ---- exact float32 constants (hex float literals; bits in comments) --------
namespace c {

// kernel A (cm_offline_input_exact.py)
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

// kernel B (cm_offline_tone_exact.py)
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
constexpr float B_TARGET_MAX_DEFAULT = 0x1.0422080000000p-1f; // 0x3f021104
constexpr float B_LUT_I_MIN = 0x1.ee03dc0000000p-7f;  // 0x3c7701ee
constexpr float B_LUT_I_MAX = 0x1.0422080000000p-1f;  // 0x3f021104

// 65^3 LUT sampler (cm29_lut.py)
constexpr float L_SCALE = 0x1.03a3120000000p+7f;      // 0x4301d189
constexpr float L_IMIN = 0x1.f508960000000p+0f;       // 0x3ffa844b
constexpr float L_IMAX = 0x1.07d4220000000p+6f;       // 0x4283ea11
constexpr float L_IDIFF = 0x1.7a844c0000000p+1f;      // 0x403d4226

}  // namespace c
}  // namespace p1
