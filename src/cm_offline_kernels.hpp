#pragma once

// DVTrim 1.2.0 offline core: kernel A (RGB16 -> pre-tone IPT) and kernel B
// (tone/chroma -> LUT coordinates), scalar float32 with hardware FMA.
//
// Kernel A mirrors cm_offline_input_exact.py:
//   * r/g/b = float32(code) * float32(1/65535)
//   * PQ decode via LUT0 (LUT1/LUT2 used by the nonlinearity inversion)
//   * RGB->XYZ (BT.2020), XYZ->LMS (Dolby); the M channel is deliberately
//     NOT fused: M = fma(M_Y, Y, (X*M_X) + (Z*M_Z))
//   * IPT matrix pre-scaled by S_IPT, accumulation order S -> L -> M
//   * frac(u) fallback: frac <= 1e-4 or frac >= 0.9999 returns the LUT1
//     interpolation value
//   * LUT2 inversion index selection and the z clamp to [0, 1024]
//
// Kernel B mirrors cm_offline_tone_exact.py:
//   * rad = sqrt(fma(T, T, P*P)); I_adj = fma(chroma_weight, rad, I)
//   * the base curve uses clamp(I_adj, 0, 1); the chroma gain uses the
//     unclamped I_adj
//   * If = fast_pow(y, power) unconditionally (power == 1 is not short-cut)
//   * P/T scaling threshold is the LUT domain pt_max, not params.target_max
//   * the LUT-domain I clamp is applied to the returned I
//
// These functions do not clamp the pre-tone IPT (clamping happens in the
// tone/LUT stages).  No exceptions; inputs come from validated RPU metadata.

#include <cstdint>

#include "cm_offline_params.hpp"

namespace dvtrim::offline {

struct Ipt {
    float I = 0.0f, P = 0.0f, T = 0.0f;
};

struct LutCoord {
    float I = 0.0f, P = 0.0f, T = 0.0f;  // LUT-domain coordinates (I clamped)
    float If = 0.0f;                     // raw tone output before the I clamp
    float I_adj = 0.0f;                  // unclamped I_adj (chroma gain input)
};

// Kernel A: RGB16 -> pre-tone IPT.
Ipt rgb16_to_ipt(std::uint16_t r16, std::uint16_t g16, std::uint16_t b16) noexcept;

// Kernel B: pre-tone IPT + CM29Params -> LUT coordinates.
LutCoord tone_ipt(const Cm29Params &params, const Ipt &in) noexcept;

#ifdef DVTRIM_OFFLINE_TEST_HOOKS
// Test-only branch counters for the scalar kernel A (test_offline_avx2).
// They are compiled only when a test target defines
// DVTRIM_OFFLINE_TEST_HOOKS; the production build has no counters and the
// scalar math is unchanged.  The differential test asserts that the
// frac(u) fallback (both sides) and all three LUT2 inversion branches are
// actually exercised by its input set.
namespace testhooks {
extern std::uint64_t fallback_low;   // fr <= A_FB_LO
extern std::uint64_t fallback_high;  // fr >= A_FB_HI
extern std::uint64_t inv_low;        // c <= L2(j)
extern std::uint64_t inv_high;       // c >  L2(j+1)
extern std::uint64_t inv_mid;        // L2(j) < c <= L2(j+1)
}  // namespace testhooks
#endif

}  // namespace dvtrim::offline
