#pragma once

// DVTrim 1.1 native core: CM 2.9 frame renderer (YUV420P12 -> YUV420P16).
//
// Pipeline of render_frame_12to16 (docs/V1_1_DECISIONS.md R02/R06/R07):
//   1. Y12 is shifted left by 4 into the 16-bit intermediate (<<4, R02).
//   2. U12/V12 enter the integer 4:2:0 -> 4:4:4 upsampler directly, without
//      a >>2 truncation (R02).  Vertical first: even rows are
//      (3a + prev + 2) >> 2 (row 0 passes through), odd rows are
//      (3a + next + 2) >> 2 with the last row replicated.  Horizontal next:
//      even columns pass through; odd columns use the 8-tap half-band
//      [22,94,-524,2456,2456,-524,94,22] at (k-3..k+4) with edge column
//      replication, (acc + 2048) >> 12, clamped to [0, 4095].  The result is
//      then shifted left by 4 into the 16-bit left-justified 4:4:4 input of
//      the colour kernel (R06).
//   3. Each full-width row is processed by a colour row function (default
//      color_row_scalar from cm29_color.hpp; injectable for a future AVX2
//      row kernel), producing 10-bit 4:4:4 Y/U/V codes.
//   4. U/V 4:4:4 -> 4:2:0: horizontal 9-tap [11,47,-262,1228,2048,1228,
//      -262,47,11] at (2k-7,2k-5,2k-3,2k-1,2k,2k+1,2k+3,2k+5,2k+7) with edge
//      column replication, arithmetic >>12 (truncation), clamped to
//      [0,1023]; then vertical 12-tap [2,6,-16,-30,69,225,225,69,-30,-16,
//      6,2] at rows (2r-5..2r+6) with edge row replication, (+256)>>9,
//      clamped to [0,1023] (R06).
//   5. All three output planes are shifted left by 6 (<<6) into YUV420P16.
//
// Memory: no full-frame intermediate is allocated.  Only width-sized row
// buffers and 12-row ring buffers for the vertical chroma decimation are
// used; output rows are written in place as soon as their window completes.
//
// Sizes: any even width/height >= 2 is accepted, including 2x2 (R07).  Edges
// are handled by sample replication inside the filters.  Input padding is
// never read and output padding beyond the active samples of a row is never
// written.  Non-multiple-of-8 widths use the same scalar formulas as the
// Python reference; for widths >= 8 the official renderer's R07 right-edge
// tail bypass is reproduced (see L5 below), while widths < 8 keep the plain
// scalar formulas.
//
// L5 (R01): the active area is the exact luma-pixel rectangle
//   rows [offset_top, height - offset_bottom), cols [offset_left, width - offset_right)
// with the raw offsets used verbatim (never rounded to even, never clamped or
// auto-cropped) for the left, top and bottom sides and for the initial
// geometry check.  R07 right-edge tail (widths >= 8): the effective right
// margin is max(R, min(R + pad, 8)) luma columns, where R is the raw right
// offset (0 when there is no L5 or has_l5 == false) and pad = (-width) % 8;
// widths below 8 keep the raw right offset.  The raw geometry is validated
// first; if the effective right margin reaches the left margin (no active
// column left on the row), interior rows run one full-row bypass call.
// Pixels inside the active rectangle run the normal colour row function (L2
// tone map included); pixels outside it are NOT black-filled or copied: they
// run the same colour transform with only the L2 tone-map step bypassed
// (color_row_scalar_bypass by default; injectable), and the 4:4:4 -> 4:2:0
// chroma downsampler then processes the whole frame (inside and outside
// mixed), so margin chroma bleeds into the active area through the shared
// filters.  Each interior row is split into up to three segments: left
// margin, active interior, effective right margin; rows entirely outside are
// one bypass call.  An all-zero L5 (or has_l5 == false, in which case
// frame.l5 is ignored) has R = 0: with width a multiple of 8 (or width < 8)
// it takes the plain full-row path with no extra per-row work, otherwise the
// R07 tail columns are bypassed.  Offsets that leave an empty active area
// (top + bottom >= height or left + right >= width) are rejected with
// std::invalid_argument before any output is written; the input is never
// modified and the L5 data itself is never altered.
//
// Floating point: the whole frame runs under ScopedFpEnv (round-to-nearest-
// even, FTZ/DAZ off; caller's environment restored on exit or exception).
// Compile with -ffp-contract=off -fno-fast-math.
//
// Errors are reported with std::invalid_argument (no silent fallback).

