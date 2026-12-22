// Self-contained acceptance test for the CM 2.9 frame renderer
// (render_frame_12to16, src/cm29_frame.{hpp,cpp}).
//
// Build (from DVTrim/):
//   g++ -std=c++20 -O3 -mavx2 -ffp-contract=off -fno-fast-math -Isrc
//       tests/native/test_frame.cpp src/cm29_tables.cpp src/cm29_cache.cpp
//       src/cm29_color.cpp src/cm29_frame.cpp <cm29_fixed_data.o> -o test_frame
//
// Covers: independent full-frame reference (R02/R06/R07 formulas), even
// sizes down to 2x2 and non-multiple-of-8 widths, independent byte strides,
// padding sentinels not overwritten, input not modified, injectable colour
// row function, argument validation, and ScopedFpEnv restore on success and
// exception.  L5 (R01) is tested absent (has_l5 == false, offsets ignored),
// explicit all-zero (equivalent to no margins), even margins, odd offsets
// (exact luma-pixel rectangle, never rounded to even), R07 right-edge tail
// widths 130/132/134/136 with R = 0/1/3/7/8/12, extreme narrow active areas,
// dynamic per-frame L5 sequences and injectable row calls; invalid (empty
// active area) margins are
// rejected without modifying input or output.  Also covers rejection of
// odd-byte strides, misaligned pointers, row*stride overflow and dimensions
// above INT_MAX.

#include "cm29_frame.hpp"
#include "cm29_color.hpp"
#include "cm29_tables.hpp"
#include "cm29_types.hpp"

#include <algorithm>
#include <cfenv>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#if defined(_MSC_VER)
#include <float.h>
#endif
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

#if defined(__x86_64__) || defined(__i386__) || defined(_M_X64) || defined(_M_IX86)
#include <xmmintrin.h>
#define TEST_HAS_MXCSR 1
#else
#define TEST_HAS_MXCSR 0
#endif

using namespace dvtrim::cm29;

