// DVTrim 1.2.0 offline tests: bridge v2 reader + timeline against the P1-B2b
// corpus golden (small RPU files in tests/native/data/rpu/), plus long-RPU
// tail handling and the Annex B splitter.

#include "offline_rpu_golden.h"

#include "cm_offline_meta.hpp"
#include "cm_offline_rpu.hpp"

#include <cstdint>
#include <stdexcept>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

#ifndef DVTRIM_TEST_DATA_DIR
#error "DVTRIM_TEST_DATA_DIR must be defined"
#endif

namespace {

int g_failures = 0;

void expect(bool ok, const std::string &what) {
    if (!ok) {
        ++g_failures;
        std::cout << "FAIL: " << what << "\n";
    }
}

std::vector<std::uint8_t> read_file(const std::string &path) {
    std::ifstream in(path, std::ios::binary);
    if (!in) throw std::runtime_error("cannot open " + path);
    in.seekg(0, std::ios::end);
    const std::streamoff n = in.tellg();
    in.seekg(0, std::ios::beg);
    std::vector<std::uint8_t> data(static_cast<std::size_t>(n));
    if (n > 0 && !in.read(reinterpret_cast<char *>(data.data()), n)) {
        throw std::runtime_error("cannot read " + path);
    }
    return data;
}

}  // namespace

