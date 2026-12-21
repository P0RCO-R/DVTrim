#include "cm29_rpu.hpp"

#include <cstring>
#include <fstream>
#include <stdexcept>
#include <string>
#include <utility>

// Thin libdovi C bridge (rpu_bridge/src/lib.rs).  Declared here with the
// exact C ABI of the Rust staticlib so no shared header is required.
extern "C" {
int dvt_rpu_parse_nal(const std::uint8_t *nal, std::size_t len, dvtrim::cm29::BridgeRpuInfo *out,
                      char *err, std::size_t err_cap);
}

namespace dvtrim::cm29 {

namespace {

constexpr std::size_t kErrCap = 1024;

std::string frame_prefix(std::size_t frame_index) {
    return "RPU frame " + std::to_string(frame_index) + ": ";
}

// Split Annex B payloads.  A 4-byte start code (00 00 00 01) is preferred
// over the overlapping 3-byte form (00 00 01 at offset +1).  Bytes before the
// first start code are ignored.  An empty payload between consecutive start
// codes is preserved as an empty NAL so later frame indices never shift.
std::vector<std::vector<std::uint8_t>> split_impl(const std::uint8_t *data, std::size_t size) {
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

void copy_base(const BridgeRpuInfo &src, FrameMetadata &dst) {
    dst.source_min_pq = src.source_min_pq;
    dst.source_max_pq = src.source_max_pq;
    dst.source_diagonal = src.source_diagonal;
    for (int i = 0; i < 9; ++i) dst.ycc_to_rgb_coef[static_cast<std::size_t>(i)] = src.ycc_to_rgb_coef[i];
    for (int i = 0; i < 3; ++i) dst.ycc_to_rgb_offset[static_cast<std::size_t>(i)] = src.ycc_to_rgb_offset[i];
    for (int i = 0; i < 9; ++i) dst.rgb_to_lms_coef[static_cast<std::size_t>(i)] = src.rgb_to_lms_coef[i];
}

void copy_extension(const BridgeRpuInfo &src, FrameMetadata &dst) {
    dst.has_l1 = src.has_l1 != 0;
    dst.l1_min_pq = src.l1_min_pq;
    dst.l1_max_pq = src.l1_max_pq;
    dst.l1_avg_pq = src.l1_avg_pq;
    dst.l2_blocks.clear();
    if (src.l2_2081_count == 1) {
        L2Block b;
        b.target_max_pq = kTargetMaxPq100Nit;
        b.trim_slope = src.trim_slope;
        b.trim_offset = src.trim_offset;
        b.trim_power = src.trim_power;
        b.trim_chroma_weight = src.trim_chroma_weight;
        b.trim_saturation_gain = src.trim_saturation_gain;
        b.ms_weight = src.ms_weight;
        dst.l2_blocks.push_back(b);
    }
    dst.has_l5 = src.has_l5 != 0;
    dst.l5 = L5ActiveArea{};
    dst.l5.offset_top = src.l5_top;
    dst.l5.offset_bottom = src.l5_bottom;
    dst.l5.offset_left = src.l5_left;
    dst.l5.offset_right = src.l5_right;
}

}  // namespace

std::vector<std::vector<std::uint8_t>> split_annexb_nals(const std::uint8_t *data, std::size_t size) {
    return split_impl(data, size);
}

BridgeRpuInfo parse_one_nal(const std::uint8_t *nal, std::size_t len) {
    if (nal == nullptr || len == 0) {
        throw std::runtime_error("parse error: empty NAL");
    }
    BridgeRpuInfo info{};
    std::memset(&info, 0, sizeof info);
    char err[kErrCap];
    err[0] = '\0';
    const int rc = dvt_rpu_parse_nal(nal, len, &info, err, sizeof err);
    if (rc == kBridgeOk) return info;
    const std::string msg = (rc == kBridgeEParse) ? std::string("parse error: ") + err
                        : (rc == kBridgeEPanic) ? std::string("libdovi panic: ") + err
                        : (rc == kBridgeEArg)   ? std::string("invalid argument: ") + err
                                                : std::string("unknown bridge status ") +
                                                      std::to_string(rc) + ": " + err;
    throw std::runtime_error(msg);
}

RpuTimeline build_timeline(const std::vector<std::vector<std::uint8_t>> &nals, std::size_t video_frames) {
    if (video_frames == 0) {
        throw std::runtime_error("RPU timeline: video_frames must be greater than zero");
    }
    if (nals.empty()) {
        throw std::runtime_error("RPU file is empty: no RPU frames found");
    }

    // Only the first min(nals.size(), video_frames) NALs are part of the
    // active prefix.  Everything after it (including damaged or duplicate
    // NALs) is ignored.  Empty NALs are never skipped: they fail with their
    // zero-based frame index so later frames cannot shift.
    const std::size_t rpu_frames = std::min(nals.size(), video_frames);

    RpuTimeline tl;
    tl.frames.reserve(video_frames);
    bool have_prev = false;
    bool any_2081 = false;

    for (std::size_t k = 0; k < rpu_frames; ++k) {
        const auto &nal = nals[k];
        if (nal.empty()) {
            throw std::runtime_error(frame_prefix(k) + "empty NAL");
        }
        BridgeRpuInfo info{};
        try {
            info = parse_one_nal(nal.data(), nal.size());
        } catch (const std::runtime_error &e) {
            throw std::runtime_error(frame_prefix(k) + e.what());
        }

        FrameMetadata frame;
        frame.frame_index = static_cast<std::uint32_t>(k);

        if (info.has_dm == 0) {
            // Normative inheritance: a NAL without DM metadata reuses the
            // previous fully resolved frame (base + extension blocks).
            if (!have_prev) {
                throw std::runtime_error(frame_prefix(k) +
                                         "no DM metadata and no previous frame to inherit");
            }
            frame = tl.frames.back();
            frame.frame_index = static_cast<std::uint32_t>(k);
            frame.has_dm = false;
        } else if (info.dm_compressed == 0) {
            // Independent (uncompressed) DM frame: base fields and extension
            // blocks are local.  A frame without L2 2081 keeps its L1 and
            // uses neutral trims locally (l2_blocks stays empty).
            frame.has_dm = true;
            copy_base(info, frame);
            copy_extension(info, frame);
            if (info.l2_2081_count > 1) {
                throw std::runtime_error(
                    frame_prefix(k) + "duplicate L2 blocks with target_max_pq 2081 (" +
                    std::to_string(info.l2_2081_count) + " occurrences)");
            }
            if (info.has_l1 == 0) {
                throw std::runtime_error(
                    frame_prefix(k) + "independent DM frame has no L1 metadata");
            }
        } else {
            // Compressed DM: base matrices/offsets and source fields inherit
            // from the previous frame's base metadata; extension blocks
            // (L1/L2/L5) are not inherited and come from this frame only.
            if (!have_prev) {
                throw std::runtime_error(
                    frame_prefix(k) + "compressed DM has no previous base metadata to inherit");
            }
            if (info.has_l1 == 0) {
                throw std::runtime_error(
                    frame_prefix(k) + "compressed DM frame has no L1 metadata");
            }
            frame.has_dm = true;
            frame.source_min_pq = tl.frames.back().source_min_pq;
            frame.source_max_pq = tl.frames.back().source_max_pq;
            frame.source_diagonal = tl.frames.back().source_diagonal;
            frame.ycc_to_rgb_coef = tl.frames.back().ycc_to_rgb_coef;
            frame.ycc_to_rgb_offset = tl.frames.back().ycc_to_rgb_offset;
            frame.rgb_to_lms_coef = tl.frames.back().rgb_to_lms_coef;
            copy_extension(info, frame);
            if (info.l2_2081_count > 1) {
                throw std::runtime_error(
                    frame_prefix(k) + "duplicate L2 blocks with target_max_pq 2081 (" +
                    std::to_string(info.l2_2081_count) + " occurrences)");
            }
        }

        if (!any_2081) {
            for (const L2Block &b : frame.l2_blocks) {
                if (b.target_max_pq == kTargetMaxPq100Nit) {
                    any_2081 = true;
                    break;
                }
            }
        }
        tl.frames.push_back(std::move(frame));
        have_prev = true;
    }

    // Whole-stream check: at least one effective L2 2081 block must exist
    // across the active RPU prefix.  Frames without 2081 use neutral trims
    // locally.
    if (!any_2081) {
        throw std::runtime_error("RPU has no effective L2 block with target_max_pq 2081");
    }

    if (video_frames > rpu_frames) {
        const FrameMetadata &last = tl.frames.back();
        for (std::size_t k = rpu_frames; k < video_frames; ++k) {
            FrameMetadata f = last;
            f.frame_index = static_cast<std::uint32_t>(k);
            tl.frames.push_back(std::move(f));
        }
        RpuWarning w;
        w.video_frames = video_frames;
        w.rpu_frames = rpu_frames;
        w.padded_frames = video_frames - rpu_frames;
        tl.warning = w;
        tl.message = "RPU shorter than video: video frames=" + std::to_string(w.video_frames) +
                     ", RPU frames=" + std::to_string(w.rpu_frames) +
                     ", padded frames=" + std::to_string(w.padded_frames);
    }
    return tl;
}

RpuTimeline parse_rpu_bytes(const std::uint8_t *data, std::size_t size, std::size_t video_frames) {
    if (data == nullptr || size == 0) {
        throw std::runtime_error("RPU file is empty");
    }
    std::vector<std::vector<std::uint8_t>> nals = split_impl(data, size);
    if (nals.empty()) {
        // No Annex B start code: pass the whole buffer as one bare NAL so
        // the bridge can accept it (0x19 0x08 0x09...) or report a precise
        // frame-0 parse error.
        nals.emplace_back(data, data + size);
    }
    return build_timeline(nals, video_frames);
}

RpuTimeline parse_rpu_bytes(const std::vector<std::uint8_t> &data, std::size_t video_frames) {
    return parse_rpu_bytes(data.data(), data.size(), video_frames);
}

RpuTimeline parse_rpu_file(const std::filesystem::path &rpu_path, std::size_t video_frames) {
    std::ifstream in(rpu_path, std::ios::binary);
    if (!in) {
        throw std::runtime_error("cannot open RPU file: " + rpu_path.string());
    }
    in.seekg(0, std::ios::end);
    const std::streamoff end = in.tellg();
    if (end < 0) {
        throw std::runtime_error("cannot determine RPU file size: " + rpu_path.string());
    }
    in.seekg(0, std::ios::beg);
    std::vector<std::uint8_t> data(static_cast<std::size_t>(end));
    if (end > 0 && !in.read(reinterpret_cast<char *>(data.data()), end)) {
        throw std::runtime_error("cannot read RPU file: " + rpu_path.string());
    }
    return parse_rpu_bytes(data, video_frames);
}

}  // namespace dvtrim::cm29
