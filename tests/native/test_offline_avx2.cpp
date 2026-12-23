// DVTrim 1.2.0 offline tests: scalar vs AVX2 differential test.
//
// The AVX2 row kernels (src/cm_offline_avx2.cpp) must be bit-exact with the
// scalar reference kernels:
//   * kernel A (RGB16 -> pre-tone IPT): 0 ULP on I/P/T
//   * kernel B (tone/chroma -> LUT coordinates): 0 ULP on all five outputs
//   * 65^3 LUT sampler: 0 LSB on RGB16
//   * YUV -> RGB16 and RGB16 -> YUV rows: 0 ULP / 0 LSB
//   * fused RGB16 core row and the full YUV/L5 frame pipeline: 0 LSB
//
// Coverage:
//   * golden vectors in tests/native/data (offline_core_* and offline_frame_*)
//   * 1,048,576 random RGB16 pixels (kernel A, LUT, core) and 1,048,576 random
//     LUT coordinates
//   * random YUV rows and YUV420P12 frames with random L5 geometry (R07,
//     margins, all-bypass, small widths/tails)
//   * boundary sets: frac(u) fallback thresholds on both sides, all three LUT2
//     inversion branches (counted with the test-only scalar hook), LUT I/P/T
//     domain clamps, P/T +-32, L2 trim extremes, non-neutral L1, high
//     saturation (I_adj > 1), power == 1, bypass params.
//
// The test target defines DVTRIM_OFFLINE_TEST_HOOKS, which only enables
// branch counters in the scalar kernel A; the production build has no
// counters.  The counter check proves the boundary input set really reaches
// the frac(u) fallback and every LUT2 inversion branch.

#include "offline_core_cases.h"
#include "offline_frame_golden.h"

#include "cm_offline_avx2.hpp"
#include "cm_offline_constants.hpp"
#include "cm_offline_data.hpp"
#include "cm_offline_frame.hpp"
#include "cm_offline_kernels.hpp"
#include "cm_offline_lut.hpp"
#include "cm_offline_meta.hpp"
#include "cm_offline_params.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <utility>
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

struct Rng {
    std::uint64_t s;
    explicit Rng(std::uint64_t seed) : s(seed) {}
    std::uint64_t next() {
        s += 0x9E3779B97F4A7C15ull;
        std::uint64_t z = s;
        z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
        z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
        return z ^ (z >> 31);
    }
    std::uint16_t u16() { return static_cast<std::uint16_t>(next() >> 48); }
    std::size_t below(std::size_t n) { return static_cast<std::size_t>(next() % n); }
    // Uniform float in [lo, hi) (24-bit mantissa is plenty for test inputs).
    float f32(float lo, float hi) {
        const double u = static_cast<double>(next() >> 11) * 0x1.0p-53;
        return static_cast<float>(static_cast<double>(lo) + u * (static_cast<double>(hi) - lo));
    }
};

std::vector<std::uint16_t> read_u16(const std::string &path, std::size_t count) {
    std::ifstream in(path, std::ios::binary);
    if (!in) throw std::runtime_error("cannot open " + path);
    std::vector<std::uint16_t> out(count);
    if (!in.read(reinterpret_cast<char *>(out.data()),
                 static_cast<std::streamsize>(count * sizeof(std::uint16_t)))) {
        throw std::runtime_error("short read: " + path);
    }
    return out;
}

bool same_f32(float a, float b) { return std::memcmp(&a, &b, sizeof(float)) == 0; }

bool same_ipt(const Ipt &a, const Ipt &b) {
    return same_f32(a.I, b.I) && same_f32(a.P, b.P) && same_f32(a.T, b.T);
}

bool same_lutcoord(const LutCoord &a, const LutCoord &b) {
    return same_f32(a.I, b.I) && same_f32(a.P, b.P) && same_f32(a.T, b.T) &&
           same_f32(a.If, b.If) && same_f32(a.I_adj, b.I_adj);
}

void print_f32(const char *name, float a, float b) {
    std::uint32_t ua, ub;
    std::memcpy(&ua, &a, 4);
    std::memcpy(&ub, &b, 4);
    std::printf("  %s scalar=%a (0x%08x) avx2=%a (0x%08x)\n", name, a, ua, b, ub);
}

