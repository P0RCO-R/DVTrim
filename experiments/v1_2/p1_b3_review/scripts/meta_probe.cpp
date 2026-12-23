// Independent P1-B3 review probe for the offline metadata selection and
// timeline layer.  Builds OfflineRawFrame values directly (no RPU parsing) and
// checks the rules stated in docs/ALGORITHM.md and V1_2_PLAN.md §10/§15.
// This is audit code; it lives in work/v1_2/p1_b3_review/ and is not part of
// the repository.

#include "cm_offline_meta.hpp"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <functional>
#include <map>
#include <set>
#include <string>
#include <tuple>
#include <vector>

using namespace dvtrim::offline;

static int g_fail = 0;
static int g_pass = 0;
static std::vector<std::string> g_failures;

static std::string join(const std::vector<OfflineWarningEvent> &evs) {
    std::string s;
    for (const auto &e : evs) {
        if (!s.empty()) s += " | ";
        s += "c" + std::to_string(e.code) + " t" + std::to_string(e.tid) + " f" +
             std::to_string(e.flags) + " b" + std::to_string(e.block_count) + " n" +
             std::to_string(e.count) + " [" + std::to_string(e.frame_index) + ".." +
             std::to_string(e.frame_end) + "] v0=" + std::to_string(e.value0);
    }
    return s;
}

static void expect(bool cond, const std::string &what, const std::string &detail = "") {
    if (cond) {
        ++g_pass;
    } else {
        ++g_fail;
        g_failures.push_back(what + (detail.empty() ? "" : (" :: " + detail)));
        std::printf("FAIL %s %s\n", what.c_str(), detail.c_str());
    }
}

static std::string codes(const std::vector<OfflineWarningEvent> &evs) {
    std::string s;
    for (const auto &e : evs) {
        if (!s.empty()) s += ",";
        s += std::to_string(e.code);
    }
    return s;
}

