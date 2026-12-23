// DVTrim 1.2.0 offline clip.  See the header.

#include "cm_offline_clip.hpp"

#include <stdexcept>
#include <string>
#include <utility>

#include "cm_offline_rpu.hpp"

namespace dvtrim::offline {

std::unique_ptr<OfflineClip> create_offline_clip(const std::filesystem::path &rpu_path,
                                                 std::uint64_t video_frames,
                                                 const OfflineTimelineOptions &options) {
    if (video_frames == 0) {
        throw std::runtime_error("RPU timeline: video_frames must be greater than zero");
    }
    if (video_frames > 0xFFFFFFFFull) {
        throw std::runtime_error("offline clip: video_frames exceeds supported range");
    }

    ParsedRpu parsed = parse_rpu_file_v2(rpu_path, video_frames);
    OfflineTimeline timeline = build_offline_timeline(parsed.active, video_frames, options);
    // The timeline's rpu_nals counts the NALs supplied to it (the active
    // prefix).  Report the total NAL count of the file instead; tail NALs are
    // counted but never parsed.
    timeline.rpu_nals = parsed.total_nals;

    auto clip = std::make_unique<OfflineClip>();
    clip->total_nals = parsed.total_nals;
    clip->params.resize(static_cast<std::size_t>(video_frames));
    for (std::size_t k = 0; k < clip->params.size(); ++k) {
        const OfflineFrameMeta &meta = timeline.frames[k];
        try {
            clip->params[k].full = build_cm29_params(meta);
            clip->params[k].bypass = build_bypass_params(meta);
        } catch (const std::invalid_argument &e) {
            throw std::runtime_error("frame " + std::to_string(k) + ": " + e.what());
        }
    }
    clip->timeline = std::move(timeline);
    return clip;
}

void render_rgb16_frame(const OfflineClip &clip, std::uint64_t frame_index,
                        std::size_t width, std::size_t height,
                        const std::uint16_t *rgb_in, std::uint16_t *rgb_out,
                        KernelMode mode) {
    const std::size_t k = static_cast<std::size_t>(frame_index);
    if (k >= clip.timeline.frames.size() || k >= clip.params.size()) {
        throw std::out_of_range("offline clip: frame index out of range");
    }
    render_rgb16_frame(clip.timeline.frames[k], clip.params[k].full, clip.params[k].bypass,
                       OfflineLut::instance(), width, height, rgb_in, rgb_out, mode);
}

void render_frame_12to16(const OfflineClip &clip, std::uint64_t frame_index,
                         std::size_t width, std::size_t height, const FrameInput &in,
                         const FrameOutput &out, KernelMode mode) {
    const std::size_t k = static_cast<std::size_t>(frame_index);
    if (k >= clip.timeline.frames.size() || k >= clip.params.size()) {
        throw std::out_of_range("offline clip: frame index out of range");
    }
    render_frame_12to16(clip.timeline.frames[k], clip.params[k].full, clip.params[k].bypass,
                        OfflineLut::instance(), width, height, in, out, mode);
}

}  // namespace dvtrim::offline
