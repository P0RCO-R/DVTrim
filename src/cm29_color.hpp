#pragma once

// CM 2.9 colour kernel: scalar C++20 port of color_kernel_row from
// tests/reference/dee_renderer_cm29.py (lines 1520-1703).
//
// All per-pixel arithmetic is IEEE-754 binary32 in the exact operation order
// of the reference; every reference fma32() call is an explicit
// std::fma(float, float, float).  Compile with -ffp-contract=off
// -fno-fast-math (see cm29_types.hpp).

#include <array>
#include <cstddef>
#include <cstdint>

#include "cm29_types.hpp"

namespace dvtrim::cm29 {

// Per-frame colour transform built from raw RPU metadata (reference
// KernelTables.with_rpu): ycc_to_rgb = coef / 8192, rgb_to_lms = X @ (coef /
// 16384) with X = 0.92*I + 0.04*(1-I), and y/u/v_off = offset / 4096, each
// rounded to float32.
struct ColorTransform {
    std::array<std::array<float, 3>, 3> ycc_to_rgb{};
    std::array<std::array<float, 3>, 3> rgb_to_lms{};
    float y_off = 0.0f;
    float u_off = 0.0f;
    float v_off = 0.0f;

    ColorTransform() = default;
    explicit ColorTransform(const FrameMetadata &frame);
};

// Run the CM 2.9 colour kernel on one row of 16-bit left-justified 4:4:4
// input planes; writes 10-bit (0..1023) 4:4:4 output codes.
void color_row_scalar(const ColorTransform &ct, const ToneTables &tables,
                      const std::uint16_t *y, const std::uint16_t *u,
                      const std::uint16_t *v, std::uint16_t *yo,
                      std::uint16_t *uo, std::uint16_t *vo, std::size_t width);

}  // namespace dvtrim::cm29
