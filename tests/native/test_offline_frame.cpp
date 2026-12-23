// DVTrim 1.2.0 offline tests: frame pipeline (YUV420P12 -> YUV420P16),
// YUV -> RGB16 -> YUV oracle golden, L5 geometry/R07, <<6, stride/padding,
// empty-active-area errors, and the RGB16 test path L5 semantics.

#include "offline_frame_golden.h"

#include "cm_offline_data.hpp"
#include "cm_offline_frame.hpp"
#include "cm_offline_lut.hpp"
#include "cm_offline_params.hpp"

#include <cstdint>
#include <algorithm>
#include <bit>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

#ifndef DVTRIM_TEST_DATA_DIR
#error "DVTRIM_TEST_DATA_DIR must be defined"
#endif

namespace {

using namespace dvtrim::offline;

int g_failures = 0;

void expect(bool ok, const std::string &what) {
    if (!ok) {
        ++g_failures;
        std::cout << "FAIL: " << what << "\n";
    }
}

std::vector<std::uint16_t> read_u16(const std::string &path) {
    std::ifstream in(path, std::ios::binary);
    if (!in) throw std::runtime_error("cannot open " + path);
    in.seekg(0, std::ios::end);
    const std::streamoff n = in.tellg();
    in.seekg(0, std::ios::beg);
    std::vector<std::uint16_t> out(static_cast<std::size_t>(n) / 2);
    if (!in.read(reinterpret_cast<char *>(out.data()), n)) {
        throw std::runtime_error("cannot read " + path);
    }
    return out;
}

OfflineFrameMeta make_meta(std::uint16_t trim_slope, std::uint16_t trim_offset,
                           std::uint16_t trim_power, bool has_l5 = false,
                           std::uint16_t top = 0, std::uint16_t bottom = 0,
                           std::uint16_t left = 0, std::uint16_t right = 0) {
    OfflineFrameMeta m;
    m.has_l1 = true;
    m.l1_min_pq = 0;
    m.l1_avg_pq = 1229;
    m.l1_max_pq = 3079;
    m.source_min_pq = 7;
    m.source_max_pq = 3079;
    m.source_diagonal = 42;
    static constexpr std::int16_t kYcc[9] = {9574, 0, 13802, 9574, -1540, -5348, 9574, 17610, 0};
    static constexpr std::uint32_t kOff[3] = {16777216, 134217728, 134217728};
    for (int i = 0; i < 9; ++i) m.ycc_to_rgb_coef[i] = kYcc[i];
    for (int i = 0; i < 3; ++i) m.ycc_to_rgb_offset[i] = kOff[i];
    m.has_l5 = has_l5;
    m.l5_top = top;
    m.l5_bottom = bottom;
    m.l5_left = left;
    m.l5_right = right;
    m.trim.slope = trim_slope;
    m.trim.offset = trim_offset;
    m.trim.power = trim_power;
    m.trim.chroma_weight = 2048;
    m.trim.saturation_gain = 2048;
    m.trim.ms_weight = 2048;
    return m;
}

ParamsInput params_input(const OfflineFrameMeta &m) {
    ParamsInput in;
    in.l1_min_pq = m.l1_min_pq;
    in.l1_avg_pq = m.l1_avg_pq;
    in.l1_max_pq = m.l1_max_pq;
    in.source_min_pq = m.source_min_pq;
    in.source_max_pq = m.source_max_pq;
    in.trim_slope = m.trim.slope;
    in.trim_offset = m.trim.offset;
    in.trim_power = m.trim.power;
    in.trim_chroma_weight = m.trim.chroma_weight;
    in.trim_saturation_gain = m.trim.saturation_gain;
    in.ms_weight = m.trim.ms_weight;
    return in;
}

// YUV420P12 planes with independent byte strides; padding is filled with a
// sentinel so the test can verify it is never written.
struct TestFrame {
    std::vector<std::uint16_t> y, u, v;
    std::size_t y_stride = 0, u_stride = 0, v_stride = 0;
};

TestFrame make_frame(std::size_t w, std::size_t h, std::size_t pad_bytes) {
    TestFrame f;
    const std::size_t cw = w / 2, ch = h / 2;
    f.y_stride = w * 2 + pad_bytes;
    f.u_stride = cw * 2 + pad_bytes;
    f.v_stride = cw * 2 + pad_bytes;
    f.y.assign(h * (f.y_stride / 2), 0xAAAA);
    f.u.assign(ch * (f.u_stride / 2), 0xAAAA);
    f.v.assign(ch * (f.v_stride / 2), 0xAAAA);
    return f;
}

void fill_planes(TestFrame &f, const std::vector<std::uint16_t> &packed, std::size_t w,
                 std::size_t h) {
    const std::size_t cw = w / 2, ch = h / 2;
    std::size_t k = 0;
    for (std::size_t r = 0; r < h; ++r) {
        std::uint16_t *dst = reinterpret_cast<std::uint16_t *>(
            reinterpret_cast<std::uint8_t *>(f.y.data()) + r * f.y_stride);
        for (std::size_t c = 0; c < w; ++c) dst[c] = packed[k++];
    }
    for (std::size_t r = 0; r < ch; ++r) {
        std::uint16_t *du = reinterpret_cast<std::uint16_t *>(
            reinterpret_cast<std::uint8_t *>(f.u.data()) + r * f.u_stride);
        for (std::size_t c = 0; c < cw; ++c) du[c] = packed[k++];
    }
    for (std::size_t r = 0; r < ch; ++r) {
        std::uint16_t *dv = reinterpret_cast<std::uint16_t *>(
            reinterpret_cast<std::uint8_t *>(f.v.data()) + r * f.v_stride);
        for (std::size_t c = 0; c < cw; ++c) dv[c] = packed[k++];
    }
}

FrameInput frame_input(const TestFrame &f) {
    FrameInput in;
    in.y = f.y.data();
    in.u = f.u.data();
    in.v = f.v.data();
    in.y_stride = f.y_stride;
    in.u_stride = f.u_stride;
    in.v_stride = f.v_stride;
    return in;
}

FrameOutput frame_output(TestFrame &f) {
    FrameOutput out;
    out.y = f.y.data();
    out.u = f.u.data();
    out.v = f.v.data();
    out.y_stride = f.y_stride;
    out.u_stride = f.u_stride;
    out.v_stride = f.v_stride;
    return out;
}

bool padding_untouched(const TestFrame &f, std::size_t w, std::size_t h) {
    const std::size_t cw = w / 2, ch = h / 2;
    const std::size_t y_row_bytes = w * 2, u_row_bytes = cw * 2;
    for (std::size_t r = 0; r < h; ++r) {
        const std::uint8_t *row =
            reinterpret_cast<const std::uint8_t *>(f.y.data()) + r * f.y_stride;
        for (std::size_t b = y_row_bytes; b < f.y_stride; ++b) {
            if (row[b] != 0xAA) return false;
        }
    }
    for (std::size_t r = 0; r < ch; ++r) {
        const std::uint8_t *ru =
            reinterpret_cast<const std::uint8_t *>(f.u.data()) + r * f.u_stride;
        const std::uint8_t *rv =
            reinterpret_cast<const std::uint8_t *>(f.v.data()) + r * f.v_stride;
        for (std::size_t b = u_row_bytes; b < f.u_stride; ++b) {
            if (ru[b] != 0xAA || rv[b] != 0xAA) return false;
        }
    }
    return true;
}

}  // namespace

