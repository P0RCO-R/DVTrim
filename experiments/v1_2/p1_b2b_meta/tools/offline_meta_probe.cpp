// P1-B2b probe: parse one RPU file with the bridge v2 staticlib and dump the
// raw frames, the offline timeline/selection and the warning events for every
// warning mode as JSON.  Used by scripts/compare_corpus.py.
//
// Usage: offline_meta_probe <rpu_file> [video_frames] [--create-ex MODE]
//   MODE = aggregate | per-frame | verbose | per-frame-verbose | none
// video_frames defaults to the number of RPU NALs (no padding).
// --create-ex additionally runs prototype_create_ex() + WarningCollector and
// prints the ABI-level events (status/error/events).

#include "json_helpers.hpp"
#include "offline_meta.hpp"
#include "offline_rpu.hpp"
#include "warning_collector.hpp"

#include <cstdlib>
#include <iostream>
#include <string>
#include <vector>

using namespace dvtrim::offline;
using namespace dvtjson;

namespace {

std::string trim_source_name(OfflineTrimSource s) {
    switch (s) {
        case OfflineTrimSource::Neutral: return "Neutral";
        case OfflineTrimSource::L2: return "L2";
        case OfflineTrimSource::L8: return "L8";
    }
    return "?";
}

std::string trim_json(const OfflineTrim &t) {
    return object({{"slope", num(t.slope)},
                   {"offset", num(t.offset)},
                   {"power", num(t.power)},
                   {"chroma_weight", num(t.chroma_weight)},
                   {"saturation_gain", num(t.saturation_gain)},
                   {"ms_weight", num(t.ms_weight)}});
}

std::string l2_json(const OfflineL2Block &b) {
    return object({{"target_max_pq", num(b.target_max_pq)},
                   {"trim_slope", num(b.trim_slope)},
                   {"trim_offset", num(b.trim_offset)},
                   {"trim_power", num(b.trim_power)},
                   {"trim_chroma_weight", num(b.trim_chroma_weight)},
                   {"trim_saturation_gain", num(b.trim_saturation_gain)},
                   {"ms_weight", num(b.ms_weight)}});
}

std::string l8_json(const OfflineL8Block &b) {
    std::vector<std::string> sat, hue;
    for (std::uint8_t v : b.saturation_vector_field) sat.push_back(num(v));
    for (std::uint8_t v : b.hue_vector_field) hue.push_back(num(v));
    return object({{"target_display_index", num(b.target_display_index)},
                   {"length", num(b.length)},
                   {"trim_slope", num(b.trim_slope)},
                   {"trim_offset", num(b.trim_offset)},
                   {"trim_power", num(b.trim_power)},
                   {"trim_chroma_weight", num(b.trim_chroma_weight)},
                   {"trim_saturation_gain", num(b.trim_saturation_gain)},
                   {"ms_weight", num(b.ms_weight)},
                   {"target_mid_contrast", num(b.target_mid_contrast)},
                   {"clip_trim", num(b.clip_trim)},
                   {"saturation_vector_field", array(sat)},
                   {"hue_vector_field", array(hue)}});
}

std::string raw_json(const OfflineRawFrame &r) {
    std::vector<std::string> l2, l8, ycc, yccoff, rgb;
    for (const auto &b : r.l2) l2.push_back(l2_json(b));
    for (const auto &b : r.l8) l8.push_back(l8_json(b));
    for (std::int16_t v : r.ycc_to_rgb_coef) ycc.push_back(num(v));
    for (std::uint32_t v : r.ycc_to_rgb_offset) yccoff.push_back(num(v));
    for (std::int16_t v : r.rgb_to_lms_coef) rgb.push_back(num(v));
    return object({{"frame_index", num(r.frame_index)},
                   {"has_dm", boolean(r.has_dm)},
                   {"dm_compressed", boolean(r.dm_compressed)},
                   {"has_v29", boolean(r.has_v29)},
                   {"has_v40", boolean(r.has_v40)},
                   {"has_l1", boolean(r.has_l1)},
                   {"l1_min_pq", num(r.l1_min_pq)},
                   {"l1_avg_pq", num(r.l1_avg_pq)},
                   {"l1_max_pq", num(r.l1_max_pq)},
                   {"has_l5", boolean(r.has_l5)},
                   {"l5_top", num(r.l5_top)},
                   {"l5_bottom", num(r.l5_bottom)},
                   {"l5_left", num(r.l5_left)},
                   {"l5_right", num(r.l5_right)},
                   {"source_min_pq", num(r.source_min_pq)},
                   {"source_max_pq", num(r.source_max_pq)},
                   {"source_diagonal", num(r.source_diagonal)},
                   {"ycc_to_rgb_coef", array(ycc)},
                   {"ycc_to_rgb_offset", array(yccoff)},
                   {"rgb_to_lms_coef", array(rgb)},
                   {"l2", array(l2)},
                   {"l8", array(l8)},
                   {"affected_dm_metadata_id", num(r.affected_dm_metadata_id)},
                   {"current_dm_metadata_id", num(r.current_dm_metadata_id)},
                   {"scene_refresh_flag", num(r.scene_refresh_flag)},
                   {"parse_error", quote(r.parse_error)}});
}

std::string event_json(const OfflineWarningEvent &e) {
    return object({{"code", num(e.code)},
                   {"flags", num(e.flags)},
                   {"frame_index", num(e.frame_index)},
                   {"frame_end", num(e.frame_end)},
                   {"tid", num(e.tid)},
                   {"block_count", num(e.block_count)},
                   {"count", num(e.count)},
                   {"value0", num(e.value0)},
                   {"value1", num(e.value1)},
                   {"value2", num(e.value2)},
                   {"message", quote(e.message)}});
}

std::string events_json(const std::vector<OfflineWarningEvent> &events) {
    std::vector<std::string> items;
    for (const auto &e : events) items.push_back(event_json(e));
    return array(items);
}

std::string frame_json(const OfflineFrameMeta &f) {
    std::vector<std::string> ycc, yccoff, rgb;
    for (std::int16_t v : f.ycc_to_rgb_coef) ycc.push_back(num(v));
    for (std::uint32_t v : f.ycc_to_rgb_offset) yccoff.push_back(num(v));
    for (std::int16_t v : f.rgb_to_lms_coef) rgb.push_back(num(v));
    return object({{"frame_index", num(f.frame_index)},
                   {"has_l1", boolean(f.has_l1)},
                   {"l1_min_pq", num(f.l1_min_pq)},
                   {"l1_avg_pq", num(f.l1_avg_pq)},
                   {"l1_max_pq", num(f.l1_max_pq)},
                   {"has_l5", boolean(f.has_l5)},
                   {"l5_top", num(f.l5_top)},
                   {"l5_bottom", num(f.l5_bottom)},
                   {"l5_left", num(f.l5_left)},
                   {"l5_right", num(f.l5_right)},
                   {"source_min_pq", num(f.source_min_pq)},
                   {"source_max_pq", num(f.source_max_pq)},
                   {"source_diagonal", num(f.source_diagonal)},
                   {"ycc_to_rgb_coef", array(ycc)},
                   {"ycc_to_rgb_offset", array(yccoff)},
                   {"rgb_to_lms_coef", array(rgb)},
                   {"trim_source", quote(trim_source_name(f.trim_source))},
                   {"trim", trim_json(f.trim)},
                   {"selected_tid", num(f.selected_tid)},
                   {"selected_block_index", num(f.selected_block_index)},
                   {"selected_block_count", num(f.selected_block_count)},
                   {"l2_block_count", num(f.l2_block_count)},
                   {"l8_block_count", num(f.l8_block_count)},
                   {"warning_mask", num(f.warning_mask)}});
}

std::string mode_name(OfflineWarningMode m) {
    std::string s;
    if (m.none) return "none";
    if (m.per_frame) s = "per-frame";
    else s = "aggregate";
    if (m.verbose) s += "+verbose";
    return s;
}

std::string build_mode_json(const std::vector<OfflineRawFrame> &raw, std::uint64_t video_frames,
                            OfflineWarningMode mode, std::uint64_t cap) {
    OfflineTimelineOptions opts;
    opts.warning_mode = mode;
    opts.per_frame_event_cap = cap;
    OfflineTimelineBuildResult r = try_build_offline_timeline(raw, video_frames, opts);
    if (!r.ok) {
        return object({{"ok", boolean(false)}, {"error", quote(r.error)}});
    }
    std::vector<std::string> frames;
    for (const auto &f : r.timeline.frames) frames.push_back(frame_json(f));
    return object({{"ok", boolean(true)},
                   {"error", quote("")},
                   {"mode", quote(mode_name(mode))},
                   {"rpu_frames", num(r.timeline.rpu_frames)},
                   {"rpu_nals", num(r.timeline.rpu_nals)},
                   {"video_frames", num(r.timeline.video_frames)},
                   {"has_short_rpu", boolean(r.timeline.has_short_rpu)},
                   {"short_rpu_padded_frames", num(r.timeline.short_rpu_padded_frames)},
                   {"per_frame_events_suppressed", num(r.timeline.per_frame_events_suppressed)},
                   {"warnings", events_json(r.timeline.warnings)},
                   {"frames", array(frames)}});
}

dvt_create_opts make_opts(const std::string &mode) {
    dvt_create_opts o{};
    o.struct_size = sizeof(dvt_create_opts);
    o.engine = DVT_ENGINE_CM_OFFLINE;
    o.warning_mode = DVT_WARN_MODE_AGGREGATE;
    if (mode == "per-frame") o.warning_mode = DVT_WARN_MODE_PER_FRAME;
    else if (mode == "verbose") o.warning_mode = DVT_WARN_MODE_VERBOSE;
    else if (mode == "per-frame-verbose") o.warning_mode = DVT_WARN_MODE_PER_FRAME | DVT_WARN_MODE_VERBOSE;
    else if (mode == "none") o.warning_mode = DVT_WARN_MODE_NONE;
    return o;
}

}  // namespace

