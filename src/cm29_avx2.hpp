#pragma once

// CM 2.9 colour kernel: AVX2/FMA/F16C port of cm29_color.cpp.
//
// color_row_avx2 / color_row_avx2_bypass have the same signature and
// bit-exact per-pixel contract as color_row_scalar / color_row_scalar_bypass:
// 8 pixels per vector iteration, trailing width % 8 pixels via the scalar
// kernel, unaligned pointers supported.
//
// Each lane executes the scalar operation sequence exactly: vmin/vmax
// operand order (NaN/ties yield the first scalar argument), explicit FMA
// (vfmadd213ps), vcvtps2ph round-to-nearest-even for fp32->fp16, vcvttps2dq
// truncation, vpackusdw saturation.  No approximate instruction is used.
// Table lookups use 32-bit-index gathers (_mm256_i32gather_ps) on the
// unchanged scalar tables; the clamped table indices are always valid
// 32-bit values.
//
// Runtime dispatch: AVX2+FMA+F16C CPUs (and OS-enabled YMM state) run the
// vector kernel (cm29_avx2.cpp, compiled separately with -mavx2 -mfma -mf16c);
// otherwise the exact scalar entry point is called.  Detection uses CPUID +
// XGETBV (including on MSVC) and is cached after the first call.

#include <cstddef>
#include <cstdint>

#include "cm29_color.hpp"

namespace dvtrim::cm29 {
namespace detail {

// True when the CPU and OS support AVX2, FMA and F16C.  Defined in
// cm29_avx2.cpp; the result is cached in a function-local static.
bool avx2_fma_f16c_available() noexcept;

void color_row_avx2_dispatch(const ColorTransform &ct, const ToneTables &tables,
                             const std::uint16_t *y, const std::uint16_t *u,
                             const std::uint16_t *v, std::uint16_t *yo,
                             std::uint16_t *uo, std::uint16_t *vo, std::size_t width,
                             bool tone_map);

}  // namespace detail

// Same contract as color_row_scalar (full L2 tone map).
inline void color_row_avx2(const ColorTransform &ct, const ToneTables &tables,
                           const std::uint16_t *y, const std::uint16_t *u,
                           const std::uint16_t *v, std::uint16_t *yo, std::uint16_t *uo,
                           std::uint16_t *vo, std::size_t width) {
    if (!detail::avx2_fma_f16c_available()) {
        color_row_scalar(ct, tables, y, u, v, yo, uo, vo, width);
        return;
    }
    detail::color_row_avx2_dispatch(ct, tables, y, u, v, yo, uo, vo, width, true);
}

// Same contract as color_row_scalar_bypass (L2 tone-map step bypassed).
inline void color_row_avx2_bypass(const ColorTransform &ct, const ToneTables &tables,
                                  const std::uint16_t *y, const std::uint16_t *u,
                                  const std::uint16_t *v, std::uint16_t *yo,
                                  std::uint16_t *uo, std::uint16_t *vo, std::size_t width) {
    if (!detail::avx2_fma_f16c_available()) {
        color_row_scalar_bypass(ct, tables, y, u, v, yo, uo, vo, width);
        return;
    }
    detail::color_row_avx2_dispatch(ct, tables, y, u, v, yo, uo, vo, width, false);
}

}  // namespace dvtrim::cm29