namespace {

int g_failures = 0;

void check(bool cond, const std::string &msg) {
    if (!cond) {
        std::printf("FAIL: %s\n", msg.c_str());
        ++g_failures;
    }
}

#if defined(_MSC_VER) && (defined(_M_X64) || defined(_M_IX86))
unsigned read_rounding_control() {
    unsigned value = 0;
    _controlfp_s(&value, 0, 0);
    return value & _MCW_RC;
}

void set_rounding_toward_zero() {
    unsigned unused = 0;
    _controlfp_s(&unused, _RC_CHOP, _MCW_RC);
}
#endif

struct Rng {
    std::uint64_t s;
    explicit Rng(std::uint64_t seed) : s(seed) {}
    std::uint64_t next() {
        std::uint64_t z = (s += 0x9E3779B97F4A7C15ull);
        z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
        z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
        return z ^ (z >> 31);
    }
    std::uint16_t value(std::uint16_t maxv) {
        return static_cast<std::uint16_t>(next() % (static_cast<std::uint64_t>(maxv) + 1));
    }
};

FrameMetadata make_frame() {
    FrameMetadata f;
    f.frame_index = 0;
    f.has_dm = true;
    f.has_l1 = true;
    f.has_l5 = false;
    f.l1_min_pq = 0;
    f.l1_avg_pq = 1229;
    f.l1_max_pq = 3079;
    f.source_min_pq = 7;
    f.source_max_pq = 3079;
    f.source_diagonal = 42;
    const std::int16_t ycc[9] = {9574, 0, 13802, 9574, -1540, -5348, 9574, 17610, 0};
    for (int i = 0; i < 9; ++i) f.ycc_to_rgb_coef[static_cast<std::size_t>(i)] = ycc[i];
    f.ycc_to_rgb_offset = {16777216u, 134217728u, 134217728u};
    const std::int16_t lms[9] = {7222, 8771, 390, 2654, 12430, 1300, 0, 422, 15962};
    for (int i = 0; i < 9; ++i) f.rgb_to_lms_coef[static_cast<std::size_t>(i)] = lms[i];
    L2Block l2;
    l2.target_max_pq = 2081;
    l2.trim_slope = 2048;
    l2.trim_offset = 2048;
    l2.trim_power = 2048;
    l2.trim_chroma_weight = 2048;
    l2.trim_saturation_gain = 2048;
    l2.ms_weight = 2048;
    f.l2_blocks.push_back(l2);
    return f;
}

std::uint16_t rd16(const std::uint8_t *p) {
    return static_cast<std::uint16_t>(p[0] | (static_cast<std::uint16_t>(p[1]) << 8));
}

void wr16(std::uint8_t *p, std::uint16_t v) {
    p[0] = static_cast<std::uint8_t>(v & 0xFFu);
    p[1] = static_cast<std::uint8_t>((v >> 8) & 0xFFu);
}

std::int32_t clamp10(std::int32_t v) {
    if (v < 0) return 0;
    if (v > 1023) return 1023;
    return v;
}

std::int32_t clamp12(std::int32_t v) {
    if (v < 0) return 0;
    if (v > 4095) return 4095;
    return v;
}

std::size_t clamp_idx(std::ptrdiff_t i, std::size_t n) {
    if (i < 0) return 0;
    if (i >= static_cast<std::ptrdiff_t>(n)) return n - 1;
    return static_cast<std::size_t>(i);
}

// Independent full-frame reference (deliberately simple, allocates full
// frame; not used by the implementation).
std::vector<std::uint16_t> ref_upsample(const std::vector<std::uint16_t> &p, std::size_t wc,
                                        std::size_t hc, std::size_t W, std::size_t H) {
    std::vector<std::int64_t> v(H * wc);
    for (std::size_t r = 0; r < H; ++r) {
        const std::size_t k = r / 2;
        for (std::size_t c = 0; c < wc; ++c) {
            const std::int64_t cur = p[k * wc + c];
            if ((r & 1u) == 0) {
                if (k == 0) {
                    v[r * wc + c] = cur;
                } else {
                    v[r * wc + c] = (3 * cur + p[(k - 1) * wc + c] + 2) >> 2;
                }
            } else {
                const std::size_t kn = std::min(k + 1, hc - 1);
                v[r * wc + c] = (3 * cur + p[kn * wc + c] + 2) >> 2;
            }
        }
    }
    const std::int64_t taps[8] = {22, 94, -524, 2456, 2456, -524, 94, 22};
    std::vector<std::uint16_t> out(H * W);
    for (std::size_t r = 0; r < H; ++r) {
        for (std::size_t x = 0; x < W; ++x) {
            if ((x & 1u) == 0) {
                out[r * W + x] = static_cast<std::uint16_t>(v[r * wc + x / 2] << 4);
            } else {
                const std::ptrdiff_t k = static_cast<std::ptrdiff_t>(x / 2);
                std::int64_t acc = 0;
                for (int t = 0; t < 8; ++t) {
                    const std::size_t idx = clamp_idx(k + (t - 3), wc);
                    acc += taps[t] * v[r * wc + idx];
                }
                const std::int32_t q =
                    clamp12(static_cast<std::int32_t>((acc + 2048) >> 12));
                out[r * W + x] = static_cast<std::uint16_t>(q << 4);
            }
        }
    }
    return out;
}

struct RefOut {
    std::vector<std::uint16_t> y, u, v;
};

RefOut ref_render(std::size_t W, std::size_t H, const FrameMetadata &frame,
                  const ToneTables &tables, const std::vector<std::uint16_t> &y12,
                  const std::vector<std::uint16_t> &u12, const std::vector<std::uint16_t> &v12,
                  const L5ActiveArea *l5 = nullptr) {
    const std::size_t cw = W / 2, ch = H / 2;
    const std::vector<std::uint16_t> u16 = ref_upsample(u12, cw, ch, W, H);
    const std::vector<std::uint16_t> v16 = ref_upsample(v12, cw, ch, W, H);
    std::vector<std::uint16_t> y16(W * H), Y10(W * H), U10(W * H), V10(W * H);
    for (std::size_t i = 0; i < W * H; ++i) {
        y16[i] = static_cast<std::uint16_t>(y12[i] << 4);
    }
    const ColorTransform ct(frame);
    const std::size_t lt = (l5 != nullptr) ? l5->offset_top : 0;
    const std::size_t lb = (l5 != nullptr) ? l5->offset_bottom : 0;
    const std::size_t ll = (l5 != nullptr) ? l5->offset_left : 0;
    std::size_t lr = (l5 != nullptr) ? l5->offset_right : 0;
    if (W >= 8) {
        const std::size_t pad = (8 - (W & 7u)) & 7u;
        lr = std::max(lr, std::min(lr + pad, static_cast<std::size_t>(8)));
    }
    const bool has_margins = (lt | lb | ll | lr) != 0;
    std::vector<std::uint16_t> ti(W), tu(W), tv(W);
    for (std::size_t r = 0; r < H; ++r) {
        const std::uint16_t *ry = &y16[r * W];
        const std::uint16_t *ru = &u16[r * W];
        const std::uint16_t *rv = &v16[r * W];
        std::uint16_t *oy = &Y10[r * W];
        std::uint16_t *ou = &U10[r * W];
        std::uint16_t *ov = &V10[r * W];
        if (!has_margins) {
            color_row_scalar(ct, tables, ry, ru, rv, oy, ou, ov, W);
        } else if (r < lt || r >= H - lb || ll >= W - lr) {
            color_row_scalar_bypass(ct, tables, ry, ru, rv, oy, ou, ov, W);
        } else if (ll == 0 && lr == 0) {
            color_row_scalar(ct, tables, ry, ru, rv, oy, ou, ov, W);
        } else {
            // Independent per-pixel selection of inside/outside kernels.
            color_row_scalar(ct, tables, ry, ru, rv, ti.data(), tu.data(), tv.data(), W);
            color_row_scalar_bypass(ct, tables, ry, ru, rv, oy, ou, ov, W);
            for (std::size_t c = ll; c < W - lr; ++c) {
                oy[c] = ti[c];
                ou[c] = tu[c];
                ov[c] = tv[c];
            }
        }
    }
    const std::int64_t dh[9] = {11, 47, -262, 1228, 2048, 1228, -262, 47, 11};
    const std::int64_t dv[12] = {2, 6, -16, -30, 69, 225, 225, 69, -30, -16, 6, 2};
    const std::int64_t dhoff[9] = {-7, -5, -3, -1, 0, 1, 3, 5, 7};
    RefOut out;
    out.y.resize(W * H);
    out.u.resize(cw * ch);
    out.v.resize(cw * ch);
    for (std::size_t i = 0; i < W * H; ++i) out.y[i] = static_cast<std::uint16_t>(Y10[i] << 6);
    std::vector<std::int32_t> hu(H * cw), hv(H * cw);
    for (std::size_t r = 0; r < H; ++r) {
        for (std::size_t k = 0; k < cw; ++k) {
            const std::ptrdiff_t c0 = static_cast<std::ptrdiff_t>(2 * k);
            std::int64_t au = 0, av = 0;
            for (int t = 0; t < 9; ++t) {
                const std::size_t idx = clamp_idx(c0 + dhoff[t], W);
                au += dh[t] * U10[r * W + idx];
                av += dh[t] * V10[r * W + idx];
            }
            hu[r * cw + k] = clamp10(static_cast<std::int32_t>(au >> 12));
            hv[r * cw + k] = clamp10(static_cast<std::int32_t>(av >> 12));
        }
    }
    for (std::size_t r = 0; r < ch; ++r) {
        for (std::size_t k = 0; k < cw; ++k) {
            std::int64_t au = 0, av = 0;
            for (int t = 0; t < 12; ++t) {
                const std::size_t rr = clamp_idx(static_cast<std::ptrdiff_t>(2 * r) + (t - 5), H);
                au += dv[t] * hu[rr * cw + k];
                av += dv[t] * hv[rr * cw + k];
            }
            out.u[r * cw + k] =
                static_cast<std::uint16_t>(clamp10(static_cast<std::int32_t>((au + 256) >> 9)) << 6);
            out.v[r * cw + k] =
                static_cast<std::uint16_t>(clamp10(static_cast<std::int32_t>((av + 256) >> 9)) << 6);
        }
    }
    return out;
}

struct PlaneBuf {
    std::vector<std::uint8_t> bytes;
    std::size_t stride = 0;
    std::size_t rows = 0;
    std::size_t active_w = 0;
};

constexpr std::size_t kTail = 32;

PlaneBuf make_plane(std::size_t w, std::size_t rows, std::size_t pad_bytes, std::uint8_t fill) {
    PlaneBuf b;
    b.stride = w * 2 + pad_bytes;
    b.rows = rows;
    b.active_w = w;
    b.bytes.assign(b.stride * rows + kTail, fill);
    return b;
}

void put_row(PlaneBuf &b, std::size_t r, const std::vector<std::uint16_t> &src, std::size_t w,
             std::size_t src_row) {
    for (std::size_t c = 0; c < w; ++c) {
        wr16(&b.bytes[r * b.stride + c * 2], src[src_row * w + c]);
    }
}

// Verify every byte outside the active samples of every row is untouched.
bool padding_intact(const PlaneBuf &b, std::uint8_t sentinel) {
    for (std::size_t r = 0; r < b.rows; ++r) {
        const std::size_t begin = r * b.stride;
        const std::size_t active_end = begin + b.active_w * 2;
        const std::size_t row_end = begin + b.stride;
        for (std::size_t i = active_end; i < row_end; ++i) {
            if (b.bytes[i] != sentinel) return false;
        }
    }
    for (std::size_t i = b.rows * b.stride; i < b.bytes.size(); ++i) {
        if (b.bytes[i] != sentinel) return false;
    }
    return true;
}

bool compare_plane(const PlaneBuf &out, const std::vector<std::uint16_t> &want,
                   std::size_t w, std::size_t rows, std::string &msg) {
    for (std::size_t r = 0; r < rows; ++r) {
        for (std::size_t c = 0; c < w; ++c) {
            const std::uint16_t got = rd16(&out.bytes[r * out.stride + c * 2]);
            const std::uint16_t exp = want[r * w + c];
            if (got != exp) {
                char buf[200];
                std::snprintf(buf, sizeof(buf),
                              "row %zu col %zu: got %u want %u (0x%04x vs 0x%04x)", r, c,
                              static_cast<unsigned>(got), static_cast<unsigned>(exp),
                              static_cast<unsigned>(got), static_cast<unsigned>(exp));
                msg += buf;
                return false;
            }
        }
    }
    return true;
}

struct Pattern {
    std::vector<std::uint16_t> y, u, v;
};

Pattern make_pattern(std::size_t W, std::size_t H, int kind, std::uint64_t seed) {
    const std::size_t cw = W / 2, ch = H / 2;
    Pattern p;
    p.y.resize(W * H);
    p.u.resize(cw * ch);
    p.v.resize(cw * ch);
    Rng rng(seed);
    for (std::size_t r = 0; r < H; ++r) {
        for (std::size_t c = 0; c < W; ++c) {
            std::uint16_t val = 0;
            if (kind == 0) {
                val = rng.value(4095);  // includes low bits (R02 extension)
            } else if (kind == 1) {     // low bits nonzero only
                val = static_cast<std::uint16_t>(rng.value(4095) & 0x3);
            } else if (kind == 2) {     // extremes / edges
                const std::uint64_t k = (r * 7 + c * 13) % 5;
                val = (k == 0) ? 0 : (k == 1) ? 4095 : (k == 2) ? 4092 : (k == 3) ? 3
                                                                             : 2048;
            } else {                    // horizontal / vertical ramps
                val = static_cast<std::uint16_t>((r * 97 + c * 53) % 4096);
            }
            p.y[r * W + c] = val;
        }
    }
    for (std::size_t r = 0; r < ch; ++r) {
        for (std::size_t c = 0; c < cw; ++c) {
            if (kind == 0) {
                p.u[r * cw + c] = rng.value(4095);
                p.v[r * cw + c] = rng.value(4095);
            } else if (kind == 1) {
                p.u[r * cw + c] = static_cast<std::uint16_t>(rng.value(4095) & 0x3);
                p.v[r * cw + c] = static_cast<std::uint16_t>(rng.value(4095) & 0x3);
            } else if (kind == 2) {
                const std::uint64_t k = (r * 3 + c * 5) % 4;
                p.u[r * cw + c] = (k == 0) ? 0 : (k == 1) ? 4095 : (k == 2) ? 1 : 4094;
                p.v[r * cw + c] = (k == 0) ? 4095 : (k == 1) ? 0 : (k == 2) ? 4094 : 2;
            } else {
                p.u[r * cw + c] = static_cast<std::uint16_t>((c * 311 + r * 17) % 4096);
                p.v[r * cw + c] = static_cast<std::uint16_t>((r * 293 + c * 41) % 4096);
            }
        }
    }
    return p;
}

bool render_case(const std::string &name, std::size_t W, std::size_t H, int kind,
                 std::uint64_t seed, std::size_t pad_in, std::size_t pad_out,
                 ColorRowFn row_fn = nullptr, const L5ActiveArea *l5 = nullptr) {
    FrameMetadata frame = make_frame();
    if (l5 != nullptr) {
        frame.has_l5 = true;
        frame.l5 = *l5;
    }
    const ToneTables tables = build_tone_tables(frame);
    const Pattern pat = make_pattern(W, H, kind, seed);
    const std::size_t cw = W / 2, ch = H / 2;
    const RefOut ref = ref_render(W, H, frame, tables, pat.y, pat.u, pat.v, l5);

    const std::uint8_t kInPadSentinel = 0x5Au;
    const std::uint8_t kOutPadSentinel = 0xA5u;
    PlaneBuf iy = make_plane(W, H, pad_in, kInPadSentinel);
    PlaneBuf iu = make_plane(cw, ch, pad_in + 2, kInPadSentinel);
    PlaneBuf iv = make_plane(cw, ch, pad_in + 4, kInPadSentinel);
    for (std::size_t r = 0; r < H; ++r) put_row(iy, r, pat.y, W, r);
    for (std::size_t r = 0; r < ch; ++r) {
        put_row(iu, r, pat.u, cw, r);
        put_row(iv, r, pat.v, cw, r);
    }
    const PlaneBuf iy0 = iy, iu0 = iu, iv0 = iv;

    PlaneBuf oy = make_plane(W, H, pad_out, kOutPadSentinel);
    PlaneBuf ou = make_plane(cw, ch, pad_out + 2, kOutPadSentinel);
    PlaneBuf ov = make_plane(cw, ch, pad_out + 4, kOutPadSentinel);

    FrameInput in;
    in.y = reinterpret_cast<const std::uint16_t *>(iy.bytes.data());
    in.u = reinterpret_cast<const std::uint16_t *>(iu.bytes.data());
    in.v = reinterpret_cast<const std::uint16_t *>(iv.bytes.data());
    in.y_stride = iy.stride;
    in.u_stride = iu.stride;
    in.v_stride = iv.stride;
    FrameOutput out;
    out.y = reinterpret_cast<std::uint16_t *>(oy.bytes.data());
    out.u = reinterpret_cast<std::uint16_t *>(ou.bytes.data());
    out.v = reinterpret_cast<std::uint16_t *>(ov.bytes.data());
    out.y_stride = oy.stride;
    out.u_stride = ou.stride;
    out.v_stride = ov.stride;

    render_frame_12to16(W, H, in, out, frame, tables, row_fn);

    bool ok = true;
    std::string msg;
    if (!compare_plane(oy, ref.y, W, H, msg)) { ok = false; msg = "Y " + msg; }
    else if (!compare_plane(ou, ref.u, cw, ch, msg)) { ok = false; msg = "U " + msg; }
    else if (!compare_plane(ov, ref.v, cw, ch, msg)) { ok = false; msg = "V " + msg; }
    if (!ok) check(false, name + ": " + msg);
    if (!padding_intact(oy, kOutPadSentinel)) check(false, name + ": Y output padding overwritten");
    if (!padding_intact(ou, kOutPadSentinel)) check(false, name + ": U output padding overwritten");
    if (!padding_intact(ov, kOutPadSentinel)) check(false, name + ": V output padding overwritten");
    if (iy.bytes != iy0.bytes || iu.bytes != iu0.bytes || iv.bytes != iv0.bytes) {
        check(false, name + ": input buffer modified");
    }
    // Low 6 bits of every output sample must be zero (10-bit << 6).
    for (std::size_t r = 0; r < H && ok; ++r) {
        for (std::size_t c = 0; c < W; ++c) {
            if ((rd16(&oy.bytes[r * oy.stride + c * 2]) & 0x3Fu) != 0) {
                ok = false;
                check(false, name + ": Y low 6 bits nonzero");
                break;
            }
        }
    }
    for (std::size_t r = 0; r < ch && ok; ++r) {
        for (std::size_t c = 0; c < cw; ++c) {
            if ((rd16(&ou.bytes[r * ou.stride + c * 2]) & 0x3Fu) != 0 ||
                (rd16(&ov.bytes[r * ov.stride + c * 2]) & 0x3Fu) != 0) {
                ok = false;
                check(false, name + ": chroma low 6 bits nonzero");
                break;
            }
        }
    }
    return ok;
}

int g_row_calls = 0;
int g_throw_on_call = -1;

void counting_row(const ColorTransform &ct, const ToneTables &tables,
                  const std::uint16_t *y, const std::uint16_t *u, const std::uint16_t *v,
                  std::uint16_t *yo, std::uint16_t *uo, std::uint16_t *vo, std::size_t width) {
    ++g_row_calls;
    if (g_throw_on_call == g_row_calls) throw std::runtime_error("injected row failure");
    color_row_scalar(ct, tables, y, u, v, yo, uo, vo, width);
}

template <typename Fn>
void expect_invalid(const std::string &name, Fn &&fn) {
    try {
        fn();
        check(false, name + ": expected std::invalid_argument, no exception");
    } catch (const std::invalid_argument &) {
        // expected
    } catch (const std::exception &e) {
        check(false, name + ": wrong exception: " + std::string(e.what()));
    }
}

void validation_tests(const FrameMetadata &frame, const ToneTables &tables) {
    const std::size_t W = 8, H = 8;
    std::vector<std::uint16_t> buf_y(W * H, 100), buf_u((W / 2) * (H / 2), 200),
        buf_v((W / 2) * (H / 2), 300);
    std::vector<std::uint16_t> out_y(W * H, 0), out_u((W / 2) * (H / 2), 0),
        out_v((W / 2) * (H / 2), 0);
    FrameInput in;
    in.y = buf_y.data();
    in.u = buf_u.data();
    in.v = buf_v.data();
    in.y_stride = W * 2;
    in.u_stride = (W / 2) * 2;
    in.v_stride = (W / 2) * 2;
    FrameOutput out;
    out.y = out_y.data();
    out.u = out_u.data();
    out.v = out_v.data();
    out.y_stride = W * 2;
    out.u_stride = (W / 2) * 2;
    out.v_stride = (W / 2) * 2;

    expect_invalid("width 0", [&] { render_frame_12to16(0, H, in, out, frame, tables); });
    expect_invalid("width 1", [&] { render_frame_12to16(1, H, in, out, frame, tables); });
    expect_invalid("width 3", [&] { render_frame_12to16(3, H, in, out, frame, tables); });
    expect_invalid("height 0", [&] { render_frame_12to16(W, 0, in, out, frame, tables); });
    expect_invalid("height 1", [&] { render_frame_12to16(W, 1, in, out, frame, tables); });
    expect_invalid("height 5", [&] { render_frame_12to16(W, 5, in, out, frame, tables); });
    expect_invalid("width 2 height 0", [&] { render_frame_12to16(2, 0, in, out, frame, tables); });

    { FrameInput bad = in; bad.y = nullptr;
      expect_invalid("null input Y", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { FrameInput bad = in; bad.u = nullptr;
      expect_invalid("null input U", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { FrameInput bad = in; bad.v = nullptr;
      expect_invalid("null input V", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { FrameOutput bad = out; bad.y = nullptr;
      expect_invalid("null output Y", [&] { render_frame_12to16(W, H, in, bad, frame, tables); }); }
    { FrameOutput bad = out; bad.u = nullptr;
      expect_invalid("null output U", [&] { render_frame_12to16(W, H, in, bad, frame, tables); }); }
    { FrameOutput bad = out; bad.v = nullptr;
      expect_invalid("null output V", [&] { render_frame_12to16(W, H, in, bad, frame, tables); }); }

    { FrameInput bad = in; bad.y_stride = W * 2 - 2;
      expect_invalid("input Y stride too small", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { FrameInput bad = in; bad.u_stride = (W / 2) * 2 - 2;
      expect_invalid("input U stride too small", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { FrameInput bad = in; bad.v_stride = (W / 2) * 2 - 2;
      expect_invalid("input V stride too small", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { FrameOutput bad = out; bad.y_stride = W * 2 - 2;
      expect_invalid("output Y stride too small", [&] { render_frame_12to16(W, H, in, bad, frame, tables); }); }
    { FrameOutput bad = out; bad.u_stride = (W / 2) * 2 - 2;
      expect_invalid("output U stride too small", [&] { render_frame_12to16(W, H, in, bad, frame, tables); }); }
    { FrameOutput bad = out; bad.v_stride = (W / 2) * 2 - 2;
      expect_invalid("output V stride too small", [&] { render_frame_12to16(W, H, in, bad, frame, tables); }); }

    { std::vector<std::uint16_t> bad_y = buf_y; bad_y[3] = 4096;
      FrameInput bad = in; bad.y = bad_y.data();
      expect_invalid("input Y sample 4096", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { std::vector<std::uint16_t> bad_u = buf_u; bad_u[1] = 4096;
      FrameInput bad = in; bad.u = bad_u.data();
      expect_invalid("input U sample 4096", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { std::vector<std::uint16_t> bad_v = buf_v; bad_v[1] = 65535;
      FrameInput bad = in; bad.v = bad_v.data();
      expect_invalid("input V sample 65535", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }

    // Odd-byte strides are rejected for every plane (input and output).
    { FrameInput bad = in; bad.y_stride = W * 2 + 1;
      expect_invalid("input Y odd stride", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { FrameInput bad = in; bad.u_stride = (W / 2) * 2 + 1;
      expect_invalid("input U odd stride", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { FrameInput bad = in; bad.v_stride = (W / 2) * 2 + 1;
      expect_invalid("input V odd stride", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { FrameOutput bad = out; bad.y_stride = W * 2 + 1;
      expect_invalid("output Y odd stride", [&] { render_frame_12to16(W, H, in, bad, frame, tables); }); }
    { FrameOutput bad = out; bad.u_stride = (W / 2) * 2 + 1;
      expect_invalid("output U odd stride", [&] { render_frame_12to16(W, H, in, bad, frame, tables); }); }
    { FrameOutput bad = out; bad.v_stride = (W / 2) * 2 + 1;
      expect_invalid("output V odd stride", [&] { render_frame_12to16(W, H, in, bad, frame, tables); }); }

    // Plane pointers must be aligned to 2 bytes.
    const auto misaligned_const = [](const std::uint16_t *p) {
        return reinterpret_cast<const std::uint16_t *>(reinterpret_cast<std::uintptr_t>(p) + 1);
    };
    const auto misaligned_mut = [](std::uint16_t *p) {
        return reinterpret_cast<std::uint16_t *>(reinterpret_cast<std::uintptr_t>(p) + 1);
    };
    { FrameInput bad = in; bad.y = misaligned_const(in.y);
      expect_invalid("misaligned input Y", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { FrameInput bad = in; bad.u = misaligned_const(in.u);
      expect_invalid("misaligned input U", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { FrameInput bad = in; bad.v = misaligned_const(in.v);
      expect_invalid("misaligned input V", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { FrameOutput bad = out; bad.y = misaligned_mut(out.y);
      expect_invalid("misaligned output Y", [&] { render_frame_12to16(W, H, in, bad, frame, tables); }); }
    { FrameOutput bad = out; bad.u = misaligned_mut(out.u);
      expect_invalid("misaligned output U", [&] { render_frame_12to16(W, H, in, bad, frame, tables); }); }
    { FrameOutput bad = out; bad.v = misaligned_mut(out.v);
      expect_invalid("misaligned output V", [&] { render_frame_12to16(W, H, in, bad, frame, tables); }); }

    // row * stride arithmetic overflow is rejected for every plane.
    const std::size_t kHugeEvenStride = std::numeric_limits<std::size_t>::max() - 1;
    { FrameInput bad = in; bad.y_stride = kHugeEvenStride;
      expect_invalid("input Y row*stride overflow", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { FrameInput bad = in; bad.u_stride = kHugeEvenStride;
      expect_invalid("input U row*stride overflow", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { FrameInput bad = in; bad.v_stride = kHugeEvenStride;
      expect_invalid("input V row*stride overflow", [&] { render_frame_12to16(W, H, bad, out, frame, tables); }); }
    { FrameOutput bad = out; bad.y_stride = kHugeEvenStride;
      expect_invalid("output Y row*stride overflow", [&] { render_frame_12to16(W, H, in, bad, frame, tables); }); }
    { FrameOutput bad = out; bad.u_stride = kHugeEvenStride;
      expect_invalid("output U row*stride overflow", [&] { render_frame_12to16(W, H, in, bad, frame, tables); }); }
    { FrameOutput bad = out; bad.v_stride = kHugeEvenStride;
      expect_invalid("output V row*stride overflow", [&] { render_frame_12to16(W, H, in, bad, frame, tables); }); }

    // Dimensions exceeding INT_MAX are rejected.
    const std::size_t kTooBig =
        static_cast<std::size_t>(std::numeric_limits<int>::max()) + 1;
    expect_invalid("width above INT_MAX", [&] { render_frame_12to16(kTooBig, H, in, out, frame, tables); });
    expect_invalid("height above INT_MAX", [&] { render_frame_12to16(W, kTooBig, in, out, frame, tables); });
    expect_invalid("width SIZE_MAX-1", [&] {
        render_frame_12to16(std::numeric_limits<std::size_t>::max() - 1, H, in, out, frame, tables);
    });

    // L5: absent L5 ignores stored offsets; explicit L5 with all four offsets
    // zero is accepted and equals the no-L5 output; any non-zero offset is
    // rejected while the feature is reserved.
    {
        FrameMetadata ignored_l5 = frame;
        ignored_l5.has_l5 = false;
        ignored_l5.l5 = L5ActiveArea{1, 2, 3, 4};
        std::vector<std::uint16_t> ty(out_y.size(), 0), tu(out_u.size(), 0),
            tv(out_v.size(), 0);
        FrameOutput tmp = out;
        tmp.y = ty.data();
        tmp.u = tu.data();
        tmp.v = tv.data();
        bool ok = true;
        try {
            render_frame_12to16(W, H, in, tmp, ignored_l5, tables);
        } catch (const std::exception &) {
            ok = false;
        }
        check(ok, "has_l5=false ignores l5 offsets");
    }
    {
        FrameMetadata zero_l5 = frame;
        zero_l5.has_l5 = true;
        zero_l5.l5 = L5ActiveArea{};
        render_frame_12to16(W, H, in, out, frame, tables);
        const std::vector<std::uint16_t> base_y = out_y, base_u = out_u, base_v = out_v;
        std::fill(out_y.begin(), out_y.end(), 0);
        std::fill(out_u.begin(), out_u.end(), 0);
        std::fill(out_v.begin(), out_v.end(), 0);
        bool ok = true;
        try {
            render_frame_12to16(W, H, in, out, zero_l5, tables);
        } catch (const std::exception &) {
            ok = false;
        }
        check(ok, "explicit all-zero L5 accepted");
        check(out_y == base_y && out_u == base_u && out_v == base_v,
              "explicit all-zero L5 matches no-L5 output");
        out_y = base_y;
        out_u = base_u;
        out_v = base_v;
    }
    // Invalid L5 margins (empty active area) are rejected and leave both the
    // input and the output buffers untouched.
    const std::vector<std::uint16_t> keep_in_y = buf_y, keep_in_u = buf_u, keep_in_v = buf_v;
    const L5ActiveArea bad_areas[] = {
        {4, 4, 0, 0}, {5, 4, 0, 0}, {8, 0, 0, 0}, {0, 8, 0, 0}, {65535, 0, 0, 0},
        {1, 7, 0, 0}, {0, 0, 4, 4}, {0, 0, 3, 5}, {0, 0, 8, 0}, {0, 0, 0, 8},
        {0, 0, 0, 65535}, {0, 0, 1, 7}, {4, 4, 4, 4},
    };
    for (const L5ActiveArea &bad : bad_areas) {
        FrameMetadata f = frame;
        f.has_l5 = true;
        f.l5 = bad;
        std::fill(out_y.begin(), out_y.end(), 0xBEEFu);
        std::fill(out_u.begin(), out_u.end(), 0xBEEFu);
        std::fill(out_v.begin(), out_v.end(), 0xBEEFu);
        expect_invalid("invalid L5 empty active area",
                       [&] { render_frame_12to16(W, H, in, out, f, tables); });
        const std::vector<std::uint16_t> sent_y(out_y.size(), 0xBEEFu),
            sent_u(out_u.size(), 0xBEEFu), sent_v(out_v.size(), 0xBEEFu);
        check(out_y == sent_y && out_u == sent_u && out_v == sent_v,
              "invalid L5 leaves output untouched");
        check(buf_y == keep_in_y && buf_u == keep_in_u && buf_v == keep_in_v,
              "invalid L5 leaves input untouched");
    }
}

void fpenv_tests(const FrameMetadata &frame, const ToneTables &tables) {
    // Reference result under a clean environment.
    const std::size_t W = 10, H = 6;
    const Pattern pat = make_pattern(W, H, 0, 0xF9E1u);
    const RefOut ref = ref_render(W, H, frame, tables, pat.y, pat.u, pat.v);
    const std::size_t cw = W / 2, ch = H / 2;
    std::vector<std::uint16_t> iy(W * H), iu(cw * ch), iv(cw * ch);
    std::vector<std::uint16_t> oy(W * H), ou(cw * ch), ov(cw * ch);
    std::memcpy(iy.data(), pat.y.data(), W * H * 2);
    std::memcpy(iu.data(), pat.u.data(), cw * ch * 2);
    std::memcpy(iv.data(), pat.v.data(), cw * ch * 2);
    FrameInput in;
    in.y = iy.data(); in.u = iu.data(); in.v = iv.data();
    in.y_stride = W * 2; in.u_stride = cw * 2; in.v_stride = cw * 2;
    FrameOutput out;
    out.y = oy.data(); out.u = ou.data(); out.v = ov.data();
    out.y_stride = W * 2; out.u_stride = cw * 2; out.v_stride = cw * 2;

#if defined(_MSC_VER) && (defined(_M_X64) || defined(_M_IX86))
    const unsigned saved_round = read_rounding_control();
#else
    const int saved_round = std::fegetround();
#endif
#if TEST_HAS_MXCSR
    const unsigned saved_csr = _mm_getcsr();
    // FTZ | DAZ | round toward zero
    const unsigned dirty_csr = saved_csr | 0x8000u | 0x0040u | 0x6000u;
    _mm_setcsr(dirty_csr);
#endif
#if defined(_MSC_VER) && (defined(_M_X64) || defined(_M_IX86))
    set_rounding_toward_zero();
#else
    std::fesetround(FE_TOWARDZERO);
#endif

    render_frame_12to16(W, H, in, out, frame, tables);

#if TEST_HAS_MXCSR
    check(_mm_getcsr() == dirty_csr, "caller MXCSR restored after successful render");
#endif
#if defined(_MSC_VER) && (defined(_M_X64) || defined(_M_IX86))
    check(read_rounding_control() == _RC_CHOP, "caller rounding mode restored after render");
    unsigned unused_round_after_render = 0;
    _controlfp_s(&unused_round_after_render, saved_round, _MCW_RC);
#else
    check(std::fegetround() == FE_TOWARDZERO, "caller x87 rounding mode restored after render");
    std::fesetround(saved_round);
#endif
#if TEST_HAS_MXCSR
    _mm_setcsr(saved_csr);
#endif

    bool ok = (oy == ref.y) && (ou == ref.u) && (ov == ref.v);
    check(ok, "render under dirty caller FP env matches clean reference");

    // Exception path: injected row failure must still restore the env.
#if TEST_HAS_MXCSR
    _mm_setcsr(dirty_csr);
#endif
#if defined(_MSC_VER) && (defined(_M_X64) || defined(_M_IX86))
    set_rounding_toward_zero();
#else
    std::fesetround(FE_TOWARDZERO);
#endif
    g_row_calls = 0;
    g_throw_on_call = 2;
    bool threw = false;
    try {
        render_frame_12to16(W, H, in, out, frame, tables, &counting_row);
    } catch (const std::runtime_error &e) {
        threw = std::string(e.what()) == "injected row failure";
    }
    g_throw_on_call = -1;
#if TEST_HAS_MXCSR
    check(_mm_getcsr() == dirty_csr, "caller MXCSR restored after exception");
#endif
#if defined(_MSC_VER) && (defined(_M_X64) || defined(_M_IX86))
    check(read_rounding_control() == _RC_CHOP, "caller rounding mode restored after exception");
    unsigned unused_round_after_exception = 0;
    _controlfp_s(&unused_round_after_exception, saved_round, _MCW_RC);
#else
    check(std::fegetround() == FE_TOWARDZERO, "caller x87 rounding mode restored after exception");
    std::fesetround(saved_round);
#endif
#if TEST_HAS_MXCSR
    _mm_setcsr(saved_csr);
#endif
    check(threw, "injected row exception propagates");
}

void l5_tests(const FrameMetadata &frame, const ToneTables &tables) {
    (void)frame;
    (void)tables;
    // Even margins.
    {
        const L5ActiveArea l5{2, 2, 2, 2};
        render_case("l5_even_22x18", 22, 18, 0, 0x51E1u, 0, 0, nullptr, &l5);
    }
    // Odd offsets: exact luma-pixel rectangle, never rounded to even.
    struct L5Case {
        const char *name;
        std::size_t w, h;
        int kind;
        std::uint64_t seed;
        L5ActiveArea l5;
    };
    const L5Case cases[] = {
        {"l5_odd_l_10x6", 10, 6, 0, 0x11u, {1, 0, 0, 0}},
        {"l5_odd_r_10x6", 10, 6, 0, 0x12u, {0, 1, 0, 0}},
        {"l5_odd_t_10x6", 10, 6, 0, 0x13u, {0, 0, 1, 0}},
        {"l5_odd_b_10x6", 10, 6, 0, 0x14u, {0, 0, 0, 1}},
        {"l5_odd_all_14x10", 14, 10, 0, 0x15u, {3, 1, 1, 3}},
        {"l5_odd_lr_18x6", 18, 6, 1, 0x16u, {1, 3, 0, 0}},
        {"l5_odd_tb_6x14", 6, 14, 2, 0x17u, {0, 0, 3, 1}},
        {"l5_odd_2x2", 2, 2, 3, 0x18u, {1, 0, 1, 0}},
        {"l5_odd_1x1_active_8x8", 8, 8, 0, 0x19u, {1, 6, 1, 6}},
        {"l5_odd_1x1_right_8x8", 8, 8, 0, 0x1Au, {0, 7, 0, 7}},
        {"l5_padded_odd_30x4", 30, 4, 0, 0x1Bu, {1, 2, 1, 1}},
        {"l5_odd_34x30", 34, 30, 0, 0x1Cu, {5, 7, 3, 1}},
    };
    for (const L5Case &c : cases) {
        render_case(c.name, c.w, c.h, c.kind, c.seed, 6, 10, nullptr, &c.l5);
    }
    // R07 right-edge tail: widths 130/132/134/136 x R = 0/1/3/7/8/12,
    // no-L5 neutral, all-zero L5 and extreme narrow active areas.
    const std::size_t tail_widths[] = {130, 132, 134, 136};
    const std::size_t tail_rights[] = {0, 1, 3, 7, 8, 12};
    for (std::size_t w : tail_widths) {
        render_case("r07_no_l5_" + std::to_string(w), w, 8, 0,
                    0x7A110000u + w, 0, 0, nullptr, nullptr);
        const L5ActiveArea zero{0, 0, 0, 0};
        render_case("r07_zero_l5_" + std::to_string(w), w, 8, 0,
                    0x7A120000u + w, 0, 0, nullptr, &zero);
        for (std::size_t r : tail_rights) {
            const L5ActiveArea l5{1, 1, 1, static_cast<std::uint16_t>(r)};
            render_case("r07_tail_" + std::to_string(w) + "_r" + std::to_string(r),
                        w, 8, 0, 0x7A200000u + w * 31 + r, 0, 0, nullptr, &l5);
        }
    }
    const L5Case narrow[] = {
        {"r07_narrow_1col_130", 130, 8, 0, 0x7B01u, {1, 1, 124, 0}},
        {"r07_narrow_cover_130", 130, 8, 0, 0x7B02u, {1, 1, 125, 0}},
        {"r07_narrow_1col_130_r6", 130, 8, 0, 0x7B03u, {1, 1, 122, 6}},
        {"r07_narrow_cover_130_r6", 130, 8, 0, 0x7B04u, {1, 1, 123, 6}},
        {"r07_narrow_1col_132", 132, 8, 0, 0x7B05u, {1, 1, 124, 3}},
        {"r07_narrow_cover_132", 132, 8, 0, 0x7B06u, {1, 1, 125, 3}},
        {"r07_narrow_1col_134", 134, 8, 0, 0x7B07u, {1, 1, 125, 7}},
        {"r07_narrow_cover_134", 134, 8, 0, 0x7B08u, {1, 1, 126, 7}},
        {"r07_narrow_1col_136", 136, 8, 0, 0x7B09u, {1, 1, 123, 12}},
        {"r07_narrow_1col_136_r12b", 136, 8, 0, 0x7B0Cu, {1, 1, 1, 133}},
    };
    for (const L5Case &c : narrow) {
        render_case(c.name, c.w, c.h, c.kind, c.seed, 6, 10, nullptr, &c.l5);
    }
    // Dynamic L5: a changing sequence of L5 areas (zero, odd, even,
    // asymmetric, zero again), tightly packed and padded.
    const L5ActiveArea dyn[] = {
        {0, 0, 0, 0}, {1, 3, 1, 1}, {4, 2, 2, 2}, {0, 1, 0, 3}, {2, 0, 1, 0}, {0, 0, 0, 0},
    };
    int k = 0;
    for (const L5ActiveArea &l5 : dyn) {
        const std::string name = "l5_dynamic_" + std::to_string(k++);
        render_case(name, 18, 10, 0, 0xD1A0u + static_cast<std::uint64_t>(k), 0, 0, nullptr, &l5);
        render_case(name + "_padded", 18, 10, 3, 0xD1A0u + static_cast<std::uint64_t>(k), 4, 8,
                    nullptr, &l5);
    }
    // has_l5 == false ignores even a non-zero stored l5.
    {
        const std::size_t W = 10, H = 6;
        const Pattern pat = make_pattern(W, H, 0, 0x7777u);
        FrameMetadata f = make_frame();
        const ToneTables t = build_tone_tables(f);
        const RefOut base = ref_render(W, H, f, t, pat.y, pat.u, pat.v, nullptr);
        f.has_l5 = false;
        f.l5 = L5ActiveArea{1, 2, 1, 2};
        const std::size_t cw = W / 2, ch = H / 2;
        std::vector<std::uint16_t> iy = pat.y, iu = pat.u, iv = pat.v;
        std::vector<std::uint16_t> oy(W * H), ou(cw * ch), ov(cw * ch);
        FrameInput in;
        in.y = iy.data(); in.u = iu.data(); in.v = iv.data();
        in.y_stride = W * 2; in.u_stride = cw * 2; in.v_stride = cw * 2;
        FrameOutput out;
        out.y = oy.data(); out.u = ou.data(); out.v = ov.data();
        out.y_stride = W * 2; out.u_stride = cw * 2; out.v_stride = cw * 2;
        render_frame_12to16(W, H, in, out, f, t);
        check(oy == base.y && ou == base.u && ov == base.v,
              "has_l5=false ignores non-zero l5 in render");
    }
    // Injectable row kernel with L5: called once per active interior row
    // segment only; margin rows and margin segments use the bypass kernel.
    {
        g_row_calls = 0;
        g_throw_on_call = -1;
        const L5ActiveArea l5{1, 1, 1, 1};
        const bool ok =
            render_case("l5_injectable_12x8", 12, 8, 0, 0x1235u, 0, 0, &counting_row, &l5);
        check(ok, "L5 injectable row output matches reference");
        check(g_row_calls == 6, "L5 injectable row called once per interior row");
    }
}

void injectable_row_tests(const FrameMetadata &frame, const ToneTables &tables) {
    const std::size_t W = 12, H = 8;
    g_row_calls = 0;
    g_throw_on_call = -1;
    const bool ok = render_case("injectable_row_12x8", W, H, 0, 0x1234u, 0, 0, &counting_row);
    check(ok, "injectable row output matches reference");
    check(g_row_calls == static_cast<int>(H), "injectable row called once per luma row");
    (void)frame;
    (void)tables;
}

}  // namespace

int main() {
    const FrameMetadata frame = make_frame();
    const ToneTables tables = build_tone_tables(frame);

    struct SizeCase { std::size_t w, h; };
    const SizeCase sizes[] = {
        {2, 2},   {2, 4},   {4, 2},   {4, 4},   {6, 2},   {6, 6},    {10, 4},
        {14, 10}, {18, 6},  {22, 18}, {30, 4},  {34, 30}, {62, 34},  {128, 8},
        {130, 14},
    };
    int case_count = 0;
    for (const SizeCase &s : sizes) {
        for (int kind = 0; kind < 4; ++kind) {
            const std::string name = "size_" + std::to_string(s.w) + "x" +
                                     std::to_string(s.h) + "_kind" + std::to_string(kind);
            // Tightly packed and padded (independent per-plane strides).
            render_case(name + "_tight", s.w, s.h, kind, 0xABCD0000u + case_count, 0, 0);
            render_case(name + "_padded", s.w, s.h, kind, 0xABCD0000u + case_count, 6, 10);
            ++case_count;
        }
    }

    // Validation of arguments and invalid L5 margins.
    validation_tests(frame, tables);

    // L5 active area: even, odd, dynamic, injectable row.
    l5_tests(frame, tables);

    // Injectable colour row function (future AVX2 hook).
    injectable_row_tests(frame, tables);

    // ScopedFpEnv save/restore on success and exception.
    fpenv_tests(frame, tables);

    // Invalid row function argument via nullptr default already covered;
    // explicit color_row_scalar equals default.
    render_case("explicit_scalar_row_22x18", 22, 18, 0, 0x7777u, 0, 0, &color_row_scalar);

    if (g_failures == 0) {
        std::printf("PASS: test_frame (%d size/pattern cases + validation + L5 + fp env + injectable row)\n",
                    case_count);
        return 0;
    }
    std::printf("FAILED: %d failures\n", g_failures);
    return 1;
}