int main() {
    using namespace dvtrim::offline;
    const std::string dir = DVTRIM_TEST_DATA_DIR;
    int cases_checked = 0;

    // ---- corpus golden ----------------------------------------------------
    for (int c = 0; c < testdata::kRpuGoldenCount; ++c) {
        const auto &g = testdata::kRpuGolden[c];
        ParsedRpu parsed;
        try {
            parsed = parse_rpu_file_v2(dir + "/" + g.file, g.video_frames);
        } catch (const std::exception &e) {
            expect(false, std::string(g.name) + ": parse threw: " + e.what());
            continue;
        }
        expect(parsed.total_nals == g.rpu_nals,
               std::string(g.name) + ": total_nals");
        expect(parsed.active.size() == g.rpu_frames,
               std::string(g.name) + ": active frames");

        OfflineTimeline tl;
        try {
            tl = build_offline_timeline(parsed.active, g.video_frames);
        } catch (const std::exception &e) {
            expect(false, std::string(g.name) + ": timeline threw: " + e.what());
            continue;
        }
        tl.rpu_nals = parsed.total_nals;
        expect(tl.rpu_frames == g.rpu_frames, std::string(g.name) + ": rpu_frames");
        expect(tl.rpu_nals == g.rpu_nals, std::string(g.name) + ": rpu_nals");
        expect(tl.frames.size() == g.video_frames, std::string(g.name) + ": video frames");
        expect(tl.warnings.size() == g.warning_count,
               std::string(g.name) + ": warning count " +
                   std::to_string(tl.warnings.size()) + " != " +
                   std::to_string(g.warning_count));
        for (std::uint32_t i = 0; i < g.warning_count && i < tl.warnings.size(); ++i) {
            expect(tl.warnings[i].code == g.warning_codes[i],
                   std::string(g.name) + ": warning code " + std::to_string(i));
        }
        for (std::uint32_t i = 0; i < g.frame_count && i < tl.frames.size(); ++i) {
            const OfflineFrameMeta &f = tl.frames[i];
            const auto &e = g.frames[i];
            const std::string p = std::string(g.name) + ": frame " + std::to_string(i) + " ";
            expect(f.l1_min_pq == e.l1_min_pq && f.l1_avg_pq == e.l1_avg_pq &&
                       f.l1_max_pq == e.l1_max_pq,
                   p + "L1");
            expect(f.source_min_pq == e.source_min_pq && f.source_max_pq == e.source_max_pq,
                   p + "source");
            expect(static_cast<std::uint8_t>(f.trim_source) == e.trim_source, p + "trim_source");
            expect(f.selected_tid == e.selected_tid, p + "selected_tid");
            expect(f.trim.slope == e.trim_slope && f.trim.offset == e.trim_offset &&
                       f.trim.power == e.trim_power &&
                       f.trim.chroma_weight == e.trim_chroma_weight &&
                       f.trim.saturation_gain == e.trim_saturation_gain &&
                       f.trim.ms_weight == e.ms_weight,
                   p + "trim");
            expect(f.warning_mask == e.warning_mask,
                   p + "warning_mask " + std::to_string(f.warning_mask) + " != " +
                       std::to_string(e.warning_mask));
        }
        ++cases_checked;
    }
    std::cout << "rpu golden: " << cases_checked << " cases\n";

    // ---- Annex B splitter --------------------------------------------------
    {
        const std::uint8_t data[] = {0x00, 0x00, 0x01, 0xAA, 0x00, 0x00, 0x00, 0x01,
                                     0xBB, 0xCC, 0x00, 0x00, 0x01};
        auto nals = split_annexb_nals_v2(data, sizeof data);
        expect(nals.size() == 3, "split: 3 NALs");
        if (nals.size() == 3) {
            expect(nals[0].size() == 1 && nals[0][0] == 0xAA, "split: NAL 0");
            expect(nals[1].size() == 2 && nals[1][0] == 0xBB && nals[1][1] == 0xCC,
                   "split: NAL 1 (4-byte start code)");
            expect(nals[2].empty(), "split: empty trailing NAL preserved");
        }
        expect(split_annexb_nals_v2(nullptr, 0).empty(), "split: null/zero");
    }

    // ---- long RPU tail: count but do not parse -----------------------------
    {
        std::vector<std::uint8_t> base = read_file(dir + "/rpu/rv_l2_allfields.rpu");
        std::vector<std::uint8_t> with_tail = base;
        // Append a start code followed by garbage that the bridge would reject.
        with_tail.insert(with_tail.end(), {0x00, 0x00, 0x00, 0x01, 0xDE, 0xAD, 0xBE, 0xEF});
        const std::string tmp = "dvt_offline_tail_test.rpu";
        {
            std::ofstream out(tmp, std::ios::binary);
            out.write(reinterpret_cast<const char *>(with_tail.data()),
                      static_cast<std::streamsize>(with_tail.size()));
        }
        ParsedRpu p1 = parse_rpu_file_v2(tmp, 1);
        expect(p1.total_nals == 2, "tail: total_nals counts the tail");
        expect(p1.active.size() == 1, "tail: only the active prefix is parsed");
        expect(p1.active[0].parse_error.empty(), "tail: active frame parses cleanly");
        OfflineTimeline tl = build_offline_timeline(p1.active, 1);
        expect(tl.warnings.empty(), "tail: no warnings for the ignored tail");

        // With video_frames = 2 the tail is active and must be reported.
        ParsedRpu p2 = parse_rpu_file_v2(tmp, 2);
        expect(p2.active.size() == 2, "tail: second NAL becomes active");
        bool threw = false;
        try {
            (void)build_offline_timeline(p2.active, 2);
        } catch (const std::runtime_error &e) {
            threw = true;
            expect(std::string(e.what()).rfind("RPU frame 1: ", 0) == 0,
                   std::string("tail: error names frame 1: ") + e.what());
        }
        expect(threw, "tail: corrupt active tail frame is an error");
        std::remove(tmp.c_str());
    }

    // ---- missing file text -------------------------------------------------
    {
        bool threw = false;
        try {
            (void)parse_rpu_file_v2("/nonexistent/dvtrim_offline_missing.rpu", 1);
        } catch (const std::runtime_error &e) {
            threw = true;
            expect(std::string(e.what()).rfind("cannot open RPU file: ", 0) == 0,
                   std::string("missing file text: ") + e.what());
        }
        expect(threw, "missing file throws");
    }

    if (g_failures == 0) {
        std::cout << "test_offline_rpu: PASS\n";
        return 0;
    }
    std::cout << "test_offline_rpu: " << g_failures << " failure(s)\n";
    return 1;
}