static OfflineL2Block l2(std::uint16_t target, std::uint16_t slope = 2048,
                         std::uint16_t offset = 2048, std::uint16_t power = 2048,
                         std::uint16_t chroma = 2048, std::uint16_t sat = 2048,
                         std::int32_t ms = 2048) {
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

static OfflineL8Block l8(std::uint8_t tid, std::uint16_t slope = 2048,
                         std::uint16_t offset = 2048, std::uint16_t power = 2048,
                         std::uint16_t chroma = 2048, std::uint16_t sat = 2048,
                         std::uint16_t ms = 2048, std::uint8_t length = 10) {
    OfflineL8Block b;
    b.target_display_index = tid;
    b.length = length;
    b.trim_slope = slope;
    b.trim_offset = offset;
    b.trim_power = power;
    b.trim_chroma_weight = chroma;
    b.trim_saturation_gain = sat;
    b.ms_weight = ms;
    return b;
}

static OfflineRawFrame frame() {
    OfflineRawFrame f;
    f.has_dm = true;
    f.has_v29 = true;
    f.has_v40 = true;
    f.has_l1 = true;
    f.l1_min_pq = 0;
    f.l1_avg_pq = 1229;
    f.l1_max_pq = 3079;
    f.source_min_pq = 7;
    f.source_max_pq = 3079;
    f.source_diagonal = 42;
    f.has_l5 = false;
    return f;
}

static OfflineRawFrame no_dm() {
    OfflineRawFrame f;
    f.has_dm = false;
    return f;
}

static OfflineRawFrame compressed() {
    OfflineRawFrame f = frame();
    f.dm_compressed = true;
    f.has_l5 = false;
    return f;
}

static OfflineRawFrame with_l5(OfflineRawFrame f, std::uint16_t t, std::uint16_t b,
                               std::uint16_t l, std::uint16_t r) {
    f.has_l5 = true;
    f.l5_top = t;
    f.l5_bottom = b;
    f.l5_left = l;
    f.l5_right = r;
    return f;
}

// Runs selection for a single raw frame and returns the selection.
static OfflineSelection sel(const OfflineRawFrame &raw) { return select_offline_frame(raw); }

static std::vector<OfflineWarningEvent> non_verbose(std::vector<OfflineWarningEvent> evs) {
    evs.erase(std::remove_if(evs.begin(), evs.end(),
                             [](const OfflineWarningEvent &e) {
                                 return is_verbose_warning_code(e.code);
                             }),
              evs.end());
    return evs;
}

static const OfflineWarningEvent *find_code(const std::vector<OfflineWarningEvent> &evs,
                                            std::uint32_t code) {
    for (const auto &e : evs)
        if (e.code == code) return &e;
    return nullptr;
}

static std::string error_of(const std::function<void()> &fn) {
    try {
        fn();
    } catch (const std::exception &e) {
        return e.what();
    }
    return "<no error>";
}

int main() {
    // ---------------- selection ----------------
    {
        // 1. L2 T1 only.
        auto f = frame();
        f.l2 = {l2(2081, 1229, 2867)};
        auto s = sel(f);
        expect(s.frame.trim_source == OfflineTrimSource::L2 && s.frame.selected_tid == 1 &&
                   s.frame.selected_block_index == 0 && s.frame.selected_block_count == 1,
               "L2 T1 selects T1");
        expect(s.frame.trim.slope == 1229 && s.frame.trim.offset == 2867, "L2 T1 trim");
        expect(s.events.empty(), "L2 T1 no events", join(s.events));
        expect(s.frame.warning_mask == 0, "L2 T1 mask 0");
    }
    {
        // 2. Any L2 disables L8, even a neutral L2 with an L8 lift present.
        auto f = frame();
        f.l2 = {l2(2081)};
        f.l8 = {l8(1, 1229, 2867)};
        auto s = sel(f);
        expect(s.frame.trim_source == OfflineTrimSource::L2, "L2 neutral disables L8: source L2");
        expect(s.frame.trim.slope == 2048 && s.frame.trim.offset == 2048,
               "L2 neutral disables L8: neutral trim");
        expect(codes(non_verbose(s.events)).empty(), "L2 neutral+L8 non-verbose no events",
               join(s.events));
        auto v = s.events;
        expect(codes(v) == "12", "L2 neutral+L8 verbose L8_IGNORED_BY_L2", join(v));
    }
    {
        // 3. L2 T28 fallback; L8 ignored.
        auto f = frame();
        f.l2 = {l2(2851, 1229, 2867)};
        f.l8 = {l8(1, 1229, 2867)};
        auto s = sel(f);
        expect(s.frame.selected_tid == 28, "L2 T28 selected");
        auto nv = non_verbose(s.events);
        expect(codes(nv) == "2", "L2 T28 fallback code 2", join(nv));
        expect(nv.size() == 1 && nv[0].tid == 28 && nv[0].block_count == 1,
               "L2 T28 fallback fields");
    }
    {
        // 4. TID priority 1 > 28 > 49 regardless of order.
        auto f = frame();
        f.l2 = {l2(3079, 1229, 2867), l2(2851, 1638, 2458), l2(2081, 819, 3277)};
        auto s = sel(f);
        expect(s.frame.selected_tid == 1 && s.frame.selected_block_index == 2,
               "L2 priority T1 wins (last index)");
        expect(s.frame.trim.slope == 819 && s.frame.trim.offset == 3277, "L2 priority T1 trim");
        expect(non_verbose(s.events).empty(), "L2 priority no events", join(s.events));
    }
    {
        // 5. Duplicate T1: last wins.
        auto f = frame();
        f.l2 = {l2(2081, 1229, 2867), l2(2081)};
        auto s = sel(f);
        expect(s.frame.selected_block_index == 1, "L2 dup T1 last index");
        expect(s.frame.trim.slope == 2048 && s.frame.trim.offset == 2048, "L2 dup T1 last trim");
        auto nv = non_verbose(s.events);
        expect(codes(nv) == "4", "L2 dup T1 code 4", join(nv));
        expect(nv.size() == 1 && nv[0].tid == 1 && nv[0].block_count == 2,
               "L2 dup T1 fields");
    }
    {
        // 6. Duplicate T28 without T1.
        auto f = frame();
        f.l2 = {l2(2851, 1229, 2867), l2(2851, 1638, 2458)};
        auto s = sel(f);
        expect(s.frame.selected_tid == 28 && s.frame.selected_block_index == 1,
               "L2 dup T28 last");
        auto nv = non_verbose(s.events);
        expect(codes(nv) == "2,4", "L2 dup T28 codes 2,4", join(nv));
    }
    {
        // 7. Unknown L2 only -> neutral, L8 disabled.
        auto f = frame();
        f.l2 = {l2(2672, 1229, 2867)};
        f.l8 = {l8(1, 1229, 2867)};
        auto s = sel(f);
        expect(s.frame.trim_source == OfflineTrimSource::Neutral, "unknown L2 only neutral");
        expect(s.frame.trim.slope == 2048 && s.frame.trim.offset == 2048, "unknown L2 trim neutral");
        auto nv = non_verbose(s.events);
        expect(codes(nv) == "10", "unknown L2 only code 10", join(nv));
        expect(nv.size() == 1 && nv[0].tid == 0 && nv[0].block_count == 1 &&
                   nv[0].value0 == 2672,
               "unknown L2 only fields");
        expect(find_code(s.events, 12) != nullptr, "unknown L2 + L8 verbose code 12");
    }
    {
        // 8. Unknown L2 + T28: T28 wins, unknown warning still emitted.
        auto f = frame();
        f.l2 = {l2(2672, 1229, 2867), l2(2851, 1638, 2458)};
        auto s = sel(f);
        expect(s.frame.selected_tid == 28 && s.frame.trim.slope == 1638,
               "unknown+T28 uses T28");
        auto nv = non_verbose(s.events);
        expect(codes(nv) == "2,10", "unknown+T28 codes 2,10", join(nv));
        auto *u = find_code(s.events, 10);
        expect(u != nullptr && u->tid == 28 && u->block_count == 1 && u->value0 == 2672,
               "unknown+T28 code 10 fields");
    }
    {
        // 9. Unknown + duplicate T1 + duplicate T28 (non-selected, verbose).
        auto f = frame();
        f.l2 = {l2(2672), l2(2081, 1229, 2867), l2(2081), l2(2851), l2(2851)};
        auto s = sel(f);
        expect(s.frame.selected_tid == 1 && s.frame.selected_block_index == 2,
               "unknown+dup T1 selects last T1");
        auto nv = non_verbose(s.events);
        expect(codes(nv) == "4,10", "unknown+dup T1 non-verbose codes 4,10", join(nv));
        auto *n = find_code(s.events, 14);
        expect(n != nullptr && n->tid == 28 && n->block_count == 2,
               "non-selected T28 duplicate verbose code 14");
        auto *u = find_code(s.events, 10);
        expect(u != nullptr && u->tid == 1 && u->block_count == 1 && u->value0 == 2672,
               "unknown+dup T1 code 10 fields");
    }
    {
        // 10. L8 T1 single.
        auto f = frame();
        f.l8 = {l8(1, 1229, 2867)};
        auto s = sel(f);
        expect(s.frame.trim_source == OfflineTrimSource::L8 && s.frame.selected_tid == 1,
               "L8 T1 selected");
        expect(s.frame.trim.slope == 1229 && s.frame.trim.offset == 2867, "L8 T1 trim");
        auto nv = non_verbose(s.events);
        expect(codes(nv) == "6", "L8 T1 code 6", join(nv));
        expect(s.frame.warning_mask == (1u << 5), "L8 T1 mask bit 6");
    }
    {
        // 11. L8 T28 single.
        auto f = frame();
        f.l8 = {l8(28, 1229, 2867)};
        auto s = sel(f);
        expect(s.frame.selected_tid == 28 && s.frame.trim.slope == 1229, "L8 T28 selected");
        auto nv = non_verbose(s.events);
        expect(codes(nv) == "3,6", "L8 T28 codes 3,6", join(nv));
        auto *t = find_code(s.events, 3);
        expect(t != nullptr && t->tid == 28 && t->block_count == 1, "L8 T28 code 3 fields");
    }
    {
        // 12. L8 T16 single: trim still used (final decision A) + unknown warning.
        auto f = frame();
        f.l8 = {l8(16, 1229, 2867)};
        auto s = sel(f);
        expect(s.frame.trim_source == OfflineTrimSource::L8 && s.frame.selected_tid == 16 &&
                   s.frame.trim.slope == 1229,
               "L8 T16 trim used");
        auto nv = non_verbose(s.events);
        expect(codes(nv) == "3,6,11", "L8 T16 codes 3,6,11", join(nv));
        auto *u = find_code(s.events, 11);
        expect(u != nullptr && u->tid == 16 && u->block_count == 1, "L8 T16 code 11 fields");
    }
    {
        // 13. Multi L8: first TID locks, T28 first (unsorted bitstream order).
        auto f = frame();
        f.l8 = {l8(28, 1229, 2867), l8(1, 1638, 2458)};
        auto s = sel(f);
        expect(s.frame.selected_tid == 28 && s.frame.selected_block_index == 0 &&
                   s.frame.trim.slope == 1229,
               "multi L8 first T28 locks");
        auto nv = non_verbose(s.events);
        expect(codes(nv) == "3,6,8", "multi L8 first T28 codes 3,6,8", join(nv));
        auto *m = find_code(s.events, 8);
        expect(m != nullptr && m->tid == 28 && m->block_count == 2, "L8_MULTIPLE fields");
    }
    {
        // 14. Multi L8 [T1, T28, T1]: first T1, last T1 wins, duplicate T1.
        auto f = frame();
        f.l8 = {l8(1, 1638, 2458), l8(28, 1229, 2867), l8(1, 819, 3277)};
        auto s = sel(f);
        expect(s.frame.selected_tid == 1 && s.frame.selected_block_index == 2 &&
                   s.frame.trim.slope == 819,
               "multi L8 dup T1 last wins");
        auto nv = non_verbose(s.events);
        expect(codes(nv) == "5,6,8", "multi L8 dup T1 codes 5,6,8", join(nv));
        auto *d = find_code(s.events, 5);
        expect(d != nullptr && d->tid == 1 && d->block_count == 2, "L8_DUPLICATE fields");
    }
    {
        // 15. Non-selected duplicate T42 (verbose).
        auto f = frame();
        f.l8 = {l8(1), l8(42), l8(42)};
        auto s = sel(f);
        expect(s.frame.selected_tid == 1, "multi L8 T1 selected");
        auto nv = non_verbose(s.events);
        expect(codes(nv) == "6,8", "multi L8 non-verbose codes 6,8", join(nv));
        auto *n = find_code(s.events, 15);
        expect(n != nullptr && n->tid == 42 && n->block_count == 2,
               "L8_NONSELECTED_DUPLICATE fields");
        expect(find_code(s.events, 11) == nullptr,
               "L8_UNKNOWN_TID only for the selected first TID");
    }
    {
        // 16. No L2, no L8.
        auto f = frame();
        auto s = sel(f);
        expect(s.frame.trim_source == OfflineTrimSource::Neutral, "no trim neutral");
        auto nv = non_verbose(s.events);
        expect(codes(nv) == "7", "no trim code 7", join(nv));
        expect(s.frame.warning_mask == (1u << 6), "no trim mask bit 7");
    }
    {
        // 17. L8 extras mask and trim still used.
        auto f = frame();
        auto b = l8(1, 1229, 2867);
        b.target_mid_contrast = 2049;
        b.clip_trim = 2049;
        b.saturation_vector_field[0] = 129;
        b.hue_vector_field[0] = 129;
        f.l8 = {b};
        auto s = sel(f);
        expect(s.frame.trim_source == OfflineTrimSource::L8 && s.frame.trim.slope == 1229,
               "extras: trim still used");
        auto *e = find_code(s.events, 9);
        expect(e != nullptr && e->flags == 15 && e->tid == 0 && e->block_count == 0,
               "extras code 9 flags=15");
        expect(codes(non_verbose(s.events)) == "6", "extras non-verbose code 6");
    }

    // ---------------- timeline ----------------
    auto meta_frame = [&](std::uint16_t l2target, std::uint16_t l2slope, std::uint16_t l2off,
                          bool with_l8) {
        auto f = frame();
        if (l2target != 0) f.l2 = {l2(l2target, l2slope, l2off)};
        if (with_l8) f.l8 = {l8(1, 1638, 2458)};
        return f;
    };
    {
        // T1 short RPU: 1 RPU frame, video 3.
        auto f0 = with_l5(meta_frame(2081, 1229, 2867, false), 2, 2, 2, 2);
        OfflineTimelineOptions o;
        auto tl = build_offline_timeline({f0}, 3, o);
        expect(tl.frames.size() == 3 && tl.has_short_rpu && tl.short_rpu_padded_frames == 2 &&
                   tl.rpu_frames == 1 && tl.rpu_nals == 1,
               "short RPU shape");
        expect(tl.frames[0].trim.slope == 1229 && tl.frames[0].has_l5, "short RPU frame0");
        expect(tl.frames[1].trim.slope == 1229 && tl.frames[1].has_l5 &&
                   tl.frames[1].l5_top == 2 && tl.frames[1].frame_index == 1,
               "short RPU frame1 copies trim+L5");
        expect(tl.frames[2].trim.slope == 1229 && tl.frames[2].frame_index == 2,
               "short RPU frame2 copies");
        expect(tl.frames[1].warning_mask == warning_bit(DVT_WARN_SHORT_RPU),
               "short RPU padded mask only bit0");
        auto nv = non_verbose(tl.warnings);
        expect(codes(nv) == "1", "short RPU event only code 1", join(tl.warnings));
        auto *e = find_code(tl.warnings, 1);
        expect(e != nullptr && e->frame_index == 1 && e->frame_end == 2 && e->count == 2 &&
                   e->value0 == 3 && e->value1 == 1 && e->value2 == 2,
               "short RPU event fields");
    }
    {
        // No-DM inheritance.
        auto f0 = with_l5(meta_frame(2081, 1229, 2867, false), 1, 1, 1, 1);
        auto f1 = no_dm();
        OfflineTimelineOptions o;
        o.warning_mode.verbose = true;
        auto tl = build_offline_timeline({f0, f1}, 2, o);
        expect(tl.frames[1].trim_source == OfflineTrimSource::L2 &&
                   tl.frames[1].trim.slope == 1229 && tl.frames[1].has_l5 &&
                   tl.frames[1].l5_top == 1 && tl.frames[1].l1_avg_pq == 1229,
               "no-DM copies effective metadata");
        expect(tl.frames[1].warning_mask == warning_bit(DVT_WARN_NO_DM_INHERIT),
               "no-DM mask only bit12");
        expect(codes(tl.warnings) == "13", "no-DM verbose event 13", join(tl.warnings));
        expect(tl.frames[0].warning_mask == 0, "no-DM frame0 mask unaffected");
        // Non-verbose: no event.
        OfflineTimelineOptions o2;
        auto tl2 = build_offline_timeline({f0, f1}, 2, o2);
        expect(tl2.warnings.empty(), "no-DM non-verbose no events", join(tl2.warnings));
    }
    {
        // Compressed DM: base inherits, extension blocks local.
        auto f0 = with_l5(meta_frame(2081, 1229, 2867, false), 1, 1, 1, 1);
        f0.source_min_pq = 26;
        f0.source_max_pq = 3696;
        f0.source_diagonal = 42;
        f0.ycc_to_rgb_coef[0] = 9574;
        auto f1 = compressed();
        f1.l2 = {l2(2851, 1638, 2458)};
        f1.l8 = {l8(1, 1229, 2867)};
        OfflineTimelineOptions o;
        o.warning_mode.verbose = true;
        auto tl = build_offline_timeline({f0, f1}, 2, o);
        expect(tl.frames[1].source_min_pq == 26 && tl.frames[1].source_max_pq == 3696,
               "compressed base source inherits");
        expect(tl.frames[1].ycc_to_rgb_coef[0] == 9574, "compressed base matrix inherits");
        expect(!tl.frames[1].has_l5, "compressed L5 is local (not inherited)");
        expect(tl.frames[1].has_l1 && tl.frames[1].l1_avg_pq == 1229,
               "compressed L1 is local");
        expect(tl.frames[1].selected_tid == 28 && tl.frames[1].trim.slope == 1638,
               "compressed local L2 T28 selected");
        auto nv = non_verbose(tl.warnings);
        expect(codes(nv) == "2", "compressed T28 fallback code 2", join(tl.warnings));
        expect(find_code(tl.warnings, 12) != nullptr, "compressed L8 ignored verbose");
    }
    {
        // Long RPU: 2 NALs, 1 video frame -> tail ignored, no short warning.
        auto f0 = meta_frame(2081, 1229, 2867, false);
        auto f1 = meta_frame(2081, 2048, 2048, false);
        f1.parse_error = "parse error: corrupted tail";
        OfflineTimelineOptions o;
        auto tl = build_offline_timeline({f0, f1}, 1, o);
        expect(tl.frames.size() == 1 && !tl.has_short_rpu && tl.rpu_frames == 1 &&
                   tl.rpu_nals == 2,
               "long RPU shape");
        expect(tl.frames[0].trim.slope == 1229, "long RPU frame0");
        expect(tl.warnings.empty(), "long RPU no warnings", join(tl.warnings));
    }
    {
        // Parse error inside the active prefix is an error with the 1.1.0 text.
        auto f0 = meta_frame(2081, 1229, 2867, false);
        auto f1 = no_dm();
        f1.parse_error = "empty NAL";
        expect(error_of([&] { build_offline_timeline({f0, f1}, 2); }) ==
                   "RPU frame 1: empty NAL",
               "empty NAL error text");
    }
    {
        // Error texts.
        expect(error_of([] { build_offline_timeline({}, 1); }) ==
                   "RPU file is empty: no RPU frames found",
               "empty input error");
        expect(error_of([] { build_offline_timeline({no_dm()}, 1); }) ==
                   "RPU frame 0: no DM metadata and no previous frame to inherit",
               "first no-DM error");
        expect(error_of([] { build_offline_timeline({compressed()}, 1); }) ==
                   "RPU frame 0: compressed DM has no previous base metadata to inherit",
               "first compressed error");
        auto no_l1 = frame();
        no_l1.has_l1 = false;
        expect(error_of([&] { build_offline_timeline({no_l1}, 1); }) ==
                   "RPU frame 0: independent DM frame has no L1 metadata",
               "independent missing L1 error");
        auto f0 = meta_frame(2081, 1229, 2867, false);
        auto c = compressed();
        c.has_l1 = false;
        expect(error_of([&] { build_offline_timeline({f0, c}, 2); }) ==
                   "RPU frame 1: compressed DM frame has no L1 metadata",
               "compressed missing L1 error");
        expect(error_of([] { build_offline_timeline({no_dm()}, 0); }) ==
                   "RPU timeline: video_frames must be greater than zero",
               "video_frames=0 error");
    }
    {
        // Warning modes: per-frame, verbose, none, aggregate grouping.
        // Frame 0: L2 T28 + L8 (fallback + L8 ignored); frame 1: same; frame 2: no trim.
        auto f0 = meta_frame(2851, 1229, 2867, true);
        auto f1 = meta_frame(2851, 1229, 2867, true);
        auto f2 = frame();
        OfflineTimelineOptions o;
        auto agg = build_offline_timeline({f0, f1, f2}, 3, o);
        // Non-verbose aggregate: code 2 count 2 frames 0..1; code 7 count 1 frame 2.
        auto *c2 = find_code(agg.warnings, 2);
        auto *c7 = find_code(agg.warnings, 7);
        expect(c2 != nullptr && c2->count == 2 && c2->frame_index == 0 &&
                   c2->frame_end == 1,
               "aggregate code 2 count/range");
        expect(c7 != nullptr && c7->count == 1 && c7->frame_index == 2,
               "aggregate code 7 count/range");
        expect(codes(agg.warnings) == "2,7", "aggregate codes 2,7", join(agg.warnings));

        o.warning_mode.verbose = true;
        auto verb = build_offline_timeline({f0, f1, f2}, 3, o);
        expect(codes(verb.warnings) == "2,12,7", "verbose aggregate codes 2,12,7",
               join(verb.warnings));
        auto *c12 = find_code(verb.warnings, 12);
        expect(c12 != nullptr && c12->count == 2 && c12->frame_index == 0 &&
                   c12->frame_end == 1,
               "verbose code 12 aggregate");

        OfflineTimelineOptions pf;
        pf.warning_mode.per_frame = true;
        auto pftl = build_offline_timeline({f0, f1, f2}, 3, pf);
        expect(codes(pftl.warnings) == "2,2,7", "per-frame codes 2,2,7", join(pftl.warnings));
        for (const auto &e : pftl.warnings) {
            expect(e.count == 1 && e.frame_index == e.frame_end, "per-frame count/frame");
        }

        OfflineTimelineOptions none;
        none.warning_mode.none = true;
        auto nontl = build_offline_timeline({f0, f1, f2}, 3, none);
        expect(nontl.warnings.empty(), "none mode no events");
        expect(nontl.frames[0].warning_mask ==
                   (warning_bit(DVT_WARN_L2_TID_FALLBACK) | warning_bit(DVT_WARN_L8_IGNORED_BY_L2)),
               "none mode mask still computed");
    }
    {
        // Per-frame event cap + TRUNCATED.  L8 [T16, T16] yields five
        // non-verbose events: 3, 5, 6, 8, 11 (sorted by code).
        auto f0 = frame();
        f0.l8 = {l8(16, 1229, 2867), l8(16, 1638, 2458)};
        OfflineTimelineOptions o;
        o.warning_mode.per_frame = true;
        o.per_frame_event_cap = 2;
        auto tl = build_offline_timeline({f0}, 1, o);
        expect(codes(tl.warnings) == "3,5,16", "cap: first 2 events + TRUNCATED",
               join(tl.warnings));
        auto *t = find_code(tl.warnings, 16);
        expect(t != nullptr && t->value0 == 2 && t->count == 3 && t->frame_index == 0 &&
                   t->frame_end == 0,
               "TRUNCATED fields");
        expect(tl.per_frame_events_suppressed == 3, "TRUNCATED suppressed count");
        expect(tl.warnings.back().code == 16, "TRUNCATED last");
        // Unlimited cap (0) emits all five.
        OfflineTimelineOptions o2;
        o2.warning_mode.per_frame = true;
        o2.per_frame_event_cap = 0;
        auto tl2 = build_offline_timeline({f0}, 1, o2);
        expect(codes(tl2.warnings) == "3,5,6,8,11", "cap 0 emits all", join(tl2.warnings));
    }
    {
        // Message spot checks.
        OfflineWarningEvent e;
        e.code = DVT_WARN_L2_UNKNOWN_TARGET;
        e.tid = 0;
        e.value0 = 1787;
        e.count = 1;
        expect(format_warning_message(e).find("unknown target_max_pq=1787") != std::string::npos &&
                   format_warning_message(e).find("neutral trim") != std::string::npos,
               "msg 10 neutral variant");
        e.tid = 28;
        expect(format_warning_message(e).find("using known L2 TID28 trim") != std::string::npos,
               "msg 10 known variant");
        OfflineWarningEvent e11;
        e11.code = DVT_WARN_L8_UNKNOWN_TID;
        e11.tid = 16;
        e11.count = 1;
        expect(format_warning_message(e11).find("using its L8 trim") != std::string::npos,
               "msg 11 uses its L8 trim");
        OfflineWarningEvent es;
        es.code = DVT_WARN_SHORT_RPU;
        es.value0 = 5;
        es.value1 = 2;
        es.value2 = 3;
        expect(format_warning_message(es) ==
                   "RPU shorter than video: video frames=5, RPU frames=2, padded frames=3",
               "msg 1 short RPU");
    }

    std::printf("meta_probe: %d passed, %d failed\n", g_pass, g_fail);
    for (const auto &f : g_failures) std::printf("  failed: %s\n", f.c_str());
    return g_fail == 0 ? 0 : 1;
}
