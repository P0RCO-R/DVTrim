// DVTrim 1.2.0 offline frame pipeline.  See the header.

#include "cm_offline_frame.hpp"

#include <algorithm>
#include <cfenv>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

#include "cm_offline_avx2.hpp"
#include "cm_offline_constants.hpp"
#include "cm_offline_data.hpp"
#include "cm_offline_kernels.hpp"

#if defined(__x86_64__) || defined(__i386__) || defined(_M_X64) || defined(_M_IX86)
#include <xmmintrin.h>
#define DVT_OFFLINE_HAS_MXCSR 1
#else
#define DVT_OFFLINE_HAS_MXCSR 0
#endif

namespace dvtrim::offline {
namespace {

// x86 vminps/vmaxps operand order A,B: NaN in either operand yields A; ties
// yield A (same helper as the 1.1.0 colour kernel).
inline float vmin(float a, float b) noexcept {
    if (std::isnan(a) || std::isnan(b)) return a;
    return (a <= b) ? a : b;
}
inline float vmax(float a, float b) noexcept {
    if (std::isnan(a) || std::isnan(b)) return a;
    return (a >= b) ? a : b;
}

// +0.5, truncate, saturate to unsigned 16-bit (1.1.0 quantize).
inline std::uint16_t quantize16(float x) noexcept {
    const float t = std::trunc(x + 0.5f);
    if (!(t >= 0.0f)) return 0;
    if (t > 65535.0f) return 65535;
    return static_cast<std::uint16_t>(t);
}

// RGB16 quantization (DVTrim input convention): clamp(trunc(R*65535+0.5)).
inline std::uint16_t quantize_rgb16(float x) noexcept {
    const float t = std::trunc(x * 65535.0f + 0.5f);
    if (!(t >= 0.0f)) return 0;
    if (t > 65535.0f) return 65535;
    return static_cast<std::uint16_t>(t);
}

// 10-bit code (0..1023) for the output stage.
inline std::uint16_t quantize10(float x) noexcept {
    const float t = std::trunc(x + 0.5f);
    if (!(t >= 0.0f)) return 0;
    if (t > 1023.0f) return 1023;
    return static_cast<std::uint16_t>(t);
}

// RAII guard: round-to-nearest-even, FTZ/DAZ off; restores the caller's FP
// environment on exit or exception (same policy as 1.1.0 ScopedFpEnv).
class ScopedFpEnv {
public:
    ScopedFpEnv() noexcept {
        if (std::fegetenv(&fenv_) == 0) has_fenv_ = true;
#if DVT_OFFLINE_HAS_MXCSR
        mxcsr_ = _mm_getcsr();
        has_mxcsr_ = true;
#endif
        std::fesetenv(FE_DFL_ENV);
        std::fesetround(FE_TONEAREST);
#if DVT_OFFLINE_HAS_MXCSR
        std::uint32_t csr = _mm_getcsr();
        csr &= ~(0x6000u | 0x8000u | 0x0040u);
        _mm_setcsr(csr);
#endif
    }
    ~ScopedFpEnv() {
        if (has_fenv_) std::fesetenv(&fenv_);
#if DVT_OFFLINE_HAS_MXCSR
        if (has_mxcsr_) _mm_setcsr(mxcsr_);
#endif
    }
    ScopedFpEnv(const ScopedFpEnv &) = delete;
    ScopedFpEnv &operator=(const ScopedFpEnv &) = delete;

private:
    std::fenv_t fenv_{};
    std::uint32_t mxcsr_ = 0;
    bool has_fenv_ = false;
    bool has_mxcsr_ = false;
};

// R06 chroma filters (same coefficients as 1.1.0).
constexpr std::int32_t kUpH[8] = {22, 94, -524, 2456, 2456, -524, 94, 22};
constexpr std::int32_t kDownH[9] = {11, 47, -262, 1228, 2048, 1228, -262, 47, 11};
constexpr std::int32_t kDownV[12] = {2, 6, -16, -30, 69, 225, 225, 69, -30, -16, 6, 2};
constexpr std::size_t kDownRing = 12;

inline std::size_t clamp_idx(std::ptrdiff_t i, std::size_t n) noexcept {
    if (i < 0) return 0;
    const std::ptrdiff_t last = static_cast<std::ptrdiff_t>(n) - 1;
    if (i > last) return static_cast<std::size_t>(last);
    return static_cast<std::size_t>(i);
}
inline std::uint16_t clamp10(std::int32_t v) noexcept {
    if (v < 0) return 0;
    if (v > 1023) return 1023;
    return static_cast<std::uint16_t>(v);
}
inline std::uint16_t clamp12(std::int32_t v) noexcept {
    if (v < 0) return 0;
    if (v > 4095) return 4095;
    return static_cast<std::uint16_t>(v);
}
inline const std::uint16_t *row_ptr(const std::uint16_t *base, std::size_t stride,
                                    std::size_t row) noexcept {
    return reinterpret_cast<const std::uint16_t *>(
        reinterpret_cast<const std::uint8_t *>(base) + row * stride);
}
inline std::uint16_t *row_ptr(std::uint16_t *base, std::size_t stride,
                              std::size_t row) noexcept {
    return reinterpret_cast<std::uint16_t *>(reinterpret_cast<std::uint8_t *>(base) +
                                             row * stride);
}

void check_plane(const std::uint16_t *p, std::size_t stride, std::size_t width,
                 std::size_t rows, const char *label) {
    const auto fail = [&](const char *what) {
        throw std::invalid_argument(std::string("offline_render_frame_12to16: ") + label +
                                    " " + what);
    };
    if (p == nullptr) fail("pointer is null");
    if (reinterpret_cast<std::uintptr_t>(p) % alignof(std::uint16_t) != 0) {
        fail("pointer is not aligned to 2 bytes");
    }
    const std::size_t max = std::numeric_limits<std::size_t>::max();
    if (width > max / sizeof(std::uint16_t)) fail("row size overflows");
    const std::size_t row_bytes = width * sizeof(std::uint16_t);
    if ((stride & (sizeof(std::uint16_t) - 1)) != 0) {
        fail("stride must be an even number of bytes");
    }
    if (stride < row_bytes) fail("stride is smaller than the active row size");
    if (rows == 0) fail("row count is zero");
    if (rows - 1 > (max - row_bytes) / stride) fail("row*stride overflows");
}

void validate_plane_values(const std::uint16_t *p, std::size_t stride, std::size_t width,
                           std::size_t height, const char *label) {
    for (std::size_t r = 0; r < height; ++r) {
        const std::uint16_t *row = row_ptr(p, stride, r);
        for (std::size_t c = 0; c < width; ++c) {
            if (row[c] > 4095) {
                throw std::invalid_argument(
                    std::string("offline_render_frame_12to16: ") + label +
                    " sample exceeds 4095");
            }
        }
    }
}

// Vertical 2-tap chroma upsample (1.1.0 R06).
void upsample_vertical(const std::uint16_t *plane, std::size_t stride, std::size_t ch,
                       std::size_t cw, std::size_t lr, std::uint16_t *dst) {
    const std::size_t k = lr / 2;
    const std::uint16_t *cur = row_ptr(plane, stride, k);
    if ((lr & 1u) == 0) {
        if (k == 0) {
            for (std::size_t c = 0; c < cw; ++c) dst[c] = cur[c];
        } else {
            const std::uint16_t *prev = row_ptr(plane, stride, k - 1);
            for (std::size_t c = 0; c < cw; ++c) {
                dst[c] = static_cast<std::uint16_t>((3 * cur[c] + prev[c] + 2) >> 2);
            }
        }
    } else {
        const std::uint16_t *next = row_ptr(plane, stride, (k + 1 < ch) ? k + 1 : ch - 1);
        for (std::size_t c = 0; c < cw; ++c) {
            dst[c] = static_cast<std::uint16_t>((3 * cur[c] + next[c] + 2) >> 2);
        }
    }
}

// Horizontal 8-tap chroma upsample into 2*cw 16-bit left-justified samples.
void upsample_horizontal(const std::uint16_t *v, std::size_t cw, std::uint16_t *dst) {
    for (std::size_t k = 0; k < cw; ++k) {
        dst[2 * k] = static_cast<std::uint16_t>(v[k] << 4);
        std::int32_t acc = 0;
        for (int t = 0; t < 8; ++t) {
            const std::size_t idx = clamp_idx(static_cast<std::ptrdiff_t>(k) + (t - 3), cw);
            acc += kUpH[t] * static_cast<std::int32_t>(v[idx]);
        }
        const std::uint16_t odd = clamp12((acc + 2048) >> 12);
        dst[2 * k + 1] = static_cast<std::uint16_t>(odd << 4);
    }
}

// Horizontal 9-tap chroma decimation of one 10-bit 4:4:4 row.
void downsample_horizontal(const std::uint16_t *src, std::size_t cw, std::uint16_t *dst) {
    const std::size_t n = 2 * cw;
    for (std::size_t k = 0; k < cw; ++k) {
        const std::ptrdiff_t center = static_cast<std::ptrdiff_t>(2 * k);
        std::int32_t acc = 0;
        for (int t = 0; t < 9; ++t) {
            const std::ptrdiff_t off =
                (t == 4) ? 0 : ((t < 4) ? (-7 + 2 * t) : (2 * t - 9));
            const std::size_t idx = clamp_idx(center + off, n);
            acc += kDownH[t] * static_cast<std::int32_t>(src[idx]);
        }
        dst[k] = clamp10(acc >> 12);
    }
}

}  // namespace

ColorTransform::ColorTransform(const OfflineFrameMeta &frame) {
    for (int r = 0; r < 3; ++r) {
        for (int c = 0; c < 3; ++c) {
            ycc_to_rgb[r][c] =
                static_cast<float>(static_cast<double>(frame.ycc_to_rgb_coef[3 * r + c]) /
                                   8192.0);
        }
    }
    y_off = static_cast<float>(frame.ycc_to_rgb_offset[0]) / 4096.0f;
    u_off = static_cast<float>(frame.ycc_to_rgb_offset[1]) / 4096.0f;
    v_off = static_cast<float>(frame.ycc_to_rgb_offset[2]) / 4096.0f;
}

L5Geometry compute_l5_geometry(const OfflineFrameMeta &frame, std::size_t width,
                               std::size_t height, const char *fn_prefix) {
    L5Geometry g;
    if (frame.has_l5) {
        g.top = frame.l5_top;
        g.bottom = frame.l5_bottom;
        g.left = frame.l5_left;
        g.right = frame.l5_right;
        if (g.top >= height || g.bottom >= height - g.top || g.left >= width ||
            g.right >= width - g.left) {
            throw std::invalid_argument(std::string(fn_prefix) +
                                        ": L5 active area is empty (offsets must leave at "
                                        "least one row and one column)");
        }
    }
    // R07 right-edge tail (same rule as 1.1.0, applied whether or not the
    // frame has an L5 block): for widths >= 8 bypass the tone map on the last
    // max(R, min(R + pad, 8)) luma columns, where R is the raw right offset
    // (0 without L5) and pad = (-width) % 8.  Widths below 8 keep the raw
    // right offset.  The raw geometry was validated above; the widened right
    // margin is always < width.
    if (width >= 8) {
        const std::size_t pad = (8 - (width & 7u)) & 7u;
        const std::size_t widened = g.right + pad;
        const std::size_t capped = (widened < 8) ? widened : 8;
        if (capped > g.right) g.right = capped;
    }
    g.has_margins = (g.top | g.bottom | g.left | g.right) != 0;
    return g;
}

void yuv_to_rgb16_row(const ColorTransform &ct, const std::uint16_t *y,
                      const std::uint16_t *u, const std::uint16_t *v,
                      std::uint16_t *rgb16, std::size_t width) {
    for (std::size_t i = 0; i < width; ++i) {
        const float yv = static_cast<float>(y[i]) - ct.y_off;
        const float uv = static_cast<float>(u[i]) - ct.u_off;
        const float vv = static_cast<float>(v[i]) - ct.v_off;

        // YUV -> RGB (RPU ycc_to_rgb / 8192).
        float R = yv * ct.ycc_to_rgb[0][0];
        float G = yv * ct.ycc_to_rgb[1][0];
        float B = yv * ct.ycc_to_rgb[2][0];
        R = std::fma(uv, ct.ycc_to_rgb[0][1], R);
        G = std::fma(uv, ct.ycc_to_rgb[1][1], G);
        B = std::fma(uv, ct.ycc_to_rgb[2][1], B);
        R = std::fma(vv, ct.ycc_to_rgb[0][2], R);
        G = std::fma(vv, ct.ycc_to_rgb[1][2], G);
        B = std::fma(vv, ct.ycc_to_rgb[2][2], B);

        // Normalize (R - 0) * f32(1/65535), clamp [0, 1.5], quantize to RGB16.
        R = (R - c::IN_NORM_OFF) * c::IN_NORM_SCALE;
        G = (G - c::IN_NORM_OFF) * c::IN_NORM_SCALE;
        B = (B - c::IN_NORM_OFF) * c::IN_NORM_SCALE;
        R = vmax(vmin(R, c::IN_RGB_MAX), c::IN_RGB_MIN);
        G = vmax(vmin(G, c::IN_RGB_MAX), c::IN_RGB_MIN);
        B = vmax(vmin(B, c::IN_RGB_MAX), c::IN_RGB_MIN);
        rgb16[3 * i] = quantize_rgb16(R);
        rgb16[3 * i + 1] = quantize_rgb16(G);
        rgb16[3 * i + 2] = quantize_rgb16(B);
    }
}

void rgb16_core_row(const Cm29Params &params, const OfflineLut &lut,
                    const std::uint16_t *rgb_in, std::uint16_t *rgb_out,
                    std::size_t width) {
    for (std::size_t i = 0; i < width; ++i) {
        const Ipt ipt =
            rgb16_to_ipt(rgb_in[3 * i], rgb_in[3 * i + 1], rgb_in[3 * i + 2]);
        const LutCoord c = tone_ipt(params, ipt);
        lut.sample(c.I, c.P, c.T, rgb_out + 3 * i);
    }
}

void rgb16_to_yuv_row(const std::uint16_t *rgb16, std::uint16_t *yo,
                      std::uint16_t *uo, std::uint16_t *vo, std::size_t width) {
    const float *M = data::kRgbToYuv;
    for (std::size_t i = 0; i < width; ++i) {
        // RGB16 -> 0..1023: a single float32 multiply.
        const float Rv = static_cast<float>(rgb16[3 * i]) * data::kRgbToYuvScale;
        const float Gv = static_cast<float>(rgb16[3 * i + 1]) * data::kRgbToYuvScale;
        const float Bv = static_cast<float>(rgb16[3 * i + 2]) * data::kRgbToYuvScale;

        // RGB -> YUV (BT.709 narrow), 1.1.0 matrix and operation order.
        float Yf = Rv * M[0];
        float Uf = Rv * M[3];
        float Vf = Rv * M[6];
        Yf = std::fma(Gv, M[1], Yf);
        Uf = std::fma(Gv, M[4], Uf);
        Vf = std::fma(Gv, M[7], Vf);
        Yf = std::fma(Bv, M[2], Yf);
        Uf = std::fma(Bv, M[5], Uf);
        Vf = std::fma(Bv, M[8], Vf);
        Yf = Yf + data::kOutYOffset;
        Uf = Uf + data::kOutUOffset;
        Vf = Vf + data::kOutVOffset;
        Yf = vmax(vmin(Yf, data::kOutMax), data::kOutMin);
        Uf = vmax(vmin(Uf, data::kOutMax), data::kOutMin);
        Vf = vmax(vmin(Vf, data::kOutMax), data::kOutMin);
        yo[i] = quantize10(Yf);
        uo[i] = quantize10(Uf);
        vo[i] = quantize10(Vf);
    }
}

void render_rgb16_frame(const OfflineFrameMeta &frame, const Cm29Params &params,
                        const Cm29Params &bypass_params, const OfflineLut &lut,
                        std::size_t width, std::size_t height,
                        const std::uint16_t *rgb_in, std::uint16_t *rgb_out,
                        KernelMode mode) {
    const bool avx2 = (mode == KernelMode::Default);
    if (width == 0 || height == 0) {
        throw std::invalid_argument("offline_render_rgb16_frame: width and height must be "
                                    "greater than zero");
    }
    const std::size_t max = std::numeric_limits<std::size_t>::max();
    if (width > max / 3u || height > max / (width * 3u)) {
        throw std::invalid_argument("offline_render_rgb16_frame: image size overflows");
    }
    if (rgb_in == nullptr || rgb_out == nullptr) {
        throw std::invalid_argument(
            "offline_render_rgb16_frame: input/output pointer is null");
    }
    const L5Geometry g = compute_l5_geometry(frame, width, height,
                                             "offline_render_rgb16_frame");
    // L5 segmentation stays scalar; only the selected row kernel changes.
    const auto core_row = [&](const Cm29Params &p, const std::uint16_t *in,
                              std::uint16_t *out, std::size_t w) {
        if (avx2) {
            rgb16_core_row_avx2(p, lut, in, out, w);
        } else {
            rgb16_core_row(p, lut, in, out, w);
        }
    };
    const std::size_t row_elems = width * 3u;
    for (std::size_t r = 0; r < height; ++r) {
        const std::uint16_t *src = rgb_in + r * row_elems;
        std::uint16_t *dst = rgb_out + r * row_elems;
        if (!g.has_margins) {
            core_row(params, src, dst, width);
        } else if (r < g.top || r >= height - g.bottom) {
            core_row(bypass_params, src, dst, width);
        } else if (g.left >= width - g.right) {
            core_row(bypass_params, src, dst, width);
        } else {
            const std::size_t inside_w = width - g.left - g.right;
            if (g.left != 0) {
                core_row(bypass_params, src, dst, g.left);
            }
            core_row(params, src + 3 * g.left, dst + 3 * g.left, inside_w);
            if (g.right != 0) {
                const std::size_t r0 = width - g.right;
                core_row(bypass_params, src + 3 * r0, dst + 3 * r0, g.right);
            }
        }
    }
}

void render_frame_12to16(const OfflineFrameMeta &frame, const Cm29Params &params,
                         const Cm29Params &bypass_params, const OfflineLut &lut,
                         std::size_t width, std::size_t height, const FrameInput &in,
                         const FrameOutput &out, KernelMode mode) {
    const bool avx2 = (mode == KernelMode::Default);
    if (width < 2 || height < 2 || (width & 1u) != 0 || (height & 1u) != 0) {
        throw std::invalid_argument(
            "offline_render_frame_12to16: width and height must be even and at least 2x2");
    }
    const std::size_t int_max = static_cast<std::size_t>(std::numeric_limits<int>::max());
    if (width > int_max || height > int_max) {
        throw std::invalid_argument(
            "offline_render_frame_12to16: width and height must not exceed INT_MAX");
    }
    const L5Geometry g = compute_l5_geometry(frame, width, height,
                                             "offline_render_frame_12to16");
    const std::size_t cw = width / 2;
    const std::size_t ch = height / 2;

    check_plane(in.y, in.y_stride, width, height, "input Y");
    check_plane(in.u, in.u_stride, cw, ch, "input U");
    check_plane(in.v, in.v_stride, cw, ch, "input V");
    check_plane(out.y, out.y_stride, width, height, "output Y");
    check_plane(out.u, out.u_stride, cw, ch, "output U");
    check_plane(out.v, out.v_stride, cw, ch, "output V");
    validate_plane_values(in.y, in.y_stride, width, height, "input Y");
    validate_plane_values(in.u, in.u_stride, cw, ch, "input U");
    validate_plane_values(in.v, in.v_stride, cw, ch, "input V");

    ScopedFpEnv fp_guard;
    const ColorTransform ct(frame);

    std::vector<std::uint16_t> y16(width);
    std::vector<std::uint16_t> u16(width);
    std::vector<std::uint16_t> v16(width);
    std::vector<std::uint16_t> rgb_a(width * 3u);
    std::vector<std::uint16_t> rgb_b(width * 3u);
    std::vector<std::uint16_t> yo(width);
    std::vector<std::uint16_t> uo(width);
    std::vector<std::uint16_t> vo(width);
    std::vector<std::uint16_t> vrow_u(cw);
    std::vector<std::uint16_t> vrow_v(cw);
    std::vector<std::uint16_t> hd_u(kDownRing * cw);
    std::vector<std::uint16_t> hd_v(kDownRing * cw);

    std::size_t produced = 0;
    std::size_t emitted = 0;

    const auto emit_chroma_row = [&](std::size_t r) {
        std::uint16_t *dst_u = row_ptr(out.u, out.u_stride, r);
        std::uint16_t *dst_v = row_ptr(out.v, out.v_stride, r);
        const std::ptrdiff_t base = static_cast<std::ptrdiff_t>(2 * r);
        for (std::size_t k = 0; k < cw; ++k) {
            std::int32_t acc_u = 0;
            std::int32_t acc_v = 0;
            for (int t = 0; t < 12; ++t) {
                const std::size_t rr = clamp_idx(base + (t - 5), height) % kDownRing;
                acc_u += kDownV[t] * static_cast<std::int32_t>(hd_u[rr * cw + k]);
                acc_v += kDownV[t] * static_cast<std::int32_t>(hd_v[rr * cw + k]);
            }
            dst_u[k] = static_cast<std::uint16_t>(clamp10((acc_u + 256) >> 9) << 6);
            dst_v[k] = static_cast<std::uint16_t>(clamp10((acc_v + 256) >> 9) << 6);
        }
    };

    // One L5 segment: YUV -> RGB16 -> offline core -> 10-bit YUV 4:4:4.
    // The row kernels are AVX2 in Default mode; the L5 segmentation and the
    // integer upsample/downsample stages stay scalar.
    const auto segment = [&](const Cm29Params &p, std::size_t off, std::size_t seg_w) {
        if (avx2) {
            yuv_to_rgb16_row_avx2(ct, y16.data() + off, u16.data() + off, v16.data() + off,
                                  rgb_a.data(), seg_w);
            rgb16_core_row_avx2(p, lut, rgb_a.data(), rgb_b.data(), seg_w);
            rgb16_to_yuv_row_avx2(rgb_b.data(), yo.data() + off, uo.data() + off,
                                  vo.data() + off, seg_w);
        } else {
            yuv_to_rgb16_row(ct, y16.data() + off, u16.data() + off, v16.data() + off,
                             rgb_a.data(), seg_w);
            rgb16_core_row(p, lut, rgb_a.data(), rgb_b.data(), seg_w);
            rgb16_to_yuv_row(rgb_b.data(), yo.data() + off, uo.data() + off,
                             vo.data() + off, seg_w);
        }
    };

    for (std::size_t lr = 0; lr < height; ++lr) {
        // 1. Chroma upsample and Y << 4 (1.1.0 integer stage).
        upsample_vertical(in.u, in.u_stride, ch, cw, lr, vrow_u.data());
        upsample_vertical(in.v, in.v_stride, ch, cw, lr, vrow_v.data());
        upsample_horizontal(vrow_u.data(), cw, u16.data());
        upsample_horizontal(vrow_v.data(), cw, v16.data());
        const std::uint16_t *ysrc = row_ptr(in.y, in.y_stride, lr);
        for (std::size_t c = 0; c < width; ++c) {
            y16[c] = static_cast<std::uint16_t>(ysrc[c] << 4);
        }

        // 2. L5 row segmentation: margins use the neutral-trim bypass params.
        if (!g.has_margins) {
            segment(params, 0, width);
        } else if (lr < g.top || lr >= height - g.bottom) {
            segment(bypass_params, 0, width);
        } else if (g.left >= width - g.right) {
            segment(bypass_params, 0, width);
        } else {
            const std::size_t inside_w = width - g.left - g.right;
            if (g.left != 0) segment(bypass_params, 0, g.left);
            segment(params, g.left, inside_w);
            if (g.right != 0) segment(bypass_params, width - g.right, g.right);
        }

        // 3. Output luma row: 10-bit << 6.
        std::uint16_t *ydst = row_ptr(out.y, out.y_stride, lr);
        for (std::size_t c = 0; c < width; ++c) {
            ydst[c] = static_cast<std::uint16_t>(yo[c] << 6);
        }

        // 4. Horizontal 9-tap chroma decimation into the 12-row ring.
        const std::size_t slot = lr % kDownRing;
        downsample_horizontal(uo.data(), cw, hd_u.data() + slot * cw);
        downsample_horizontal(vo.data(), cw, hd_v.data() + slot * cw);
        ++produced;

        // 5. Emit every chroma row whose 12-row vertical window is complete.
        while (emitted < ch) {
            const std::size_t need_last =
                std::min<std::size_t>(2 * emitted + 6, height - 1) + 1;
            if (produced < need_last) break;
            emit_chroma_row(emitted);
            ++emitted;
        }
    }
}

}  // namespace dvtrim::offline
