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

void write_file(const std::string &path, const std::vector<std::uint8_t> &data) {
    std::ofstream out(path, std::ios::binary);
    if (!out) throw std::runtime_error("cannot write " + path);
    if (!data.empty()) {
        out.write(reinterpret_cast<const char *>(data.data()),
                  static_cast<std::streamsize>(data.size()));
    }
    if (!out) throw std::runtime_error("cannot write " + path);
}

// Change the first Annex B start code's 0x01 byte to 0x02.  The following
// records then become the first start code seen by the splitter.
void corrupt_first_start_code(std::vector<std::uint8_t> &bytes) {
    for (std::size_t i = 0; i + 2 < bytes.size(); ++i) {
        if (bytes[i] == 0 && bytes[i + 1] == 0 && bytes[i + 2] == 1) {
            bytes[i + 2] = 2;
            return;
        }
    }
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

    // ---- leading data, start-code forms, bare NAL and short RPU ------------
    {
        const std::vector<std::uint8_t> a = read_file(dir + "/rpu/rv_l2_allfields.rpu");
        const std::vector<std::uint8_t> b = read_file(dir + "/rpu/rv_l8_order_t49_t28_t1.rpu");
        const auto &ga = testdata::kRpuGolden[0].frames[0];
        auto expect_a = [&](const std::vector<OfflineRawFrame> &active, const std::string &what) {
            expect(active.size() == 1, what + ": active frames");
            if (active.empty()) return;
            OfflineTimeline tl = build_offline_timeline(active, 1);
            expect(tl.frames.size() == 1, what + ": timeline frames");
            if (tl.frames.empty()) return;
            const OfflineFrameMeta &f = tl.frames[0];
            expect(f.l1_max_pq == ga.l1_max_pq && f.l1_avg_pq == ga.l1_avg_pq &&
                       f.selected_tid == ga.selected_tid && f.trim.slope == ga.trim_slope &&
                       f.trim.offset == ga.trim_offset && f.trim.power == ga.trim_power,
                   what + ": metadata matches the A golden");
        };

        const std::string tmp = "dvt_offline_leading_test.rpu";
        write_file(tmp, a);
        expect_a(parse_rpu_file_v2(tmp, 1).active, "4-byte start code");

        // 3-byte start code: replace the 4-byte prefix with 00 00 01.
        std::vector<std::uint8_t> a3;
        if (a.size() >= 4 && a[0] == 0 && a[1] == 0 && a[2] == 0 && a[3] == 1) {
            a3 = {0, 0, 1};
            a3.insert(a3.end(), a.begin() + 4, a.end());
        }
        write_file(tmp, a3);
        expect_a(parse_rpu_file_v2(tmp, 1).active, "3-byte start code");

        // Legal zero padding before the first start code.
        std::vector<std::uint8_t> az(3, 0);
        az.insert(az.end(), a.begin(), a.end());
        write_file(tmp, az);
        expect_a(parse_rpu_file_v2(tmp, 1).active, "leading zeros");

        // A single bare NAL (no start code at all) keeps the legacy path.
        std::vector<std::uint8_t> bare(a.begin() + 4, a.end());
        expect_a(parse_rpu_bytes_v2(bare, 1), "single bare NAL");

        // Corrupt only the first start code of A+B.  The old reader promoted B
        // to frame 0 and then padded it as a short RPU; both are wrong.
        std::vector<std::uint8_t> bad = a;
        bad.insert(bad.end(), b.begin(), b.end());
        corrupt_first_start_code(bad);
        write_file(tmp, bad);
        ParsedRpu pb = parse_rpu_file_v2(tmp, 3);
        expect(pb.total_nals == 1, "damaged first start code: only B is counted");
        expect(pb.active.size() == 1, "damaged first start code: one active record");
        bool threw = false;
        try {
            (void)build_offline_timeline(pb.active, 3);
        } catch (const std::runtime_error &e) {
            threw = true;
            expect(std::string(e.what()).rfind(
                       "RPU frame 0: non-zero data before the first Annex B start code", 0) == 0,
                   std::string("damaged first start code: ") + e.what());
        }
        expect(threw, "damaged first start code is a frame-0 error, not a short-RPU pad");

        // Empty NAL in the active prefix still reports its frame index.
        const std::vector<std::uint8_t> only_start = {0, 0, 0, 1};
        const std::vector<OfflineRawFrame> pe = parse_rpu_bytes_v2(only_start, 1);
        bool empty_threw = false;
        try {
            (void)build_offline_timeline(pe, 1);
        } catch (const std::runtime_error &e) {
            empty_threw = true;
            expect(std::string(e.what()).rfind("RPU frame 0: empty NAL", 0) == 0,
                   std::string("empty NAL: ") + e.what());
        }
        expect(empty_threw, "empty NAL is still a frame-0 error");

        // A genuine short RPU still pads and warns.
        const std::vector<OfflineRawFrame> short_frames = parse_rpu_bytes_v2(a, 3);
        const OfflineTimeline short_tl = build_offline_timeline(short_frames, 3);
        expect(short_tl.frames.size() == 3 && short_tl.has_short_rpu,
               "genuine short RPU pads to the video length");
        bool short_warn = false;
        for (const OfflineWarningEvent &w : short_tl.warnings) {
            if (w.code == DVT_WARN_SHORT_RPU) short_warn = true;
        }
        expect(short_warn, "genuine short RPU emits the short-RPU warning");
        std::remove(tmp.c_str());
    }

    // ---- long RPU with a short video vs full parse -------------------------
    {
        const std::vector<std::uint8_t> a = read_file(dir + "/rpu/rv_l2_allfields.rpu");
        const std::size_t count = 500;
        std::vector<std::uint8_t> many;
        many.reserve(a.size() * count);
        for (std::size_t i = 0; i < count; ++i) many.insert(many.end(), a.begin(), a.end());

        const std::string tmp = "dvt_offline_long_test.rpu";
        write_file(tmp, many);

        // A short video parses only the active prefix but still counts every
        // NAL in the file.
        ParsedRpu short_p = parse_rpu_file_v2(tmp, 1);
        expect(short_p.total_nals == count, "long RPU: short-video total_nals");
        expect(short_p.active.size() == 1, "long RPU: short-video active prefix");
        OfflineTimeline short_tl = build_offline_timeline(short_p.active, 1);
        expect(short_tl.frames.size() == 1 && short_tl.rpu_frames == 1,
               "long RPU: short-video timeline");

        // A long video parses the whole prefix; frame 0 metadata is unchanged.
        ParsedRpu full_p = parse_rpu_file_v2(tmp, count);
        expect(full_p.total_nals == count, "long RPU: full-parse total_nals");
        expect(full_p.active.size() == count, "long RPU: full-parse active prefix");
        OfflineTimeline full_tl = build_offline_timeline(full_p.active, count);
        expect(full_tl.frames.size() == count && full_tl.rpu_frames == count,
               "long RPU: full-parse timeline");
        const auto &ga = testdata::kRpuGolden[0].frames[0];
        expect(full_tl.frames[0].l1_max_pq == ga.l1_max_pq &&
                   full_tl.frames[0].selected_tid == ga.selected_tid &&
                   full_tl.frames[0].trim.slope == ga.trim_slope,
               "long RPU: frame 0 metadata unchanged");

        // A damaged tail beyond the active prefix is ignored; when it becomes
        // active it reports its own zero-based frame index.
        many.insert(many.end(), {0x00, 0x00, 0x00, 0x01, 0xDE, 0xAD, 0xBE, 0xEF});
        write_file(tmp, many);
        ParsedRpu tail_short = parse_rpu_file_v2(tmp, count);
        expect(tail_short.total_nals == count + 1, "long RPU: damaged tail counted");
        expect(tail_short.active.size() == count, "long RPU: damaged tail not active");
        OfflineTimeline tail_tl = build_offline_timeline(tail_short.active, count);
        expect(tail_tl.frames.size() == count, "long RPU: damaged tail does not affect frames");
        ParsedRpu tail_full = parse_rpu_file_v2(tmp, count + 1);
        expect(tail_full.active.size() == count + 1, "long RPU: tail becomes active");
        bool tail_threw = false;
        try {
            (void)build_offline_timeline(tail_full.active, count + 1);
        } catch (const std::runtime_error &e) {
            tail_threw = true;
            const std::string prefix = "RPU frame " + std::to_string(count) + ": ";
            expect(std::string(e.what()).rfind(prefix, 0) == 0,
                   std::string("long RPU: damaged tail frame index: ") + e.what());
        }
        expect(tail_threw, "long RPU: damaged active tail is an error");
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