// ---------------------------------------------------------------- frame helpers
OfflineFrameMeta make_meta(std::uint16_t trim_slope, std::uint16_t trim_offset,
                           std::uint16_t trim_power, std::uint16_t trim_chroma,
                           std::uint16_t trim_sat, bool has_l5, std::uint16_t top,
                           std::uint16_t bottom, std::uint16_t left,
                           std::uint16_t right) {
    OfflineFrameMeta m;
    m.has_l1 = true;
    m.l1_min_pq = 0;
    m.l1_avg_pq = 1229;
    m.l1_max_pq = 3079;
    m.source_min_pq = 7;
    m.source_max_pq = 3079;
    m.source_diagonal = 42;
    static constexpr std::int16_t kYcc[9] = {9574, 0, 13802, 9574, -1540, -5348,
                                             9574, 17610, 0};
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
    m.trim.chroma_weight = trim_chroma;
    m.trim.saturation_gain = trim_sat;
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

std::vector<std::uint16_t> gather_frame(const TestFrame &f, std::size_t w, std::size_t h) {
    const std::size_t cw = w / 2, ch = h / 2;
    std::vector<std::uint16_t> got;
    got.reserve(w * h + 2 * cw * ch);
    for (std::size_t r = 0; r < h; ++r) {
        const std::uint16_t *row = reinterpret_cast<const std::uint16_t *>(
            reinterpret_cast<const std::uint8_t *>(f.y.data()) + r * f.y_stride);
        for (std::size_t x = 0; x < w; ++x) got.push_back(row[x]);
    }
    for (std::size_t r = 0; r < ch; ++r) {
        const std::uint16_t *row = reinterpret_cast<const std::uint16_t *>(
            reinterpret_cast<const std::uint8_t *>(f.u.data()) + r * f.u_stride);
        for (std::size_t x = 0; x < cw; ++x) got.push_back(row[x]);
    }
    for (std::size_t r = 0; r < ch; ++r) {
        const std::uint16_t *row = reinterpret_cast<const std::uint16_t *>(
            reinterpret_cast<const std::uint8_t *>(f.v.data()) + r * f.v_stride);
        for (std::size_t x = 0; x < cw; ++x) got.push_back(row[x]);
    }
    return got;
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

// Compare two packed outputs; returns number of differing samples.
std::size_t compare_u16(const std::vector<std::uint16_t> &a,
                        const std::vector<std::uint16_t> &b, const std::string &tag,
                        int *maxdiff) {
    std::size_t bad = 0;
    int mx = 0;
    const std::size_t n = std::min(a.size(), b.size());
    for (std::size_t i = 0; i < n; ++i) {
        if (a[i] != b[i]) {
            ++bad;
            const int d = static_cast<int>(a[i]) - static_cast<int>(b[i]);
            const int ad = d < 0 ? -d : d;
            if (ad > mx) mx = ad;
        }
    }
    if (a.size() != b.size()) ++bad;
    if (bad != 0) {
        std::cout << "FAIL: " << tag << " bad=" << bad << " maxdiff=" << mx << "\n";
    }
    if (maxdiff != nullptr) *maxdiff = mx;
    return bad;
}

// ---------------------------------------------------------------- parameter sets
struct ParamCase {
    std::string name;
    Cm29Params p;
};

ParamsInput base_input() {
    ParamsInput in;
    in.l1_min_pq = 0;
    in.l1_avg_pq = 1229;
    in.l1_max_pq = 3079;
    in.source_min_pq = 7;
    in.source_max_pq = 3079;
    in.trim_slope = 2048;
    in.trim_offset = 2048;
    in.trim_power = 2048;
    in.trim_chroma_weight = 2048;
    in.trim_saturation_gain = 2048;
    in.ms_weight = 2048;
    return in;
}

std::vector<ParamCase> make_param_cases() {
    std::vector<ParamCase> v;
    const ParamsInput base = base_input();
    auto add = [&](const std::string &name, const ParamsInput &in) {
        v.push_back({name, build_cm29_params(in)});
    };
    add("neutral", base);
    {
        ParamsInput in = base;
        in.trim_slope = 1229;
        in.trim_offset = 2867;
        in.trim_power = 1365;
        in.trim_chroma_weight = 2867;
        in.trim_saturation_gain = 4095;
        add("trim_mixed", in);
    }
    {
        ParamsInput in = base;
        in.trim_slope = 0;
        in.trim_offset = 0;
        in.trim_power = 0;
        in.trim_chroma_weight = 0;
        in.trim_saturation_gain = 0;
        in.ms_weight = -4096;
        add("trim_lo", in);
    }
    {
        ParamsInput in = base;
        in.trim_slope = 4095;
        in.trim_offset = 4095;
        in.trim_power = 4095;
        in.trim_chroma_weight = 4095;
        in.trim_saturation_gain = 4095;
        in.ms_weight = 4095;
        add("trim_hi", in);
    }
    {
        ParamsInput in = base;
        in.l1_min_pq = 0;
        in.l1_avg_pq = 2048;
        in.l1_max_pq = 4095;
        in.source_min_pq = 0;
        in.source_max_pq = 4095;
        add("l1_wide", in);
    }
    {
        ParamsInput in = base;
        in.l1_min_pq = 500;
        in.l1_avg_pq = 1500;
        in.l1_max_pq = 3000;
        in.source_min_pq = 100;
        in.source_max_pq = 2000;
        add("l1_narrow", in);
    }
    {
        ParamsInput in = base;
        in.l1_min_pq = 0;
        in.l1_avg_pq = 0;
        in.l1_max_pq = 4095;
        add("l1_flat_min", in);
    }
    {
        ParamsInput in = base;
        in.l1_min_pq = 0;
        in.l1_avg_pq = 4095;
        in.l1_max_pq = 4095;
        add("l1_flat_max", in);
    }
    {
        // L5 bypass trim: power == 1, neutral trim, base curve kept.
        Cm29Params p = v[0].p;
        p.slope = 1.0f;
        p.offset = 0.0f;
        p.power = 1.0f;
        p.chroma_weight = 0.0f;
        p.edge_weight = 1.0f;
        v.push_back({"bypass_power1", p});
    }
    {
        // Synthetic high-saturation parameters: I_adj > 1, power == 1,
        // large P/T scaling, edge_weight at its maximum.
        Cm29Params p = v[0].p;
        p.slope = 1.5f;
        p.offset = 0.5f;
        p.power = 1.0f;
        p.chroma_weight = 0.5f;
        p.edge_weight = 1.5f;
        v.push_back({"synthetic_highsat", p});
    }
    return v;
}

// ---------------------------------------------------------------- frame render helpers
struct FrameBoth {
    std::vector<std::uint16_t> scalar;
    std::vector<std::uint16_t> avx2;
};

FrameBoth render_yuv_both(const OfflineFrameMeta &meta, const Cm29Params &full,
                          const Cm29Params &bypass, const OfflineLut &lut,
                          std::size_t w, std::size_t h,
                          const std::vector<std::uint16_t> &packed_in) {
    FrameBoth r;
    for (int mode = 0; mode < 2; ++mode) {
        TestFrame in_frame = make_frame(w, h, 0);
        fill_planes(in_frame, packed_in, w, h);
        TestFrame out_frame = make_frame(w, h, 8);
        const KernelMode km = mode == 0 ? KernelMode::Scalar : KernelMode::Avx2;
        render_frame_12to16(meta, full, bypass, lut, w, h, frame_input(in_frame),
                            frame_output(out_frame), km);
        if (!padding_untouched(out_frame, w, h)) {
            std::cout << "FAIL: frame padding touched (mode " << mode << ", " << w << "x"
                      << h << ")\n";
            ++g_failures;
        }
        if (mode == 0) {
            r.scalar = gather_frame(out_frame, w, h);
        } else {
            r.avx2 = gather_frame(out_frame, w, h);
        }
    }
    return r;
}

FrameBoth render_rgb16_both(const OfflineFrameMeta &meta, const Cm29Params &full,
                            const Cm29Params &bypass, const OfflineLut &lut,
                            std::size_t w, std::size_t h,
                            const std::vector<std::uint16_t> &rgb_in) {
    FrameBoth r;
    for (int mode = 0; mode < 2; ++mode) {
        std::vector<std::uint16_t> out(w * h * 3, 0xBEEF);
        const KernelMode km = mode == 0 ? KernelMode::Scalar : KernelMode::Avx2;
        render_rgb16_frame(meta, full, bypass, lut, w, h, rgb_in.data(), out.data(), km);
        if (mode == 0) {
            r.scalar = out;
        } else {
            r.avx2 = out;
        }
    }
    return r;
}

}  // namespace

int main() {
    const std::string dir = DVTRIM_TEST_DATA_DIR;
    const OfflineLut &lut = OfflineLut::instance();
    Rng rng(0xD17A5EED0FF11CE5ull);
    std::uint64_t checks = 0;

    // ---- 1. golden core cases: scalar == AVX2 == golden ----------------------
    for (int c = 0; c < testdata::kCoreGoldenCount; ++c) {
        const auto &g = testdata::kCoreGolden[c];
        const std::size_t pixels =
            static_cast<std::size_t>(g.width) * static_cast<std::size_t>(g.height);
        const std::size_t samples = pixels * 3;
        const std::vector<std::uint16_t> in = read_u16(dir + "/" + g.in_file, samples);
        const std::vector<std::uint16_t> expected = read_u16(dir + "/" + g.out_file, samples);
        ParamsInput pin;
        pin.l1_min_pq = g.l1_min_pq;
        pin.l1_avg_pq = g.l1_avg_pq;
        pin.l1_max_pq = g.l1_max_pq;
        pin.source_min_pq = g.source_min_pq;
        pin.source_max_pq = g.source_max_pq;
        pin.trim_slope = g.trim_slope;
        pin.trim_offset = g.trim_offset;
        pin.trim_power = g.trim_power;
        pin.trim_chroma_weight = g.trim_chroma_weight;
        pin.trim_saturation_gain = g.trim_saturation_gain;
        pin.ms_weight = g.ms_weight;
        const Cm29Params params = build_cm29_params(pin);
        std::vector<std::uint16_t> sc(samples), av(samples);
        for (std::uint32_t r = 0; r < g.height; ++r) {
            const std::size_t off = static_cast<std::size_t>(r) * g.width * 3;
            rgb16_core_row(params, lut, in.data() + off, sc.data() + off, g.width);
            rgb16_core_row_avx2(params, lut, in.data() + off, av.data() + off, g.width);
        }
        int mx = 0;
        const std::size_t bad_gold = compare_u16(av, expected, std::string(g.name) + " avx2 vs golden", &mx);
        const std::size_t bad_pair = compare_u16(av, sc, std::string(g.name) + " avx2 vs scalar", &mx);
        expect(bad_gold == 0 && bad_pair == 0,
               std::string("golden core ") + g.name + " avx2/scalar/golden 0 LSB");
        checks += samples;
    }
    std::cout << "ok: golden core cases (5, 10,432 px) scalar == avx2 == golden, 0 LSB\n";

    // ---- 2. golden frame cases: both modes == golden -------------------------
    for (int c = 0; c < testdata::kFrameGoldenCount; ++c) {
        const auto &g = testdata::kFrameGolden[c];
        const std::size_t w = g.width, h = g.height;
        const std::size_t cw = w / 2, ch = h / 2;
        OfflineFrameMeta meta = make_meta(g.trim_slope, g.trim_offset, g.trim_power,
                                          g.trim_chroma_weight, g.trim_saturation_gain,
                                          g.has_l5 != 0, g.l5_top, g.l5_bottom, g.l5_left,
                                          g.l5_right);
        const ParamsInput pin = params_input(meta);
        const Cm29Params full = build_cm29_params(pin);
        const Cm29Params bypass = build_bypass_params(meta);
        const std::size_t n_out = w * h + 2 * cw * ch;
        const std::vector<std::uint16_t> packed_in = read_u16(dir + "/" + g.in_file, n_out);
        const std::vector<std::uint16_t> packed_exp = read_u16(dir + "/" + g.out_file, n_out);
        const FrameBoth r = render_yuv_both(meta, full, bypass, lut, w, h, packed_in);
        int mx = 0;
        const std::size_t bad_g = compare_u16(r.avx2, packed_exp, std::string(g.name) + " avx2 vs golden", &mx);
        const std::size_t bad_p = compare_u16(r.avx2, r.scalar, std::string(g.name) + " avx2 vs scalar", &mx);
        expect(bad_g == 0 && bad_p == 0,
               std::string("golden frame ") + g.name + " avx2/scalar/golden 0 LSB");
        checks += r.avx2.size();
    }
    std::cout << "ok: golden frame cases (4) both modes 0 LSB\n";

    // ---- 3. kernel A: 1,048,576 random pixels, per-stage 0 ULP ----------------
    const std::size_t kRandomPixels = 1u << 20;  // 1,048,576
    const std::size_t kRowW = 1024;
    const std::size_t kRows = kRandomPixels / kRowW;
    std::vector<std::uint16_t> rgb(kRandomPixels * 3);
    for (auto &x : rgb) x = rng.u16();
    std::vector<Ipt> ipt_sc(kRandomPixels), ipt_av(kRandomPixels);
    for (std::size_t r = 0; r < kRows; ++r) {
        const std::size_t off = r * kRowW;
        for (std::size_t c = 0; c < kRowW; ++c) {
            const std::size_t i = off + c;
            ipt_sc[i] = rgb16_to_ipt(rgb[3 * i], rgb[3 * i + 1], rgb[3 * i + 2]);
        }
        rgb16_to_ipt_row_avx2(rgb.data() + 3 * off, ipt_av.data() + off, kRowW);
    }
    {
        std::size_t bad = 0;
        for (std::size_t i = 0; i < kRandomPixels; ++i) {
            if (!same_ipt(ipt_sc[i], ipt_av[i])) {
                if (bad < 4) {
                    std::cout << "FAIL: kernel A mismatch at pixel " << i << "\n";
                    print_f32("I", ipt_sc[i].I, ipt_av[i].I);
                    print_f32("P", ipt_sc[i].P, ipt_av[i].P);
                    print_f32("T", ipt_sc[i].T, ipt_av[i].T);
                }
                ++bad;
            }
        }
        expect(bad == 0, "kernel A random 1,048,576 px: 0 ULP");
        checks += kRandomPixels;
        std::cout << "ok: kernel A random 1,048,576 px, 0 ULP\n";
    }

    // ---- 4. kernel A: tails and unaligned row starts --------------------------
    {
        std::size_t bad = 0;
        for (std::size_t w = 1; w <= 17; ++w) {
            for (std::size_t off = 0; off < 8; ++off) {
                const std::size_t n = off + w + 3;
                std::vector<std::uint16_t> buf(n * 3, 0xABCD);
                for (std::size_t i = 0; i < w; ++i) {
                    buf[3 * (off + i)] = rng.u16();
                    buf[3 * (off + i) + 1] = rng.u16();
                    buf[3 * (off + i) + 2] = rng.u16();
                }
                std::vector<Ipt> sc(w), av(w, Ipt{-1.0f, -1.0f, -1.0f});
                for (std::size_t i = 0; i < w; ++i) {
                    sc[i] = rgb16_to_ipt(buf[3 * (off + i)], buf[3 * (off + i) + 1],
                                         buf[3 * (off + i) + 2]);
                }
                rgb16_to_ipt_row_avx2(buf.data() + 3 * off, av.data(), w);
                for (std::size_t i = 0; i < w; ++i) {
                    if (!same_ipt(sc[i], av[i])) ++bad;
                }
            }
        }
        expect(bad == 0, "kernel A tail/unaligned widths 1..17 offsets 0..7: 0 ULP");
        checks += 17 * 8;
        std::cout << "ok: kernel A tails/unaligned starts, 0 ULP\n";
    }

    // ---- 5. kernel A: frac(u) fallback and LUT2 inversion branches -----------
    {
#ifdef DVTRIM_OFFLINE_TEST_HOOKS
        testhooks::fallback_low = 0;
        testhooks::fallback_high = 0;
        testhooks::inv_low = 0;
        testhooks::inv_high = 0;
        testhooks::inv_mid = 0;
#endif
        // Fixed G/B, full R ramp.  This scans 8 x 65,536 pixels and is expected
        // to hit the narrow fallback bands (1e-4 at each end of frac(u)) many
        // times; the counters below prove it.
        static constexpr std::uint16_t kG[] = {0, 12345, 30000, 65535};
        static constexpr std::uint16_t kB[] = {0, 54321};
        const std::size_t w = 65536;
        std::vector<std::uint16_t> row(w * 3);
        std::vector<Ipt> sc(w), av(w);
        std::size_t bad = 0;
        for (std::uint16_t gv : kG) {
            for (std::uint16_t bv : kB) {
                for (std::size_t r = 0; r < w; ++r) {
                    row[3 * r] = static_cast<std::uint16_t>(r);
                    row[3 * r + 1] = gv;
                    row[3 * r + 2] = bv;
                }
                for (std::size_t r = 0; r < w; ++r) {
                    sc[r] = rgb16_to_ipt(row[3 * r], row[3 * r + 1], row[3 * r + 2]);
                }
                rgb16_to_ipt_row_avx2(row.data(), av.data(), w);
                for (std::size_t r = 0; r < w; ++r) {
                    if (!same_ipt(sc[r], av[r])) {
                        if (bad < 4) {
                            std::cout << "FAIL: kernel A boundary mismatch g=" << gv
                                      << " b=" << bv << " r=" << r << "\n";
                        }
                        ++bad;
                    }
                }
            }
        }
        expect(bad == 0, "kernel A boundary scan (8 x 65,536 px): 0 ULP");
        checks += 8 * w;
#ifdef DVTRIM_OFFLINE_TEST_HOOKS
        std::cout << "  branches: fallback_low=" << testhooks::fallback_low
                  << " fallback_high=" << testhooks::fallback_high
                  << " inv_low=" << testhooks::inv_low
                  << " inv_high=" << testhooks::inv_high
                  << " inv_mid=" << testhooks::inv_mid << "\n";
        expect(testhooks::fallback_low > 0 && testhooks::fallback_high > 0,
               "frac(u) fallback exercised on both sides");
        expect(testhooks::inv_low > 0 && testhooks::inv_high > 0 &&
                   testhooks::inv_mid > 0,
               "all three LUT2 inversion branches exercised");
#endif
        std::cout << "ok: kernel A boundary scan (fallback both sides + inversion branches), 0 ULP\n";
    }

    // ---- 6. kernel B: natural and synthetic Ipt, all parameter sets ----------
    const std::vector<ParamCase> pcases = make_param_cases();
    const std::size_t kTonePixels = 1u << 17;  // 131,072
    const std::size_t kToneRows = kTonePixels / kRowW;
    {
        // Natural pre-tone IPT from the random RGB16 set.
        std::vector<LutCoord> sc(kTonePixels), av(kTonePixels);
        std::size_t bad = 0;
        for (const auto &pc : pcases) {
            for (std::size_t r = 0; r < kToneRows; ++r) {
                const std::size_t off = r * kRowW;
                for (std::size_t c = 0; c < kRowW; ++c) {
                    sc[off + c] = tone_ipt(pc.p, ipt_sc[off + c]);
                }
                tone_ipt_row_avx2(pc.p, ipt_sc.data() + off, av.data() + off, kRowW);
            }
            for (std::size_t i = 0; i < kTonePixels; ++i) {
                if (!same_lutcoord(sc[i], av[i])) {
                    if (bad < 4) {
                        std::cout << "FAIL: kernel B mismatch case=" << pc.name << " pixel "
                                  << i << "\n";
                        print_f32("I", sc[i].I, av[i].I);
                        print_f32("P", sc[i].P, av[i].P);
                        print_f32("T", sc[i].T, av[i].T);
                        print_f32("If", sc[i].If, av[i].If);
                        print_f32("I_adj", sc[i].I_adj, av[i].I_adj);
                    }
                    ++bad;
                }
            }
            checks += kTonePixels;
        }
        expect(bad == 0, "kernel B natural Ipt, all parameter sets: 0 ULP");
        std::cout << "ok: kernel B natural Ipt x " << pcases.size()
                  << " parameter sets, 0 ULP\n";
    }
    {
        // Synthetic Ipt spanning high saturation (I_adj > 1), P/T +-32 and the
        // scale branch on both sides.
        std::vector<Ipt> syn(kTonePixels);
        for (std::size_t i = 0; i < kTonePixels; ++i) {
            syn[i].I = rng.f32(-1.0f, 2.0f);
            syn[i].P = rng.f32(-40.0f, 40.0f);
            syn[i].T = rng.f32(-40.0f, 40.0f);
        }
        std::vector<LutCoord> sc(kTonePixels), av(kTonePixels);
        std::size_t bad = 0;
        for (const auto &pc : pcases) {
            for (std::size_t r = 0; r < kToneRows; ++r) {
                const std::size_t off = r * kRowW;
                for (std::size_t c = 0; c < kRowW; ++c) {
                    sc[off + c] = tone_ipt(pc.p, syn[off + c]);
                }
                tone_ipt_row_avx2(pc.p, syn.data() + off, av.data() + off, kRowW);
            }
            for (std::size_t i = 0; i < kTonePixels; ++i) {
                if (!same_lutcoord(sc[i], av[i])) {
                    if (bad < 4) {
                        std::cout << "FAIL: kernel B synthetic mismatch case=" << pc.name
                                  << " pixel " << i << "\n";
                        print_f32("I", sc[i].I, av[i].I);
                        print_f32("P", sc[i].P, av[i].P);
                        print_f32("T", sc[i].T, av[i].T);
                        print_f32("If", sc[i].If, av[i].If);
                        print_f32("I_adj", sc[i].I_adj, av[i].I_adj);
                    }
                    ++bad;
                }
            }
            checks += kTonePixels;
        }
        expect(bad == 0, "kernel B synthetic Ipt (high saturation, P/T +-32): 0 ULP");
        std::cout << "ok: kernel B synthetic Ipt x " << pcases.size()
                  << " parameter sets, 0 ULP\n";
    }
    {
        // Targeted clamp checks through the scalar kernel B, then AVX2 equality.
        auto find = [&](const char *name) -> const Cm29Params & {
            for (const auto &pc : pcases) {
                if (pc.name == name) return pc.p;
            }
            throw std::runtime_error(std::string("missing param case ") + name);
        };
        const Cm29Params &hi = find("trim_hi");
        const Cm29Params &lo = find("trim_lo");
        const Cm29Params &byp = find("bypass_power1");
        const Cm29Params &sat = find("synthetic_highsat");

        // High saturation: I_adj > 1 is used unclamped by the chroma gain.
        const Ipt hi_ipt{1.5f, 0.0f, 0.0f};
        const LutCoord c_hi = tone_ipt(sat, hi_ipt);
        expect(c_hi.I_adj > 1.0f, "high-saturation I_adj > 1 is produced");
        expect(c_hi.I == data::kLutIMax, "LUT I upper clamp (If > kLutIMax) is exercised");

        // LUT I lower clamp: I = 0 with the low trim drives If to 0.
        const Ipt zero_ipt{0.0f, 0.0f, 0.0f};
        const LutCoord c_lo = tone_ipt(lo, zero_ipt);
        expect(c_lo.I == data::kLutIMin, "LUT I lower clamp (If < kLutIMin) is exercised");

        // P/T +-32: large P/T with edge_weight 1.5 clamps to +-32.
        const Ipt pt_ipt{0.5f, 20.0f, -20.0f};
        const LutCoord c_pt = tone_ipt(hi, pt_ipt);
        expect(std::fabs(c_pt.P) == 32.0f && std::fabs(c_pt.T) == 32.0f,
               "P/T +-32 clamp is exercised");
        expect(c_pt.P == 32.0f && c_pt.T == -32.0f, "P/T clamp sign is preserved");

        // power == 1 bypass params: If is not short-circuited and matches the
        // base curve output; compare AVX2 at the same inputs.
        Ipt byp_ipt{0.75f, 0.1f, -0.1f};
        const LutCoord c_byp = tone_ipt(byp, byp_ipt);
        expect(c_byp.I_adj == byp_ipt.I, "bypass chroma_weight 0 keeps I_adj == I");
        std::vector<Ipt> one{byp_ipt};
        std::vector<LutCoord> av_one(1);
        tone_ipt_row_avx2(byp, one.data(), av_one.data(), 1);
        expect(same_lutcoord(c_byp, av_one[0]), "power == 1 targeted AVX2 equality");

        // A tiny row of the targeted inputs, scalar vs AVX2.
        std::vector<Ipt> targ{hi_ipt, zero_ipt, pt_ipt, byp_ipt};
        std::vector<LutCoord> sc_t(4), av_t(4);
        for (std::size_t i = 0; i < 4; ++i) sc_t[i] = tone_ipt(i == 0 ? sat : (i == 1 ? lo : (i == 2 ? hi : byp)), targ[i]);
        // tone_ipt_row_avx2 uses one parameter set; check the four inputs
        // separately so each uses the same parameter set as above.
        for (std::size_t i = 0; i < 4; ++i) {
            const Cm29Params &p = i == 0 ? sat : (i == 1 ? lo : (i == 2 ? hi : byp));
            tone_ipt_row_avx2(p, &targ[i], &av_t[i], 1);
            expect(same_lutcoord(sc_t[i], av_t[i]),
                   "targeted kernel B clamp AVX2 equality #" + std::to_string(i));
        }
    }

    // ---- 7. LUT sampler: random 1,048,576 coordinates -------------------------
    {
        std::vector<float> I(kRandomPixels), P(kRandomPixels), T(kRandomPixels);
        for (std::size_t i = 0; i < kRandomPixels; ++i) {
            I[i] = rng.f32(-0.5f, 1.5f);
            P[i] = rng.f32(-40.0f, 40.0f);
            T[i] = rng.f32(-40.0f, 40.0f);
        }
        std::vector<std::uint16_t> sc(kRandomPixels * 3), av(kRandomPixels * 3);
        for (std::size_t r = 0; r < kRows; ++r) {
            const std::size_t off = r * kRowW;
            for (std::size_t c = 0; c < kRowW; ++c) {
                lut.sample(I[off + c], P[off + c], T[off + c], sc.data() + 3 * (off + c));
            }
            lut_sample_row_avx2(lut, I.data() + off, P.data() + off, T.data() + off,
                                av.data() + 3 * off, kRowW);
        }
        int mx = 0;
        const std::size_t bad = compare_u16(sc, av, "LUT sampler random 1,048,576", &mx);
        expect(bad == 0, "LUT sampler random 1,048,576: 0 LSB");
        checks += kRandomPixels;
        std::cout << "ok: LUT sampler random 1,048,576 coordinates, 0 LSB\n";
    }

    // ---- 8. LUT sampler: 65^3 structured grid + domain boundary cross product
    {
        // Grid nodes: I = (L_IMIN + k) / L_SCALE, P = -32 + p, T = -32 + t.
        const std::size_t n = 65 * 65 * 65;
        std::vector<float> I(n), P(n), T(n);
        std::size_t k = 0;
        for (int t = 0; t < 65; ++t) {
            for (int p = 0; p < 65; ++p) {
                for (int i = 0; i < 65; ++i) {
                    I[k] = static_cast<float>((static_cast<double>(c::L_IMIN) + i) /
                                              static_cast<double>(c::L_SCALE));
                    P[k] = static_cast<float>(-32 + p);
                    T[k] = static_cast<float>(-32 + t);
                    ++k;
                }
            }
        }
        std::vector<std::uint16_t> sc(n * 3), av(n * 3);
        const std::size_t w = 65 * 65;  // one T slice; 4225 = 528*8 + 1 -> tail too
        for (std::size_t off = 0; off < n; off += w) {
            for (std::size_t i = 0; i < w; ++i) {
                lut.sample(I[off + i], P[off + i], T[off + i], sc.data() + 3 * (off + i));
            }
            lut_sample_row_avx2(lut, I.data() + off, P.data() + off, T.data() + off,
                                av.data() + 3 * off, w);
        }
        int mx = 0;
        const std::size_t bad = compare_u16(sc, av, "LUT sampler 65^3 grid", &mx);
        expect(bad == 0, "LUT sampler 65^3 structured grid: 0 LSB");
        checks += n;

        // Boundary cross product (I/P/T domain clamps and exact edges).
        const float kI[] = {-1.0f, 0.0f, c::L_IMIN - 0.01f, c::L_IMIN, c::L_IMIN + 1e-4f,
                            (c::L_IMIN + c::L_IMAX) * 0.5f, c::L_IMAX - 1e-4f, c::L_IMAX,
                            c::L_IMAX + 0.01f, 1.0f, 1.5f, 100.0f};
        const float kPT[] = {-40.0f, -32.0f, -32.0f + 1e-4f, -31.9f, -0.0f, 0.0f,
                             31.9f, 32.0f - 1e-4f, 32.0f, 32.0f + 1e-4f, 40.0f};
        std::vector<float> bI, bP, bT;
        for (float iv : kI) {
            for (float pv : kPT) {
                for (float tv : kPT) {
                    bI.push_back(iv);
                    bP.push_back(pv);
                    bT.push_back(tv);
                }
            }
        }
        const std::size_t bn = bI.size();
        std::vector<std::uint16_t> bsc(bn * 3), bav(bn * 3);
        for (std::size_t i = 0; i < bn; ++i) {
            lut.sample(bI[i], bP[i], bT[i], bsc.data() + 3 * i);
        }
        lut_sample_row_avx2(lut, bI.data(), bP.data(), bT.data(), bav.data(), bn);
        const std::size_t bbad = compare_u16(bsc, bav, "LUT sampler boundary cross product", &mx);
        expect(bbad == 0, "LUT sampler boundary cross product: 0 LSB");
        checks += bn;
        std::cout << "ok: LUT sampler 65^3 grid + boundary cross product, 0 LSB\n";
    }

    // ---- 9. fused core row: 1,048,576 random pixels x parameter sets ----------
    {
        const std::size_t n = kRandomPixels;
        std::vector<std::uint16_t> sc(n * 3), av(n * 3);
        std::size_t bad = 0;
        for (const auto &pc : pcases) {
            for (std::size_t r = 0; r < kRows; ++r) {
                const std::size_t off = r * kRowW;
                rgb16_core_row(pc.p, lut, rgb.data() + 3 * off, sc.data() + 3 * off, kRowW);
                rgb16_core_row_avx2(pc.p, lut, rgb.data() + 3 * off, av.data() + 3 * off,
                                    kRowW);
            }
            for (std::size_t i = 0; i < n * 3; ++i) {
                if (sc[i] != av[i]) {
                    if (bad < 4) {
                        std::cout << "FAIL: core row mismatch case=" << pc.name << " sample "
                                  << i << " scalar=" << sc[i] << " avx2=" << av[i] << "\n";
                    }
                    ++bad;
                }
            }
            checks += n;
        }
        expect(bad == 0, "fused core row 1,048,576 px x parameter sets: 0 LSB");
        std::cout << "ok: fused core row 1,048,576 px x " << pcases.size()
                  << " parameter sets, 0 LSB\n";
    }

    // ---- 10. YUV rows: random data, widths, tails, unaligned starts -----------
    {
        // Standard transform plus a second, arbitrary transform to exercise
        // the general matrix path.
        OfflineFrameMeta m1 = make_meta(1229, 2867, 1365, 2867, 3500, false, 0, 0, 0, 0);
        ColorTransform ct1(m1);
        OfflineFrameMeta m2 = m1;
        for (int i = 0; i < 9; ++i) m2.ycc_to_rgb_coef[i] = static_cast<std::int16_t>(rng.u16());
        for (int i = 0; i < 3; ++i) m2.ycc_to_rgb_offset[i] = static_cast<std::uint32_t>(rng.next());
        ColorTransform ct2(m2);
        std::size_t bad = 0;
        for (const ColorTransform *ct : {&ct1, &ct2}) {
            for (std::size_t w = 1; w <= 17; ++w) {
                for (std::size_t off = 0; off < 8; ++off) {
                    const std::size_t n = off + w + 3;
                    std::vector<std::uint16_t> y(n, 0xAAAA), u(n, 0xAAAA), v(n, 0xAAAA);
                    for (std::size_t i = 0; i < w; ++i) {
                        y[off + i] = static_cast<std::uint16_t>(rng.below(4096));
                        u[off + i] = static_cast<std::uint16_t>(rng.below(4096));
                        v[off + i] = static_cast<std::uint16_t>(rng.below(4096));
                    }
                    std::vector<std::uint16_t> sc(w * 3, 0x1111), av(w * 3, 0x2222);
                    yuv_to_rgb16_row(*ct, y.data() + off, u.data() + off, v.data() + off,
                                     sc.data(), w);
                    yuv_to_rgb16_row_avx2(*ct, y.data() + off, u.data() + off,
                                          v.data() + off, av.data(), w);
                    for (std::size_t i = 0; i < w * 3; ++i) {
                        if (sc[i] != av[i]) ++bad;
                    }
                }
            }
        }
        // Large rows with all input values.
        const std::size_t big = 4096;
        std::vector<std::uint16_t> y(big), u(big), v(big);
        for (std::size_t i = 0; i < big; ++i) {
            y[i] = static_cast<std::uint16_t>(rng.below(4096));
            u[i] = static_cast<std::uint16_t>(rng.below(4096));
            v[i] = static_cast<std::uint16_t>(rng.below(4096));
        }
        std::vector<std::uint16_t> sc(big * 3), av(big * 3);
        yuv_to_rgb16_row(ct1, y.data(), u.data(), v.data(), sc.data(), big);
        yuv_to_rgb16_row_avx2(ct1, y.data(), u.data(), v.data(), av.data(), big);
        for (std::size_t i = 0; i < big * 3; ++i) {
            if (sc[i] != av[i]) ++bad;
        }
        expect(bad == 0, "YUV -> RGB16 row random/tails/unaligned: 0 ULP");
        checks += 2 * 17 * 8 + big;
        std::cout << "ok: YUV -> RGB16 rows, 0 ULP\n";

        // RGB16 -> YUV rows.
        bad = 0;
        for (std::size_t w = 1; w <= 17; ++w) {
            for (std::size_t off = 0; off < 8; ++off) {
                const std::size_t n = off + w + 3;
                std::vector<std::uint16_t> in(n * 3, 0xABCD);
                for (std::size_t i = 0; i < w * 3; ++i) in[3 * off + i] = rng.u16();
                std::vector<std::uint16_t> sy(w), su(w), sv(w), ay(w), au(w), avv(w);
                rgb16_to_yuv_row(in.data() + 3 * off, sy.data(), su.data(), sv.data(), w);
                rgb16_to_yuv_row_avx2(in.data() + 3 * off, ay.data(), au.data(), avv.data(), w);
                for (std::size_t i = 0; i < w; ++i) {
                    if (sy[i] != ay[i] || su[i] != au[i] || sv[i] != avv[i]) ++bad;
                }
            }
        }
        // Large row: all RGB16 values appear across the ramp.
        std::vector<std::uint16_t> rin(big * 3);
        for (std::size_t i = 0; i < big; ++i) {
            rin[3 * i] = static_cast<std::uint16_t>(i * 16 + (i & 15));
            rin[3 * i + 1] = static_cast<std::uint16_t>(65535 - i * 16);
            rin[3 * i + 2] = rng.u16();
        }
        std::vector<std::uint16_t> sy(big), su(big), sv(big), ay(big), au(big), avv(big);
        rgb16_to_yuv_row(rin.data(), sy.data(), su.data(), sv.data(), big);
        rgb16_to_yuv_row_avx2(rin.data(), ay.data(), au.data(), avv.data(), big);
        for (std::size_t i = 0; i < big; ++i) {
            if (sy[i] != ay[i] || su[i] != au[i] || sv[i] != avv[i]) ++bad;
        }
        expect(bad == 0, "RGB16 -> YUV row random/tails/unaligned: 0 ULP");
        checks += 17 * 8 + big;
        std::cout << "ok: RGB16 -> YUV rows, 0 ULP\n";
    }

    // ---- 11. random YUV420P12 frames with random L5 geometry ------------------
    {
        std::size_t bad = 0;
        std::size_t frames = 0;
        std::size_t pixels = 0;
        const std::size_t kW[] = {2, 4, 6, 8, 10, 12, 14, 16, 18, 24, 30, 32, 34, 48, 64, 66};
        const std::size_t kH[] = {2, 4, 6, 8, 10, 12, 16, 18, 24, 32};
        for (std::size_t wi = 0; wi < sizeof(kW) / sizeof(kW[0]); ++wi) {
            for (std::size_t hi = 0; hi < sizeof(kH) / sizeof(kH[0]); ++hi) {
                const std::size_t w = kW[wi], h = kH[hi];
                const bool has_l5 = rng.below(2) == 1;
                std::uint16_t top = 0, bottom = 0, left = 0, right = 0;
                if (has_l5) {
                    top = static_cast<std::uint16_t>(rng.below(h));
                    bottom = static_cast<std::uint16_t>(rng.below(h - top));
                    left = static_cast<std::uint16_t>(rng.below(w));
                    right = static_cast<std::uint16_t>(rng.below(w - left));
                }
                OfflineFrameMeta meta =
                    make_meta(static_cast<std::uint16_t>(rng.below(4096)),
                              static_cast<std::uint16_t>(rng.below(4096)),
                              static_cast<std::uint16_t>(rng.below(4096)),
                              static_cast<std::uint16_t>(rng.below(4096)),
                              static_cast<std::uint16_t>(rng.below(4096)), has_l5, top,
                              bottom, left, right);
                const Cm29Params full = build_cm29_params(params_input(meta));
                const Cm29Params bypass = build_bypass_params(meta);
                const std::size_t cw = w / 2, ch = h / 2;
                std::vector<std::uint16_t> packed(w * h + 2 * cw * ch);
                for (auto &x : packed) x = static_cast<std::uint16_t>(rng.below(4096));
                const FrameBoth r = render_yuv_both(meta, full, bypass, lut, w, h, packed);
                if (r.scalar != r.avx2) {
                    if (bad < 4) {
                        std::cout << "FAIL: YUV frame " << w << "x" << h << " L5=" << has_l5
                                  << " (" << top << "," << bottom << "," << left << ","
                                  << right << ") scalar != avx2\n";
                    }
                    ++bad;
                }
                for (std::uint16_t v : r.avx2) {
                    if ((v & 0x3F) != 0) {
                        ++bad;
                        break;
                    }
                }
                ++frames;
                pixels += w * h;
            }
        }
        expect(bad == 0, "random YUV frames (160) with random L5 geometry: 0 LSB");
        checks += pixels;
        std::cout << "ok: random YUV420P12 frames (" << frames << " sizes, " << pixels
                  << " px) scalar == avx2, 0 LSB\n";
    }

    // ---- 12. random RGB16 frames with random L5 geometry ----------------------
    {
        std::size_t bad = 0;
        std::size_t frames = 0;
        const std::size_t kW[] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16,
                                  17, 18, 23, 24, 31, 32, 33, 47, 48, 64, 65};
        const std::size_t kH[] = {1, 2, 3, 5, 8, 9, 16, 17};
        for (std::size_t wi = 0; wi < sizeof(kW) / sizeof(kW[0]); ++wi) {
            for (std::size_t hi = 0; hi < sizeof(kH) / sizeof(kH[0]); ++hi) {
                const std::size_t w = kW[wi], h = kH[hi];
                const bool has_l5 = rng.below(2) == 1;
                std::uint16_t top = 0, bottom = 0, left = 0, right = 0;
                if (has_l5) {
                    top = static_cast<std::uint16_t>(rng.below(h));
                    bottom = static_cast<std::uint16_t>(rng.below(h - top));
                    left = static_cast<std::uint16_t>(rng.below(w));
                    right = static_cast<std::uint16_t>(rng.below(w - left));
                }
                OfflineFrameMeta meta =
                    make_meta(static_cast<std::uint16_t>(rng.below(4096)),
                              static_cast<std::uint16_t>(rng.below(4096)),
                              static_cast<std::uint16_t>(rng.below(4096)),
                              static_cast<std::uint16_t>(rng.below(4096)),
                              static_cast<std::uint16_t>(rng.below(4096)), has_l5, top,
                              bottom, left, right);
                const Cm29Params full = build_cm29_params(params_input(meta));
                const Cm29Params bypass = build_bypass_params(meta);
                std::vector<std::uint16_t> rgb(w * h * 3);
                for (auto &x : rgb) x = rng.u16();
                const FrameBoth r = render_rgb16_both(meta, full, bypass, lut, w, h, rgb);
                if (r.scalar != r.avx2) {
                    if (bad < 4) {
                        std::cout << "FAIL: RGB16 frame " << w << "x" << h << " L5=" << has_l5
                                  << " scalar != avx2\n";
                    }
                    ++bad;
                }
                ++frames;
            }
        }
        expect(bad == 0, "random RGB16 frames (216) with random L5 geometry: 0 LSB");
        std::cout << "ok: random RGB16 frames (" << frames << " sizes) scalar == avx2, 0 LSB\n";
    }

    if (g_failures == 0) {
        std::cout << "test_offline_avx2: PASS (" << checks << " compared samples/pixels)\n";
        return 0;
    }
    std::cout << "test_offline_avx2: " << g_failures << " failure(s)\n";
    return 1;
}
