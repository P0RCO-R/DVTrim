// DVTrim 1.1 native core: CM 2.9 frame renderer.  See cm29_frame.hpp for the
// pipeline, memory layout and contract.

#include "cm29_frame.hpp"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

#include "cm29_cache.hpp"

namespace dvtrim::cm29 {

namespace {

// R06 chroma filters.
constexpr std::int32_t kUpH[8] = {22, 94, -524, 2456, 2456, -524, 94, 22};
constexpr std::int32_t kDownH[9] = {11, 47, -262, 1228, 2048, 1228, -262, 47, 11};
constexpr std::int32_t kDownV[12] = {2, 6, -16, -30, 69, 225, 225, 69, -30, -16, 6, 2};

// Vertical chroma decimation keeps the last 12 horizontally filtered rows.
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
        throw std::invalid_argument(std::string("render_frame_12to16: ") + label + " " +
                                    what);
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
    // rows >= 1 is guaranteed by the width/height validation.  The last active
    // row must fit in the address space: (rows - 1) * stride + row_bytes must
    // not overflow, which also guarantees row * stride never overflows.
    if (rows == 0) fail("row count is zero");
    if (rows - 1 > (max - row_bytes) / stride) fail("row*stride overflows");
}

void validate_plane_values(const std::uint16_t *p, std::size_t stride, std::size_t width,
                           std::size_t height, const char *label) {
    for (std::size_t r = 0; r < height; ++r) {
        const std::uint16_t *row = row_ptr(p, stride, r);
        for (std::size_t c = 0; c < width; ++c) {
            if (row[c] > 4095) {
                throw std::invalid_argument(std::string("render_frame_12to16: ") + label +
                                            " sample exceeds 4095");
            }
        }
    }
}

// Vertical 2-tap chroma upsample for luma row `lr` (R06: (3a+b+2)>>2, even
// row 0 passes through, bottom edge replicates the last chroma row).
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

// Horizontal 8-tap upsample of one vertically interpolated chroma row (cw
// samples) into 2*cw 16-bit left-justified samples (R06: odd columns
// (acc+2048)>>12 clamped to [0,4095], then <<4; even columns pass through).
void upsample_horizontal(const std::uint16_t *v, std::size_t cw, std::uint16_t *dst) {
    for (std::size_t k = 0; k < cw; ++k) {
        dst[2 * k] = static_cast<std::uint16_t>(v[k] << 4);
        std::int32_t acc = 0;
        for (int t = 0; t < 8; ++t) {
            const std::size_t idx =
                clamp_idx(static_cast<std::ptrdiff_t>(k) + (t - 3), cw);
            acc += kUpH[t] * static_cast<std::int32_t>(v[idx]);
        }
        const std::uint16_t odd = clamp12((acc + 2048) >> 12);
        dst[2 * k + 1] = static_cast<std::uint16_t>(odd << 4);
    }
}

// Horizontal 9-tap decimation of one 10-bit 4:4:4 row (2*cw samples) into cw
// samples: arithmetic >>12 (truncation), clamped to [0,1023] (R06).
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

void render_frame_12to16(std::size_t width, std::size_t height, const FrameInput &in,
                         const FrameOutput &out, const FrameMetadata &frame,
                         const ToneTables &tables, ColorRowFn color_row,
                         ColorRowFn color_row_bypass) {
    if (width < 2 || height < 2 || (width & 1u) != 0 || (height & 1u) != 0) {
        throw std::invalid_argument(
            "render_frame_12to16: width and height must be even and at least 2x2");
    }
    const std::size_t int_max =
        static_cast<std::size_t>(std::numeric_limits<int>::max());
    if (width > int_max || height > int_max) {
        throw std::invalid_argument(
            "render_frame_12to16: width and height must not exceed INT_MAX");
    }
    // L5 active area (R01): exact luma-pixel rectangle from the raw offsets.
    // An empty active area is invalid and rejected before any work.
    std::size_t l5_top = 0, l5_bottom = 0, l5_left = 0, l5_right = 0;
    if (frame.has_l5) {
        l5_top = frame.l5.offset_top;
        l5_bottom = frame.l5.offset_bottom;
        l5_left = frame.l5.offset_left;
        l5_right = frame.l5.offset_right;
        if (l5_top >= height || l5_bottom >= height - l5_top ||
            l5_left >= width || l5_right >= width - l5_left) {
            throw std::invalid_argument(
                "render_frame_12to16: L5 active area is empty "
                "(offsets must leave at least one row and one column)");
        }
    }
    // R07 right-edge tail: for widths >= 8 the official renderer bypasses
    // the tone map on the last max(R, min(R + pad, 8)) luma columns, where R
    // is the raw L5 right offset (0 without L5) and pad = (-width) % 8.
    // Widths below 8 keep the raw right offset.  The raw geometry was
    // validated above; the widened right margin is always < width.
    std::size_t l5_right_eff = l5_right;
    if (width >= 8) {
        const std::size_t pad = (8 - (width & 7u)) & 7u;
        const std::size_t widened = l5_right + pad;
        const std::size_t capped = (widened < 8) ? widened : 8;
        if (capped > l5_right_eff) l5_right_eff = capped;
    }
    const bool has_margins = (l5_top | l5_bottom | l5_left | l5_right_eff) != 0;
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

    const ColorRowFn row_fn = (color_row != nullptr) ? color_row : &color_row_scalar;
    const ColorRowFn bypass_fn =
        (color_row_bypass != nullptr) ? color_row_bypass : &color_row_scalar_bypass;

    // Everything floating point below (ColorTransform construction, scalar
    // or injected colour row kernel) runs with a clean FP environment.
    ScopedFpEnv fp_guard;
    const ColorTransform ct(frame);

    // O(width) row buffers and ring buffers; no full-frame intermediate.
    std::vector<std::uint16_t> y16(width);
    std::vector<std::uint16_t> u16(width);
    std::vector<std::uint16_t> v16(width);
    std::vector<std::uint16_t> yo(width);
    std::vector<std::uint16_t> uo(width);
    std::vector<std::uint16_t> vo(width);
    std::vector<std::uint16_t> vrow_u(cw);
    std::vector<std::uint16_t> vrow_v(cw);
    std::vector<std::uint16_t> hd_u(kDownRing * cw);
    std::vector<std::uint16_t> hd_v(kDownRing * cw);

    std::size_t produced = 0;  // luma rows processed so far (rows 0..produced-1)
    std::size_t emitted = 0;   // chroma output rows written so far

    const auto emit_chroma_row = [&](std::size_t r) {
        std::uint16_t *dst_u = row_ptr(out.u, out.u_stride, r);
        std::uint16_t *dst_v = row_ptr(out.v, out.v_stride, r);
        const std::ptrdiff_t base = static_cast<std::ptrdiff_t>(2 * r);
        for (std::size_t k = 0; k < cw; ++k) {
            std::int32_t acc_u = 0;
            std::int32_t acc_v = 0;
            for (int t = 0; t < 12; ++t) {
                const std::size_t rr =
                    clamp_idx(base + (t - 5), height) % kDownRing;
                acc_u += kDownV[t] * static_cast<std::int32_t>(hd_u[rr * cw + k]);
                acc_v += kDownV[t] * static_cast<std::int32_t>(hd_v[rr * cw + k]);
            }
            dst_u[k] = static_cast<std::uint16_t>(clamp10((acc_u + 256) >> 9) << 6);
            dst_v[k] = static_cast<std::uint16_t>(clamp10((acc_v + 256) >> 9) << 6);
        }
    };

    for (std::size_t lr = 0; lr < height; ++lr) {
        // 1. Chroma upsample: vertical first, then horizontal (R06).
        upsample_vertical(in.u, in.u_stride, ch, cw, lr, vrow_u.data());
        upsample_vertical(in.v, in.v_stride, ch, cw, lr, vrow_v.data());
        upsample_horizontal(vrow_u.data(), cw, u16.data());
        upsample_horizontal(vrow_v.data(), cw, v16.data());

        // 2. Luma: Y12 << 4 (R02).
        const std::uint16_t *ysrc = row_ptr(in.y, in.y_stride, lr);
        for (std::size_t c = 0; c < width; ++c) {
            y16[c] = static_cast<std::uint16_t>(ysrc[c] << 4);
        }

        // 3. Colour kernel row -> 10-bit 4:4:4.  Without L5 margins the whole
        // row is one injected call (no extra overhead).  With margins each
        // row is split into left margin / active interior / right margin:
        // margins use bypass_fn (only the L2 tone map is bypassed), the
        // interior uses row_fn.
        if (!has_margins) {
            row_fn(ct, tables, y16.data(), u16.data(), v16.data(), yo.data(), uo.data(),
                   vo.data(), width);
        } else if (lr < l5_top || lr >= height - l5_bottom) {
            bypass_fn(ct, tables, y16.data(), u16.data(), v16.data(),
                                    yo.data(), uo.data(), vo.data(), width);
        } else if (l5_left >= width - l5_right_eff) {
            // Effective right margin covers the whole active width: bypass
            // the full row (also avoids unsigned subtraction underflow).
            bypass_fn(ct, tables, y16.data(), u16.data(), v16.data(),
                                    yo.data(), uo.data(), vo.data(), width);
        } else {
            const std::size_t inside_w = width - l5_left - l5_right_eff;
            if (l5_left != 0) {
                bypass_fn(ct, tables, y16.data(), u16.data(), v16.data(),
                                        yo.data(), uo.data(), vo.data(), l5_left);
            }
            row_fn(ct, tables, y16.data() + l5_left, u16.data() + l5_left,
                   v16.data() + l5_left, yo.data() + l5_left, uo.data() + l5_left,
                   vo.data() + l5_left, inside_w);
            if (l5_right_eff != 0) {
                const std::size_t r0 = width - l5_right_eff;
                bypass_fn(ct, tables, y16.data() + r0, u16.data() + r0,
                                        v16.data() + r0, yo.data() + r0, uo.data() + r0,
                                        vo.data() + r0, l5_right_eff);
            }
        }

        // 4. Output luma row: 10-bit << 6.
        std::uint16_t *ydst = row_ptr(out.y, out.y_stride, lr);
        for (std::size_t c = 0; c < width; ++c) {
            ydst[c] = static_cast<std::uint16_t>(yo[c] << 6);
        }

        // 5. Horizontal 9-tap chroma decimation into the 12-row ring.
        const std::size_t slot = lr % kDownRing;
        downsample_horizontal(uo.data(), cw, hd_u.data() + slot * cw);
        downsample_horizontal(vo.data(), cw, hd_v.data() + slot * cw);
        ++produced;

        // 6. Emit every chroma row whose 12-row vertical window is complete.
        // Output row r needs rows 2r-5..2r+6 clamped to [0, height-1]; the
        // last needed row is min(2r+6, height-1).
        while (emitted < ch) {
            const std::size_t need_last =
                std::min<std::size_t>(2 * emitted + 6, height - 1) + 1;
            if (produced < need_last) break;
            emit_chroma_row(emitted);
            ++emitted;
        }
    }
}

}  // namespace dvtrim::cm29
