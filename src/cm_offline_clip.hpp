#pragma once

// DVTrim 1.2.0 offline clip: immutable timeline + precomputed CM29Params.
//
// create_offline_clip() parses the RPU (bridge v2), builds the metadata
// timeline (selection, inheritance, short/long RPU, warnings) and precomputes
// two CM29Params per video frame:
//   * full:   the frame's selected trim (L2/L8/neutral),
//   * bypass: the same base curve (L1/source/target) with a neutral trim
//             (slope=1, offset=0, power=1, chroma=0, edge=1) for L5 margins.
// The clip is read-only after creation, so concurrent dvt_render calls are
// safe; no lock is needed and no warning is produced during render.
//
// Errors from create_offline_clip are std::runtime_error (RPU/timeline errors
// keep the 1.1.0 "RPU frame <k>: ..." style; parameter errors are reported as
// "frame <k>: ...").  std::bad_alloc propagates.  The caller maps them to the
// C ABI status.

#include <cstdint>
#include <filesystem>
#include <memory>
#include <vector>

#include "cm_offline_frame.hpp"
#include "cm_offline_meta.hpp"
#include "cm_offline_params.hpp"

namespace dvtrim::offline {

struct OfflineFrameParams {
    Cm29Params full;
    Cm29Params bypass;
};

struct OfflineClip {
    OfflineTimeline timeline;
    std::vector<OfflineFrameParams> params;  // size == timeline.frames.size()
    std::uint64_t total_nals = 0;            // NALs in the RPU file (active + tail)
};

// Parse the RPU, build the timeline and precompute the per-frame parameters.
std::unique_ptr<OfflineClip> create_offline_clip(const std::filesystem::path &rpu_path,
                                                 std::uint64_t video_frames,
                                                 const OfflineTimelineOptions &options);

// Clip-level render entry points.  frame_index must be < clip.timeline.frames.size()
// (the C ABI validates it and returns DVT_E_FRAME_INDEX).
void render_rgb16_frame(const OfflineClip &clip, std::uint64_t frame_index,
                        std::size_t width, std::size_t height,
                        const std::uint16_t *rgb_in, std::uint16_t *rgb_out,
                        KernelMode mode = KernelMode::Default);

void render_frame_12to16(const OfflineClip &clip, std::uint64_t frame_index,
                         std::size_t width, std::size_t height, const FrameInput &in,
                         const FrameOutput &out, KernelMode mode = KernelMode::Default);

}  // namespace dvtrim::offline
