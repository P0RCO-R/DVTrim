// P1-B2b unit tests: M1-M24 (P1_design.md §5.1, adjusted for the final
// decision), warning modes/aggregation, timeline semantics and ABI layout.
// Pure logic: synthetic OfflineRawFrame; no bridge, no files.
//
// Output: one JSON object on stdout; exit code 0 when every case passes.

#include "json_helpers.hpp"
#include "offline_meta.hpp"
#include "offline_rpu.hpp"
#include "warning_collector.hpp"

#include <cstddef>
#include <cstdint>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

using namespace dvtrim::offline;
using namespace dvtjson;

// ---------------------------------------------------------------------------
// ABI layout assertions (warning_abi.h must match interface_draft.hpp)
// ---------------------------------------------------------------------------
static_assert(sizeof(dvt_warning_event) == 72, "dvt_warning_event size");
static_assert(offsetof(dvt_warning_event, code) == 0, "code offset");
static_assert(offsetof(dvt_warning_event, flags) == 4, "flags offset");
static_assert(offsetof(dvt_warning_event, frame_index) == 8, "frame_index offset");
static_assert(offsetof(dvt_warning_event, frame_end) == 16, "frame_end offset");
static_assert(offsetof(dvt_warning_event, tid) == 24, "tid offset");
static_assert(offsetof(dvt_warning_event, block_count) == 28, "block_count offset");
static_assert(offsetof(dvt_warning_event, count) == 32, "count offset");
static_assert(offsetof(dvt_warning_event, value0) == 40, "value0 offset");
static_assert(offsetof(dvt_warning_event, value1) == 48, "value1 offset");
static_assert(offsetof(dvt_warning_event, value2) == 56, "value2 offset");
static_assert(offsetof(dvt_warning_event, message) == 64, "message offset");
static_assert(sizeof(dvt_create_opts) == 32, "dvt_create_opts size");
static_assert(offsetof(dvt_create_opts, struct_size) == 0, "struct_size offset");
static_assert(offsetof(dvt_create_opts, engine) == 4, "engine offset");
static_assert(offsetof(dvt_create_opts, warning_mode) == 8, "warning_mode offset");
static_assert(offsetof(dvt_create_opts, reserved) == 12, "reserved offset");
static_assert(DVT_WARN_SHORT_RPU == 1 && DVT_WARN_TRUNCATED == 16, "warning code values");

// ---------------------------------------------------------------------------
// Test harness
// ---------------------------------------------------------------------------
namespace {

struct Case {
    std::string id;
    std::string desc;
    bool pass = true;
    std::vector<std::string> checks;
};

std::vector<Case> g_cases;

Case &begin_case(const std::string &id, const std::string &desc) {
    g_cases.push_back(Case{id, desc, true, {}});
    return g_cases.back();
}

void check(Case &c, bool ok, const std::string &what) {
    if (!ok) {
        c.pass = false;
        c.checks.push_back("FAIL: " + what);
    } else {
        c.checks.push_back("ok: " + what);
    }
}

template <typename T, typename U>
void eq(Case &c, const std::string &what, const T &actual, const U &expected) {
    std::ostringstream a, b;
    a << actual;
    b << expected;
    if (a.str() != b.str()) {
        c.pass = false;
        c.checks.push_back("FAIL " + what + " (actual=" + a.str() + ", expected=" + b.str() + ")");
    } else {
        c.checks.push_back("ok " + what);
    }
}

std::string codes_str(const std::vector<OfflineWarningEvent> &events) {
    std::string s;
    for (const auto &e : events) {
        if (!s.empty()) s += ",";
        s += std::to_string(e.code);
    }
    return s;
}

void expect_codes(Case &c, const std::string &what, const std::vector<OfflineWarningEvent> &events,
                  const std::string &expected) {
    const std::string actual = codes_str(events);
    if (actual != expected) {
        c.pass = false;
        c.checks.push_back("FAIL " + what + " (actual=[" + actual + "], expected=[" + expected + "])");
    } else {
        c.checks.push_back("ok " + what + "=[" + actual + "]");
    }
}

const OfflineWarningEvent *find_code(const std::vector<OfflineWarningEvent> &events, std::uint32_t code,
                                     int tid = -1) {
    for (const auto &e : events) {
        if (e.code == code && (tid < 0 || e.tid == static_cast<std::uint32_t>(tid))) return &e;
    }
    return nullptr;
}

void expect_event(Case &c, const std::string &what, const std::vector<OfflineWarningEvent> &events,
                  std::uint32_t code, int tid, std::uint32_t block_count, std::uint64_t value0,
                  std::uint64_t frame_index, std::uint64_t frame_end, std::uint64_t count,
                  std::uint32_t flags = 0) {
    const OfflineWarningEvent *e = find_code(events, code, tid);
    if (e == nullptr) {
        c.pass = false;
        c.checks.push_back("FAIL " + what + ": code " + std::to_string(code) + " not found");
        return;
    }
    const bool ok = e->tid == static_cast<std::uint32_t>(tid < 0 ? e->tid : tid) &&
                    e->block_count == block_count && e->value0 == value0 &&
                    e->frame_index == frame_index && e->frame_end == frame_end &&
                    e->count == count && e->flags == flags;
    if (!ok) {
        c.pass = false;
        std::ostringstream o;
        o << "FAIL " << what << ": code " << code << " tid=" << e->tid
          << " block_count=" << e->block_count << " value0=" << e->value0
          << " frames=" << e->frame_index << ".." << e->frame_end << " count=" << e->count
          << " flags=" << e->flags << " (expected tid=" << tid << " block_count=" << block_count
          << " value0=" << value0 << " frames=" << frame_index << ".." << frame_end
          << " count=" << count << " flags=" << flags << ")";
        c.checks.push_back(o.str());
    } else {
        c.checks.push_back("ok " + what);
    }
}

// ---------------------------------------------------------------------------
// Synthetic frame builders
// ---------------------------------------------------------------------------
OfflineL2Block mk_l2(std::uint16_t target, std::uint16_t slope = 2048, std::uint16_t offset = 2048,
                     std::uint16_t power = 2048, std::uint16_t chroma = 2048,
                     std::uint16_t sat = 2048, std::int32_t ms = 2048) {
    OfflineL2Block b;
    b.target_max_pq = target;
    b.trim_slope = slope;
    b.trim_offset = offset;
    b.trim_power = power;
    b.trim_chroma_weight = chroma;
    b.trim_saturation_gain = sat;
    b.ms_weight = ms;
    return b;
}

OfflineL8Block mk_l8(std::uint8_t tid, std::uint16_t slope = 2048, std::uint16_t offset = 2048,
                     std::uint16_t power = 2048, std::uint16_t chroma = 2048,
                     std::uint16_t sat = 2048, std::uint16_t ms = 2048, std::uint8_t length = 10,
                     std::uint16_t mid = 2048, std::uint16_t clip = 2048,
                     std::uint8_t satvec = 128, std::uint8_t huevec = 128) {
    OfflineL8Block b;
    b.target_display_index = tid;
    b.length = length;
    b.trim_slope = slope;
    b.trim_offset = offset;
    b.trim_power = power;
    b.trim_chroma_weight = chroma;
    b.trim_saturation_gain = sat;
    b.ms_weight = ms;
    b.target_mid_contrast = mid;
    b.clip_trim = clip;
    b.saturation_vector_field.fill(satvec);
    b.hue_vector_field.fill(huevec);
    return b;
}

// Independent DM frame with L1 and the corpus base values.
OfflineRawFrame make_dm() {
    OfflineRawFrame f;
    f.has_dm = true;
    f.dm_compressed = false;
    f.has_v29 = true;
    f.has_v40 = true;
    f.has_l1 = true;
    f.l1_min_pq = 0;
    f.l1_avg_pq = 1229;
    f.l1_max_pq = 3079;
    f.source_min_pq = 7;
    f.source_max_pq = 3079;
    f.source_diagonal = 42;
    f.ycc_to_rgb_coef = {9574, 0, 13802, 9574, -1540, -5348, 9574, 17610, 0};
    f.ycc_to_rgb_offset = {16777216, 134217728, 134217728};
    f.rgb_to_lms_coef = {7222, 8771, 390, 2654, 12430, 1300, 0, 422, 15962};
    return f;
}

OfflineRawFrame raw_with_l2(std::initializer_list<OfflineL2Block> blocks) {
    OfflineRawFrame f = make_dm();
    f.l2.assign(blocks.begin(), blocks.end());
    return f;
}

OfflineRawFrame raw_with_l8(std::initializer_list<OfflineL8Block> blocks) {
    OfflineRawFrame f = make_dm();
    f.l8.assign(blocks.begin(), blocks.end());
    return f;
}

OfflineRawFrame raw_no_trim() { return make_dm(); }

OfflineRawFrame no_dm_frame() {
    OfflineRawFrame f;
    f.has_dm = false;
    return f;
}

OfflineRawFrame compressed_frame() {
    OfflineRawFrame f;
    f.has_dm = true;
    f.dm_compressed = true;
    f.has_v29 = true;
    f.has_v40 = true;
    f.has_l1 = true;
    // Deliberately different base values: the timeline must inherit the
    // previous resolved base instead of these.
    f.source_min_pq = 99;
    f.source_max_pq = 199;
    f.source_diagonal = 77;
    f.ycc_to_rgb_coef.fill(1);
    f.ycc_to_rgb_offset.fill(2);
    f.rgb_to_lms_coef.fill(3);
    return f;
}

// Standard trims: lift 0.2 -> (1638, 2458), lift 0.4 -> (1229, 2867), neutral.
constexpr std::uint16_t kSlope02 = 1638;
constexpr std::uint16_t kOffset02 = 2458;
constexpr std::uint16_t kSlope04 = 1229;
constexpr std::uint16_t kOffset04 = 2867;

void expect_trim(Case &c, const std::string &what, const OfflineFrameMeta &f,
                 OfflineTrimSource src, int tid, std::uint32_t idx, std::uint32_t sel_count,
                 std::uint16_t slope, std::uint16_t offset, std::uint16_t power = 2048,
                 std::uint16_t chroma = 2048, std::uint16_t sat = 2048, std::int32_t ms = 2048) {
    const bool ok = f.trim_source == src && static_cast<int>(f.selected_tid) == tid &&
                    f.selected_block_index == idx && f.selected_block_count == sel_count &&
                    f.trim.slope == slope && f.trim.offset == offset && f.trim.power == power &&
                    f.trim.chroma_weight == chroma && f.trim.saturation_gain == sat &&
                    f.trim.ms_weight == ms;
    if (!ok) {
        c.pass = false;
        std::ostringstream o;
        o << "FAIL " << what << ": source=" << static_cast<int>(f.trim_source)
          << " tid=" << static_cast<int>(f.selected_tid) << " idx=" << f.selected_block_index
          << " sel_count=" << f.selected_block_count << " trim=(" << f.trim.slope << ","
          << f.trim.offset << "," << f.trim.power << "," << f.trim.chroma_weight << ","
          << f.trim.saturation_gain << "," << f.trim.ms_weight << ") expected source="
          << static_cast<int>(src) << " tid=" << tid << " idx=" << idx
          << " sel_count=" << sel_count << " trim=(" << slope << "," << offset << "," << power
          << "," << chroma << "," << sat << "," << ms << ")";
        c.checks.push_back(o.str());
    } else {
        c.checks.push_back("ok " + what);
    }
}

template <typename Fn>
std::string error_of(Fn &&fn) {
    try {
        fn();
        return "";
    } catch (const std::exception &e) {
        return e.what();
    }
}

int g_throw_calls = 0;
extern "C" void throwing_warning_cb(void *, const dvt_warning_event *) {
    ++g_throw_calls;
    throw std::runtime_error("callback boom");
}

}  // namespace

