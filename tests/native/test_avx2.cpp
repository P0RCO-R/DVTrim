// Native differential test: color_row_avx2 / color_row_avx2_bypass against
// color_row_scalar / color_row_scalar_bypass, bit-exact per sample.
// Covers >= 1,000,000 random pixels per mode, boundary codes, tail widths,
// odd start offsets (unaligned pointers), canaries and both modes.

#include "cm29_avx2.hpp"
#include "cm29_tables.hpp"

#include <cstdint>
#include <cstdio>
#include <exception>
#include <stdexcept>
#include <vector>

using namespace dvtrim::cm29;

namespace {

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
};

std::uint64_t g_rows = 0;
std::uint64_t g_pixels[2] = {0, 0};
std::uint64_t g_bad = 0;

void compare_row(const char *tag, const ColorTransform &ct, const ToneTables &tables,
                 const std::uint16_t *y, const std::uint16_t *u, const std::uint16_t *v,
                 std::size_t off, std::size_t width, bool bypass) {
    const std::size_t pad = 16;
    const std::size_t n = off + width + pad;
    const std::uint16_t canary = 0x5A5A;
    std::vector<std::uint16_t> ay(n, 0xABCD), au(n, 0xABCD), av(n, 0xABCD);
    std::vector<std::uint16_t> sy(n, canary), su(n, canary), sv(n, canary);
    std::vector<std::uint16_t> vy(n, canary), vu(n, canary), vv(n, canary);
    for (std::size_t i = 0; i < width; ++i) {
        ay[off + i] = y[i];
        au[off + i] = u[i];
        av[off + i] = v[i];
    }
    if (bypass) {
        color_row_scalar_bypass(ct, tables, ay.data() + off, au.data() + off, av.data() + off,
                                sy.data() + off, su.data() + off, sv.data() + off, width);
        color_row_avx2_bypass(ct, tables, ay.data() + off, au.data() + off, av.data() + off,
                              vy.data() + off, vu.data() + off, vv.data() + off, width);
    } else {
        color_row_scalar(ct, tables, ay.data() + off, au.data() + off, av.data() + off,
                         sy.data() + off, su.data() + off, sv.data() + off, width);
        color_row_avx2(ct, tables, ay.data() + off, au.data() + off, av.data() + off,
                       vy.data() + off, vu.data() + off, vv.data() + off, width);
    }
    std::uint64_t bad = 0;
    for (std::size_t i = 0; i < n; ++i) {
        if (sy[i] != vy[i] || su[i] != vu[i] || sv[i] != vv[i]) {
            if (bad < 4) {
                const bool in = i >= off && i < off + width;
                std::printf("MISMATCH %s bypass=%d width=%zu off=%zu i=%zu in=%d "
                            "Y %u/%u U %u/%u V %u/%u\n",
                            tag, static_cast<int>(bypass), width, off, i, static_cast<int>(in),
                            sy[i], vy[i], su[i], vu[i], sv[i], vv[i]);
            }
            ++bad;
        }
    }
    ++g_rows;
    g_pixels[bypass ? 1 : 0] += width;
    g_bad += bad;
}

std::vector<FrameMetadata> make_frames() {
    std::vector<FrameMetadata> frames;
    FrameMetadata f;
    f.has_dm = true;
    f.has_l1 = true;
    f.l1_min_pq = 7;
    f.l1_avg_pq = 1024;
    f.l1_max_pq = 3079;
    f.source_min_pq = 7;
    f.source_max_pq = 3079;
    f.source_diagonal = 42;
    const std::int16_t ycc1[9] = {11976, 0, 15201, 11976, -1534, -3835, 11976, 12900, 0};
    const std::int16_t lms1[9] = {6557, 11592, -1322, -3736, 18842, 1003, 0, 0, 15047};
    for (int i = 0; i < 9; ++i) {
        f.ycc_to_rgb_coef[static_cast<std::size_t>(i)] = ycc1[i];
        f.rgb_to_lms_coef[static_cast<std::size_t>(i)] = lms1[i];
    }
    f.ycc_to_rgb_offset = {0u, 8388608u, 8388608u};
    L2Block l2;
    l2.target_max_pq = 2081;
    f.l2_blocks.push_back(l2);
    frames.push_back(f);

    FrameMetadata g = f;
    g.l1_min_pq = 12;
    g.l1_avg_pq = 1500;
    g.l1_max_pq = 2600;
    g.ycc_to_rgb_offset = {1024u, 8192000u, 8500000u};
    const std::int16_t ycc2[9] = {12500, 1000, 14500, 12000, -2000, -3000, 11800, 13500, 500};
    for (int i = 0; i < 9; ++i) g.ycc_to_rgb_coef[static_cast<std::size_t>(i)] = ycc2[i];
    g.l2_blocks.clear();
    L2Block l2b;
    l2b.target_max_pq = 2081;
    l2b.trim_slope = 2150;
    l2b.trim_offset = 1990;
    l2b.trim_power = 1900;
    l2b.trim_chroma_weight = 2200;
    l2b.trim_saturation_gain = 2100;
    g.l2_blocks.push_back(l2b);
    frames.push_back(g);
    return frames;
}

}  // namespace

