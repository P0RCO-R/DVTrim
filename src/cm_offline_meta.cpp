#include "cm_offline_meta.hpp"

#include <algorithm>
#include <cstdio>
#include <map>
#include <stdexcept>
#include <tuple>
#include <utility>

namespace dvtrim::offline {

namespace {

OfflineTrim neutral_trim() { return OfflineTrim{}; }

OfflineTrim trim_from_l2(const OfflineL2Block &b) {
    OfflineTrim t;
    t.slope = b.trim_slope;
    t.offset = b.trim_offset;
    t.power = b.trim_power;
    t.chroma_weight = b.trim_chroma_weight;
    t.saturation_gain = b.trim_saturation_gain;
    t.ms_weight = b.ms_weight;
    return t;
}

OfflineTrim trim_from_l8(const OfflineL8Block &b) {
    OfflineTrim t;
    t.slope = b.trim_slope;
    t.offset = b.trim_offset;
    t.power = b.trim_power;
    t.chroma_weight = b.trim_chroma_weight;
    t.saturation_gain = b.trim_saturation_gain;
    t.ms_weight = static_cast<std::int32_t>(b.ms_weight);  // 12-bit unsigned, 1:1
    return t;
}

OfflineWarningEvent make_frame_event(std::uint32_t code, std::uint64_t frame,
                                     std::uint32_t tid = 0,
                                     std::uint32_t block_count = 0,
                                     std::uint64_t value0 = 0,
                                     std::uint64_t value1 = 0,
                                     std::uint64_t value2 = 0,
                                     std::uint32_t flags = 0) {
    OfflineWarningEvent ev;
    ev.code = code;
    ev.flags = flags;
    ev.frame_index = frame;
    ev.frame_end = frame;
    ev.tid = tid;
    ev.block_count = block_count;
    ev.count = 1;
    ev.value0 = value0;
    ev.value1 = value1;
    ev.value2 = value2;
    return ev;
}

std::string frame_prefix(std::size_t frame_index) {
    return "RPU frame " + std::to_string(frame_index) + ": ";
}

bool event_less(const OfflineWarningEvent &a, const OfflineWarningEvent &b) {
    return std::tie(a.code, a.tid, a.flags, a.block_count, a.value0, a.value1, a.value2) <
           std::tie(b.code, b.tid, b.flags, b.block_count, b.value0, b.value1, b.value2);
}

bool output_less(const OfflineWarningEvent &a, const OfflineWarningEvent &b) {
    return std::tie(a.frame_index, a.code, a.tid, a.flags, a.block_count, a.value0) <
           std::tie(b.frame_index, b.code, b.tid, b.flags, b.block_count, b.value0);
}

// Group key for aggregate mode: (code, tid, flags, block_count, value0).
struct GroupKey {
    std::uint32_t code;
    std::uint32_t tid;
    std::uint32_t flags;
    std::uint32_t block_count;
    std::uint64_t value0;
    bool operator<(const GroupKey &o) const {
        return std::tie(code, tid, flags, block_count, value0) <
               std::tie(o.code, o.tid, o.flags, o.block_count, o.value0);
    }
};

struct Group {
    std::uint64_t first = 0;
    std::uint64_t last = 0;
    std::uint64_t count = 0;
    OfflineWarningEvent tmpl;
};

}  // namespace

std::uint32_t l8_extras_flags(const OfflineL8Block &block) {
    std::uint32_t flags = 0;
    if (block.target_mid_contrast != kNeutralTrim12) flags |= 1u;
    if (block.clip_trim != kNeutralTrim12) flags |= 2u;
    for (std::uint8_t v : block.saturation_vector_field) {
        if (v != kNeutralVec) {
            flags |= 4u;
            break;
        }
    }
    for (std::uint8_t v : block.hue_vector_field) {
        if (v != kNeutralVec) {
            flags |= 8u;
            break;
        }
    }
    return flags;
}

OfflineSelection select_offline_frame(const OfflineRawFrame &raw,
                                      const OfflineSelectOptions &options) {
    OfflineSelection out;
    OfflineFrameMeta &f = out.frame;

    // Base fields (already inheritance-resolved by the timeline).
    f.frame_index = raw.frame_index;
    f.has_l1 = raw.has_l1;
    f.l1_min_pq = raw.l1_min_pq;
    f.l1_avg_pq = raw.l1_avg_pq;
    f.l1_max_pq = raw.l1_max_pq;
    f.has_l5 = raw.has_l5;
    f.l5_top = raw.l5_top;
    f.l5_bottom = raw.l5_bottom;
    f.l5_left = raw.l5_left;
    f.l5_right = raw.l5_right;
    f.source_min_pq = raw.source_min_pq;
    f.source_max_pq = raw.source_max_pq;
    f.source_diagonal = raw.source_diagonal;
    f.ycc_to_rgb_coef = raw.ycc_to_rgb_coef;
    f.ycc_to_rgb_offset = raw.ycc_to_rgb_offset;
    f.rgb_to_lms_coef = raw.rgb_to_lms_coef;

    f.l2_block_count = static_cast<std::uint32_t>(raw.l2.size());
    f.l8_block_count = static_cast<std::uint32_t>(raw.l8.size());
    f.trim = neutral_trim();
    f.trim_source = OfflineTrimSource::Neutral;
    f.selected_tid = 0;
    f.selected_block_index = kNoBlockIndex;
    f.selected_block_count = 0;

    auto add = [&](std::uint32_t code, std::uint32_t tid = 0, std::uint32_t block_count = 0,
                   std::uint64_t value0 = 0, std::uint64_t value1 = 0,
                   std::uint64_t value2 = 0, std::uint32_t flags = 0) {
        f.warning_mask |= warning_bit(code);
        if (!options.collect_events) return;
        if (!options.include_verbose && is_verbose_warning_code(code)) return;
        out.events.push_back(
            make_frame_event(code, raw.frame_index, tid, block_count, value0, value1, value2, flags));
    };

    if (!raw.l2.empty()) {
        // 1) L2 present: L8 is disabled for this frame, even if all L2 targets
        //    are unknown or the trims are neutral.
        static constexpr std::uint16_t kPriorityTargets[3] = {kL2TargetPqTid1, kL2TargetPqTid28,
                                                              kL2TargetPqTid49};
        static constexpr std::uint8_t kPriorityTids[3] = {1, 28, 49};

        bool have_unknown = false;
        std::uint16_t first_unknown = 0;
        std::uint32_t unknown_count = 0;
        for (const OfflineL2Block &b : raw.l2) {
            if (!is_known_l2_target(b.target_max_pq)) {
                if (!have_unknown) {
                    have_unknown = true;
                    first_unknown = b.target_max_pq;
                }
                ++unknown_count;
            }
        }

        // Per-known-TID counts and last index.
        std::uint32_t known_count[3] = {0, 0, 0};
        std::uint32_t known_last[3] = {kNoBlockIndex, kNoBlockIndex, kNoBlockIndex};
        for (std::size_t i = 0; i < raw.l2.size(); ++i) {
            const std::uint16_t t = raw.l2[i].target_max_pq;
            for (int k = 0; k < 3; ++k) {
                if (t == kPriorityTargets[k]) {
                    ++known_count[k];
                    known_last[k] = static_cast<std::uint32_t>(i);
                }
            }
        }

        int chosen = -1;
        for (int k = 0; k < 3; ++k) {
            if (known_last[k] != kNoBlockIndex) {
                chosen = k;
                break;
            }
        }

        if (chosen >= 0) {
            const std::uint32_t idx = known_last[chosen];
            const std::uint32_t cnt = known_count[chosen];
            const std::uint8_t tid = kPriorityTids[chosen];
            f.trim = trim_from_l2(raw.l2[idx]);
            f.trim_source = OfflineTrimSource::L2;
            f.selected_tid = tid;
            f.selected_block_index = idx;
            f.selected_block_count = cnt;
            if (cnt > 1) add(DVT_WARN_L2_DUPLICATE, tid, cnt);
            if (tid != 1) add(DVT_WARN_L2_TID_FALLBACK, tid, cnt);
        } else {
            // Only unknown targets: neutral trim; L8 stays disabled.
            f.trim = neutral_trim();
            f.trim_source = OfflineTrimSource::Neutral;
            f.selected_tid = 0;
            f.selected_block_index = kNoBlockIndex;
            f.selected_block_count = 0;
        }

        // Any non-whitelisted target triggers this warning, even when a known
        // target wins.  tid carries the selected known TID (0 when neutral) so
        // aggregation and the message are unambiguous.
        if (have_unknown) {
            add(DVT_WARN_L2_UNKNOWN_TARGET, chosen >= 0 ? static_cast<std::uint32_t>(f.selected_tid) : 0u,
                unknown_count, first_unknown);
        }
        // Verbose: L8 blocks present but ignored because L2 exists.
        if (!raw.l8.empty()) add(DVT_WARN_L8_IGNORED_BY_L2);
        // Verbose: duplicates of known TIDs that were not selected.
        for (int k = 0; k < 3; ++k) {
            if (known_count[k] > 1 && k != chosen) {
                add(DVT_WARN_L2_NONSELECTED_DUPLICATE, kPriorityTids[k], known_count[k]);
            }
        }
    } else if (!raw.l8.empty()) {
        // 2) No L2: L8 fallback.  The TID of the first L8 block in RPU order
        //    locks the selection; the last block with that TID wins; the 6 trim
        //    fields are used for ANY TID.
        const std::uint8_t first_tid = raw.l8.front().target_display_index;
        if (raw.l8.size() > 1) {
            add(DVT_WARN_L8_MULTIPLE, first_tid, static_cast<std::uint32_t>(raw.l8.size()));
        }

        std::uint32_t idx = kNoBlockIndex;
        std::uint32_t cnt = 0;
        std::map<std::uint8_t, std::uint32_t> tid_counts;
        for (std::size_t i = 0; i < raw.l8.size(); ++i) {
            const std::uint8_t tid = raw.l8[i].target_display_index;
            ++tid_counts[tid];
            if (tid == first_tid) {
                idx = static_cast<std::uint32_t>(i);
                ++cnt;
            }
        }

        // idx is always valid: the first block matches first_tid.
        f.trim = trim_from_l8(raw.l8[idx]);
        f.trim_source = OfflineTrimSource::L8;
        f.selected_tid = first_tid;
        f.selected_block_index = idx;
        f.selected_block_count = cnt;

        add(DVT_WARN_L8_FALLBACK, first_tid, 0);
        if (first_tid != 1) add(DVT_WARN_L8_TID_FALLBACK, first_tid, cnt);
        if (!is_known_l8_tid(first_tid)) {
            // Informational only: the trim is still used (final decision A).
            add(DVT_WARN_L8_UNKNOWN_TID, first_tid, cnt);
        }
        if (cnt > 1) add(DVT_WARN_L8_DUPLICATE, first_tid, cnt);

        const std::uint32_t extras = l8_extras_flags(raw.l8[idx]);
        if (extras != 0) add(DVT_WARN_L8_EXTRAS_IGNORED, 0, 0, 0, 0, 0, extras);

        for (const auto &entry : tid_counts) {
            if (entry.first != first_tid && entry.second > 1) {
                add(DVT_WARN_L8_NONSELECTED_DUPLICATE, entry.first, entry.second);
            }
        }
    } else {
        // 3) No L2 and no L8.
        add(DVT_WARN_NEUTRAL_NO_TRIM);
    }

    // Deterministic per-frame order; warning_mask was already accumulated.
    std::stable_sort(out.events.begin(), out.events.end(), event_less);
    if (options.format_messages) {
        for (OfflineWarningEvent &ev : out.events) ev.message = format_warning_message(ev);
    }
    return out;
}

// ---------------------------------------------------------------------------
// Message templates (P1_design.md §2.7.2, plus the two variants required by
// the final decision; see the header comment).
// ---------------------------------------------------------------------------

std::string format_warning_message(const OfflineWarningEvent &ev) {
    char buf[512];
    const unsigned long long fi = static_cast<unsigned long long>(ev.frame_index);
    const unsigned long long fe = static_cast<unsigned long long>(ev.frame_end);
    const unsigned long long cnt = static_cast<unsigned long long>(ev.count);
    const unsigned int tid = static_cast<unsigned int>(ev.tid);
    const unsigned int bc = static_cast<unsigned int>(ev.block_count);
    const unsigned long long v0 = static_cast<unsigned long long>(ev.value0);
    const unsigned long long v1 = static_cast<unsigned long long>(ev.value1);
    const unsigned long long v2 = static_cast<unsigned long long>(ev.value2);
    const unsigned int flags = static_cast<unsigned int>(ev.flags);

    switch (ev.code) {
        case DVT_WARN_SHORT_RPU:
            std::snprintf(buf, sizeof buf,
                          "RPU shorter than video: video frames=%llu, RPU frames=%llu, padded frames=%llu",
                          v0, v1, v2);
            break;
        case DVT_WARN_L2_TID_FALLBACK:
            std::snprintf(buf, sizeof buf,
                          "target 1: no L2 TID1 block; using L2 TID%u trim in %llu frame(s) "
                          "(frames %llu..%llu)",
                          tid, cnt, fi, fe);
            break;
        case DVT_WARN_L8_TID_FALLBACK:
            std::snprintf(buf, sizeof buf,
                          "target 1: using L8 TID%u fallback trim in %llu frame(s) (frames %llu..%llu)",
                          tid, cnt, fi, fe);
            break;
        case DVT_WARN_L2_DUPLICATE:
            std::snprintf(buf, sizeof buf,
                          "target 1: duplicate L2 TID%u blocks (%u); last block wins in %llu frame(s) "
                          "(frames %llu..%llu)",
                          tid, bc, cnt, fi, fe);
            break;
        case DVT_WARN_L8_DUPLICATE:
            std::snprintf(buf, sizeof buf,
                          "target 1: duplicate L8 TID%u blocks (%u); last block wins in %llu frame(s) "
                          "(frames %llu..%llu)",
                          tid, bc, cnt, fi, fe);
            break;
        case DVT_WARN_L8_FALLBACK:
            std::snprintf(buf, sizeof buf,
                          "target 1: frame(s) have no L2 block; using L8 TID%u fallback in %llu frame(s) "
                          "(frames %llu..%llu)",
                          tid, cnt, fi, fe);
            break;
        case DVT_WARN_NEUTRAL_NO_TRIM:
            std::snprintf(buf, sizeof buf,
                          "target 1: frame(s) have no L2 or L8 block; using neutral trim in %llu frame(s) "
                          "(frames %llu..%llu)",
                          cnt, fi, fe);
            break;
        case DVT_WARN_L8_MULTIPLE:
            std::snprintf(buf, sizeof buf,
                          "target 1: multiple L8 blocks (%u); first L8 TID%u locks the selection in "
                          "%llu frame(s) (frames %llu..%llu)",
                          bc, tid, cnt, fi, fe);
            break;
        case DVT_WARN_L8_EXTRAS_IGNORED:
            std::snprintf(buf, sizeof buf,
                          "target 1: L8 mid/clip/vectors are ignored in CM2.9 fallback (flags=0x%x) in "
                          "%llu frame(s) (frames %llu..%llu)",
                          flags, cnt, fi, fe);
            break;
        case DVT_WARN_L2_UNKNOWN_TARGET:
            if (tid == 0) {
                std::snprintf(buf, sizeof buf,
                              "target 1: L2 block(s) with unknown target_max_pq=%u; no usable L2 "
                              "TID1/28/49; using neutral trim in %llu frame(s) (frames %llu..%llu)",
                              static_cast<unsigned int>(ev.value0), cnt, fi, fe);
            } else {
                // Final decision: known target wins even when unknown targets
                // exist.  The design template's "using neutral trim" would be
                // wrong here, so a variant is used.
                std::snprintf(buf, sizeof buf,
                              "target 1: L2 block(s) with unknown target_max_pq=%u ignored; using known "
                              "L2 TID%u trim in %llu frame(s) (frames %llu..%llu)",
                              static_cast<unsigned int>(ev.value0), tid, cnt, fi, fe);
            }
            break;
        case DVT_WARN_L8_UNKNOWN_TID:
            // Final decision A: the unknown TID's trim is still used.
            std::snprintf(buf, sizeof buf,
                          "target 1: first L8 block has unknown TID=%u; using its L8 trim in %llu "
                          "frame(s) (frames %llu..%llu)",
                          tid, cnt, fi, fe);
            break;
        case DVT_WARN_L8_IGNORED_BY_L2:
            std::snprintf(buf, sizeof buf,
                          "target 1: L8 blocks ignored because L2 is present in %llu frame(s) "
                          "(frames %llu..%llu)",
                          cnt, fi, fe);
            break;
        case DVT_WARN_NO_DM_INHERIT:
            std::snprintf(buf, sizeof buf,
                          "RPU frame(s) without DM metadata inherit the previous frame in %llu frame(s) "
                          "(frames %llu..%llu)",
                          cnt, fi, fe);
            break;
        case DVT_WARN_L2_NONSELECTED_DUPLICATE:
            std::snprintf(buf, sizeof buf,
                          "target 1: non-selected L2 TID%u has duplicate blocks (%u) in %llu frame(s) "
                          "(frames %llu..%llu)",
                          tid, bc, cnt, fi, fe);
            break;
        case DVT_WARN_L8_NONSELECTED_DUPLICATE:
            std::snprintf(buf, sizeof buf,
                          "target 1: non-selected L8 TID%u has duplicate blocks (%u) in %llu frame(s) "
                          "(frames %llu..%llu)",
                          tid, bc, cnt, fi, fe);
            break;
        case DVT_WARN_TRUNCATED:
            std::snprintf(buf, sizeof buf,
                          "warning event limit reached (%llu); further per-frame warnings suppressed",
                          v0);
            break;
        default:
            std::snprintf(buf, sizeof buf, "unknown warning code %u", static_cast<unsigned int>(ev.code));
            break;
    }
    return std::string(buf);
}

// ---------------------------------------------------------------------------
// Timeline
// ---------------------------------------------------------------------------

namespace {

OfflineRawFrame resolve_compressed(const OfflineRawFrame &raw, const OfflineFrameMeta &prev,
                                   std::uint32_t frame_index) {
    OfflineRawFrame r = raw;
    r.frame_index = frame_index;
    // Base (source PQ/diagonal + matrices) inherits from the previous resolved
    // frame; extension blocks (L1/L2/L5/L8) stay local to this frame.
    r.source_min_pq = prev.source_min_pq;
    r.source_max_pq = prev.source_max_pq;
    r.source_diagonal = prev.source_diagonal;
    r.ycc_to_rgb_coef = prev.ycc_to_rgb_coef;
    r.ycc_to_rgb_offset = prev.ycc_to_rgb_offset;
    r.rgb_to_lms_coef = prev.rgb_to_lms_coef;
    return r;
}

}  // namespace

OfflineTimeline build_offline_timeline(const std::vector<OfflineRawFrame> &rpu_frames,
                                       std::uint64_t video_frames,
                                       const OfflineTimelineOptions &options) {
    if (video_frames == 0) {
        throw std::runtime_error("RPU timeline: video_frames must be greater than zero");
    }
    if (rpu_frames.empty()) {
        throw std::runtime_error("RPU file is empty: no RPU frames found");
    }

    OfflineTimeline tl;
    tl.video_frames = video_frames;
    tl.rpu_nals = rpu_frames.size();
    tl.rpu_frames = std::min<std::uint64_t>(rpu_frames.size(), video_frames);

    const std::uint64_t active = tl.rpu_frames;
    tl.frames.reserve(static_cast<std::size_t>(video_frames));

    const bool collect = !options.warning_mode.none;
    const bool per_frame = options.warning_mode.per_frame;
    const bool verbose = options.warning_mode.verbose;
    OfflineSelectOptions select_options;
    select_options.collect_events = collect;
    select_options.include_verbose = verbose;
    select_options.format_messages = false;

    // Aggregate mode updates one group per event as frames are resolved; the
    // per-frame mode writes events directly and only counts suppressed ones
    // once the cap is reached.  No mode keeps all per-frame events or formats
    // messages for events it will not deliver.
    std::map<GroupKey, Group> groups;
    std::uint64_t emitted = 0;
    std::uint64_t suppressed = 0;
    std::uint64_t first_suppressed = 0;
    std::uint64_t last_suppressed = 0;
    auto handle_event = [&](OfflineWarningEvent ev) {
        if (per_frame) {
            const std::uint64_t cap = options.per_frame_event_cap;
            if (cap != 0 && emitted >= cap) {
                if (suppressed == 0) first_suppressed = ev.frame_index;
                last_suppressed = ev.frame_end;
                ++suppressed;
                return;
            }
            ev.count = 1;
            ev.message = format_warning_message(ev);
            tl.warnings.push_back(std::move(ev));
            ++emitted;
            return;
        }
        const GroupKey key{ev.code, ev.tid, ev.flags, ev.block_count, ev.value0};
        auto it = groups.find(key);
        if (it == groups.end()) {
            Group g;
            g.first = ev.frame_index;
            g.last = ev.frame_end;
            g.count = 1;
            g.tmpl = std::move(ev);
            groups.emplace(key, std::move(g));
        } else {
            it->second.last = ev.frame_end;
            ++it->second.count;
        }
    };

    bool have_prev = false;
    for (std::uint64_t k = 0; k < active; ++k) {
        const OfflineRawFrame &raw = rpu_frames[static_cast<std::size_t>(k)];
        if (!raw.parse_error.empty()) {
            throw std::runtime_error(frame_prefix(static_cast<std::size_t>(k)) + raw.parse_error);
        }

        if (!raw.has_dm) {
            // Normative no-DM inheritance: reuse the previous fully resolved
            // frame (base + L1/L5 + selected trim).  No re-selection and no new
            // metadata warnings; only the verbose NO_DM_INHERIT condition.
            if (!have_prev) {
                throw std::runtime_error(
                    frame_prefix(static_cast<std::size_t>(k)) +
                    "no DM metadata and no previous frame to inherit");
            }
            OfflineFrameMeta meta = tl.frames.back();
            meta.frame_index = static_cast<std::uint32_t>(k);
            meta.warning_mask = warning_bit(DVT_WARN_NO_DM_INHERIT);
            tl.frames.push_back(meta);

            if (collect && verbose) {
                handle_event(make_frame_event(DVT_WARN_NO_DM_INHERIT, k, 0, 0));
            }
        } else if (!raw.dm_compressed) {
            // Independent DM: base and extension blocks are local.
            if (!raw.has_l1) {
                throw std::runtime_error(frame_prefix(static_cast<std::size_t>(k)) +
                                         "independent DM frame has no L1 metadata");
            }
            OfflineRawFrame resolved = raw;
            resolved.frame_index = static_cast<std::uint32_t>(k);
            OfflineSelection sel = select_offline_frame(resolved, select_options);
            tl.frames.push_back(sel.frame);
            for (OfflineWarningEvent &ev : sel.events) handle_event(std::move(ev));
        } else {
            // Compressed DM: base inherits, extension blocks are local.
            if (!have_prev) {
                throw std::runtime_error(
                    frame_prefix(static_cast<std::size_t>(k)) +
                    "compressed DM has no previous base metadata to inherit");
            }
            if (!raw.has_l1) {
                throw std::runtime_error(frame_prefix(static_cast<std::size_t>(k)) +
                                         "compressed DM frame has no L1 metadata");
            }
            OfflineRawFrame resolved =
                resolve_compressed(raw, tl.frames.back(), static_cast<std::uint32_t>(k));
            OfflineSelection sel = select_offline_frame(resolved, select_options);
            tl.frames.push_back(sel.frame);
            for (OfflineWarningEvent &ev : sel.events) handle_event(std::move(ev));
        }
        have_prev = true;
    }

    // Short RPU: copy the last resolved frame to the tail; no re-selection, no
    // extra metadata warnings.  Padded frames carry only the SHORT_RPU mask bit.
    bool have_short = false;
    OfflineWarningEvent short_event;
    if (video_frames > active) {
        const OfflineFrameMeta &last = tl.frames.back();
        for (std::uint64_t k = active; k < video_frames; ++k) {
            OfflineFrameMeta meta = last;
            meta.frame_index = static_cast<std::uint32_t>(k);
            meta.warning_mask = warning_bit(DVT_WARN_SHORT_RPU);
            tl.frames.push_back(meta);
        }
        tl.has_short_rpu = true;
        tl.short_rpu_padded_frames = video_frames - active;

        have_short = true;
        short_event.code = DVT_WARN_SHORT_RPU;
        short_event.frame_index = active;
        short_event.frame_end = video_frames - 1;
        short_event.tid = 0;
        short_event.block_count = 0;
        short_event.count = video_frames - active;
        short_event.value0 = video_frames;
        short_event.value1 = active;
        short_event.value2 = video_frames - active;
    }

    if (options.warning_mode.none) {
        // No events at all, including SHORT_RPU.  Frames/masks are unaffected.
        return tl;
    }

    if (per_frame) {
        const std::uint64_t cap = options.per_frame_event_cap;
        tl.per_frame_events_suppressed = suppressed;
        if (suppressed > 0) {
            OfflineWarningEvent trunc;
            trunc.code = DVT_WARN_TRUNCATED;
            trunc.frame_index = first_suppressed;
            trunc.frame_end = last_suppressed;
            trunc.count = suppressed;
            trunc.value0 = cap;
            trunc.message = format_warning_message(trunc);
            tl.warnings.push_back(std::move(trunc));
        }
        if (have_short) {
            short_event.message = format_warning_message(short_event);
            tl.warnings.push_back(std::move(short_event));
        }
        return tl;
    }

    // Aggregate mode: materialise groups and the short-RPU event only now.
    std::vector<OfflineWarningEvent> out;
    out.reserve(groups.size() + (have_short ? 1u : 0u));
    for (const auto &entry : groups) {
        OfflineWarningEvent ev = entry.second.tmpl;
        ev.frame_index = entry.second.first;
        ev.frame_end = entry.second.last;
        ev.count = entry.second.count;
        ev.message = format_warning_message(ev);
        out.push_back(std::move(ev));
    }
    if (have_short) {
        short_event.message = format_warning_message(short_event);
        out.push_back(std::move(short_event));
    }
    std::stable_sort(out.begin(), out.end(), output_less);
    tl.warnings = std::move(out);
    return tl;
}

OfflineTimelineBuildResult try_build_offline_timeline(
    const std::vector<OfflineRawFrame> &rpu_frames, std::uint64_t video_frames,
    const OfflineTimelineOptions &options) noexcept {
    OfflineTimelineBuildResult result;
    try {
        result.timeline = build_offline_timeline(rpu_frames, video_frames, options);
        result.ok = true;
    } catch (const std::exception &e) {
        result.ok = false;
        result.error = e.what();
    } catch (...) {
        result.ok = false;
        result.error = "unknown error while building the offline timeline";
    }
    return result;
}

void dispatch_offline_warnings(const std::vector<OfflineWarningEvent> &warnings,
                               dvt_warning_fn2 warn, void *warn_user) {
    if (warn == nullptr) return;
    for (const OfflineWarningEvent &ev : warnings) {
        std::string message = ev.message.empty() ? format_warning_message(ev) : ev.message;
        dvt_warning_event c{};
        c.code = ev.code;
        c.flags = ev.flags;
        c.frame_index = ev.frame_index;
        c.frame_end = ev.frame_end;
        c.tid = ev.tid;
        c.block_count = ev.block_count;
        c.count = ev.count;
        c.value0 = ev.value0;
        c.value1 = ev.value1;
        c.value2 = ev.value2;
        c.message = message.c_str();
        try {
            warn(warn_user, &c);
        } catch (...) {
            // A C++ exception must not cross the C ABI; keep delivering the
            // remaining events.
        }
    }
}

}  // namespace dvtrim::offline
