// DVTrim 1.2.0 offline tests: kernel A/B + 65^3 LUT end-to-end RGB16 -> RGB16
// against Python-reference golden data (code-derived CM29Params).
//
// Golden files live in tests/native/data/ (see offline_core_cases.h and
// work/v1_2/p1_b3a/scripts/gen_offline_golden.py).  The expected output is
// computed by the validated Python reference; this test checks 0 LSB on every
// sample.

#include "offline_core_cases.h"

#include "cm_offline_data.hpp"
#include "cm_offline_frame.hpp"
#include "cm_offline_lut.hpp"
#include "cm_offline_params.hpp"

#include <cstdint>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

#ifndef DVTRIM_TEST_DATA_DIR
#error "DVTRIM_TEST_DATA_DIR must be defined"
#endif

namespace {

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

}  // namespace

int main() {
    using namespace dvtrim::offline;
    int failures = 0;
    const std::string dir = DVTRIM_TEST_DATA_DIR;
    const OfflineLut &lut = OfflineLut::instance();
    // Basic domain checks (65^3 header values).
    if (lut.data().size() != data::kLut4Count) {
        std::cout << "FAIL: LUT size\n";
        ++failures;
    }

    for (int c = 0; c < testdata::kCoreGoldenCount; ++c) {
        const auto &g = testdata::kCoreGolden[c];
        const std::size_t pixels =
            static_cast<std::size_t>(g.width) * static_cast<std::size_t>(g.height);
        const std::size_t samples = pixels * 3;
        std::vector<std::uint16_t> in = read_u16(dir + "/" + g.in_file, samples);
        std::vector<std::uint16_t> expected = read_u16(dir + "/" + g.out_file, samples);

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

        std::vector<std::uint16_t> out(samples);
        for (std::uint32_t r = 0; r < g.height; ++r) {
            rgb16_core_row(params, lut, in.data() + static_cast<std::size_t>(r) * g.width * 3,
                           out.data() + static_cast<std::size_t>(r) * g.width * 3, g.width);
        }
        std::size_t bad = 0;
        int maxdiff = 0;
        for (std::size_t i = 0; i < samples; ++i) {
            const int d = static_cast<int>(out[i]) - static_cast<int>(expected[i]);
            if (d != 0) {
                ++bad;
                const int ad = d < 0 ? -d : d;
                if (ad > maxdiff) maxdiff = ad;
            }
        }
        if (bad != 0) {
            std::cout << "FAIL: " << g.name << " bad=" << bad << " maxdiff=" << maxdiff
                      << " samples=" << samples << "\n";
            ++failures;
        } else {
            std::cout << "ok: " << g.name << " pixels=" << pixels << " bad=0 maxdiff=0\n";
        }
    }

    if (failures == 0) {
        std::cout << "test_offline_core: PASS\n";
        return 0;
    }
    std::cout << "test_offline_core: " << failures << " failure(s)\n";
    return 1;
}