int main() {
    try {
        const std::vector<FrameMetadata> frames = make_frames();
        const std::uint16_t edge[] = {0,     1,     2,     3,     7,     15,    63,    255,
                                      511,   512,   940,   1023,  1024,  2047,  4095,  8191,
                                      16383, 16384, 32767, 32768, 65534, 65535, 32769, 16385,
                                      8192,  4096,  0x4000, 0xC000, 0x7FFF, 0x8000, 0x1000, 0x2000};
        const std::size_t n_edge = sizeof(edge) / sizeof(edge[0]);
        const std::size_t widths[] = {0,   1,   2,   3,   4,   5,   6,   7,   8,   9,   10,
                                      15,  16,  17,  23,  24,  25,  31,  32,  33,  63,  64,
                                      65,  127, 128, 129, 255, 256, 257, 1000, 4096, 16384};
        const std::size_t offs[] = {0, 1, 2, 3, 7, 8, 15};
        Rng rng(0xD17A5EED12345678ull);

        for (std::size_t fi = 0; fi < frames.size(); ++fi) {
            const ColorTransform ct(frames[fi]);
            const ToneTables tables = build_tone_tables(frames[fi]);
            char tag[32];
            std::snprintf(tag, sizeof(tag), "frame%zu", fi);
            for (int mode = 0; mode < 2; ++mode) {
                const bool bypass = mode == 1;
                // Boundary combos: all edge^3 triples, chunked into rows.
                const std::size_t total = n_edge * n_edge * n_edge;
                std::vector<std::uint16_t> y, u, v;
                y.reserve(total);
                u.reserve(total);
                v.reserve(total);
                for (std::size_t a = 0; a < n_edge; ++a)
                    for (std::size_t b = 0; b < n_edge; ++b)
                        for (std::size_t c = 0; c < n_edge; ++c) {
                            y.push_back(edge[a]);
                            u.push_back(edge[b]);
                            v.push_back(edge[c]);
                        }
                for (std::size_t s = 0, k = 0; s < total; s += 257, ++k) {
                    const std::size_t w = total - s < 257 ? total - s : 257;
                    compare_row(tag, ct, tables, y.data() + s, u.data() + s, v.data() + s,
                                offs[k % 7], w, bypass);
                }
                // Fixed widths x odd offsets.
                for (std::size_t wi = 0; wi < sizeof(widths) / sizeof(widths[0]); ++wi) {
                    const std::size_t w = widths[wi];
                    std::vector<std::uint16_t> ry(w), ru(w), rv(w);
                    for (std::size_t i = 0; i < w; ++i) {
                        ry[i] = (i & 1) ? edge[rng.below(n_edge)] : rng.u16();
                        ru[i] = (i & 1) ? edge[rng.below(n_edge)] : rng.u16();
                        rv[i] = (i & 1) ? edge[rng.below(n_edge)] : rng.u16();
                    }
                    for (std::size_t oi = 0; oi < sizeof(offs) / sizeof(offs[0]); ++oi) {
                        compare_row(tag, ct, tables, ry.data(), ru.data(), rv.data(), offs[oi], w,
                                    bypass);
                    }
                }
                // Random widths, offsets and data.
                for (int r = 0; r < 200; ++r) {
                    const std::size_t w = rng.below(301);
                    const std::size_t off = rng.below(16);
                    std::vector<std::uint16_t> ry(w), ru(w), rv(w);
                    for (std::size_t i = 0; i < w; ++i) {
                        ry[i] = rng.u16();
                        ru[i] = rng.u16();
                        rv[i] = rng.u16();
                    }
                    compare_row(tag, ct, tables, ry.data(), ru.data(), rv.data(), off, w, bypass);
                }
                // Bulk random pixels: 64 rows x 16384 = 1,048,576 per (frame, mode).
                const std::size_t row_w = 16384;
                std::vector<std::uint16_t> ry(row_w), ru(row_w), rv(row_w);
                for (int r = 0; r < 64; ++r) {
                    for (std::size_t i = 0; i < row_w; ++i) {
                        ry[i] = rng.u16();
                        ru[i] = rng.u16();
                        rv[i] = rng.u16();
                    }
                    compare_row(tag, ct, tables, ry.data(), ru.data(), rv.data(), offs[r % 7],
                                row_w - static_cast<std::size_t>(r % 7), bypass);
                }
            }
        }
        std::printf("rows=%llu pixels_full=%llu pixels_bypass=%llu mismatches=%llu\n",
                    static_cast<unsigned long long>(g_rows),
                    static_cast<unsigned long long>(g_pixels[0]),
                    static_cast<unsigned long long>(g_pixels[1]),
                    static_cast<unsigned long long>(g_bad));
        if (g_bad != 0 || g_pixels[0] < 1000000 || g_pixels[1] < 1000000) {
            std::printf("FAIL\n");
            return 1;
        }
        std::printf("PASS\n");
        return 0;
    } catch (const std::exception &e) {
        std::printf("EXCEPTION: %s\n", e.what());
        return 1;
    }
}
