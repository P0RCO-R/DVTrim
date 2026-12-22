// Self-contained unit tests for the CM 2.9 dynamic tone mathematics
// (DVTrim/src/cm29_types.hpp, cm29_tables.hpp, cm29_tables.cpp).
//
// Build and run directly:
//   cmake --build build/core --target test_tables
//   ctest --test-dir build/core -R test_tables
//
// Every expected value below is derived from the mathematical definition
// (or from the reference algorithm in tests/reference/dee_renderer_cm29.py);
// no sample output is hard-coded as a golden blob.

#include "cm29_tables.hpp"

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <limits>
#include <stdexcept>
#include <string>

namespace {

using namespace dvtrim::cm29;

int g_failures = 0;
int g_checks = 0;

void check(bool cond, const std::string &what) {
    ++g_checks;
    if (!cond) {
        ++g_failures;
        std::printf("FAIL: %s\n", what.c_str());
    }
}

template <typename Fn>
void check_throws(Fn &&fn, const std::string &what, const std::string &needle = "") {
    ++g_checks;
    try {
        fn();
    } catch (const std::invalid_argument &e) {
        if (needle.empty() || std::string(e.what()).find(needle) != std::string::npos) return;
        ++g_failures;
        std::printf("FAIL: %s (message missing '%s': %s)\n", what.c_str(), needle.c_str(), e.what());
        return;
    } catch (...) {
        ++g_failures;
        std::printf("FAIL: %s (wrong exception type)\n", what.c_str());
        return;
    }
    ++g_failures;
    std::printf("FAIL: %s (did not throw)\n", what.c_str());
}

std::uint32_t fbits(float v) {
    std::uint32_t u;
    std::memcpy(&u, &v, sizeof u);
    return u;
}

bool same_float_array(const float *a, const float *b, std::size_t n, std::size_t *first_diff = nullptr) {
    for (std::size_t i = 0; i < n; ++i) {
        if (fbits(a[i]) != fbits(b[i])) {
            if (first_diff) *first_diff = i;
            return false;
        }
    }
    return true;
}

// Independent float32 reference of the T3 definition:
//   T3[i] = 1 / (1 + (max(i/1022, 1/4095) - 1)^3)
bool verify_t3_by_definition(const std::array<float, kToneTableSize> &t3) {
    for (int i = 0; i < kToneTableSize; ++i) {
        const float x = static_cast<float>(i) / 1022.0f;
        const float xc = x > kInv4095 ? x : kInv4095;
        const float d = xc - 1.0f;
        const float d3 = (d * d) * d;
        const float want = 1.0f / (1.0f + d3);
        if (fbits(t3[static_cast<std::size_t>(i)]) != fbits(want)) return false;
    }
    return true;
}

// Independent double reference of the PQ OETF used by the CM setup:
// standard ST.2084 constants, evaluated directly.
double pq_oetf_ref(double nits) {
    const double m1 = 2610.0 / 16384.0, m2 = 2523.0 / 32.0;
    const double c1 = 3424.0 / 4096.0, c2 = 2413.0 / 128.0, c3 = 2392.0 / 128.0;
    const double x = (nits > 0.0 ? nits : 0.0) / 10000.0;
    const double y = std::pow(x, m1);
    return std::pow((c1 + c2 * y) / (1.0 + c3 * y), m2);
}

FrameMetadata neutral_frame() {
    FrameMetadata f;
    f.frame_index = 0;
    f.has_dm = true;
    f.has_l1 = true;
    // Existing explicit L2 cases exercise positive trim offsets (and mirror
    // the RPU assets, which carry an explicit all-zero L5 block); no-L5
    // clamping has dedicated coverage in test_no_l5_trim_offset_policy.
    f.has_l5 = true;
    f.l1_min_pq = 0;
    f.l1_avg_pq = 1229;
    f.l1_max_pq = 3079;
    f.source_min_pq = 7;
    f.source_max_pq = 3079;
    f.source_diagonal = 42;
    L2Block l2;
    l2.target_max_pq = 2081;
    f.l2_blocks.push_back(l2);
    return f;
}

void test_fma32() {
    // Exact products and ties.
    check(fma32(2.0f, 3.0f, 4.0f) == 10.0f, "fma32 basic");
    check(fma32(1.0f, 1.0f, 0.0f) == 1.0f, "fma32 identity");
    // Single rounding: (1 + 2^-12)^2 = 1 + 2^-11 + 2^-24; the residual 2^-24
    // is kept by FMA and lost by separate multiply + add.
    const float a = 1.0f + std::ldexp(1.0f, -12);
    const float b = 1.0f + std::ldexp(1.0f, -12);
    const float exact = std::ldexp(1.0f, -24);
    check(fma32(a, b, -(1.0f + std::ldexp(1.0f, -11))) == exact, "fma32 single rounding");
    check((a * b + -(1.0f + std::ldexp(1.0f, -11))) == 0.0f, "separate mul+add loses the residual");
    // RNE tie: 1 + 2^-24 is exactly halfway between 1 and 1+2^-23 -> even = 1.
    const float half_ulp = std::ldexp(1.0f, -24);
    check(fma32(1.0f, 1.0f, half_ulp) == 1.0f, "fma32 tie to even (down)");
    check(fma32(1.0f + std::ldexp(1.0f, -23), 1.0f, half_ulp) == 1.0f + std::ldexp(1.0f, -22),
          "fma32 tie to even (up)");
    // Just above the tie rounds up.
    const float above = std::ldexp(1.0f, -24) + std::ldexp(1.0f, -30);
    check(fma32(1.0f, 1.0f, above) == 1.0f + std::ldexp(1.0f, -23), "fma32 above tie");
    // Negative zero and NaN propagation.
    check(std::isnan(fma32(std::numeric_limits<float>::quiet_NaN(), 1.0f, 1.0f)), "fma32 NaN");
    check(fma32(0.0f, 0.0f, -0.0f) == 0.0f, "fma32 signed zero value");
}

void test_t3_definition() {
    const auto t3 = build_t3();
    check(verify_t3_by_definition(t3), "T3 matches definition bit-exactly");
    // Monotone decreasing from 1/(1+0) at i=1022 down to 1/2 at i=0 (clamped).
    check(t3[1022] == 1.0f, "T3[1022] == 1");
    check(t3[1023] == 1.0f, "T3[1023] rounds to 1 in float32");
    // i=0 clamps to 1/4095 (not 1/4096): 1/(1+(1/4095-1)^3) = 1365.333...
    check(std::fabs(t3[0] - 1365.3334f) < 0.01f, "T3[0] clamps at 1/4095");
    bool decreasing = true;
    for (int i = 1; i < kToneTableSize; ++i) {
        if (!(t3[static_cast<std::size_t>(i)] <= t3[static_cast<std::size_t>(i - 1)])) decreasing = false;
    }
    check(decreasing, "T3 monotone non-increasing");
}

void test_neutral_and_frames() {
    const FrameMetadata nf = neutral_frame();
    const Cm29Params p = compute_cm_params(nf);
    // Neutral L2 => slope=1, offset=0, power=1, sat_gain=1.
    check(p.sat_gain == 1.0f, "neutral sat_gain == 1");
    check(p.luma_max == 1.0f && p.tone_mul1 == 1.0f && p.t2_gamma == 1.0f, "neutral constants");
    // T2 endpoints follow PQ(0.005 nits) and PQ(100 nits).
    const float want_tmin = static_cast<float>(pq_oetf_ref(0.005));
    const float want_tmax = static_cast<float>(pq_oetf_ref(100.0));
    check(p.t2_tmin == want_tmin, "t2_tmin == PQ(0.005 nits)");
    check(p.t2_tmax == want_tmax, "t2_tmax == PQ(100 nits)");
    check(p.pq_tmin == want_tmin && p.c4095 == 4095.0f, "pq_tmin/c4095");
    check(p.tone_s_off == kB37X0 && p.tone_s_slope == kB37K, "b37 constants");
    check(p.t2_s18 == 0.0f && p.t2_sub == 0.0f && p.t2_sc == 0.0f, "zero T2 thresholds");

    const ToneTables tt = build_tone_tables(p);
    check(verify_t3_by_definition(tt.t3), "frame T3 matches definition");
    check(same_float_array(tt.t1.data(), build_t1(p).data(), kToneTableSize), "t1 via build_t1");
    check(same_float_array(tt.t2.data(), build_t2(p).data(), kToneTableSize), "t2 via build_t2");
    // T2 is the PQ EOTF -> PQ OETF round trip through a linear identity curve:
    // for neutral parameters T2(x) ~ x with TMin/TMax mapping; check bounds.
    check(tt.t2[0] >= 0.0f && tt.t2[1022] <= 1.0f, "T2 within [0,1]");
    // T1 is monotone non-decreasing (slope positive) and covers the target range.
    bool t1_monotone = true;
    for (int i = 1; i < kToneTableSize; ++i) {
        if (tt.t1[static_cast<std::size_t>(i)] < tt.t1[static_cast<std::size_t>(i - 1)]) t1_monotone = false;
    }
    check(t1_monotone, "neutral T1 monotone non-decreasing");
    check(tt.t1[1022] > tt.t1[0], "neutral T1 spans a range");

    // One-call FrameMetadata overload agrees with the explicit path.
    const ToneTables tt2 = build_tone_tables(nf);
    check(same_float_array(tt.t1.data(), tt2.t1.data(), kToneTableSize), "FrameMetadata t1");
    check(same_float_array(tt.t2.data(), tt2.t2.data(), kToneTableSize), "FrameMetadata t2");
    check(same_float_array(tt.t3.data(), tt2.t3.data(), kToneTableSize), "FrameMetadata t3");
    check(tt2.constants.luma_min == tt.constants.luma_min &&
              tt2.constants.chroma_slope == tt.constants.chroma_slope,
          "FrameMetadata constants");
    // Tone constants are finite.
    for (float v : {tt.constants.sat_gain, tt.constants.luma_min, tt.constants.luma_slope,
                    tt.constants.chroma_min, tt.constants.chroma_slope, tt.constants.tone_mul0,
                    tt.constants.tone_mul1, tt.constants.tone_mul2, tt.constants.pq_tmin,
                    tt.constants.c4095, tt.constants.tone_s_off, tt.constants.tone_s_slope}) {
        check(std::isfinite(v), "neutral tone constant finite");
    }
    check(tt.constants.luma_min >= 0.0f && tt.constants.luma_min <= 1.0f, "luma_min in [0,1]");
    check(tt.constants.chroma_min >= 0.0f && tt.constants.chroma_min <= 1.0f, "chroma_min in [0,1]");
    check(tt.constants.luma_slope <= 0.0f && tt.constants.chroma_slope <= 0.0f, "slopes non-positive");
}

void test_non_neutral_and_p3() {
    // Non-neutral L2 trims change the tables and constants relative to neutral.
    FrameMetadata nnf = neutral_frame();
    nnf.l2_blocks[0].trim_slope = 3000;
    nnf.l2_blocks[0].trim_offset = 2500;
    nnf.l2_blocks[0].trim_power = 2000;
    nnf.l2_blocks[0].trim_saturation_gain = 2500;
    const Cm29Params pn = compute_cm_params(neutral_frame());
    const Cm29Params pnn = compute_cm_params(nnf);
    check(pnn.sat_gain == static_cast<float>(2500.0 / 4096.0 + 0.5), "non-neutral sat_gain");
    const ToneTables tn = build_tone_tables(pn);
    const ToneTables tnn = build_tone_tables(pnn);
    check(!same_float_array(tn.t1.data(), tnn.t1.data(), kToneTableSize), "non-neutral T1 differs");
    check(!same_float_array(tn.t2.data(), tnn.t2.data(), kToneTableSize), "non-neutral T2 differs");
    check(same_float_array(tn.t3.data(), tnn.t3.data(), kToneTableSize), "T3 independent of L2");
    check(tnn.constants.sat_gain != tn.constants.sat_gain, "non-neutral constant differs");

    // Extra L1 values (0,1000,2500) and P3 source (BT.2020 vs P3 matrices in
    // the RPU) change the derived matrices/L1-driven tables.  The matrix
    // fields are raw here; this layer must at least keep the L1 change.
    FrameMetadata el1 = neutral_frame();
    el1.l1_min_pq = 0;
    el1.l1_avg_pq = 1000;
    el1.l1_max_pq = 2500;
    const Cm29Params pe = compute_cm_params(el1);
    const ToneTables te = build_tone_tables(pe);
    check(!same_float_array(tn.t1.data(), te.t1.data(), kToneTableSize), "extra L1 T1 differs");
    check(std::isfinite(te.t2[0]) && std::isfinite(te.t2[1023]), "extra L1 T2 finite");

    // P3 frame: same L1/L2 as neutral but different raw rgb_to_lms matrix.
    // The tone math depends only on L1/L2/source PQ, so the dynamic tables
    // must be identical while the raw matrix fields stay distinct.
    FrameMetadata p3 = neutral_frame();
    for (int i = 0; i < 9; ++i) p3.rgb_to_lms_coef[static_cast<std::size_t>(i)] = static_cast<std::int16_t>(i * 100 - 400);
    check(p3.rgb_to_lms_coef != neutral_frame().rgb_to_lms_coef, "P3 matrix differs from neutral raw");
    const ToneTables tp3 = build_tone_tables(p3);
    check(same_float_array(tn.t1.data(), tp3.t1.data(), kToneTableSize), "P3-neutral T1 same");
    check(same_float_array(tn.t2.data(), tp3.t2.data(), kToneTableSize), "P3-neutral T2 same");
}


void test_l2_selection() {
    // Neutral (no L2 block) -> neutral trims (R04).
    FrameMetadata no_l2 = neutral_frame();
    no_l2.l2_blocks.clear();
    const TrimInputs t0 = select_trims(no_l2);
    check(t0.trim_slope == 2048 && t0.trim_offset == 2048 && t0.trim_power == 2048 &&
              t0.trim_saturation_gain == 2048,
          "missing L2 -> neutral trims");
    const ToneTables ta = build_tone_tables(no_l2);
    const ToneTables tb = build_tone_tables(neutral_frame());
    check(same_float_array(ta.t1.data(), tb.t1.data(), kToneTableSize), "missing L2 == neutral T1");

    // 2081 selected among several L2 blocks.
    FrameMetadata multi = neutral_frame();
    multi.l2_blocks[0].target_max_pq = 2672;
    multi.l2_blocks[0].trim_slope = 100;
    L2Block b2081;
    b2081.target_max_pq = 2081;
    b2081.trim_slope = 3000;
    multi.l2_blocks.push_back(b2081);
    const TrimInputs ts = select_trims(multi);
    check(ts.trim_slope == 3000, "selects the 2081 block");

    // L2 blocks without 2081 -> neutral trims (local selection; frame-level
    // policy checks belong to the upper layer).
    FrameMetadata other = neutral_frame();
    other.l2_blocks[0].target_max_pq = 2672;
    other.l2_blocks[0].trim_slope = 100;
    const TrimInputs to = select_trims(other);
    check(to.trim_slope == 2048 && to.trim_offset == 2048 && to.trim_power == 2048 &&
              to.trim_saturation_gain == 2048,
          "no 2081 block -> neutral trims");

    // Duplicate 2081 -> rejected.
    FrameMetadata dup = neutral_frame();
    dup.l2_blocks.push_back(dup.l2_blocks[0]);
    check_throws([&] { select_trims(dup); }, "duplicate 2081 rejected", "duplicate");

    // More than four L2 blocks are allowed (no fixed cap); 2081 selected.
    FrameMetadata many = neutral_frame();
    many.l2_blocks.clear();
    for (int i = 0; i < 5; ++i) {
        L2Block b;
        b.target_max_pq = (i == 4) ? 2081 : 2672;
        b.trim_slope = (i == 4) ? 3456 : 100;
        many.l2_blocks.push_back(b);
    }
    const TrimInputs tm = select_trims(many);
    check(tm.trim_slope == 3456, "selects 2081 among more than four blocks");
}


void test_no_l5_trim_offset_policy() {
    FrameMetadata base = neutral_frame();
    base.l2_blocks[0].trim_slope = 3000;
    base.l2_blocks[0].trim_offset = 2500;
    base.l2_blocks[0].trim_power = 2000;
    base.l2_blocks[0].trim_saturation_gain = 2500;

    // With an explicit L5 block (even all-zero geometry), raw 2500 is used.
    FrameMetadata with_l5 = base;
    with_l5.has_l5 = true;
    with_l5.l5 = L5ActiveArea{0, 0, 0, 0};
    const TrimInputs tw = select_trims(with_l5);
    check(tw.trim_offset == 2500, "L5 present keeps explicit positive offset");
    check(with_l5.l2_blocks[0].trim_offset == 2500, "L5 raw L2 unchanged");

    // Without an L5 block, positive offsets clamp to neutral 2048.
    FrameMetadata no_l5 = base;
    no_l5.has_l5 = false;
    const TrimInputs tn = select_trims(no_l5);
    check(tn.trim_offset == 2048, "no L5 clamps positive offset to 2048");
    check(no_l5.l2_blocks[0].trim_offset == 2500, "no-L5 raw L2 unchanged");
    check(tn.trim_slope == 3000 && tn.trim_power == 2000 && tn.trim_saturation_gain == 2500,
          "no L5 only clamps trim_offset");

    // Effective offset 2048 without L5 matches an explicit 2048 L5 frame.
    FrameMetadata l5_2048 = base;
    l5_2048.has_l5 = true;
    l5_2048.l2_blocks[0].trim_offset = 2048;
    const ToneTables t_with = build_tone_tables(with_l5);
    const ToneTables t_no = build_tone_tables(no_l5);
    const ToneTables t_2048 = build_tone_tables(l5_2048);
    check(!same_float_array(t_with.t1.data(), t_no.t1.data(), kToneTableSize),
          "no L5 changes positive-offset T1");
    check(same_float_array(t_no.t1.data(), t_2048.t1.data(), kToneTableSize),
          "no-L5 positive offset matches effective 2048");
    check(same_float_array(t_no.t2.data(), t_2048.t2.data(), kToneTableSize),
          "no-L5 positive offset T2 matches effective 2048");

    // Negative offsets (raw < 2048) are unchanged without L5.
    FrameMetadata neg = no_l5;
    neg.l2_blocks[0].trim_offset = 1500;
    const TrimInputs tneg = select_trims(neg);
    check(tneg.trim_offset == 1500, "no L5 keeps negative offset 1500");
    check(neg.l2_blocks[0].trim_offset == 1500, "no-L5 negative raw unchanged");
    FrameMetadata neg_l5 = neg;
    neg_l5.has_l5 = true;
    const ToneTables tneg_no = build_tone_tables(neg);
    const ToneTables tneg_l5 = build_tone_tables(neg_l5);
    check(same_float_array(tneg_no.t1.data(), tneg_l5.t1.data(), kToneTableSize),
          "negative offset same with/without L5");

    // Boundaries: 0 stays 0, 2048 neutral, 2049 clamps without L5, 4095
    // clamps without L5 (so it never reaches the degenerate curve path).
    for (auto [off, expected] : {std::pair{0, 0}, std::pair{2048, 2048},
                                 std::pair{2049, 2048}, std::pair{4095, 2048}}) {
        FrameMetadata f = base;
        f.has_l5 = false;
        f.l2_blocks[0].trim_offset = static_cast<std::uint16_t>(off);
        const TrimInputs t = select_trims(f);
        check(t.trim_offset == expected,
              "no-L5 boundary offset " + std::to_string(off) + " -> " +
                  std::to_string(expected));
        check(f.l2_blocks[0].trim_offset == static_cast<std::uint16_t>(off),
              "no-L5 boundary raw unchanged " + std::to_string(off));
    }
    {
        FrameMetadata deg = base;
        deg.has_l5 = false;
        deg.l2_blocks[0].trim_offset = 4095;
        const Cm29Params pd = compute_cm_params(deg);
        check(std::isfinite(pd.t1_coef[0]), "no-L5 4095 clamps to usable 2048");
    }

    // Direct compute_cm_params treats passed trims as already effective.
    TrimInputs direct;
    direct.trim_slope = 3000;
    direct.trim_offset = 2500;
    direct.trim_power = 2000;
    direct.trim_saturation_gain = 2500;
    const Cm29Params p_direct = compute_cm_params(l1_codes(base), 7.0, 3079.0, direct);
    const Cm29Params p_with = compute_cm_params(with_l5);
    const Cm29Params p_no = compute_cm_params(no_l5);
    check(std::memcmp(&p_direct, &p_with, sizeof p_direct) == 0,
          "direct compute_cm_params treats passed trim as effective");
    check(std::memcmp(&p_direct, &p_no, sizeof p_direct) != 0,
          "no-L5 frame effective params differ from direct 2500");

    // Has -> no-L5 -> has sequence: effective 2500 -> 2048 -> 2500, raw unchanged.
    FrameMetadata seq1 = base;
    seq1.has_l5 = true;
    FrameMetadata seq2 = base;
    seq2.has_l5 = false;
    FrameMetadata seq3 = base;
    seq3.has_l5 = true;
    check(select_trims(seq1).trim_offset == 2500 &&
              select_trims(seq2).trim_offset == 2048 &&
              select_trims(seq3).trim_offset == 2500,
          "has->no->has effective offsets");
    const ToneTables s1 = build_tone_tables(seq1);
    const ToneTables s2 = build_tone_tables(seq2);
    const ToneTables s3 = build_tone_tables(seq3);
    check(same_float_array(s1.t1.data(), s3.t1.data(), kToneTableSize),
          "has->no->has returns to L5 tables");
    check(!same_float_array(s1.t1.data(), s2.t1.data(), kToneTableSize),
          "has->no->has no-L5 middle differs");
    check(seq1.l2_blocks[0].trim_offset == 2500 && seq2.l2_blocks[0].trim_offset == 2500 &&
              seq3.l2_blocks[0].trim_offset == 2500,
          "has->no->has raw RPU unchanged");
}

void test_zero_offset_and_extremes() {
    // R03 offsets: 0, 1, 2047, 2048, 2049, 3061, 4066, 4067 are finite and
    // produce distinct tables; 4068..4095 follow the validated flat-top path.
    FrameMetadata base = neutral_frame();
    auto with_offset = [&](int off) {
        FrameMetadata f = base;
        f.l2_blocks[0].trim_offset = static_cast<std::uint16_t>(off);
        return f;
    };
    const ToneTables t2048 = build_tone_tables(with_offset(2048));
    for (int off : {0, 1, 27, 28, 29, 30, 1042, 2047, 2049, 3061, 4066, 4067}) {
        const FrameMetadata f = with_offset(off);
        const Cm29Params p = compute_cm_params(f);
        bool finite = true;
        for (float v : p.t1_coef) finite = finite && std::isfinite(v);
        for (float v : p.curve2) finite = finite && std::isfinite(v);
        check(finite, "offset " + std::to_string(off) + " finite coefficients");
        const ToneTables t = build_tone_tables(p);
        bool tab_finite = true;
        for (int i = 0; i < kToneTableSize; ++i) {
            tab_finite = tab_finite && std::isfinite(t.t1[static_cast<std::size_t>(i)]) &&
                         std::isfinite(t.t2[static_cast<std::size_t>(i)]) &&
                         std::isfinite(t.t3[static_cast<std::size_t>(i)]);
        }
        check(tab_finite, "offset " + std::to_string(off) + " finite tables");
        if (off != 2048) {
            check(!same_float_array(t.t1.data(), t2048.t1.data(), kToneTableSize),
                  "offset " + std::to_string(off) + " T1 differs from 2048");
        }
    }
    // Offset 0: top control point is trimmed(1.0), not trimmed(S[2]), so the
    // T1 spline spans a range (the old reference collapsed to a constant).
    const ToneTables t0 = build_tone_tables(with_offset(0));
    float mn = t0.t1[0], mx = t0.t1[0];
    for (float v : t0.t1) {
        if (v < mn) mn = v;
        if (v > mx) mx = v;
    }
    check(mx - mn > 0.01f, "offset 0 T1 spans a range");
    check(mx > 0.04f && mx < 0.06f, "offset 0 T1 top near trimmed(1.0)");

    // Flat-top degenerate high offsets (official zero-diff verification in
    // /tmp/dvt-flat-dFAmQ7/run_flat.py): all clamped control points coincide
    // at TPQ1 and unclamped trim(0) >= TPQ1.  T1 is identically raw trim(0)
    // (x2 = 0), so the constant changes with the raw offset; radial tone
    // constants stay finite; the non-degenerate control (4067) still spans.
    float prev_raw_t1 = 0.0f;
    bool have_prev = false;
    for (int off : {4068, 4069, 4094, 4095}) {
        const Cm29Params p = compute_cm_params(with_offset(off));
        check(p.t1_coef[2] == 0.0f, "offset " + std::to_string(off) + " flat-top x2 == 0");
        bool coef_finite = true;
        for (float v : p.t1_coef) coef_finite = coef_finite && std::isfinite(v);
        for (float v : p.curve2) coef_finite = coef_finite && std::isfinite(v);
        check(coef_finite, "offset " + std::to_string(off) + " flat-top finite coefficients");
        for (float v : {p.luma_min, p.luma_slope, p.chroma_min, p.chroma_slope}) {
            check(std::isfinite(v), "offset " + std::to_string(off) + " flat-top finite constants");
        }
        check(p.luma_min >= 0.0f && p.luma_min <= 1.0f &&
                  p.chroma_min >= 0.0f && p.chroma_min <= 1.0f &&
                  p.luma_slope <= 0.0f && p.chroma_slope <= 0.0f,
              "offset " + std::to_string(off) + " flat-top radial constants in range");
        const ToneTables t = build_tone_tables(p);
        bool constant = true;
        for (int i = 0; i < kToneTableSize; ++i) {
            if (fbits(t.t1[static_cast<std::size_t>(i)]) != fbits(t.t1[0])) constant = false;
            if (!std::isfinite(t.t1[static_cast<std::size_t>(i)]) ||
                !std::isfinite(t.t2[static_cast<std::size_t>(i)]))
                constant = false;
        }
        check(constant, "offset " + std::to_string(off) + " flat-top T1 constant and finite");
        check(t.t1[0] > p.t2_tmax,
              "offset " + std::to_string(off) + " flat-top T1 == raw trim(0) above TPQ1");
        check(t.t2[0] == 0.0f && t.t2[1023] == 1.0f,
              "offset " + std::to_string(off) + " flat-top T2 identity");
        if (have_prev) {
            check(t.t1[0] > prev_raw_t1,
                  "offset " + std::to_string(off) + " flat-top T1 increases with raw offset");
        }
        prev_raw_t1 = t.t1[0];
        have_prev = true;
        check(!same_float_array(t.t1.data(), t2048.t1.data(), kToneTableSize),
              "offset " + std::to_string(off) + " flat-top T1 differs from 2048");
    }
    // Non-degenerate control remains: 4067 produces a varying T1.
    {
        const Cm29Params p = compute_cm_params(with_offset(4067));
        const ToneTables t = build_tone_tables(p);
        float lo = t.t1[0], hi = t.t1[0];
        for (float v : t.t1) {
            if (v < lo) lo = v;
            if (v > hi) hi = v;
        }
        check(hi - lo > 0.0f, "offset 4067 non-degenerate T1 spans a range");
        check(t.t1[0] != prev_raw_t1, "offset 4067 non-degenerate T1 differs from flat-top");
    }
    // Other unsupported degeneracies are still rejected: all clamped control
    // points collapse at TPQ0 with unclamped trim(0) < TPQ1.
    {
        FrameMetadata low = base;
        low.l2_blocks[0].trim_slope = 0;
        low.l2_blocks[0].trim_offset = 0;
        low.l2_blocks[0].trim_power = 0;
        check_throws([&] { compute_cm_params(low); },
                     "TPQ0-collapsed degenerate rejected", "trim_offset");
    }
}

void test_source_pq_and_validation() {
    // Source PQ endpoints: 0 is valid, 4095 is valid, equal/reversed/out of
    // range rejected with context.
    FrameMetadata base = neutral_frame();
    {
        FrameMetadata z = base;
        z.source_min_pq = 0;
        const Cm29Params p = compute_cm_params(z);
        check(std::isfinite(p.t1_coef[0]) && std::isfinite(p.luma_slope), "source_min_pq=0 valid");
        const ToneTables t = build_tone_tables(p);
        check(std::isfinite(t.t1[0]) && std::isfinite(t.t2[0]), "source_min_pq=0 finite tables");
    }
    {
        FrameMetadata hi = base;
        hi.source_max_pq = 4095;
        const ToneTables t = build_tone_tables(hi);
        check(std::isfinite(t.t1[0]) && std::isfinite(t.t2[0]), "source_max_pq=4095 valid");
    }
    // R12 source black/peak combinations stay finite.
    for (int smin : {0, 7, 62}) {
        for (int smax : {2851, 3079, 3696, 4095}) {
            FrameMetadata f = base;
            f.source_min_pq = static_cast<std::uint16_t>(smin);
            f.source_max_pq = static_cast<std::uint16_t>(smax);
            const Cm29Params p = compute_cm_params(f);
            bool ok = true;
            for (float v : p.t1_coef) ok = ok && std::isfinite(v);
            check(ok, "R12 source PQ finite " + std::to_string(smin) + "/" + std::to_string(smax));
        }
    }
    // Invalid endpoints.
    for (auto [smin, smax] : {std::pair{7, 7}, std::pair{3079, 7}, std::pair{-1, 3079},
                              std::pair{7, 4096}}) {
        FrameMetadata f = base;
        f.source_min_pq = static_cast<std::uint16_t>(smin < 0 ? 0 : smin);
        f.source_max_pq = static_cast<std::uint16_t>(smax);
        if (smin < 0) {
            check_throws(
                [&] {
                    compute_cm_params(l1_codes(f), -1.0, 3079.0, select_trims(f));
                },
                "negative source_min_pq rejected", "source_min_pq");
        } else {
            check_throws([&] { compute_cm_params(f); }, "invalid source PQ rejected",
                         "source_min_pq");
        }
    }
    // Non-finite L1, degenerate target range.
    check_throws(
        [&] {
            compute_cm_params({0.0, std::numeric_limits<double>::quiet_NaN(), 3079.0}, 7.0, 3079.0,
                              TrimInputs{});
        },
        "NaN L1 rejected", "non-finite");
    check_throws(
        [&] { compute_cm_params({0.0, 1229.0, 3079.0}, 7.0, 3079.0, TrimInputs{}, 0.0, 100.0); },
        "tmin <= 0 rejected", "degenerate target");
    check_throws(
        [&] { compute_cm_params({0.0, 1229.0, 3079.0}, 7.0, 3079.0, TrimInputs{}, 100.0, 100.0); },
        "tmax <= tmin rejected", "degenerate target");
    // Non-finite source endpoint.
    check_throws(
        [&] {
            compute_cm_params({0.0, 1229.0, 3079.0}, std::numeric_limits<double>::infinity(), 3079.0,
                              TrimInputs{});
        },
        "inf source_min_pq rejected");

    // t2_eval rejects a non-zero b378c0 threshold (R10) instead of guessing.
    Cm29Params p = compute_cm_params(base);
    p.t2_s18 = 0.5f;
    check_throws([&] { t2_eval(0.5f, p); }, "t2_s18 non-zero rejected", "S+0x18");
}

void test_float32_overflow_and_param_injection() {
    // The full-domain lower knot exposes this collapsed range before the
    // former float32 coefficient overflow. Never return a corrupt table.
    TrimInputs tr;
    tr.trim_slope = 0;
    tr.trim_offset = 2048;
    tr.trim_power = 0;
    tr.trim_saturation_gain = 0;
    check_throws(
        [&] { compute_cm_params({1272.0, 1542.0, 2989.0}, 1957.0, 2520.0, tr); },
        "collapsed control points rejected", "degenerate");

    TrimInputs positive;
    positive.trim_offset = 2160;
    const auto lifted = compute_cm_params({12, 1200, 2500}, 7, 3079, positive);
    check(fbits(lifted.curve2[0]) == fbits(0.042413373f),
          "domain starts at zero even when L1 min is nonzero");
    check(fbits(lifted.t1_coef[3]) == fbits(0.06569663f),
          "first spline ordinate uses full-domain range");

    FrameMetadata base = neutral_frame();
    const Cm29Params p = compute_cm_params(base);

    {
        auto bad = p;
        bad.t1_coef[5] = bad.t1_coef[8] = std::numeric_limits<float>::max();
        check_throws([&] { build_t1(bad); }, "finite coefficients overflow in T1",
                     "non-finite table entry");
    }
    // Injected non-finite parameters must be rejected by the builders and
    // t2_eval (no silent NaN/inf propagation).
    {
        Cm29Params bad = p;
        bad.t1_coef[3] = std::numeric_limits<float>::quiet_NaN();
        check_throws([&] { build_t1(bad); }, "build_t1 rejects NaN t1_coef", "non-finite");
        check_throws([&] { build_tone_tables(bad); }, "build_tone_tables rejects NaN t1_coef",
                     "non-finite");
    }
    {
        Cm29Params bad = p;
        bad.t2_sub = std::numeric_limits<float>::infinity();
        check_throws([&] { t2_eval(0.5f, bad); }, "t2_eval rejects inf t2_sub", "non-finite");
        check_throws([&] { build_t2(bad); }, "build_t2 rejects inf t2_sub", "non-finite");
        check_throws([&] { build_tone_tables(bad); }, "build_tone_tables rejects inf t2_sub",
                     "non-finite");
    }
    {
        Cm29Params bad = p;
        bad.curve2[4] = std::numeric_limits<float>::quiet_NaN();
        check_throws([&] { t2_eval(0.5f, bad); }, "t2_eval rejects NaN curve2", "non-finite");
        check_throws([&] { build_t2(bad); }, "build_t2 rejects NaN curve2", "non-finite");
    }
    {
        Cm29Params bad = p;
        bad.t2_tmin = bad.t2_tmax;
        check_throws([&] { t2_eval(0.5f, bad); }, "t2_eval rejects tmin == tmax", "illegal T2 range");
        check_throws([&] { build_t2(bad); }, "build_t2 rejects tmin == tmax", "illegal T2 range");
    }
    {
        Cm29Params bad = p;
        std::swap(bad.t2_tmin, bad.t2_tmax);
        check_throws([&] { t2_eval(0.5f, bad); }, "t2_eval rejects tmin > tmax", "illegal T2 range");
        check_throws([&] { build_t2(bad); }, "build_t2 rejects tmin > tmax", "illegal T2 range");
    }
    {
        Cm29Params bad = p;
        bad.t2_tmax = std::numeric_limits<float>::quiet_NaN();
        check_throws([&] { t2_eval(0.5f, bad); }, "t2_eval rejects NaN t2_tmax", "non-finite");
        check_throws([&] { build_t2(bad); }, "build_t2 rejects NaN t2_tmax", "non-finite");
    }
    check_throws([&] { t2_eval(std::numeric_limits<float>::quiet_NaN(), p); },
                 "t2_eval rejects NaN input", "non-finite");
}

void test_curve_and_t2_helpers() {
    // curve_a_eval clamps x to [0, 1.5] and is continuous at x1.
    CurveCoefficients coef{};
    // Identity-ish cubic: x0=0, x1=0.5, x2=1, c0=0, c1=0.5, c2=1,
    // lin1=lin2=lin3=1, quad/cubic=0.
    coef = {0.0f, 0.5f, 1.0f, 0.0f, 0.5f, 1.0f, 1.0f, 1.0f, 1.0f, 0.0f, 0.0f, 0.0f, 0.0f};
    check(curve_a_eval(-1.0f, coef) == 0.0f, "curve_a clamps below 0");
    check(curve_a_eval(0.25f, coef) == 0.25f, "curve_a linear below x1");
    check(curve_a_eval(0.75f, coef) == 0.75f, "curve_a linear between x1 and x2");
    check(curve_a_eval(1.25f, coef) == 1.25f, "curve_a linear above x2");
    check(curve_a_eval(2.0f, coef) == 1.5f, "curve_a clamps above 1.5");
    // Clamping uses _vmax/_vmin with NaN propagation from the first operand.
    check(std::isnan(curve_a_eval(std::numeric_limits<float>::quiet_NaN(), coef)), "curve_a NaN");

    // PQ OETF/EOTF round trip in float32.
    const float nits = 50.0f;
    const float code = pq_oetf_f32(nits);
    const float back = pq_eotf_f32(code);
    check(std::fabs(back - nits) < 0.01f, "pq oetf/eotf round trip");
    // PQ OETF of 0 is the black code powf(c1, m2), not 0.
    check(std::fabs(pq_oetf_f32(0.0f) - 7.309559e-07f) < 1e-12f, "pq oetf 0 == black code");
    check(pq_oetf_f32(-nits) == -code, "pq oetf odd extension");
    check(pq_eotf_f32(pq_oetf_f32(-nits)) < 0.0f, "pq eotf negative branch");
    // Deep sub-black reflects through the -core(d) branch: PQ EOTF is odd
    // outside the valid code range, so -1 maps to -10000 nits.
    check(pq_eotf_f32(-1.0f) == -10000.0f, "pq eotf deep sub-black reflection");
    check(pq_oetf_f32(10000.0f) == 1.0f, "pq oetf 10000 nits == 1");
}

void test_determinism_and_aliasing() {
    // Repeated calls produce bit-identical results; build functions do not
    // mutate their inputs.
    const FrameMetadata f = neutral_frame();
    const Cm29Params p1 = compute_cm_params(f);
    const Cm29Params p2 = compute_cm_params(f);
    check(std::memcmp(&p1, &p2, sizeof p1) == 0, "compute_cm_params deterministic");
    const ToneTables a = build_tone_tables(p1);
    const ToneTables b = build_tone_tables(p2);
    check(std::memcmp(a.t1.data(), b.t1.data(), sizeof a.t1) == 0, "T1 deterministic");
    check(std::memcmp(a.t2.data(), b.t2.data(), sizeof a.t2) == 0, "T2 deterministic");
    check(std::memcmp(a.t3.data(), b.t3.data(), sizeof a.t3) == 0, "T3 deterministic");
    check(std::memcmp(&a.constants, &b.constants, sizeof a.constants) == 0, "constants deterministic");
}

void test_b37_smoothstep_continuity() {
    // Regression: the old s1/s2 used (1-t)*t for t<=1 and 1 above it, which
    // jumped when u crossed 1 (trim_offset 2931 -> 2932 made chroma_min jump
    // from ~0.756 to 1.0).  The smoothstep t=min(1,v or u), t*(2-t) keeps
    // chroma_min continuous across that boundary.
    FrameMetadata base = neutral_frame();
    auto chroma_at = [&](int off) {
        FrameMetadata f = base;
        f.l2_blocks[0].trim_offset = static_cast<std::uint16_t>(off);
        return compute_cm_params(f).chroma_min;
    };
    const float c2931 = chroma_at(2931);
    const float c2932 = chroma_at(2932);
    check(std::fabs(c2932 - c2931) < 0.01f,
          "b37 chroma_min continuous across trim_offset 2931 -> 2932");
    check(c2932 < 0.99f, "b37 chroma_min at 2932 is not the old 1.0 jump");
    check(std::fabs(c2931 - 0.7561187f) < 1e-5f, "b37 chroma_min at 2931");
    check(std::fabs(c2932 - 0.7559950f) < 1e-5f, "b37 chroma_min at 2932");
    float prev = chroma_at(2925);
    for (int off = 2926; off <= 2940; ++off) {
        const float cur = chroma_at(off);
        check(std::isfinite(cur) && std::fabs(cur - prev) < 0.01f,
              "b37 chroma_min continuous near 2931 (offset " + std::to_string(off) + ")");
        prev = cur;
    }
}

}  // namespace

int main() {
    test_fma32();
    test_t3_definition();
    test_neutral_and_frames();
    test_non_neutral_and_p3();
    test_l2_selection();
    test_no_l5_trim_offset_policy();
    test_zero_offset_and_extremes();
    test_b37_smoothstep_continuity();
    test_source_pq_and_validation();
    test_float32_overflow_and_param_injection();
    test_curve_and_t2_helpers();
    test_determinism_and_aliasing();
    std::printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures == 0 ? 0 : 1;
}