int main() {
    const std::string dir = DVTRIM_TEST_DATA_DIR;
    const OfflineLut &lut = OfflineLut::instance();

    // ---- YUV frame golden --------------------------------------------------
    for (int c = 0; c < testdata::kFrameGoldenCount; ++c) {
        const auto &g = testdata::kFrameGolden[c];
        const std::size_t w = g.width, h = g.height;
        const std::size_t cw = w / 2, ch = h / 2;
        OfflineFrameMeta meta = make_meta(g.trim_slope, g.trim_offset, g.trim_power,
                                          g.has_l5 != 0, g.l5_top, g.l5_bottom, g.l5_left,
                                          g.l5_right);
        const ParamsInput pin = params_input(meta);
        const Cm29Params full = build_cm29_params(pin);
        const Cm29Params bypass = build_bypass_params(meta);
        const std::vector<std::uint16_t> packed_in = read_u16(dir + "/" + g.in_file);
        const std::vector<std::uint16_t> packed_exp = read_u16(dir + "/" + g.out_file);
        const std::size_t n_out = w * h + 2 * cw * ch;

        for (int mode_i = 0; mode_i < 2; ++mode_i) {
            const KernelMode mode =
                mode_i == 0 ? KernelMode::Default : KernelMode::Scalar;
            // Padded output planes (sentinel padding must stay untouched).
            TestFrame in_frame = make_frame(w, h, 0);
            fill_planes(in_frame, packed_in, w, h);
            TestFrame out_frame = make_frame(w, h, 8);
            render_frame_12to16(meta, full, bypass, lut, w, h, frame_input(in_frame),
                                frame_output(out_frame), mode);
            // Gather the active output samples.
            std::vector<std::uint16_t> got;
            got.reserve(n_out);
            for (std::size_t r = 0; r < h; ++r) {
                const std::uint16_t *row = reinterpret_cast<const std::uint16_t *>(
                    reinterpret_cast<const std::uint8_t *>(out_frame.y.data()) +
                    r * out_frame.y_stride);
                for (std::size_t x = 0; x < w; ++x) got.push_back(row[x]);
            }
            for (std::size_t r = 0; r < ch; ++r) {
                const std::uint16_t *row = reinterpret_cast<const std::uint16_t *>(
                    reinterpret_cast<const std::uint8_t *>(out_frame.u.data()) +
                    r * out_frame.u_stride);
                for (std::size_t x = 0; x < cw; ++x) got.push_back(row[x]);
            }
            for (std::size_t r = 0; r < ch; ++r) {
                const std::uint16_t *row = reinterpret_cast<const std::uint16_t *>(
                    reinterpret_cast<const std::uint8_t *>(out_frame.v.data()) +
                    r * out_frame.v_stride);
                for (std::size_t x = 0; x < cw; ++x) got.push_back(row[x]);
            }
            expect(got.size() == packed_exp.size(), std::string(g.name) + ": output size");
            std::size_t bad = 0;
            int maxdiff = 0;
            for (std::size_t i = 0; i < got.size() && i < packed_exp.size(); ++i) {
                const int d = static_cast<int>(got[i]) - static_cast<int>(packed_exp[i]);
                if (d != 0) {
                    ++bad;
                    const int ad = d < 0 ? -d : d;
                    if (ad > maxdiff) maxdiff = ad;
                }
                if ((got[i] & 0x3Fu) != 0) {
                    ++bad;
                    maxdiff = 9999;
                }
            }
            const std::string tag = std::string(g.name) +
                                    (mode_i == 0 ? " [default]" : " [scalar]");
            if (bad != 0) {
                std::cout << "FAIL: " << tag << " bad=" << bad << " maxdiff=" << maxdiff
                          << "\n";
                ++g_failures;
            } else {
                std::cout << "ok: " << tag << " samples=" << got.size()
                          << " bad=0 maxdiff=0 low6=0\n";
            }
            expect(padding_untouched(out_frame, w, h), tag + ": output padding untouched");
        }
    }

    // ---- RGB16 path: L5 full/bypass selection and R07 -----------------------
    {
        const std::size_t w = 16, h = 8;
        std::vector<std::uint16_t> rgb(w * h * 3);
        for (std::size_t i = 0; i < w * h; ++i) {
            rgb[3 * i] = static_cast<std::uint16_t>((i * 37) % 65536);
            rgb[3 * i + 1] = static_cast<std::uint16_t>((i * 91 + 1000) % 65536);
            rgb[3 * i + 2] = static_cast<std::uint16_t>((i * 13 + 20000) % 65536);
        }
        const OfflineFrameMeta plain = make_meta(1229, 2048, 1365);
        const OfflineFrameMeta l5 = make_meta(1229, 2048, 1365, true, 1, 1, 2, 3);
        const Cm29Params full = build_cm29_params(params_input(plain));
        const Cm29Params bypass = build_bypass_params(plain);
        std::vector<std::uint16_t> out_plain(w * h * 3), out_neutral(w * h * 3),
            out_l5(w * h * 3);
        render_rgb16_frame(plain, full, bypass, lut, w, h, rgb.data(), out_plain.data());
        render_rgb16_frame(plain, bypass, bypass, lut, w, h, rgb.data(), out_neutral.data());
        render_rgb16_frame(l5, full, bypass, lut, w, h, rgb.data(), out_l5.data());
        std::size_t bad = 0;
        for (std::size_t r = 0; r < h; ++r) {
            for (std::size_t c = 0; c < w; ++c) {
                const bool inside = r >= 1 && r < h - 1 && c >= 2 && c < w - 3;
                const std::uint16_t *want =
                    (inside ? out_plain : out_neutral).data() + (r * w + c) * 3;
                const std::uint16_t *got = out_l5.data() + (r * w + c) * 3;
                if (got[0] != want[0] || got[1] != want[1] || got[2] != want[2]) ++bad;
            }
        }
        expect(bad == 0, "RGB16 L5 full/bypass selection (16x8 L5 1,1,2,3)");
        expect(std::memcmp(out_plain.data(), out_neutral.data(), out_plain.size() * 2) != 0,
               "RGB16 non-neutral trim differs from neutral trim (test is meaningful)");
    }
    {
        // R07: width 12 -> pad 4, L5 right 1 -> right_eff 5; interior columns
        // 0..6 use full (left 0), columns 7..11 bypass.
        const std::size_t w = 12, h = 8;
        std::vector<std::uint16_t> rgb(w * h * 3);
        for (std::size_t i = 0; i < w * h; ++i) {
            rgb[3 * i] = static_cast<std::uint16_t>((i * 53) % 65536);
            rgb[3 * i + 1] = static_cast<std::uint16_t>((i * 17 + 500) % 65536);
            rgb[3 * i + 2] = static_cast<std::uint16_t>((i * 29 + 9000) % 65536);
        }
        const OfflineFrameMeta plain = make_meta(1229, 2048, 1365);
        const OfflineFrameMeta l5 = make_meta(1229, 2048, 1365, true, 0, 0, 0, 1);
        const Cm29Params full = build_cm29_params(params_input(plain));
        const Cm29Params bypass = build_bypass_params(plain);
        std::vector<std::uint16_t> out_plain(w * h * 3), out_neutral(w * h * 3),
            out_l5(w * h * 3);
        render_rgb16_frame(plain, full, bypass, lut, w, h, rgb.data(), out_plain.data());
        render_rgb16_frame(plain, bypass, bypass, lut, w, h, rgb.data(), out_neutral.data());
        render_rgb16_frame(l5, full, bypass, lut, w, h, rgb.data(), out_l5.data());
        std::size_t bad = 0;
        for (std::size_t r = 0; r < h; ++r) {
            for (std::size_t c = 0; c < w; ++c) {
                const bool inside = c < 7;  // right_eff = max(1, min(1+4, 8)) = 5
                const std::uint16_t *want =
                    (inside ? out_plain : out_neutral).data() + (r * w + c) * 3;
                const std::uint16_t *got = out_l5.data() + (r * w + c) * 3;
                if (got[0] != want[0] || got[1] != want[1] || got[2] != want[2]) ++bad;
            }
        }
        expect(bad == 0, "RGB16 R07 right_eff=5 on width 12");
    }
    {
        // R07 also applies when has_l5 == false: R = 0, so width 12 (pad 4)
        // bypasses the last 4 columns and width 10 (pad 6) bypasses the last
        // 6 columns, exactly like 1.1.0.
        const OfflineFrameMeta plain = make_meta(1229, 2048, 1365);
        const Cm29Params full = build_cm29_params(params_input(plain));
        const Cm29Params bypass = build_bypass_params(plain);
        const auto check_no_l5_r07 = [&](std::size_t w, std::size_t h,
                                         std::size_t pad, const char *what) {
            std::vector<std::uint16_t> rgb(w * h * 3);
            for (std::size_t i = 0; i < w * h; ++i) {
                rgb[3 * i] = static_cast<std::uint16_t>((i * 53 + 7) % 65536);
                rgb[3 * i + 1] = static_cast<std::uint16_t>((i * 17 + 500) % 65536);
                rgb[3 * i + 2] = static_cast<std::uint16_t>((i * 29 + 9000) % 65536);
            }
            std::vector<std::uint16_t> full_row(w * h * 3), bypass_row(w * h * 3);
            for (std::size_t r = 0; r < h; ++r) {
                rgb16_core_row(full, lut, rgb.data() + r * w * 3,
                               full_row.data() + r * w * 3, w);
                rgb16_core_row(bypass, lut, rgb.data() + r * w * 3,
                               bypass_row.data() + r * w * 3, w);
            }
            std::vector<std::uint16_t> got(w * h * 3);
            render_rgb16_frame(plain, full, bypass, lut, w, h, rgb.data(), got.data());
            std::size_t bad = 0;
            for (std::size_t r = 0; r < h; ++r) {
                for (std::size_t c = 0; c < w; ++c) {
                    const bool inside = c < w - pad;
                    const std::uint16_t *want =
                        (inside ? full_row : bypass_row).data() + (r * w + c) * 3;
                    const std::uint16_t *g = got.data() + (r * w + c) * 3;
                    if (g[0] != want[0] || g[1] != want[1] || g[2] != want[2]) ++bad;
                }
            }
            expect(bad == 0, what);
        };
        check_no_l5_r07(12, 8, 4, "RGB16 R07 no-L5 width 12 bypasses last 4 columns");
        check_no_l5_r07(10, 8, 6, "RGB16 R07 no-L5 width 10 bypasses last 6 columns");

        // has_l5 == false ignores non-zero L5 fields but still applies R07;
        // an all-zero L5 block is equivalent to no L5 block under cm_offline
        // (no DEE-style trim clamp), while a non-zero L5 block differs.
        const OfflineFrameMeta ignored = make_meta(1229, 2048, 1365, false, 1, 1, 2, 3);
        const OfflineFrameMeta zero_l5 = make_meta(1229, 2048, 1365, true, 0, 0, 0, 0);
        const OfflineFrameMeta l5 = make_meta(1229, 2048, 1365, true, 1, 1, 2, 3);
        const std::size_t w = 12, h = 8;
        std::vector<std::uint16_t> rgb(w * h * 3);
        for (std::size_t i = 0; i < w * h; ++i) {
            rgb[3 * i] = static_cast<std::uint16_t>((i * 53 + 7) % 65536);
            rgb[3 * i + 1] = static_cast<std::uint16_t>((i * 17 + 500) % 65536);
            rgb[3 * i + 2] = static_cast<std::uint16_t>((i * 29 + 9000) % 65536);
        }
        std::vector<std::uint16_t> out_plain(w * h * 3), out_ignored(w * h * 3),
            out_zero_l5(w * h * 3), out_l5(w * h * 3);
        render_rgb16_frame(plain, full, bypass, lut, w, h, rgb.data(), out_plain.data());
        render_rgb16_frame(ignored, full, bypass, lut, w, h, rgb.data(), out_ignored.data());
        render_rgb16_frame(zero_l5, full, bypass, lut, w, h, rgb.data(), out_zero_l5.data());
        render_rgb16_frame(l5, full, bypass, lut, w, h, rgb.data(), out_l5.data());
        expect(out_plain == out_ignored,
               "has_l5 == false ignores L5 fields (width 12, R07 still applied)");
        expect(out_plain == out_zero_l5, "all-zero L5 equals no L5 (width 12)");
        expect(out_plain != out_l5, "non-zero L5 differs from no L5 (width 12)");
    }
    {
        // Empty active area: error before any output is written.
        const std::size_t w = 16, h = 8;
        std::vector<std::uint16_t> rgb(w * h * 3, 0x1234);
        std::vector<std::uint16_t> out(w * h * 3, 0xBEEF);
        const OfflineFrameMeta l5 = make_meta(1229, 2048, 1365, true, 4, 4, 0, 0);
        const Cm29Params full = build_cm29_params(params_input(l5));
        const Cm29Params bypass = build_bypass_params(l5);
        bool threw = false;
        try {
            render_rgb16_frame(l5, full, bypass, lut, w, h, rgb.data(), out.data());
        } catch (const std::invalid_argument &e) {
            threw = true;
            expect(std::string(e.what()).find("L5 active area is empty") != std::string::npos,
                   "RGB16 empty L5 message");
        }
        expect(threw, "RGB16 empty L5 active area throws");
        bool untouched = true;
        for (std::uint16_t v : out) {
            if (v != 0xBEEF) untouched = false;
        }
        expect(untouched, "RGB16 empty L5 writes nothing");
    }

    // ---- YUV path: empty active area, sample validation ----------------------
    {
        const std::size_t w = 8, h = 4;
        TestFrame in_frame = make_frame(w, h, 0);
        std::fill(in_frame.y.begin(), in_frame.y.end(), 100);
        std::fill(in_frame.u.begin(), in_frame.u.end(), 512);
        std::fill(in_frame.v.begin(), in_frame.v.end(), 512);
        TestFrame out_frame = make_frame(w, h, 0);
        std::fill(out_frame.y.begin(), out_frame.y.end(), 0xBEEF);
        std::fill(out_frame.u.begin(), out_frame.u.end(), 0xBEEF);
        std::fill(out_frame.v.begin(), out_frame.v.end(), 0xBEEF);
        const OfflineFrameMeta l5 = make_meta(1229, 2048, 1365, true, 2, 2, 0, 0);
        const Cm29Params full = build_cm29_params(params_input(l5));
        const Cm29Params bypass = build_bypass_params(l5);
        bool threw = false;
        try {
            render_frame_12to16(l5, full, bypass, lut, w, h, frame_input(in_frame),
                                frame_output(out_frame));
        } catch (const std::invalid_argument &e) {
            threw = true;
            expect(std::string(e.what()).find("L5 active area is empty") != std::string::npos,
                   "YUV empty L5 message");
        }
        expect(threw, "YUV empty L5 active area throws");
        bool untouched = true;
        for (std::uint16_t v : out_frame.y) {
            if (v != 0xBEEF) untouched = false;
        }
        expect(untouched, "YUV empty L5 writes nothing");

        // Sample above 4095 is rejected.
        TestFrame bad = make_frame(w, h, 0);
        std::fill(bad.y.begin(), bad.y.end(), 100);
        std::fill(bad.u.begin(), bad.u.end(), 512);
        std::fill(bad.v.begin(), bad.v.end(), 512);
        bad.y[3] = 4096;
        const OfflineFrameMeta plain = make_meta(2048, 2048, 2048);
        const Cm29Params pf = build_cm29_params(params_input(plain));
        const Cm29Params pb = build_bypass_params(plain);
        threw = false;
        try {
            TestFrame of = make_frame(w, h, 0);
            render_frame_12to16(plain, pf, pb, lut, w, h, frame_input(bad),
                                frame_output(of));
        } catch (const std::invalid_argument &e) {
            threw = true;
            expect(std::string(e.what()).find("sample exceeds 4095") != std::string::npos,
                   "YUV sample > 4095 message");
        }
        expect(threw, "YUV sample > 4095 throws");
    }

    // ---- YUV path: all-zero L5 == no L5; R07 still applies without L5 ------
    {
        const std::size_t w = 12, h = 8;
        TestFrame in_frame = make_frame(w, h, 0);
        for (std::size_t i = 0; i < in_frame.y.size(); ++i) {
            in_frame.y[i] = static_cast<std::uint16_t>((i * 37 + 100) % 4096);
        }
        for (std::size_t i = 0; i < in_frame.u.size(); ++i) {
            in_frame.u[i] = static_cast<std::uint16_t>((i * 53 + 512) % 4096);
            in_frame.v[i] = static_cast<std::uint16_t>((i * 29 + 512) % 4096);
        }
        const OfflineFrameMeta plain = make_meta(1229, 2048, 1365);
        const OfflineFrameMeta zero_l5 = make_meta(1229, 2048, 1365, true, 0, 0, 0, 0);
        const OfflineFrameMeta ignored = make_meta(1229, 2048, 1365, false, 1, 1, 2, 3);
        const OfflineFrameMeta l5 = make_meta(1229, 2048, 1365, true, 1, 1, 2, 3);
        const Cm29Params full = build_cm29_params(params_input(plain));
        const Cm29Params bypass = build_bypass_params(plain);
        for (int mode_i = 0; mode_i < 2; ++mode_i) {
            const KernelMode mode =
                mode_i == 0 ? KernelMode::Default : KernelMode::Scalar;
            const auto render = [&](const OfflineFrameMeta &m, TestFrame &out) {
                out = make_frame(w, h, 0);
                render_frame_12to16(m, full, bypass, lut, w, h, frame_input(in_frame),
                                    frame_output(out), mode);
            };
            TestFrame out_plain, out_zero, out_ignored, out_l5;
            render(plain, out_plain);
            render(zero_l5, out_zero);
            render(ignored, out_ignored);
            render(l5, out_l5);
            const std::string tag = mode_i == 0 ? " [default]" : " [scalar]";
            expect(out_plain.y == out_zero.y && out_plain.u == out_zero.u &&
                       out_plain.v == out_zero.v,
                   "YUV all-zero L5 equals no L5 (width 12)" + tag);
            expect(out_plain.y == out_ignored.y && out_plain.u == out_ignored.u &&
                       out_plain.v == out_ignored.v,
                   "YUV has_l5 == false ignores L5 fields, R07 still applied" + tag);
            expect(out_plain.y != out_l5.y || out_plain.u != out_l5.u ||
                       out_plain.v != out_l5.v,
                   "YUV non-zero L5 differs from no L5 (width 12)" + tag);
        }
    }

    // ---- output constants are bit-identical to the 1.1.0 fixed tables -------
    {
        static constexpr std::uint32_t kRgbToYuvBits[9] = {
            0x3e3a7430u, 0x3f1cc669u, 0x3d7d358bu, 0xbdcd8cc7u, 0xbeacd4dcu,
            0x3ee0380eu, 0x3ee0380eu, 0xbecba91au, 0xbd24779du};
        bool ok = true;
        for (int i = 0; i < 9; ++i) {
            if (std::bit_cast<std::uint32_t>(data::kRgbToYuv[i]) != kRgbToYuvBits[i]) {
                ok = false;
            }
        }
        expect(ok, "kRgbToYuv matches the 1.1.0 fixed-table bit patterns");
        expect(std::bit_cast<std::uint32_t>(data::kOutScale) == 0x447fc000u &&
                   std::bit_cast<std::uint32_t>(data::kOutOff) == 0x00000000u &&
                   std::bit_cast<std::uint32_t>(data::kOutYOffset) == 0x42800000u &&
                   std::bit_cast<std::uint32_t>(data::kOutUOffset) == 0x44000000u &&
                   std::bit_cast<std::uint32_t>(data::kOutVOffset) == 0x44000000u &&
                   std::bit_cast<std::uint32_t>(data::kOutMin) == 0x00000000u &&
                   std::bit_cast<std::uint32_t>(data::kOutMax) == 0x447fc000u &&
                   std::bit_cast<std::uint32_t>(data::kRgbToYuvScale) == 0x3c7fc100u,
               "output scalars match the 1.1.0 / RGB16-scale bit patterns");
        expect(std::bit_cast<std::uint32_t>(data::kLutIMin) == 0x3c7701eeu &&
                   std::bit_cast<std::uint32_t>(data::kLutIMax) == 0x3f021104u &&
                   std::bit_cast<std::uint32_t>(data::kLutPtMax) == 0x3f021104u,
               "LUT tone-domain constants");
    }

    // ---- bypass params: neutral trim, same base curve ------------------------
    {
        const OfflineFrameMeta m = make_meta(1229, 2048, 1365);
        const Cm29Params full = build_cm29_params(params_input(m));
        const Cm29Params bypass = build_bypass_params(m);
        expect(bypass.slope == 1.0f && bypass.offset == 0.0f && bypass.power == 1.0f &&
                   bypass.chroma_weight == 0.0f && bypass.edge_weight == 1.0f,
               "bypass trim is neutral");
        expect(bypass.c1 == full.c1 && bypass.c2 == full.c2 && bypass.c3 == full.c3 &&
                   bypass.sor == full.sor && bypass.target_min == full.target_min &&
                   bypass.target_max == full.target_max,
               "bypass keeps the frame base curve");
    }

    if (g_failures == 0) {
        std::cout << "test_offline_frame: PASS\n";
        return 0;
    }
    std::cout << "test_offline_frame: " << g_failures << " failure(s)\n";
    return 1;
}