int main(int argc, char **argv) {
    if (argc < 2) {
        std::cerr << "usage: offline_meta_probe <rpu_file> [video_frames] [--create-ex MODE]\n";
        return 2;
    }
    const std::string file = argv[1];
    std::uint64_t video_frames = 0;
    std::string create_mode;
    for (int i = 2; i < argc; ++i) {
        const std::string a = argv[i];
        if (a == "--create-ex" && i + 1 < argc) {
            create_mode = argv[++i];
        } else if (video_frames == 0) {
            video_frames = std::strtoull(a.c_str(), nullptr, 10);
        }
    }

    std::vector<OfflineRawFrame> raw;
    std::string parse_error;
    try {
        raw = parse_rpu_file_v2(std::filesystem::path(file));
    } catch (const std::exception &e) {
        parse_error = e.what();
    }
    if (video_frames == 0) video_frames = raw.size();

    std::vector<std::string> raw_items;
    for (const auto &r : raw) raw_items.push_back(raw_json(r));

    std::vector<Field> fields;
    fields.push_back(Field{"file", quote(file)});
    fields.push_back(Field{"video_frames", num(video_frames)});
    fields.push_back(Field{"rpu_nals", num(static_cast<std::uint64_t>(raw.size()))});
    fields.push_back(Field{"parse_error", quote(parse_error)});
    fields.push_back(Field{"raw", array(raw_items)});

    if (!parse_error.empty() || raw.empty()) {
        fields.push_back(Field{"ok", boolean(false)});
        fields.push_back(Field{"error", quote(parse_error.empty() ? "RPU file is empty" : parse_error)});
        std::cout << object(fields) << "\n";
        return 0;
    }

    // Default (aggregate) timeline: ok/error at top level.
    OfflineWarningMode default_mode;
    OfflineWarningMode verbose_mode;
    verbose_mode.verbose = true;
    OfflineWarningMode per_frame_mode;
    per_frame_mode.per_frame = true;
    OfflineWarningMode per_frame_verbose_mode;
    per_frame_verbose_mode.per_frame = true;
    per_frame_verbose_mode.verbose = true;
    OfflineWarningMode none_mode;
    none_mode.none = true;

    OfflineTimelineBuildResult def = try_build_offline_timeline(raw, video_frames, {});
    fields.push_back(Field{"ok", boolean(def.ok)});
    fields.push_back(Field{"error", quote(def.ok ? "" : def.error)});

    fields.push_back(Field{"aggregate", build_mode_json(raw, video_frames, default_mode, kDefaultPerFrameEventCap)});
    fields.push_back(Field{"aggregate_verbose", build_mode_json(raw, video_frames, verbose_mode, kDefaultPerFrameEventCap)});
    fields.push_back(Field{"per_frame", build_mode_json(raw, video_frames, per_frame_mode, kDefaultPerFrameEventCap)});
    fields.push_back(Field{"per_frame_verbose", build_mode_json(raw, video_frames, per_frame_verbose_mode, kDefaultPerFrameEventCap)});
    fields.push_back(Field{"none", build_mode_json(raw, video_frames, none_mode, kDefaultPerFrameEventCap)});

    if (!create_mode.empty()) {
        dvt_create_opts opts = make_opts(create_mode);
        WarningCollector collector;
        PrototypeCreateResult res =
            prototype_create_ex(file.c_str(), video_frames, &opts, &WarningCollector::callback, &collector);
        std::vector<std::string> evs;
        for (const auto &e : collector.entries()) {
            OfflineWarningEvent o;
            o.code = e.event.code;
            o.flags = e.event.flags;
            o.frame_index = e.event.frame_index;
            o.frame_end = e.event.frame_end;
            o.tid = e.event.tid;
            o.block_count = e.event.block_count;
            o.count = e.event.count;
            o.value0 = e.event.value0;
            o.value1 = e.event.value1;
            o.value2 = e.event.value2;
            o.message = e.message;
            evs.push_back(event_json(o));
        }
        fields.push_back(Field{"create_ex", object({{"mode", quote(create_mode)},
                                              {"status", num(res.status)},
                                              {"error", quote(res.error)},
                                              {"events", array(evs)},
                                              {"frames", num(static_cast<std::uint64_t>(res.timeline.frames.size()))}}) });
    }

    std::cout << object(fields) << "\n";
    return 0;
}
