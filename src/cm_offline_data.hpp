#pragma once

// DVTrim 1.2.0 offline (CM 2.9 / cm_offline) data declarations.
//
// The arrays are generated into the build tree by
// scripts/gen_cm_offline_data.py from the bundled files in cm29_data/:
//   offline_lut4.u16   65^3 gamut LUT, 3 x 65^3 uint16 LE, [channel][T][P][I]
//   offline_pq.bin     LUT0 (932) + LUT1 (944) + LUT2 (1025) float32 LE
//   offline_mats.bin   rgb2xyz[9], xyz2lms[9], ipt[9] float32 LE
// and the fixed output-stage constants (RGB->YUV matrix, 10-bit offsets and
// clamps, RGB16->0..1023 scale) copied bit-for-bit from the 1.1.0 DEE fixed
// tables.  The offline engine does not call dvtrim::cm29::fixed_tables().
//
// LUT domain constants (65^3 header values and sampler constants) are
// compile-time constants here; they are part of the validated reference, not
// of the bundled payload.
//
// Distribution: the 65^3 LUT and the PQ tables are bundled and embedded under
// the project owner's LUT distribution rights (see NOTICE.md).  The MIT
// License does not apply to this data.

#include <cstddef>
#include <cstdint>

namespace dvtrim::offline::data {

inline constexpr int kLutSize = 65;
inline constexpr std::size_t kLut4Count = 3u * 65u * 65u * 65u;  // 823,875

inline constexpr std::size_t kPqLut0Size = 932;
inline constexpr std::size_t kPqLut1Size = 944;
inline constexpr std::size_t kPqLut2Size = 1025;

extern const std::uint16_t kLut4[kLut4Count];  // uint16, [channel][T][P][I]

// Kernel A PQ lookup tables (float32 bit patterns preserved).
extern const float kPqLut0[kPqLut0Size];
extern const float kPqLut1[kPqLut1Size];
extern const float kPqLut2[kPqLut2Size];

// Kernel A matrices, column-major as used by the reference.
extern const float kRgb2Xyz[9];
extern const float kXyz2Lms[9];
// IPT matrix pre-scaled by S_IPT (float32), row-major.
extern const float kIptScaled[9];

// Output stage: RGB16 -> 10-bit YUV 4:4:4 (BT.709 limited), then the 1.1.0
// chroma downsampler.  Bit patterns are identical to the 1.1.0 fixed tables.
extern const float kRgbToYuv[9];   // row-major
extern const float kOutScale;      // 1023.0
extern const float kOutOff;        // 0.0
extern const float kOutYOffset;    // 64.0
extern const float kOutUOffset;    // 512.0
extern const float kOutVOffset;    // 512.0
extern const float kOutMin;        // 0.0
extern const float kOutMax;        // 1023.0
// float32(1023.0 / 65535.0): RGB16 -> 0..1023 scaling.
extern const float kRgbToYuvScale;

// 65^3 LUT tone-domain limits (cm_offline block 4 header: 494/32767,
// 16648/32767).  Kernel B clamps the LUT input I to [kLutIMin, kLutIMax];
// pt_max is the P/T scaling threshold and equals i_max after float32 rounding
// (the reference TARGET_MAX_DEFAULT is the same float32 value).
// The sampler's scaled-domain constants (I * scale clamped to ~1.957..65.957)
// live in cm_offline_constants.hpp as c::L_*.
inline constexpr float kLutIMin = 0x1.ee03dc0000000p-7f;  // 0x3c7701ee
inline constexpr float kLutIMax = 0x1.0422080000000p-1f;  // 0x3f021104
inline constexpr float kLutPtMax = kLutIMax;

}  // namespace dvtrim::offline::data