#include <cstddef>
#include <cstdint>

#include "cm29_color.hpp"
#include "cm29_types.hpp"

namespace dvtrim::cm29 {

// One YUV420P12 input frame.  Plane values must be in [0, 4095]; each plane
// is row-major with its own byte stride between consecutive rows.  Every
// plane pointer must be 2-byte aligned and every stride must be an even byte
// count (>= width*2 for Y, >= (width/2)*2 for U/V) such that (rows - 1) *
// stride + active row bytes does not overflow std::size_t.
struct FrameInput {
    const std::uint16_t *y = nullptr;  // height rows of width samples
    const std::uint16_t *u = nullptr;  // height/2 rows of width/2 samples
    const std::uint16_t *v = nullptr;  // height/2 rows of width/2 samples
    std::size_t y_stride = 0;          // bytes
    std::size_t u_stride = 0;          // bytes
    std::size_t v_stride = 0;          // bytes
};

// One YUV420P16 output frame (10-bit codes << 6, low 6 bits zero).  Each
// plane has its own byte stride; pointers must be 2-byte aligned and strides
// must be even byte counts (>= width*2 for Y, >= (width/2)*2 for U/V) with
// no row*stride overflow; only the active samples of each row are written.
struct FrameOutput {
    std::uint16_t *y = nullptr;  // height rows of width samples
    std::uint16_t *u = nullptr;  // height/2 rows of width/2 samples
    std::uint16_t *v = nullptr;  // height/2 rows of width/2 samples
    std::size_t y_stride = 0;    // bytes
    std::size_t u_stride = 0;    // bytes
    std::size_t v_stride = 0;    // bytes
};

// Colour row function contract: processes `width` 16-bit left-justified
// 4:4:4 samples per plane and writes `width` 10-bit (0..1023) codes per
// plane.  color_row_scalar satisfies it; an AVX2 row kernel may be injected.
using ColorRowFn = void (*)(const ColorTransform &ct, const ToneTables &tables,
                            const std::uint16_t *y, const std::uint16_t *u,
                            const std::uint16_t *v, std::uint16_t *yo,
                            std::uint16_t *uo, std::uint16_t *vo, std::size_t width);

// Render one native 12-bit YUV420P12 frame into YUV420P16.
//
//   width, height : even and >= 2 (minimum 2x2), each <= INT_MAX.
//   in, out       : three 2-byte-aligned plane pointers and independent
//                   even-byte strides without row*stride overflow.
//   frame         : per-frame RPU metadata; ColorTransform (matrices and
//                   input bias, R11) is built from it.  frame.has_l5 enables
//                   the L5 active area (dynamic per frame, R01); an all-zero
//                   L5 equals no margins.
//   tables        : dynamic T1/T2/T3 and tone constants for this frame.
//   color_row        : row kernel for active-area pixels (and whole rows when
//                      there are no margins); nullptr selects color_row_scalar.
//   color_row_bypass : row kernel for L5 margin pixels (L2 tone map bypassed);
//                      nullptr selects color_row_scalar_bypass.
// Throws std::invalid_argument on invalid dimensions (including values above
// INT_MAX), null or misaligned pointers, odd or too-small strides, row*stride
// overflow, input samples outside [0, 4095], or an L5 active area that is
// empty (top + bottom >= height or left + right >= width);
// exceptions from select_trims and the colour row function propagate
// unchanged.  The caller's floating-point environment is restored in all
// cases.
void render_frame_12to16(std::size_t width, std::size_t height, const FrameInput &in,
                         const FrameOutput &out, const FrameMetadata &frame,
                         const ToneTables &tables, ColorRowFn color_row = nullptr,
                         ColorRowFn color_row_bypass = nullptr);

}  // namespace dvtrim::cm29