int main() {
    // =====================================================================
    // M1-M24: selection layer
    // =====================================================================

    {
        Case &c = begin_case("M1", "L2 TID priority T1>T28>T49, order independent");
        OfflineSelection s = select_offline_frame(
            raw_with_l2({mk_l2(2851, kSlope02, kOffset02), mk_l2(3079, kSlope04, kOffset04),
                         mk_l2(2081, 819, 3277)}));
        expect_trim(c, "order T28,T49,T1 -> T1 last block", s.frame, OfflineTrimSource::L2, 1, 2, 1,
                    819, 3277);
        expect_codes(c, "T28,T49,T1 events", s.events, "");

        s = select_offline_frame(raw_with_l2({mk_l2(3079, kSlope04, kOffset04), mk_l2(2081, 819, 3277),
                                              mk_l2(2851, kSlope02, kOffset02)}));
        expect_trim(c, "order T49,T1,T28 -> T1", s.frame, OfflineTrimSource::L2, 1, 1, 1, 819, 3277);

        s = select_offline_frame(raw_with_l2({mk_l2(2851, kSlope02, kOffset02),
                                              mk_l2(3079, kSlope04, kOffset04)}));
        expect_trim(c, "order T28,T49 -> T28", s.frame, OfflineTrimSource::L2, 28, 0, 1, kSlope02,
                    kOffset02);
        expect_codes(c, "T28,T49 events", s.events, "2");

        s = select_offline_frame(raw_with_l2({mk_l2(3079, kSlope04, kOffset04),
                                              mk_l2(2851, kSlope02, kOffset02)}));
        expect_trim(c, "order T49,T28 -> T28 (last)", s.frame, OfflineTrimSource::L2, 28, 1, 1,
                    kSlope02, kOffset02);
        expect_codes(c, "T49,T28 events", s.events, "2");

        s = select_offline_frame(raw_with_l2({mk_l2(3079, kSlope04, kOffset04)}));
        expect_trim(c, "only T49", s.frame, OfflineTrimSource::L2, 49, 0, 1, kSlope04, kOffset04);
        expect_codes(c, "only T49 events", s.events, "2");
    }

    {
        Case &c = begin_case("M2", "L2 T1 neutral + T28 lift + L8: T1 neutral wins, L8 unused");
        OfflineRawFrame raw = raw_with_l2({mk_l2(2081), mk_l2(2851, kSlope04, kOffset04)});
        raw.l8.push_back(mk_l8(1, kSlope04, kOffset04));
        OfflineSelection s = select_offline_frame(raw);
        expect_trim(c, "T1 neutral", s.frame, OfflineTrimSource::L2, 1, 0, 1, 2048, 2048);
        expect_codes(c, "events", s.events, "12");
    }

    {
        Case &c = begin_case("M3", "L2 T28 neutral + L8 T1 lift: L2 T28 wins, fallback warning");
        OfflineRawFrame raw = raw_with_l2({mk_l2(2851)});
        raw.l8.push_back(mk_l8(1, kSlope04, kOffset04));
        OfflineSelection s = select_offline_frame(raw);
        expect_trim(c, "T28 neutral", s.frame, OfflineTrimSource::L2, 28, 0, 1, 2048, 2048);
        expect_codes(c, "events", s.events, "2,12");
    }

    {
        Case &c = begin_case("M4", "L2 T49 lift + L8 T1 lift: L2 T49 wins, fallback warning");
        OfflineRawFrame raw = raw_with_l2({mk_l2(3079, kSlope04, kOffset04)});
        raw.l8.push_back(mk_l8(1, kSlope02, kOffset02));
        OfflineSelection s = select_offline_frame(raw);
        expect_trim(c, "T49 lift", s.frame, OfflineTrimSource::L2, 49, 0, 1, kSlope04, kOffset04);
        expect_codes(c, "events", s.events, "2,12");
    }

    {
        Case &c = begin_case("M5", "Only L2 T28 / only L2 T49");
        OfflineSelection s = select_offline_frame(raw_with_l2({mk_l2(2851, kSlope02, kOffset02)}));
        expect_trim(c, "only T28", s.frame, OfflineTrimSource::L2, 28, 0, 1, kSlope02, kOffset02);
        expect_codes(c, "only T28 events", s.events, "2");
        s = select_offline_frame(raw_with_l2({mk_l2(3079, kSlope04, kOffset04)}));
        expect_trim(c, "only T49", s.frame, OfflineTrimSource::L2, 49, 0, 1, kSlope04, kOffset04);
        expect_codes(c, "only T49 events", s.events, "2");
    }

    {
        Case &c = begin_case("M6", "No L2, single L8 T1/T28/T49: fallback trim + warnings");
        OfflineSelection s = select_offline_frame(raw_with_l8({mk_l8(1, kSlope04, kOffset04)}));
        expect_trim(c, "L8 T1", s.frame, OfflineTrimSource::L8, 1, 0, 1, kSlope04, kOffset04);
        expect_codes(c, "L8 T1 events", s.events, "6");

        s = select_offline_frame(raw_with_l8({mk_l8(28, kSlope04, kOffset04)}));
        expect_trim(c, "L8 T28", s.frame, OfflineTrimSource::L8, 28, 0, 1, kSlope04, kOffset04);
        expect_codes(c, "L8 T28 events", s.events, "3,6");

        s = select_offline_frame(raw_with_l8({mk_l8(49, kSlope04, kOffset04)}));
        expect_trim(c, "L8 T49", s.frame, OfflineTrimSource::L8, 49, 0, 1, kSlope04, kOffset04);
        expect_codes(c, "L8 T49 events", s.events, "3,6");
    }

    {
        Case &c = begin_case("M7", "No L2, multiple L8 (T1=0.2,T28=0.4) in both orders");
        OfflineSelection s = select_offline_frame(raw_with_l8(
            {mk_l8(1, kSlope02, kOffset02), mk_l8(28, kSlope04, kOffset04)}));
        expect_trim(c, "T1 first -> T1 0.2", s.frame, OfflineTrimSource::L8, 1, 0, 1, kSlope02,
                    kOffset02);
        expect_codes(c, "T1 first events", s.events, "6,8");

        s = select_offline_frame(raw_with_l8(
            {mk_l8(28, kSlope04, kOffset04), mk_l8(1, kSlope02, kOffset02)}));
        expect_trim(c, "T28 first -> T28 0.4", s.frame, OfflineTrimSource::L8, 28, 0, 1, kSlope04,
                    kOffset04);
        expect_codes(c, "T28 first events", s.events, "3,6,8");
        const OfflineWarningEvent *m = find_code(s.events, DVT_WARN_L8_MULTIPLE);
        check(c, m != nullptr && m->tid == 28 && m->block_count == 2,
              "L8_MULTIPLE tid=first TID, block_count=total");
    }

    {
        Case &c = begin_case("M8", "No L2, multiple L8 (T28=0.4,T1=0.2): first RPU TID locks");
        OfflineSelection s = select_offline_frame(raw_with_l8(
            {mk_l8(28, kSlope04, kOffset04), mk_l8(1, kSlope02, kOffset02)}));
        expect_trim(c, "T28 first -> 0.4", s.frame, OfflineTrimSource::L8, 28, 0, 1, kSlope04,
                    kOffset04);
        expect_codes(c, "events", s.events, "3,6,8");
    }

    {
        Case &c = begin_case("M9", "No L2, L8 same-TID duplicates: last wins; MULTIPLE+DUPLICATE");
        OfflineSelection s = select_offline_frame(raw_with_l8(
            {mk_l8(1, kSlope02, kOffset02), mk_l8(1, kSlope04, kOffset04),
             mk_l8(28, 819, 3277)}));
        expect_trim(c, "last T1 0.4", s.frame, OfflineTrimSource::L8, 1, 1, 2, kSlope04, kOffset04);
        expect_codes(c, "events", s.events, "5,6,8");
        expect_event(c, "L8_MULTIPLE", s.events, DVT_WARN_L8_MULTIPLE, 1, 3, 0, 0, 0, 1);
        expect_event(c, "L8_DUPLICATE", s.events, DVT_WARN_L8_DUPLICATE, 1, 2, 0, 0, 0, 1);

        s = select_offline_frame(raw_with_l8({mk_l8(1, kSlope02, kOffset02),
                                              mk_l8(1, kSlope04, kOffset04),
                                              mk_l8(28, 819, 3277), mk_l8(28, 1638, 2458)}));
        expect_trim(c, "last T1 0.4 with T28 dup", s.frame, OfflineTrimSource::L8, 1, 1, 2,
                    kSlope04, kOffset04);
        expect_codes(c, "events with nonselected dup", s.events, "5,6,8,15");
        expect_event(c, "L8_NONSELECTED_DUPLICATE", s.events, DVT_WARN_L8_NONSELECTED_DUPLICATE, 28,
                     2, 0, 0, 0, 1);
    }

    {
        Case &c = begin_case("M10", "L8 T1 lift + non-neutral extras: trim still used, extras ignored");
        OfflineSelection s = select_offline_frame(raw_with_l8(
            {mk_l8(1, kSlope04, kOffset04, 2048, 2048, 2048, 2048, 25, 2458, 2253, 141, 154)}));
        expect_trim(c, "trim 0.4", s.frame, OfflineTrimSource::L8, 1, 0, 1, kSlope04, kOffset04);
        expect_codes(c, "events", s.events, "6,9");
        const OfflineWarningEvent *e = find_code(s.events, DVT_WARN_L8_EXTRAS_IGNORED);
        check(c, e != nullptr && e->flags == 0xFu, "L8_EXTRAS_IGNORED flags=0xf");

        check(c, l8_extras_flags(mk_l8(1, 2048, 2048, 2048, 2048, 2048, 2048, 10)) == 0,
              "length=10 defaults are neutral");
        check(c, l8_extras_flags(mk_l8(1, 2048, 2048, 2048, 2048, 2048, 2048, 12, 2253)) == 1,
              "mid -> flag 0x1");
        check(c, l8_extras_flags(mk_l8(1, 2048, 2048, 2048, 2048, 2048, 2048, 13, 2048, 2253)) == 2,
              "clip -> flag 0x2");
        check(c, l8_extras_flags(mk_l8(1, 2048, 2048, 2048, 2048, 2048, 2048, 19, 2048, 2048, 141)) == 4,
              "satvec -> flag 0x4");
        check(c,
              l8_extras_flags(mk_l8(1, 2048, 2048, 2048, 2048, 2048, 2048, 25, 2048, 2048, 128, 154)) == 8,
              "huevec -> flag 0x8");
    }

    {
        Case &c = begin_case("M11", "No L2, no L8: neutral + NEUTRAL_NO_TRIM");
        OfflineSelection s = select_offline_frame(raw_no_trim());
        expect_trim(c, "neutral", s.frame, OfflineTrimSource::Neutral, 0, kNoBlockIndex, 0, 2048, 2048);
        expect_codes(c, "events", s.events, "7");
        eq(c, "l2_block_count", s.frame.l2_block_count, 0u);
        eq(c, "l8_block_count", s.frame.l8_block_count, 0u);
    }

    {
        Case &c = begin_case("M12", "Only L2 unknown target + L8: neutral, unknown-target warning, L8 disabled");
        OfflineRawFrame raw = raw_with_l2({mk_l2(2672, kSlope04, kOffset04)});
        raw.l8.push_back(mk_l8(1, kSlope02, kOffset02));
        OfflineSelection s = select_offline_frame(raw);
        expect_trim(c, "neutral", s.frame, OfflineTrimSource::Neutral, 0, kNoBlockIndex, 0, 2048, 2048);
        expect_codes(c, "events", s.events, "10,12");
        expect_event(c, "L2_UNKNOWN_TARGET", s.events, DVT_WARN_L2_UNKNOWN_TARGET, 0, 1, 2672, 0, 0, 1);
        eq(c, "l8 not used (l8_block_count)", s.frame.l8_block_count, 1u);
    }

    {
        Case &c = begin_case("M13", "Only L8 unknown TID (20): trim still used + informational warning");
        OfflineSelection s = select_offline_frame(raw_with_l8({mk_l8(20, kSlope04, kOffset04)}));
        expect_trim(c, "unknown TID trim used", s.frame, OfflineTrimSource::L8, 20, 0, 1, kSlope04,
                    kOffset04);
        expect_codes(c, "events", s.events, "3,6,11");
        expect_event(c, "L8_UNKNOWN_TID", s.events, DVT_WARN_L8_UNKNOWN_TID, 20, 1, 0, 0, 0, 1);
        expect_event(c, "L8_TID_FALLBACK", s.events, DVT_WARN_L8_TID_FALLBACK, 20, 1, 0, 0, 0, 1);
    }

    {
        Case &c = begin_case("M14", "L2 T1 duplicate (0.4, neutral): last wins, L2_DUPLICATE");
        OfflineSelection s = select_offline_frame(raw_with_l2({mk_l2(2081, kSlope04, kOffset04),
                                                               mk_l2(2081)}));
        expect_trim(c, "last neutral", s.frame, OfflineTrimSource::L2, 1, 1, 2, 2048, 2048);
        expect_codes(c, "events", s.events, "4");
        expect_event(c, "L2_DUPLICATE", s.events, DVT_WARN_L2_DUPLICATE, 1, 2, 0, 0, 0, 1);
    }

    {
        Case &c = begin_case("M15", "L2 T28 duplicate, no T1: last wins, DUPLICATE + TID_FALLBACK");
        OfflineSelection s = select_offline_frame(raw_with_l2({mk_l2(2851, kSlope04, kOffset04),
                                                               mk_l2(2851, kSlope02, kOffset02)}));
        expect_trim(c, "last T28 0.2", s.frame, OfflineTrimSource::L2, 28, 1, 2, kSlope02, kOffset02);
        expect_codes(c, "events", s.events, "2,4");
        expect_event(c, "L2_DUPLICATE", s.events, DVT_WARN_L2_DUPLICATE, 28, 2, 0, 0, 0, 1);
        expect_event(c, "L2_TID_FALLBACK", s.events, DVT_WARN_L2_TID_FALLBACK, 28, 2, 0, 0, 0, 1);
    }

    {
        Case &c = begin_case("M16", "Per-frame independence: f0 L2, f1 L8, f2 none");
        std::vector<OfflineRawFrame> raw = {
            raw_with_l2({mk_l2(2081, kSlope04, kOffset04)}),
            raw_with_l8({mk_l8(28, kSlope04, kOffset04)}),
            raw_no_trim(),
        };
        OfflineTimeline tl = build_offline_timeline(raw, 3);
        expect_trim(c, "f0 L2 T1", tl.frames[0], OfflineTrimSource::L2, 1, 0, 1, kSlope04, kOffset04);
        expect_trim(c, "f1 L8 T28", tl.frames[1], OfflineTrimSource::L8, 28, 0, 1, kSlope04, kOffset04);
        expect_trim(c, "f2 neutral", tl.frames[2], OfflineTrimSource::Neutral, 0, kNoBlockIndex, 0,
                    2048, 2048);
        expect_codes(c, "aggregate events", tl.warnings, "3,6,7");
        expect_event(c, "L8_TID_FALLBACK f1", tl.warnings, DVT_WARN_L8_TID_FALLBACK, 28, 1, 0, 1, 1, 1);
        expect_event(c, "L8_FALLBACK f1", tl.warnings, DVT_WARN_L8_FALLBACK, 28, 0, 0, 1, 1, 1);
        expect_event(c, "NEUTRAL f2", tl.warnings, DVT_WARN_NEUTRAL_NO_TRIM, 0, 0, 0, 2, 2, 1);
        eq(c, "f1 warning_mask", tl.frames[1].warning_mask,
           warning_bit(3) | warning_bit(6));
        eq(c, "f2 warning_mask", tl.frames[2].warning_mask, warning_bit(7));
    }

    {
        Case &c = begin_case("M17", "Short RPU: 2 RPU frames, 4 video frames");
        std::vector<OfflineRawFrame> raw = {
            raw_with_l2({mk_l2(2081, kSlope04, kOffset04)}),
            raw_no_trim(),
        };
        raw[1].has_l5 = true;
        raw[1].l5_top = 12;
        raw[1].l5_bottom = 34;
        raw[1].l5_left = 56;
        raw[1].l5_right = 78;
        OfflineTimeline tl = build_offline_timeline(raw, 4);
        eq(c, "frames size", tl.frames.size(), 4u);
        eq(c, "rpu_frames", tl.rpu_frames, 2u);
        eq(c, "has_short_rpu", tl.has_short_rpu, true);
        eq(c, "padded", tl.short_rpu_padded_frames, 2u);
        expect_trim(c, "f3 copies f1 neutral", tl.frames[3], OfflineTrimSource::Neutral, 0,
                    kNoBlockIndex, 0, 2048, 2048);
        eq(c, "f2 inherits L5", tl.frames[2].l5_top, 12u);
        eq(c, "f3 inherits L5", tl.frames[3].l5_right, 78u);
        eq(c, "f2 frame_index", tl.frames[2].frame_index, 2u);
        eq(c, "f2 mask SHORT_RPU", tl.frames[2].warning_mask, warning_bit(1));
        eq(c, "f3 mask SHORT_RPU", tl.frames[3].warning_mask, warning_bit(1));
        expect_codes(c, "aggregate events", tl.warnings, "7,1");
        expect_event(c, "NEUTRAL count 1", tl.warnings, DVT_WARN_NEUTRAL_NO_TRIM, 0, 0, 0, 1, 1, 1);
        expect_event(c, "SHORT_RPU", tl.warnings, DVT_WARN_SHORT_RPU, 0, 0, 4, 2, 3, 2);
        const OfflineWarningEvent *sh = find_code(tl.warnings, DVT_WARN_SHORT_RPU);
        check(c, sh != nullptr && sh->value1 == 2 && sh->value2 == 2,
              "SHORT_RPU value1=2 (rpu), value2=2 (padded)");
    }

    {
        Case &c = begin_case("M18", "Long RPU: 4 RPU frames, 2 video frames; tail ignored");
        std::vector<OfflineRawFrame> raw = {
            raw_with_l2({mk_l2(2081, kSlope04, kOffset04)}),
            raw_with_l8({mk_l8(28, kSlope04, kOffset04)}),
            raw_no_trim(),
            raw_no_trim(),
        };
        raw[3].parse_error = "parse error: damaged tail NAL";
        OfflineTimeline tl = build_offline_timeline(raw, 2);
        eq(c, "frames size", tl.frames.size(), 2u);
        eq(c, "rpu_nals", tl.rpu_nals, 4u);
        eq(c, "rpu_frames", tl.rpu_frames, 2u);
        eq(c, "has_short_rpu", tl.has_short_rpu, false);
        expect_codes(c, "no warning for ignored tail", tl.warnings, "3,6");
    }

    {
        Case &c = begin_case("M19", "no-DM frames inherit previous effective metadata (verbose)");
        std::vector<OfflineRawFrame> raw = {
            raw_with_l2({mk_l2(2081, kSlope04, kOffset04)}),
            no_dm_frame(),
            raw_with_l2({mk_l2(2851, kSlope02, kOffset02)}),
            no_dm_frame(),
        };
        raw[0].has_l5 = true;
        raw[0].l5_top = 100;
        raw[0].l5_bottom = 50;
        raw[0].l5_left = 10;
        raw[0].l5_right = 20;
        OfflineTimelineOptions opts;
        opts.warning_mode.verbose = true;
        OfflineTimeline tl = build_offline_timeline(raw, 4, opts);
        expect_trim(c, "f1 inherits T1 0.4", tl.frames[1], OfflineTrimSource::L2, 1, 0, 1, kSlope04,
                    kOffset04);
        eq(c, "f1 inherits L5 top", tl.frames[1].l5_top, 100u);
        eq(c, "f1 inherits L5 right", tl.frames[1].l5_right, 20u);
        eq(c, "f1 mask NO_DM_INHERIT", tl.frames[1].warning_mask, warning_bit(13));
        expect_trim(c, "f3 inherits T28 0.2", tl.frames[3], OfflineTrimSource::L2, 28, 0, 1, kSlope02,
                    kOffset02);
        eq(c, "f3 has_l5 false", tl.frames[3].has_l5, false);
        eq(c, "f3 mask NO_DM_INHERIT", tl.frames[3].warning_mask, warning_bit(13));
        expect_codes(c, "verbose events", tl.warnings, "13,2");
        expect_event(c, "NO_DM_INHERIT", tl.warnings, DVT_WARN_NO_DM_INHERIT, 0, 0, 0, 1, 3, 2);
        expect_event(c, "T28 fallback f2", tl.warnings, DVT_WARN_L2_TID_FALLBACK, 28, 1, 0, 2, 2, 1);

        OfflineTimeline default_tl = build_offline_timeline(raw, 4);
        expect_codes(c, "non-verbose omits NO_DM_INHERIT", default_tl.warnings, "2");
    }

    {
        Case &c = begin_case("M20", "Compressed DM: base inherits, L1/L2/L5 local");
        OfflineRawFrame f1 = compressed_frame();
        f1.l2.push_back(mk_l2(2851, kSlope02, kOffset02));
        f1.has_l5 = true;
        f1.l5_top = 7;
        std::vector<OfflineRawFrame> raw = {raw_with_l2({mk_l2(2081, kSlope04, kOffset04)}), f1};
        OfflineTimeline tl = build_offline_timeline(raw, 2);
        eq(c, "f1 source_min inherited", tl.frames[1].source_min_pq, 7u);
        eq(c, "f1 source_diagonal inherited", tl.frames[1].source_diagonal, 42u);
        eq(c, "f1 ycc coef inherited", tl.frames[1].ycc_to_rgb_coef[0], 9574);
        eq(c, "f1 rgb_to_lms inherited", tl.frames[1].rgb_to_lms_coef[8], 15962);
        expect_trim(c, "f1 L2 T28 local", tl.frames[1], OfflineTrimSource::L2, 28, 0, 1, kSlope02,
                    kOffset02);
        eq(c, "f1 L5 local", tl.frames[1].l5_top, 7u);
        expect_codes(c, "events", tl.warnings, "2");

        // Missing L1 in a compressed frame.
        OfflineRawFrame bad = compressed_frame();
        bad.has_l1 = false;
        bad.l2.push_back(mk_l2(2851));
        const std::string err =
            error_of([&] { build_offline_timeline({raw_with_l2({mk_l2(2081)}), bad}, 2); });
        eq(c, "compressed missing L1 error", err,
           std::string("RPU frame 1: compressed DM frame has no L1 metadata"));

        // Compressed DM as the first frame.
        OfflineRawFrame first = compressed_frame();
        first.l2.push_back(mk_l2(2851));
        const std::string err0 = error_of([&] { build_offline_timeline({first}, 1); });
        eq(c, "compressed first frame error", err0,
           std::string("RPU frame 0: compressed DM has no previous base metadata to inherit"));
    }

    {
        Case &c = begin_case("M21", "Independent DM without L2 but with L8: L8 fallback (1.2.0 change)");
        OfflineSelection s = select_offline_frame(raw_with_l8({mk_l8(28, kSlope04, kOffset04)}));
        expect_trim(c, "L8 T28", s.frame, OfflineTrimSource::L8, 28, 0, 1, kSlope04, kOffset04);
        expect_codes(c, "events", s.events, "3,6");
    }

    {
        Case &c = begin_case("M22", "L2 T1 neutral + L8: L2 wins, L8 ignored (verbose)");
        OfflineRawFrame raw = raw_with_l2({mk_l2(2081)});
        raw.l8.push_back(mk_l8(1, kSlope04, kOffset04));
        OfflineSelection s = select_offline_frame(raw);
        expect_trim(c, "T1 neutral", s.frame, OfflineTrimSource::L2, 1, 0, 1, 2048, 2048);
        expect_codes(c, "selection events", s.events, "12");
        OfflineTimeline tl = build_offline_timeline({raw}, 1);
        expect_codes(c, "default timeline omits verbose 12", tl.warnings, "");
        OfflineTimelineOptions opts;
        opts.warning_mode.verbose = true;
        tl = build_offline_timeline({raw}, 1, opts);
        expect_codes(c, "verbose timeline includes 12", tl.warnings, "12");
    }

    {
        Case &c = begin_case("M23", "L2 offset>2048 without L5: trim passed through, no clamp");
        OfflineRawFrame raw = raw_with_l2({mk_l2(2081, kSlope04, kOffset04)});
        raw.has_l5 = false;
        OfflineSelection s = select_offline_frame(raw);
        expect_trim(c, "offset 2867 preserved", s.frame, OfflineTrimSource::L2, 1, 0, 1, kSlope04,
                    kOffset04);
        eq(c, "has_l5", s.frame.has_l5, false);
        check(c, s.frame.trim.offset == 2867, "trim_offset is not clamped to 2048");
    }

    {
        Case &c = begin_case("M24", "Unknown + known L2 targets: known wins, L2_UNKNOWN_TARGET fires");
        OfflineSelection s = select_offline_frame(raw_with_l2({mk_l2(2112, kSlope04, kOffset04),
                                                               mk_l2(2851, kSlope02, kOffset02)}));
        expect_trim(c, "T42 + T28 -> T28", s.frame, OfflineTrimSource::L2, 28, 1, 1, kSlope02,
                    kOffset02);
        expect_codes(c, "events", s.events, "2,10");
        expect_event(c, "unknown target value0=2112, tid=28", s.events, DVT_WARN_L2_UNKNOWN_TARGET,
                     28, 1, 2112, 0, 0, 1);

        s = select_offline_frame(raw_with_l2({mk_l2(2112, kSlope04, kOffset04),
                                              mk_l2(2081, kSlope02, kOffset02)}));
        expect_trim(c, "T42 + T1 -> T1", s.frame, OfflineTrimSource::L2, 1, 1, 1, kSlope02, kOffset02);
        expect_codes(c, "T1 events", s.events, "10");
        expect_event(c, "unknown target value0=2112, tid=1", s.events, DVT_WARN_L2_UNKNOWN_TARGET, 1,
                     1, 2112, 0, 0, 1);

        s = select_offline_frame(raw_with_l2({mk_l2(2112, kSlope04, kOffset04),
                                              mk_l2(2851, kSlope02, kOffset02),
                                              mk_l2(3079, 819, 3277)}));
        expect_trim(c, "T42 + T28 + T49 -> T28", s.frame, OfflineTrimSource::L2, 28, 1, 1, kSlope02,
                    kOffset02);
        expect_codes(c, "three-way events", s.events, "2,10");

        s = select_offline_frame(raw_with_l2({mk_l2(2112, kSlope04, kOffset04),
                                              mk_l2(3079, kSlope02, kOffset02)}));
        expect_trim(c, "T42 + T49 -> T49", s.frame, OfflineTrimSource::L2, 49, 1, 1, kSlope02,
                    kOffset02);
        expect_codes(c, "T49 events", s.events, "2,10");
        expect_event(c, "unknown target tid=49", s.events, DVT_WARN_L2_UNKNOWN_TARGET, 49, 1, 2112,
                     0, 0, 1);
    }

    // =====================================================================
    // Warning aggregation / modes
    // =====================================================================

    std::vector<OfflineRawFrame> warn_raw = {
        raw_with_l2({mk_l2(2081, kSlope04, kOffset04)}),
        raw_with_l8({mk_l8(1, kSlope04, kOffset04)}),
        raw_no_trim(),
        raw_no_trim(),
        raw_with_l8({mk_l8(28, kSlope04, kOffset04)}),
        raw_with_l8({mk_l8(28, kSlope04, kOffset04)}),
    };

    {
        Case &c = begin_case("W1", "Aggregate mode: grouping, frame ranges, counts");
        OfflineTimeline tl = build_offline_timeline(warn_raw, 6);
        expect_codes(c, "aggregate codes", tl.warnings, "6,7,3,6");
        expect_event(c, "L8_FALLBACK T1 f1", tl.warnings, DVT_WARN_L8_FALLBACK, 1, 0, 0, 1, 1, 1);
        expect_event(c, "NEUTRAL f2..f3", tl.warnings, DVT_WARN_NEUTRAL_NO_TRIM, 0, 0, 0, 2, 3, 2);
        expect_event(c, "L8_TID_FALLBACK T28 f4..f5", tl.warnings, DVT_WARN_L8_TID_FALLBACK, 28, 1,
                     0, 4, 5, 2);
        expect_event(c, "L8_FALLBACK T28 f4..f5", tl.warnings, DVT_WARN_L8_FALLBACK, 28, 0, 0, 4, 5, 2);
    }

    {
        Case &c = begin_case("W2", "Per-frame mode: count=1, frame_index==frame_end");
        OfflineTimelineOptions opts;
        opts.warning_mode.per_frame = true;
        OfflineTimeline tl = build_offline_timeline(warn_raw, 6, opts);
        expect_codes(c, "per-frame codes", tl.warnings, "6,7,7,3,6,3,6");
        bool all_single = true;
        for (const auto &e : tl.warnings) {
            if (e.count != 1 || e.frame_index != e.frame_end) all_single = false;
        }
        check(c, all_single, "every per-frame event has count=1 and frame_index==frame_end");
        expect_event(c, "first event f1", tl.warnings, DVT_WARN_L8_FALLBACK, 1, 0, 0, 1, 1, 1);
    }

    std::vector<OfflineRawFrame> verbose_raw = {
        raw_with_l2({mk_l2(2081, kSlope04, kOffset04)}),
        raw_with_l8({mk_l8(1, kSlope04, kOffset04, 2048, 2048, 2048, 2048, 25, 2458, 2253, 141, 154)}),
        no_dm_frame(),
        raw_with_l2({mk_l2(2081, kSlope04, kOffset04), mk_l2(2081, kSlope02, kOffset02),
                     mk_l2(2851, kSlope04, kOffset04), mk_l2(2851, kSlope02, kOffset02)}),
        raw_with_l8({mk_l8(1, kSlope02, kOffset02), mk_l8(1, kSlope04, kOffset04),
                     mk_l8(28, kSlope02, kOffset02), mk_l8(28, kSlope04, kOffset04)}),
    };
    verbose_raw[0].l8.push_back(mk_l8(1, kSlope04, kOffset04));

    {
        Case &c = begin_case("W3", "Verbose mode: codes 9/12/13/14/15 only with verbose");
        OfflineTimeline def = build_offline_timeline(verbose_raw, 5);
        // f1 (single L8 T1) and f4 (L8 T1 dup + T28 dup) share the same
        // L8_FALLBACK key (code 6, tid 1, block_count 0), so they aggregate.
        expect_codes(c, "default aggregate", def.warnings, "6,4,5,8");
        expect_event(c, "L8_FALLBACK aggregates f1 and f4", def.warnings, DVT_WARN_L8_FALLBACK, 1, 0,
                     0, 1, 4, 2);
        OfflineTimelineOptions opts;
        opts.warning_mode.verbose = true;
        OfflineTimeline verb = build_offline_timeline(verbose_raw, 5, opts);
        expect_codes(c, "verbose aggregate", verb.warnings, "12,6,9,13,4,14,5,8,15");
        expect_event(c, "L8_IGNORED_BY_L2 f0", verb.warnings, DVT_WARN_L8_IGNORED_BY_L2, 0, 0, 0, 0,
                     0, 1);
        expect_event(c, "L8_EXTRAS flags f1", verb.warnings, DVT_WARN_L8_EXTRAS_IGNORED, 0, 0, 0, 1,
                     1, 1, 0xFu);
        expect_event(c, "NO_DM_INHERIT f2", verb.warnings, DVT_WARN_NO_DM_INHERIT, 0, 0, 0, 2, 2, 1);
        expect_event(c, "L2_NONSELECTED_DUPLICATE f3", verb.warnings, DVT_WARN_L2_NONSELECTED_DUPLICATE,
                     28, 2, 0, 3, 3, 1);
        expect_event(c, "L8_NONSELECTED_DUPLICATE f4", verb.warnings, DVT_WARN_L8_NONSELECTED_DUPLICATE,
                     28, 2, 0, 4, 4, 1);
    }

    {
        Case &c = begin_case("W4", "none mode: no events at all; frames/masks still computed");
        OfflineTimelineOptions opts;
        opts.warning_mode.none = true;
        opts.warning_mode.verbose = true;
        OfflineTimeline tl = build_offline_timeline(verbose_raw, 5, opts);
        eq(c, "warnings empty", tl.warnings.size(), 0u);
        eq(c, "frames size", tl.frames.size(), 5u);
        eq(c, "f0 mask includes 12", tl.frames[0].warning_mask, warning_bit(12));
        eq(c, "f2 mask includes 13", tl.frames[2].warning_mask, warning_bit(13));
        check(c, tl.frames[0].trim_source == OfflineTrimSource::L2, "f0 trim still selected (L2)");
    }

    {
        Case &c = begin_case("W5", "Unknown-target aggregation: neutral vs known-selected groups");
        std::vector<OfflineRawFrame> raw = {
            raw_with_l2({mk_l2(2112, kSlope04, kOffset04)}),
            raw_with_l2({mk_l2(2112, kSlope04, kOffset04)}),
            raw_with_l2({mk_l2(2112, kSlope04, kOffset04), mk_l2(2851, kSlope02, kOffset02)}),
            raw_with_l2({mk_l2(2112, kSlope04, kOffset04), mk_l2(3079, kSlope02, kOffset02)}),
        };
        OfflineTimeline tl = build_offline_timeline(raw, 4);
        expect_codes(c, "aggregate codes", tl.warnings, "10,2,10,2,10");
        expect_event(c, "unknown neutral f0..f1", tl.warnings, DVT_WARN_L2_UNKNOWN_TARGET, 0, 1, 2112,
                     0, 1, 2);
        expect_event(c, "T28 f2", tl.warnings, DVT_WARN_L2_TID_FALLBACK, 28, 1, 0, 2, 2, 1);
        expect_event(c, "unknown known-selected tid28 f2", tl.warnings, DVT_WARN_L2_UNKNOWN_TARGET, 28,
                     1, 2112, 2, 2, 1);
        expect_event(c, "T49 f3", tl.warnings, DVT_WARN_L2_TID_FALLBACK, 49, 1, 0, 3, 3, 1);
        expect_event(c, "unknown known-selected tid49 f3", tl.warnings, DVT_WARN_L2_UNKNOWN_TARGET, 49,
                     1, 2112, 3, 3, 1);
    }

    {
        Case &c = begin_case("W6", "Per-frame event cap + TRUNCATED (code 16)");
        std::vector<OfflineRawFrame> raw;
        for (int i = 0; i < 10; ++i) raw.push_back(raw_with_l8({mk_l8(28, kSlope04, kOffset04)}));
        OfflineTimelineOptions opts;
        opts.warning_mode.per_frame = true;
        opts.per_frame_event_cap = 5;
        OfflineTimeline tl = build_offline_timeline(raw, 10, opts);
        eq(c, "suppressed", tl.per_frame_events_suppressed, 15u);
        expect_codes(c, "codes (5 emitted + truncated)", tl.warnings, "3,6,3,6,3,16");
        const OfflineWarningEvent *t = find_code(tl.warnings, DVT_WARN_TRUNCATED);
        check(c, t != nullptr && t->frame_index == 2 && t->frame_end == 9 && t->count == 15 &&
                     t->value0 == 5,
              "TRUNCATED range 2..9, count=15, value0=5");
        eq(c, "truncated message", t != nullptr ? t->message : std::string(),
           std::string("warning event limit reached (5); further per-frame warnings suppressed"));

        opts.per_frame_event_cap = 100;
        tl = build_offline_timeline(raw, 10, opts);
        eq(c, "no truncation under cap", find_code(tl.warnings, DVT_WARN_TRUNCATED) != nullptr, false);
        eq(c, "20 events", tl.warnings.size(), 20u);

        OfflineTimeline agg = build_offline_timeline(raw, 10);
        expect_codes(c, "aggregate ignores cap", agg.warnings, "3,6");
        expect_event(c, "aggregate TID fallback count 10", agg.warnings, DVT_WARN_L8_TID_FALLBACK, 28,
                     1, 0, 0, 9, 10);
    }

    {
        Case &c = begin_case("W7", "SHORT_RPU: one clip-level event in every mode except none");
        std::vector<OfflineRawFrame> raw = {
            raw_with_l2({mk_l2(2081, kSlope04, kOffset04)}),
            raw_with_l2({mk_l2(2081, kSlope04, kOffset04)}),
        };
        OfflineTimeline agg = build_offline_timeline(raw, 4);
        expect_codes(c, "aggregate", agg.warnings, "1");
        expect_event(c, "SHORT_RPU aggregate", agg.warnings, DVT_WARN_SHORT_RPU, 0, 0, 4, 2, 3, 2);
        eq(c, "message", agg.warnings[0].message,
           std::string("RPU shorter than video: video frames=4, RPU frames=2, padded frames=2"));

        OfflineTimelineOptions opts;
        opts.warning_mode.per_frame = true;
        OfflineTimeline pf = build_offline_timeline(raw, 4, opts);
        expect_codes(c, "per-frame", pf.warnings, "1");
        expect_event(c, "SHORT_RPU per-frame still count=2", pf.warnings, DVT_WARN_SHORT_RPU, 0, 0, 4,
                     2, 3, 2);

        opts.warning_mode = {};
        opts.warning_mode.verbose = true;
        OfflineTimeline verb = build_offline_timeline(raw, 4, opts);
        expect_codes(c, "verbose", verb.warnings, "1");

        opts.warning_mode = {};
        opts.warning_mode.none = true;
        OfflineTimeline none = build_offline_timeline(raw, 4, opts);
        eq(c, "none suppresses SHORT_RPU", none.warnings.size(), 0u);
        eq(c, "none still reports short info", none.has_short_rpu, true);
        eq(c, "padded frame mask still SHORT_RPU", none.frames[2].warning_mask, warning_bit(1));
    }

    {
        Case &c = begin_case("W8", "Message templates (English) for codes 1-16");
        // Code 2
        OfflineSelection s = select_offline_frame(raw_with_l2({mk_l2(2851, kSlope02, kOffset02)}));
        eq(c, "msg 2", s.events[0].message,
           std::string("target 1: no L2 TID1 block; using L2 TID28 trim in 1 frame(s) (frames 0..0)"));
        // Code 3 + 6
        s = select_offline_frame(raw_with_l8({mk_l8(28, kSlope04, kOffset04)}));
        eq(c, "msg 3", find_code(s.events, 3)->message,
           std::string("target 1: using L8 TID28 fallback trim in 1 frame(s) (frames 0..0)"));
        eq(c, "msg 6", find_code(s.events, 6)->message,
           std::string("target 1: frame(s) have no L2 block; using L8 TID28 fallback in 1 frame(s) (frames 0..0)"));
        // Code 4
        s = select_offline_frame(raw_with_l2({mk_l2(2081, kSlope04, kOffset04), mk_l2(2081)}));
        eq(c, "msg 4", s.events[0].message,
           std::string("target 1: duplicate L2 TID1 blocks (2); last block wins in 1 frame(s) (frames 0..0)"));
        // Code 5
        s = select_offline_frame(raw_with_l8({mk_l8(1, kSlope02, kOffset02), mk_l8(1, kSlope04, kOffset04)}));
        eq(c, "msg 5", find_code(s.events, 5)->message,
           std::string("target 1: duplicate L8 TID1 blocks (2); last block wins in 1 frame(s) (frames 0..0)"));
        // Code 7
        s = select_offline_frame(raw_no_trim());
        eq(c, "msg 7", s.events[0].message,
           std::string("target 1: frame(s) have no L2 or L8 block; using neutral trim in 1 frame(s) (frames 0..0)"));
        // Code 8
        s = select_offline_frame(raw_with_l8({mk_l8(1, kSlope02, kOffset02), mk_l8(28, kSlope04, kOffset04)}));
        eq(c, "msg 8", find_code(s.events, 8)->message,
           std::string("target 1: multiple L8 blocks (2); first L8 TID1 locks the selection in 1 frame(s) (frames 0..0)"));
        // Code 9
        s = select_offline_frame(raw_with_l8(
            {mk_l8(1, kSlope04, kOffset04, 2048, 2048, 2048, 2048, 25, 2458, 2253, 141, 154)}));
        eq(c, "msg 9", find_code(s.events, 9)->message,
           std::string("target 1: L8 mid/clip/vectors are ignored in CM2.9 fallback (flags=0xf) in 1 frame(s) (frames 0..0)"));
        // Code 10 neutral
        s = select_offline_frame(raw_with_l2({mk_l2(2112, kSlope04, kOffset04)}));
        eq(c, "msg 10 neutral", find_code(s.events, 10)->message,
           std::string("target 1: L2 block(s) with unknown target_max_pq=2112; no usable L2 TID1/28/49; using neutral trim in 1 frame(s) (frames 0..0)"));
        // Code 10 known-selected variant
        s = select_offline_frame(raw_with_l2({mk_l2(2112, kSlope04, kOffset04), mk_l2(2851, kSlope02, kOffset02)}));
        eq(c, "msg 10 known", find_code(s.events, 10)->message,
           std::string("target 1: L2 block(s) with unknown target_max_pq=2112 ignored; using known L2 TID28 trim in 1 frame(s) (frames 0..0)"));
        // Code 11
        s = select_offline_frame(raw_with_l8({mk_l8(20, kSlope04, kOffset04)}));
        eq(c, "msg 11", find_code(s.events, 11)->message,
           std::string("target 1: first L8 block has unknown TID=20; using its L8 trim in 1 frame(s) (frames 0..0)"));
        // Code 12
        OfflineRawFrame with_l2_l8 = raw_with_l2({mk_l2(2081)});
        with_l2_l8.l8.push_back(mk_l8(1, kSlope04, kOffset04));
        s = select_offline_frame(with_l2_l8);
        eq(c, "msg 12", find_code(s.events, 12)->message,
           std::string("target 1: L8 blocks ignored because L2 is present in 1 frame(s) (frames 0..0)"));
        // Code 13 (timeline, verbose)
        OfflineTimelineOptions vopts;
        vopts.warning_mode.verbose = true;
        OfflineTimeline tl = build_offline_timeline(
            {raw_with_l2({mk_l2(2081)}), no_dm_frame()}, 2, vopts);
        eq(c, "msg 13", find_code(tl.warnings, 13)->message,
           std::string("RPU frame(s) without DM metadata inherit the previous frame in 1 frame(s) (frames 1..1)"));
        // Code 14
        s = select_offline_frame(raw_with_l2({mk_l2(2081, kSlope04, kOffset04), mk_l2(2081, kSlope02, kOffset02),
                                              mk_l2(2851, kSlope04, kOffset04), mk_l2(2851, kSlope02, kOffset02)}));
        eq(c, "msg 14", find_code(s.events, 14)->message,
           std::string("target 1: non-selected L2 TID28 has duplicate blocks (2) in 1 frame(s) (frames 0..0)"));
        // Code 15
        s = select_offline_frame(raw_with_l8({mk_l8(1, kSlope02, kOffset02), mk_l8(1, kSlope04, kOffset04),
                                              mk_l8(28, kSlope02, kOffset02), mk_l8(28, kSlope04, kOffset04)}));
        eq(c, "msg 15", find_code(s.events, 15)->message,
           std::string("target 1: non-selected L8 TID28 has duplicate blocks (2) in 1 frame(s) (frames 0..0)"));
        // Code 1 and 16 are covered in W6/W7.
        OfflineTimeline short_tl = build_offline_timeline({raw_with_l2({mk_l2(2081)})}, 3);
        eq(c, "msg 1", find_code(short_tl.warnings, 1)->message,
           std::string("RPU shorter than video: video frames=3, RPU frames=1, padded frames=2"));
    }

    {
        Case &c = begin_case("W9", "Aggregate counts non-contiguous frames (0 and 2)");
        std::vector<OfflineRawFrame> raw = {
            raw_with_l2({mk_l2(2851, kSlope02, kOffset02)}),
            raw_with_l2({mk_l2(2081, kSlope04, kOffset04)}),
            raw_with_l2({mk_l2(2851, kSlope02, kOffset02)}),
        };
        OfflineTimeline tl = build_offline_timeline(raw, 3);
        expect_codes(c, "codes", tl.warnings, "2");
        expect_event(c, "T28 fallback count 2 frames 0..2", tl.warnings, DVT_WARN_L2_TID_FALLBACK, 28,
                     1, 0, 0, 2, 2);
    }

    {
        Case &c = begin_case("W10", "WarningCollector + dispatch_offline_warnings ABI flow");
        OfflineTimelineOptions opts;
        opts.warning_mode.verbose = true;
        OfflineTimeline tl = build_offline_timeline(verbose_raw, 5, opts);
        WarningCollector collector;
        dispatch_offline_warnings(tl.warnings, &WarningCollector::callback, &collector);
        eq(c, "collected event count", collector.size(), tl.warnings.size());
        bool fields_ok = true;
        for (std::size_t i = 0; i < tl.warnings.size() && i < collector.size(); ++i) {
            const OfflineWarningEvent &a = tl.warnings[i];
            const dvt_warning_event &b = collector.entries()[i].event;
            if (a.code != b.code || a.flags != b.flags || a.frame_index != b.frame_index ||
                a.frame_end != b.frame_end || a.tid != b.tid || a.block_count != b.block_count ||
                a.count != b.count || a.value0 != b.value0 || a.value1 != b.value1 ||
                a.value2 != b.value2 || a.message != collector.entries()[i].message) {
                fields_ok = false;
            }
        }
        check(c, fields_ok, "all event fields and copied messages match");

        g_throw_calls = 0;
        dispatch_offline_warnings(tl.warnings, &throwing_warning_cb, nullptr);
        eq(c, "throwing callback still receives every event (exceptions swallowed)", g_throw_calls,
           static_cast<int>(tl.warnings.size()));
        dispatch_offline_warnings(tl.warnings, nullptr, nullptr);  // no crash
        check(c, true, "null callback is skipped");
    }

    {
        Case &c = begin_case("W11", "dvt_create_opts validation and mode mapping");
        dvt_create_opts good{};
        good.struct_size = sizeof(dvt_create_opts);
        good.engine = DVT_ENGINE_CM_OFFLINE;
        good.warning_mode = DVT_WARN_MODE_AGGREGATE;
        std::string err;
        check(c, validate_create_opts(nullptr, err), "NULL opts is valid");
        check(c, validate_create_opts(&good, err), "aggregate opts valid");
        good.warning_mode = DVT_WARN_MODE_PER_FRAME | DVT_WARN_MODE_VERBOSE;
        check(c, validate_create_opts(&good, err), "per-frame+verbose opts valid");
        good.warning_mode = DVT_WARN_MODE_PER_FRAME | DVT_WARN_MODE_NONE;
        check(c, !validate_create_opts(&good, err), "per-frame + none rejected");
        good.warning_mode = 8u;
        check(c, !validate_create_opts(&good, err), "unknown warning_mode bit rejected");
        good.warning_mode = 0;
        good.reserved[2] = 1;
        check(c, !validate_create_opts(&good, err), "non-zero reserved rejected");
        good.reserved[2] = 0;
        good.struct_size = 4;
        check(c, !validate_create_opts(&good, err), "small struct_size rejected");
        good.struct_size = sizeof(dvt_create_opts);
        good.engine = 7;
        check(c, !validate_create_opts(&good, err), "unknown engine rejected");

        OfflineTimelineOptions mapped = timeline_options_from_opts(nullptr);
        check(c, !mapped.warning_mode.per_frame && !mapped.warning_mode.verbose &&
                     !mapped.warning_mode.none,
              "NULL opts maps to aggregate non-verbose");
        dvt_create_opts o{};
        o.struct_size = sizeof(o);
        o.warning_mode = DVT_WARN_MODE_PER_FRAME | DVT_WARN_MODE_VERBOSE;
        mapped = timeline_options_from_opts(&o);
        check(c, mapped.warning_mode.per_frame && mapped.warning_mode.verbose &&
                     !mapped.warning_mode.none,
              "mode bits map to per-frame + verbose");
        eq(c, "default cap", mapped.per_frame_event_cap, kDefaultPerFrameEventCap);

        // prototype_create_ex argument validation happens before any file I/O.
        PrototypeCreateResult r = prototype_create_ex(nullptr, 1, nullptr, nullptr, nullptr);
        eq(c, "prototype null path status", r.status, 1);
        eq(c, "prototype null path message", r.error,
           std::string("dvt_create_ex: RPU path is null or empty"));
        r = prototype_create_ex("x.rpu", 0, nullptr, nullptr, nullptr);
        eq(c, "prototype video_frames=0 status", r.status, 1);
        dvt_create_opts bad = good;
        bad.engine = 7;
        r = prototype_create_ex("x.rpu", 1, &bad, nullptr, nullptr);
        eq(c, "prototype bad engine status", r.status, 1);
        dvt_create_opts dee = good;
        dee.engine = DVT_ENGINE_DEE;
        r = prototype_create_ex("x.rpu", 1, &dee, nullptr, nullptr);
        eq(c, "prototype DEE not implemented status", r.status, 1);

        // Missing file: status 2 (DVT_E_RPU) with the 1.1.0 text, ABI-prefixed.
        r = prototype_create_ex("/nonexistent/p1_b2b_meta_missing.rpu", 1, nullptr, nullptr, nullptr);
        eq(c, "prototype missing file status", r.status, 2);
        check(c, r.error.rfind("dvt_create_ex: cannot open RPU file: ", 0) == 0,
              "prototype missing file error prefix/text");
    }

    // =====================================================================
    // Timeline errors / edge cases
    // =====================================================================

    {
        Case &c = begin_case("T1", "Timeline argument errors");
        eq(c, "no RPU frames", error_of([] { build_offline_timeline({}, 1); }),
           std::string("RPU file is empty: no RPU frames found"));
        eq(c, "video_frames=0", error_of([] { build_offline_timeline({raw_no_trim()}, 0); }),
           std::string("RPU timeline: video_frames must be greater than zero"));
    }

    {
        Case &c = begin_case("T2", "First frame without DM is an error");
        eq(c, "first no-DM", error_of([] { build_offline_timeline({no_dm_frame()}, 1); }),
           std::string("RPU frame 0: no DM metadata and no previous frame to inherit"));
    }

    {
        Case &c = begin_case("T3", "Independent DM without L1 is an error");
        OfflineRawFrame bad = raw_with_l2({mk_l2(2081)});
        bad.has_l1 = false;
        eq(c, "missing L1", error_of([&] { build_offline_timeline({bad}, 1); }),
           std::string("RPU frame 0: independent DM frame has no L1 metadata"));
        OfflineRawFrame bad2 = raw_no_trim();
        bad2.has_l1 = false;
        eq(c, "missing L1 neutral frame", error_of([&] { build_offline_timeline({bad2}, 1); }),
           std::string("RPU frame 0: independent DM frame has no L1 metadata"));
    }

    {
        Case &c = begin_case("T4", "Compressed DM as first frame is an error");
        OfflineRawFrame f = compressed_frame();
        f.l2.push_back(mk_l2(2851));
        eq(c, "compressed first", error_of([&] { build_offline_timeline({f}, 1); }),
           std::string("RPU frame 0: compressed DM has no previous base metadata to inherit"));
    }

    {
        Case &c = begin_case("T5", "Compressed DM without L1 is an error (frame index preserved)");
        OfflineRawFrame f0 = raw_with_l2({mk_l2(2081)});
        OfflineRawFrame f1 = compressed_frame();
        f1.has_l1 = false;
        f1.l2.push_back(mk_l2(2851));
        eq(c, "compressed missing L1", error_of([&] { build_offline_timeline({f0, f1}, 2); }),
           std::string("RPU frame 1: compressed DM frame has no L1 metadata"));
    }

    {
        Case &c = begin_case("T6", "Empty NAL and parse errors keep the 1.1.0 frame-prefixed text");
        OfflineRawFrame f0 = raw_with_l2({mk_l2(2081)});
        OfflineRawFrame empty;
        empty.parse_error = "empty NAL";
        eq(c, "empty NAL", error_of([&] { build_offline_timeline({f0, empty}, 2); }),
           std::string("RPU frame 1: empty NAL"));
        OfflineRawFrame bad;
        bad.parse_error = "parse error: Invalid RPU length: 7";
        eq(c, "parse error", error_of([&] { build_offline_timeline({bad}, 1); }),
           std::string("RPU frame 0: parse error: Invalid RPU length: 7"));
    }

    {
        Case &c = begin_case("T7", "No-DM inheritance chain: f0 DM, f1 no-DM, f2 compressed");
        OfflineRawFrame f0 = raw_with_l2({mk_l2(2081, kSlope04, kOffset04)});
        f0.has_l5 = true;
        f0.l5_top = 5;
        OfflineRawFrame f2 = compressed_frame();
        f2.l2.push_back(mk_l2(2851, kSlope02, kOffset02));
        std::vector<OfflineRawFrame> raw = {f0, no_dm_frame(), f2};
        OfflineTimeline tl = build_offline_timeline(raw, 3);
        eq(c, "f2 base inherits f0 via f1", tl.frames[2].source_min_pq, 7u);
        eq(c, "f2 ycc inherits", tl.frames[2].ycc_to_rgb_coef[0], 9574);
        expect_trim(c, "f2 L2 T28 local", tl.frames[2], OfflineTrimSource::L2, 28, 0, 1, kSlope02,
                    kOffset02);
        eq(c, "f2 L5 not inherited (compressed extension local)", tl.frames[2].has_l5, false);
        expect_trim(c, "f1 inherits T1", tl.frames[1], OfflineTrimSource::L2, 1, 0, 1, kSlope04,
                    kOffset04);
    }

    {
        Case &c = begin_case("T8", "Compressed DM does not inherit previous L2/L8");
        OfflineRawFrame f0 = raw_with_l2({mk_l2(2081, kSlope04, kOffset04)});
        f0.l8.push_back(mk_l8(1, kSlope02, kOffset02));
        OfflineRawFrame f1 = compressed_frame();  // L1 only, no L2/L8
        OfflineTimeline tl = build_offline_timeline({f0, f1}, 2);
        expect_trim(c, "f1 neutral", tl.frames[1], OfflineTrimSource::Neutral, 0, kNoBlockIndex, 0,
                    2048, 2048);
        eq(c, "f1 l2_block_count", tl.frames[1].l2_block_count, 0u);
        eq(c, "f1 l8_block_count", tl.frames[1].l8_block_count, 0u);
        expect_codes(c, "events", tl.warnings, "7");
        eq(c, "f1 base inherited", tl.frames[1].source_max_pq, 3079u);
    }

    {
        Case &c = begin_case("T9", "raw_from_bridge overflow/count guards");
        BridgeRpuInfoV2 info{};
        info.has_dm = 1;
        info.has_l1 = 1;
        info.has_v29 = 1;
        info.l2_overflow = 1;
        OfflineRawFrame raw = raw_from_bridge(info, 3);
        eq(c, "l2_overflow parse_error", raw.parse_error,
           std::string("bridge reported dropped L2/L8 blocks (overflow)"));
        eq(c, "frame_index kept", raw.frame_index, 3u);
        info.l2_overflow = 0;
        info.l8_overflow = 1;
        eq(c, "l8_overflow parse_error", raw_from_bridge(info, 0).parse_error,
           std::string("bridge reported dropped L2/L8 blocks (overflow)"));
        info.l8_overflow = 0;
        info.l2_count = kBridgeMaxL2 + 1;
        eq(c, "invalid l2_count", raw_from_bridge(info, 0).parse_error,
           std::string("bridge returned invalid L2/L8 block count"));
        info.l2_count = 0;
        info.l8_count = kBridgeMaxL8 + 1;
        eq(c, "invalid l8_count", raw_from_bridge(info, 0).parse_error,
           std::string("bridge returned invalid L2/L8 block count"));

        // The timeline rejects the frame with the frame prefix.
        info.l8_count = 0;
        info.l2_overflow = 1;
        OfflineRawFrame bad = raw_from_bridge(info, 0);
        eq(c, "timeline overflow error", error_of([&] { build_offline_timeline({bad}, 1); }),
           std::string("RPU frame 0: bridge reported dropped L2/L8 blocks (overflow)"));
    }

    {
        Case &c = begin_case("T10", "1.1.0 duplicate-2081 / no-2081 errors do not apply offline");
        std::vector<OfflineRawFrame> dup = {
            raw_with_l2({mk_l2(2081, kSlope04, kOffset04), mk_l2(2081, kSlope02, kOffset02)})};
        OfflineTimeline tl = build_offline_timeline(dup, 1);
        expect_trim(c, "duplicate 2081: last wins", tl.frames[0], OfflineTrimSource::L2, 1, 1, 2,
                    kSlope02, kOffset02);
        expect_codes(c, "duplicate 2081 events", tl.warnings, "4");

        std::vector<OfflineRawFrame> no2081 = {
            raw_with_l2({mk_l2(2851, kSlope02, kOffset02)}),
            raw_with_l2({mk_l2(2851, kSlope02, kOffset02)}),
        };
        tl = build_offline_timeline(no2081, 2);
        expect_trim(c, "no 2081 stream: T28 fallback", tl.frames[1], OfflineTrimSource::L2, 28, 0, 1,
                    kSlope02, kOffset02);
        expect_codes(c, "no 2081 events", tl.warnings, "2");
    }

    {
        Case &c = begin_case("T11", "Warning mask bits (code-1) for selection and timeline codes");
        OfflineSelection s = select_offline_frame(raw_with_l8({mk_l8(28, kSlope04, kOffset04)}));
        eq(c, "codes 3+6 mask", s.frame.warning_mask, warning_bit(3) | warning_bit(6));
        s = select_offline_frame(raw_with_l2({mk_l2(2081, kSlope04, kOffset04), mk_l2(2081, kSlope02, kOffset02)}));
        eq(c, "code 4 mask", s.frame.warning_mask, warning_bit(4));
        s = select_offline_frame(raw_with_l2({mk_l2(2112, kSlope04, kOffset04), mk_l2(2851, kSlope02, kOffset02)}));
        eq(c, "codes 2+10 mask", s.frame.warning_mask, warning_bit(2) | warning_bit(10));
        check(c, warning_bit(1) == 1u && warning_bit(16) == 0x8000u, "bit positions");
    }

    {
        Case &c = begin_case("T12", "try_build_offline_timeline is non-throwing");
        OfflineTimelineBuildResult r = try_build_offline_timeline({}, 1);
        check(c, !r.ok && !r.error.empty(), "error captured");
        r = try_build_offline_timeline({raw_no_trim()}, 1);
        check(c, r.ok && r.timeline.frames.size() == 1, "success captured");
    }

    {
        Case &c = begin_case("T13", "parse_rpu_nals_v2 empty input and bare start-code NAL");
        eq(c, "null/zero input", error_of([] { parse_rpu_nals_v2(nullptr, 0); }),
           std::string("RPU file is empty"));
        std::vector<std::uint8_t> start_code = {0, 0, 0, 1};
        std::vector<OfflineRawFrame> raw = parse_rpu_nals_v2(start_code.data(), start_code.size());
        eq(c, "one empty NAL", raw.size(), 1u);
        eq(c, "empty NAL parse_error", raw[0].parse_error, std::string("empty NAL"));
        eq(c, "timeline error", error_of([&] { build_offline_timeline(raw, 1); }),
           std::string("RPU frame 0: empty NAL"));
    }

    {
        Case &c = begin_case("T14", "L5 does not participate in selection");
        OfflineRawFrame a = raw_with_l2({mk_l2(2081, kSlope04, kOffset04)});
        OfflineRawFrame b = a;
        b.has_l5 = true;
        b.l5_top = 11;
        b.l5_bottom = 22;
        b.l5_left = 33;
        b.l5_right = 44;
        OfflineSelection sa = select_offline_frame(a);
        OfflineSelection sb = select_offline_frame(b);
        check(c, sa.frame.trim.slope == sb.frame.trim.slope && sa.frame.trim.offset == sb.frame.trim.offset &&
                     sa.frame.trim_source == sb.frame.trim_source,
              "L5 presence does not change trim/selection");
        eq(c, "L5 copied", sb.frame.l5_right, 44u);
        eq(c, "L5 flag copied", sb.frame.has_l5, true);
    }

    {
        Case &c = begin_case("T15", "Maximum block counts: 8 L2 blocks and 5 L8 blocks");
        std::vector<OfflineL2Block> l2s;
        // 8 L2 blocks: T28, T49, unknown, T1 (last), T28, unknown, T49, T28.
        l2s.push_back(mk_l2(2851, kSlope02, kOffset02));
        l2s.push_back(mk_l2(3079, kSlope04, kOffset04));
        l2s.push_back(mk_l2(2112, 1000, 1000));
        l2s.push_back(mk_l2(2081, kSlope04, kOffset04));
        l2s.push_back(mk_l2(2851, 819, 3277));
        l2s.push_back(mk_l2(3388, 1100, 1100));
        l2s.push_back(mk_l2(3079, 1200, 1200));
        l2s.push_back(mk_l2(2851, 1300, 1300));
        OfflineRawFrame raw = make_dm();
        raw.l2 = l2s;
        OfflineSelection s = select_offline_frame(raw);
        expect_trim(c, "T1 wins among 8 L2 blocks", s.frame, OfflineTrimSource::L2, 1, 3, 1, kSlope04,
                    kOffset04);
        expect_codes(c, "events", s.events, "10,14,14");
        expect_event(c, "unknown first=2112 count=2", s.events, DVT_WARN_L2_UNKNOWN_TARGET, 1, 2,
                     2112, 0, 0, 1);
        expect_event(c, "non-selected T28 dup (3)", s.events, DVT_WARN_L2_NONSELECTED_DUPLICATE, 28,
                     3, 0, 0, 0, 1);
        expect_event(c, "non-selected T49 dup (2)", s.events, DVT_WARN_L2_NONSELECTED_DUPLICATE, 49,
                     2, 0, 0, 0, 1);
        eq(c, "l2_block_count", s.frame.l2_block_count, 8u);

        std::vector<OfflineL8Block> l8s;
        l8s.push_back(mk_l8(49, kSlope04, kOffset04));
        l8s.push_back(mk_l8(1, 1000, 1000));
        l8s.push_back(mk_l8(49, 1100, 1100));
        l8s.push_back(mk_l8(28, 1200, 1200));
        l8s.push_back(mk_l8(49, 1300, 1300));
        OfflineRawFrame raw8 = make_dm();
        raw8.l8 = l8s;
        s = select_offline_frame(raw8);
        expect_trim(c, "L8 first TID 49, last of 3", s.frame, OfflineTrimSource::L8, 49, 4, 3, 1300,
                    1300);
        expect_codes(c, "L8 events", s.events, "3,5,6,8");
        expect_event(c, "L8_MULTIPLE total 5", s.events, DVT_WARN_L8_MULTIPLE, 49, 5, 0, 0, 0, 1);
        expect_event(c, "L8_DUPLICATE T49 3", s.events, DVT_WARN_L8_DUPLICATE, 49, 3, 0, 0, 0, 1);
        eq(c, "l8_block_count", s.frame.l8_block_count, 5u);
    }

    {
        Case &c = begin_case("T16", "Extras are detected by value (defaults are neutral; defensive)");
        // libdovi never emits a non-neutral field when length omits it, but the
        // value comparison still catches one; length 10 has no extras fields.
        OfflineSelection s = select_offline_frame(
            raw_with_l8({mk_l8(1, kSlope04, kOffset04, 2048, 2048, 2048, 2048, 10, 2253)}));
        expect_codes(c, "length=10 non-neutral mid still warns", s.events, "6,9");
        eq(c, "flags", find_code(s.events, 9)->flags, 0x1u);
        s = select_offline_frame(raw_with_l8({mk_l8(1, kSlope04, kOffset04, 2048, 2048, 2048, 2048, 10)}));
        expect_codes(c, "length=10 neutral defaults", s.events, "6");
    }

    // =====================================================================
    // Output JSON
    // =====================================================================
    std::size_t failures = 0;
    std::vector<std::string> case_items;
    for (const Case &c : g_cases) {
        if (!c.pass) ++failures;
        std::vector<std::string> checks;
        checks.reserve(c.checks.size());
        for (const std::string &s : c.checks) checks.push_back(quote(s));
        case_items.push_back(object({{"id", quote(c.id)},
                                     {"description", quote(c.desc)},
                                     {"pass", boolean(c.pass)},
                                     {"checks", array(checks)}}));
    }
    std::cout << object({{"suite", quote("p1_b2b_meta_unit")},
                         {"total", num(static_cast<std::uint64_t>(g_cases.size()))},
                         {"failed", num(static_cast<std::uint64_t>(failures))},
                         {"cases", array(case_items)}})
              << "\n";
    return failures == 0 ? 0 : 1;
}
