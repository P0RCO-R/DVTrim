#pragma once

// DVTrim 1.2.0 offline (CM 2.9) frame pipeline.
//
// Pipeline of offline_render_frame_12to16 (YUV420P12 -> YUV420P16):
//   1. YUV420P12 -> 4:4:4 16-bit left-justified input: the exact 1.1.0 integer
//      upsampler (Y << 4; U/V vertical (3a+b+2)>>2 then horizontal 8-tap
//      (acc+2048)>>12 clamped to [0,4095] and << 4).
//   2. YUV -> RGB (RPU ycc_to_rgb / 8192, input bias offset / 4096) -> normalize
//      (R - 0) * f32(1/65535) -> clamp [0, 1.5] -> RGB16
//      (trunc(R * 65535 + 0.5), saturated to 0..65535).  This input stage is
//      DVTrim's own convention; the RGB16 acceptance is defined from RGB16 on.
//   3. Offline core: kernel A (RGB16 -> pre-tone IPT), kernel B (tone/chroma ->
//      LUT coordinates), 65^3 LUT -> RGB16.  L5 margins use the neutral-trim
//      CM29Params (slope=1, offset=0, power=1, chroma=0, edge=1) but keep the
//      base curve and the LUT.
//   4. RGB16 -> 10-bit YUV 4:4:4: Rv = f32(rgb16) * f32(1023/65535), the 1.1.0
//      RGB->YUV matrix and +64/+512/+512 offsets, clamp [0,1023], +0.5,
//      truncate.
//   5. The 1.1.0 4:2:0 chroma downsampler: horizontal 9-tap >>12 + clamp,
//      vertical 12-tap (+256)>>9 + clamp, 12-row ring, edge replication.
//   6. All planes << 6 into YUV420P16.
//
// L5 geometry is the 1.1.0 geometry: raw offsets (never rounded to even, never
// clamped/cropped), empty active area rejected before any output is written,
// R07 right-edge tail right_eff = max(R, min(R + pad, 8)) for widths >= 8
// (raw R for widths < 8), rows split into left margin / active interior /
// right margin, whole-row bypass outside the active rows.  R07 is applied
// unconditionally for widths >= 8, exactly as in 1.1.0: has_l5 == false
// ignores the L5 offsets (top/bottom/left = 0) but still bypasses the last
// max(0, min(0 + pad, 8)) columns (R = 0).  For cm_offline a frame with an
// all-zero L5 block is therefore equivalent to a frame without L5 (the DEE
// "no L5 clamps a positive trim offset" rule does not apply here).  The RGB16
// acceptance set is 64x64 (pad = 0), where R07 has no effect.
//
// The test-only RGB16 -> RGB16 path applies the same core and the same L5
// segmentation (with neutral-trim bypass) but skips the YUV input/output
// stages.  RGB16 is interleaved and contiguous: row stride = width * 3
// uint16 samples.
//
// Errors are reported with std::invalid_argument (no silent fallback).
// KernelMode::Default runs the AVX2 row kernels (src/cm_offline_avx2.cpp);
// KernelMode::Scalar runs the scalar reference kernels.  The AVX2 and scalar
// paths are bit-exact for RGB16 and YUV output (0 ULP / 0 LSB); the L5 row
// segmentation itself stays scalar and only selects which row kernel runs.

#include <cstddef>
#include <cstdint>

#include "cm_offline_lut.hpp"
#include "cm_offline_meta.hpp"
#include "cm_offline_params.hpp"

namespace dvtrim::offline {

// One YUV420P12 input frame (same contract as 1.1.0 cm29::FrameInput).
struct FrameInput {
    const std::uint16_t *y = nullptr;
    const std::uint16_t *u = nullptr;
    const std::uint16_t *v = nullptr;
    std::size_t y_stride = 0;  // bytes
    std::size_t u_stride = 0;  // bytes
    std::size_t v_stride = 0;  // bytes
};

// One YUV420P16 output frame (10-bit codes << 6, low 6 bits zero).
struct FrameOutput {
    std::uint16_t *y = nullptr;
    std::uint16_t *u = nullptr;
    std::uint16_t *v = nullptr;
    std::size_t y_stride = 0;  // bytes
    std::size_t u_stride = 0;  // bytes
    std::size_t v_stride = 0;  // bytes
};

// Kernel selection.  Default (also spelled Avx2) corresponds to
// dvt_render_opts == NULL and runs the AVX2 row kernels; Scalar corresponds to
// kernel == 0 and runs the scalar reference kernels.  Both produce identical
// RGB16 and YUV output.
enum class KernelMode : std::uint32_t {
    Scalar = 0,
    Default = 1,
    Avx2 = 1,
};

// Per-frame YUV -> RGB transform (1.1.0 ColorTransform subset used by the
// offline input stage).
struct ColorTransform {
    float ycc_to_rgb[3][3] = {};
    float y_off = 0.0f;
    float u_off = 0.0f;
    float v_off = 0.0f;
    ColorTransform() = default;
    explicit ColorTransform(const OfflineFrameMeta &frame);
};

// L5 geometry after validation and the R07 right-edge widening.
struct L5Geometry {
    std::size_t top = 0;
    std::size_t bottom = 0;
    std::size_t left = 0;
    std::size_t right = 0;  // effective right margin (R07)
    bool has_margins = false;
};

// Validates the L5 active area and computes the effective margins.  Throws
// std::invalid_argument with `fn_prefix` when the active area is empty.
L5Geometry compute_l5_geometry(const OfflineFrameMeta &frame, std::size_t width,
                               std::size_t height, const char *fn_prefix);

// Row helpers (used by the frame loops and by tests).
void yuv_to_rgb16_row(const ColorTransform &ct, const std::uint16_t *y,
                      const std::uint16_t *u, const std::uint16_t *v,
                      std::uint16_t *rgb16, std::size_t width);
void rgb16_core_row(const Cm29Params &params, const OfflineLut &lut,
                    const std::uint16_t *rgb_in, std::uint16_t *rgb_out,
                    std::size_t width);
void rgb16_to_yuv_row(const std::uint16_t *rgb16, std::uint16_t *yo,
                      std::uint16_t *uo, std::uint16_t *vo, std::size_t width);

// Render one offline RGB16 frame (test-only path; same core and L5 semantics).
//   width, height >= 1; rgb_in/rgb_out are interleaved RGB16, contiguous.
//   Throws std::invalid_argument on invalid size/pointers, an empty L5 active
//   area, or out-of-range frame metadata.
void render_rgb16_frame(const OfflineFrameMeta &frame, const Cm29Params &params,
                        const Cm29Params &bypass_params, const OfflineLut &lut,
                        std::size_t width, std::size_t height,
                        const std::uint16_t *rgb_in, std::uint16_t *rgb_out,
                        KernelMode mode = KernelMode::Default);

// Render one YUV420P12 frame into YUV420P16.  Same validation contract as
// 1.1.0 render_frame_12to16 (even width/height >= 2, 2-byte aligned planes,
// even strides, samples in [0,4095], no row*stride overflow).  Throws
// std::invalid_argument with an "offline_render_frame_12to16: ..." prefix.
void render_frame_12to16(const OfflineFrameMeta &frame, const Cm29Params &params,
                         const Cm29Params &bypass_params, const OfflineLut &lut,
                         std::size_t width, std::size_t height, const FrameInput &in,
                         const FrameOutput &out, KernelMode mode = KernelMode::Default);

}  // namespace dvtrim::offline
