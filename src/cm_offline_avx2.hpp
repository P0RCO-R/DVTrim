#pragma once

// DVTrim 1.2.0 offline core: AVX2 row kernels (8 pixels per vector iteration,
// trailing width % 8 pixels via the scalar reference kernels).
//
// Compile cm_offline_avx2.cpp alone with
//   -mavx2 -mfma -mf16c -mno-avx512f -fno-fast-math -ffp-contract=off
// (MSVC: /arch:AVX2 /fp:precise).  This header needs only the ordinary
// offline headers.
//
// Contract: every vector lane executes the scalar operation sequence exactly.
//   * hardware FMA (vfmadd*) wherever the scalar code calls fma_hw
//   * separate multiplies/adds stay separate (the kernel-A M channel, the LUT
//     output quantization and the base-curve algebra are never contracted)
//   * vmin/vmax operand order matches std::min/std::max (NaN/tie -> first
//     scalar argument)
//   * truncation via vcvttps2dq / round-to-zero, not round-to-nearest
//   * table lookups use _mm256_i32gather_ps on the unchanged scalar tables
//   * branches become masked selects with the same priority as the scalar
//     if/else chain
// No approximate instruction (rcpps, rsqrtps, fast exp/ln) is used.
//
// The row functions are used by the frame pipeline and by the differential
// test test_offline_avx2.  rgb16_core_row_avx2 fuses kernel A, kernel B and
// the 65^3 LUT sampler in registers (no intermediate Ipt/LutCoord arrays).

#include <cstddef>
#include <cstdint>

#include "cm_offline_kernels.hpp"
#include "cm_offline_lut.hpp"
#include "cm_offline_params.hpp"

namespace dvtrim::offline {

struct ColorTransform;

// Kernel A: RGB16 -> pre-tone IPT (8 pixels per iteration).
void rgb16_to_ipt_row_avx2(const std::uint16_t *rgb_in, Ipt *out, std::size_t width);

// Kernel B: pre-tone IPT + CM29Params -> LUT coordinates (8 pixels per iteration).
void tone_ipt_row_avx2(const Cm29Params &params, const Ipt *in, LutCoord *out,
                       std::size_t width);

// 65^3 LUT sampler (8 pixels per iteration).  I/P/T are per-pixel input
// arrays; rgb_out is interleaved RGB16 (3 uint16 per pixel).
void lut_sample_row_avx2(const OfflineLut &lut, const float *I, const float *P,
                         const float *T, std::uint16_t *rgb_out, std::size_t width);

// Fused RGB16 -> RGB16 core row (kernel A + kernel B + LUT sampler).
void rgb16_core_row_avx2(const Cm29Params &params, const OfflineLut &lut,
                         const std::uint16_t *rgb_in, std::uint16_t *rgb_out,
                         std::size_t width);

// YUV -> RGB16 and RGB16 -> YUV output rows (1.1.0 input/output conventions).
void yuv_to_rgb16_row_avx2(const ColorTransform &ct, const std::uint16_t *y,
                           const std::uint16_t *u, const std::uint16_t *v,
                           std::uint16_t *rgb16, std::size_t width);
void rgb16_to_yuv_row_avx2(const std::uint16_t *rgb16, std::uint16_t *yo,
                           std::uint16_t *uo, std::uint16_t *vo, std::size_t width);

}  // namespace dvtrim::offline
