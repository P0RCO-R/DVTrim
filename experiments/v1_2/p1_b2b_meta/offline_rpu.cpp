#include "offline_rpu.hpp"

#include "warning_collector.hpp"

#include <cstring>
#include <fstream>
#include <stdexcept>
#include <utility>

namespace dvtrim::offline {

namespace {

constexpr std::size_t kErrCap = 1024;

std::string bridge_error_text(int rc, const char *err) {
    const std::string text = err != nullptr ? std::string(err) : std::string();
    if (rc == kBridgeEParse) return "parse error: " + text;
    if (rc == kBridgeEPanic) return "libdovi panic: " + text;
    if (rc == kBridgeEArg) return "invalid argument: " + text;
    return "unknown bridge status " + std::to_string(rc) + ": " + text;
}

}  // namespace

std::vector<std::vector<std::uint8_t>> split_annexb_nals_v2(const std::uint8_t *data,
                                                            std::size_t size) {
    // Identical to 1.1.0 cm29_rpu.cpp split_impl (kept local so this prototype
    // does not depend on the DEE reader; integration should share one helper).
    std::vector<std::vector<std::uint8_t>> out;
    if (data == nullptr || size == 0) return out;
    struct Start {
        std::size_t pos;
        std::size_t len;
    };
    std::vector<Start> starts;
    for (std::size_t i = 0; i + 2 < size;) {
        if (data[i] == 0 && data[i + 1] == 0 && data[i + 2] == 1) {
            if (i > 0 && data[i - 1] == 0) {
                starts.push_back(Start{i - 1, 4});
                i += 3;
            } else {
                starts.push_back(Start{i, 3});
                i += 3;
            }
        } else {
            ++i;
        }
    }
    for (std::size_t k = 0; k < starts.size(); ++k) {
        const std::size_t begin = starts[k].pos + starts[k].len;
        const std::size_t end = (k + 1 < starts.size()) ? starts[k + 1].pos : size;
        out.emplace_back(data + begin, data + end);
    }
    return out;
}

OfflineRawFrame raw_from_bridge(const BridgeRpuInfoV2 &info, std::uint32_t frame_index) {
    OfflineRawFrame raw;
    raw.frame_index = frame_index;

    // Defensive: overflow is unreachable with libdovi 3.3.2 (validate enforces
    // L2 <= 8 and L8 <= 5).  If it ever happens the frame is rejected by the
    // timeline rather than silently truncated.
    if (info.l2_overflow != 0 || info.l8_overflow != 0) {
        raw.parse_error = "bridge reported dropped L2/L8 blocks (overflow)";
        return raw;
    }
    if (info.l2_count > kBridgeMaxL2 || info.l8_count > kBridgeMaxL8) {
        raw.parse_error = "bridge returned invalid L2/L8 block count";
        return raw;
    }

    raw.has_dm = info.has_dm != 0;
    raw.dm_compressed = info.dm_compressed != 0;
    raw.has_v29 = info.has_v29 != 0;
    raw.has_v40 = info.has_v40 != 0;
    raw.has_l1 = info.has_l1 != 0;
    raw.l1_min_pq = info.l1_min_pq;
    raw.l1_avg_pq = info.l1_avg_pq;
    raw.l1_max_pq = info.l1_max_pq;
    raw.has_l5 = info.has_l5 != 0;
    raw.l5_top = info.l5_top;
    raw.l5_bottom = info.l5_bottom;
    raw.l5_left = info.l5_left;
    raw.l5_right = info.l5_right;
    raw.source_min_pq = info.source_min_pq;
    raw.source_max_pq = info.source_max_pq;
    raw.source_diagonal = info.source_diagonal;
    for (std::size_t i = 0; i < 9; ++i) raw.ycc_to_rgb_coef[i] = info.ycc_to_rgb_coef[i];
    for (std::size_t i = 0; i < 3; ++i) raw.ycc_to_rgb_offset[i] = info.ycc_to_rgb_offset[i];
    for (std::size_t i = 0; i < 9; ++i) raw.rgb_to_lms_coef[i] = info.rgb_to_lms_coef[i];
    raw.affected_dm_metadata_id = info.affected_dm_metadata_id;
    raw.current_dm_metadata_id = info.current_dm_metadata_id;
    raw.scene_refresh_flag = info.scene_refresh_flag;

    raw.l2.reserve(info.l2_count);
    for (std::uint32_t i = 0; i < info.l2_count; ++i) {
        const BridgeL2BlockV2 &b = info.l2[i];
        OfflineL2Block out;
        out.target_max_pq = b.target_max_pq;
        out.trim_slope = b.trim_slope;
        out.trim_offset = b.trim_offset;
        out.trim_power = b.trim_power;
        out.trim_chroma_weight = b.trim_chroma_weight;
        out.trim_saturation_gain = b.trim_saturation_gain;
        out.ms_weight = b.ms_weight;
        raw.l2.push_back(out);
    }
    raw.l8.reserve(info.l8_count);
    for (std::uint32_t i = 0; i < info.l8_count; ++i) {
        const BridgeL8BlockV2 &b = info.l8[i];
        OfflineL8Block out;
        out.target_display_index = b.target_display_index;
        out.length = b.length;
        out.trim_slope = b.trim_slope;
        out.trim_offset = b.trim_offset;
        out.trim_power = b.trim_power;
        out.trim_chroma_weight = b.trim_chroma_weight;
        out.trim_saturation_gain = b.trim_saturation_gain;
        out.ms_weight = b.ms_weight;
        out.target_mid_contrast = b.target_mid_contrast;
        out.clip_trim = b.clip_trim;
        for (std::size_t j = 0; j < 6; ++j) {
            out.saturation_vector_field[j] = b.saturation_vector_field[j];
            out.hue_vector_field[j] = b.hue_vector_field[j];
        }
        raw.l8.push_back(out);
    }
    return raw;
}

std::vector<OfflineRawFrame> parse_rpu_nals_v2(const std::uint8_t *data, std::size_t size) {
    if (data == nullptr || size == 0) throw std::runtime_error("RPU file is empty");
    std::vector<std::vector<std::uint8_t>> nals = split_annexb_nals_v2(data, size);
    if (nals.empty()) {
        // No Annex B start code: pass the whole buffer as one bare NAL so the
        // bridge can accept it or report a precise frame-0 parse error.
        nals.emplace_back(data, data + size);
    }

    std::vector<OfflineRawFrame> out;
    out.reserve(nals.size());
    for (std::size_t k = 0; k < nals.size(); ++k) {
        const std::vector<std::uint8_t> &nal = nals[k];
        OfflineRawFrame raw;
        raw.frame_index = static_cast<std::uint32_t>(k);
        if (nal.empty()) {
            // Same text as 1.1.0 build_timeline's empty-NAL error.
            raw.parse_error = "empty NAL";
            out.push_back(std::move(raw));
            continue;
        }
        BridgeRpuInfoV2 info{};
        char err[kErrCap];
        err[0] = '\0';
        const int rc = dvt_rpu_parse_nal_v2(nal.data(), nal.size(), &info, err, sizeof err);
        if (rc != kBridgeOk) {
            raw.parse_error = bridge_error_text(rc, err);
            out.push_back(std::move(raw));
            continue;
        }
        out.push_back(raw_from_bridge(info, static_cast<std::uint32_t>(k)));
    }
    return out;
}

std::vector<OfflineRawFrame> parse_rpu_bytes_v2(const std::vector<std::uint8_t> &data) {
    return parse_rpu_nals_v2(data.data(), data.size());
}

std::vector<OfflineRawFrame> parse_rpu_file_v2(const std::filesystem::path &rpu_path) {
    std::ifstream in(rpu_path, std::ios::binary);
    if (!in) throw std::runtime_error("cannot open RPU file: " + rpu_path.string());
    in.seekg(0, std::ios::end);
    const std::streamoff end = in.tellg();
    if (end < 0) throw std::runtime_error("cannot determine RPU file size: " + rpu_path.string());
    in.seekg(0, std::ios::beg);
    std::vector<std::uint8_t> data(static_cast<std::size_t>(end));
    if (end > 0 && !in.read(reinterpret_cast<char *>(data.data()), end)) {
        throw std::runtime_error("cannot read RPU file: " + rpu_path.string());
    }
    return parse_rpu_bytes_v2(data);
}

PrototypeCreateResult prototype_create_ex(const char *rpu_path_utf8, std::uint64_t video_frames,
                                          const dvt_create_opts *opts, dvt_warning_fn2 warn,
                                          void *warn_user) {
    PrototypeCreateResult result;

    if (rpu_path_utf8 == nullptr || rpu_path_utf8[0] == '\0') {
        result.status = 1;  // DVT_E_ARG
        result.error = "dvt_create_ex: RPU path is null or empty";
        return result;
    }
    if (video_frames == 0) {
        result.status = 1;  // DVT_E_ARG (same as 1.1.0 dvt_create)
        result.error = "dvt_create_ex: video_frames must be greater than zero";
        return result;
    }
    if (video_frames > 0xFFFFFFFFull) {
        result.status = 1;
        result.error = "dvt_create_ex: video_frames exceeds supported range";
        return result;
    }
    std::string opt_error;
    if (!validate_create_opts(opts, opt_error)) {
        result.status = 1;
        result.error = opt_error;
        return result;
    }
    if (opts != nullptr && opts->engine == DVT_ENGINE_DEE) {
        // The DEE engine is not implemented in this offline prototype; the
        // production dvt_create_ex would dispatch to the legacy DEE path and
        // deliver only SHORT_RPU through `warn`.
        result.status = 1;
        result.error = "dvt_create_ex: DVT_ENGINE_DEE is not implemented in the P1-B2b prototype";
        return result;
    }

    const OfflineTimelineOptions options = timeline_options_from_opts(opts);
    try {
        const std::vector<OfflineRawFrame> raw = parse_rpu_file_v2(std::filesystem::path(rpu_path_utf8));
        result.timeline = build_offline_timeline(raw, video_frames, options);
    } catch (const std::exception &e) {
        result.status = 2;  // DVT_E_RPU
        // Same prefix style as 1.1.0 dvt_create ("dvt_create: ...").
        result.error = std::string("dvt_create_ex: ") + e.what();
        return result;
    } catch (...) {
        result.status = 2;
        result.error = "dvt_create_ex: unknown error while creating the offline clip";
        return result;
    }

    dispatch_offline_warnings(result.timeline.warnings, warn, warn_user);
    result.status = 0;
    return result;
}

}  // namespace dvtrim::offline
