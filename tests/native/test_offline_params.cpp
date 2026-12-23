// DVTrim 1.2.0 offline tests: CM29Params builder golden and validation.
//
// 17 P1-B1 XML metadata sets encoded as 12-bit RPU codes (L1, source PQ, trim)
// with expected 26-field float32 bit patterns from the validated Python
// reference (see tests/native/data/offline_params_golden.h and
// work/v1_2/p1_b3a/scripts/gen_offline_golden.py).  Also checks the input
// validation errors (std::invalid_argument).

#include "offline_params_golden.h"

#include "cm_offline_params.hpp"

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {

int g_failures = 0;

std::uint32_t bits_of(float x) {
    std::uint32_t u;
    std::memcpy(&u, &x, 4);
    return u;
}

const char *const kFields[26] = {
    "target_min", "target_mid", "target_max", "target_min_pq", "target_max_pq",
    "source_min", "source_mid", "source_max", "source_min2", "source_mid2",
    "source_max2", "slope_min", "slope_mid", "slope_max", "sor", "c1", "c2", "c3",
    "slope", "offset", "power", "chroma_weight", "edge_weight", "field_5c",
    "ms_weight", "field_64"};

void expect(bool ok, const std::string &what) {
    if (!ok) {
        ++g_failures;
        std::cout << "FAIL: " << what << "\n";
    }
}

std::uint32_t field_bits(const dvtrim::offline::Cm29Params &p, int i) {
    const float *base = &p.target_min;
    return bits_of(base[i]);
}

void expect_throws(const std::string &what, const dvtrim::offline::ParamsInput &in) {
    bool threw = false;
    try {
        (void)dvtrim::offline::build_cm29_params(in);
    } catch (const std::invalid_argument &) {
        threw = true;
    } catch (...) {
    }
    expect(threw, what);
}

}  // namespace

int main() {
    using namespace dvtrim::offline;
    static_assert(sizeof(Cm29Params) == 128, "Cm29Params must be 128 bytes");
    static_assert(sizeof(dvtrim::offline::testdata::ParamsGoldenCase) > 0, "golden present");

    // ---- 17 XML golden cases ---------------------------------------------
    const auto &cases = dvtrim::offline::testdata::kParamsGolden;
    for (int c = 0; c < dvtrim::offline::testdata::kParamsGoldenCount; ++c) {
        const auto &g = cases[c];
        ParamsInput in;
        in.l1_min_pq = g.l1_min_pq;
        in.l1_avg_pq = g.l1_avg_pq;
        in.l1_max_pq = g.l1_max_pq;
        in.source_min_pq = g.source_min_pq;
        in.source_max_pq = g.source_max_pq;
        in.trim_slope = g.trim_slope;
        in.trim_offset = g.trim_offset;
        in.trim_power = g.trim_power;
        in.trim_chroma_weight = g.trim_chroma_weight;
        in.trim_saturation_gain = g.trim_saturation_gain;
        in.ms_weight = g.ms_weight;
        const Cm29Params p = build_cm29_params(in);
        for (int f = 0; f < 26; ++f) {
            if (field_bits(p, f) != g.expected[f]) {
                char buf[256];
                std::snprintf(buf, sizeof buf, "%s: %s bits 0x%08x != 0x%08x", g.name,
                              kFields[f], field_bits(p, f), g.expected[f]);
                expect(false, buf);
            }
        }
    }
    std::cout << "params golden: " << dvtrim::offline::testdata::kParamsGoldenCount
              << " cases\n";

    // ---- validation -------------------------------------------------------
    {
        ParamsInput in;
        in.l1_min_pq = 100;
        in.l1_avg_pq = 50;
        in.l1_max_pq = 200;
        expect_throws("decreasing L1 rejected", in);
    }
    {
        ParamsInput in;
        in.l1_min_pq = 0;
        in.l1_avg_pq = 100;
        in.l1_max_pq = 4096;
        expect_throws("L1 code > 4095 rejected", in);
    }
    {
        ParamsInput in;
        in.source_min_pq = 3079;
        in.source_max_pq = 3079;
        expect_throws("source min == max rejected", in);
    }
    {
        ParamsInput in;
        in.source_min_pq = 3079;
        in.source_max_pq = 7;
        expect_throws("source min > max rejected", in);
    }
    {
        ParamsInput in;
        in.source_max_pq = 4096;
        expect_throws("source code > 4095 rejected", in);
    }
    {
        ParamsInput in;
        in.trim_slope = 4096;
        expect_throws("trim code > 4095 rejected", in);
    }
    {
        ParamsInput in;
        in.ms_weight = 4096;
        expect_throws("ms_weight > 4095 rejected", in);
    }
    {
        ParamsInput in;
        in.ms_weight = -4097;
        expect_throws("ms_weight < -4096 rejected", in);
    }

    // ---- neutral trim yields slope=1, offset=0, power=1, chroma=0, edge=1 -
    {
        ParamsInput in;
        in.l1_min_pq = 0;
        in.l1_avg_pq = 1229;
        in.l1_max_pq = 3079;
        const Cm29Params p = build_cm29_params(in);
        expect(bits_of(p.slope) == 0x3f800000u, "neutral slope is 1.0f");
        expect(bits_of(p.offset) == 0x00000000u, "neutral offset is 0.0f");
        expect(bits_of(p.power) == 0x3f800000u, "neutral power is 1.0f");
        expect(bits_of(p.chroma_weight) == 0x00000000u, "neutral chroma_weight is 0");
        expect(bits_of(p.edge_weight) == 0x3f800000u, "neutral edge_weight is 1.0f");
        expect(bits_of(p.field_5c) == 0x40800000u, "field_5c is 4.0f");
        expect(bits_of(p.field_64) == 0x3f000000u, "field_64 is 0.5f");
        expect(bits_of(p.target_min_pq) == 0x3c770300u, "target_min_pq bits");
        expect(bits_of(p.target_max_pq) == 0x3f02116du, "target_max_pq bits");
    }

    if (g_failures == 0) {
        std::cout << "test_offline_params: PASS\n";
        return 0;
    }
    std::cout << "test_offline_params: " << g_failures << " failure(s)\n";
    return 1;
}
