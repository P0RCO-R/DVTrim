#pragma once

// DVTrim 1.1 native core: Annex B dovi_tool RPU.bin reader.
//
// Reads CM 2.9 RPU metadata through the thin libdovi C bridge
// (rpu_bridge/src/lib.rs), one NAL per call to dvt_rpu_parse_nal, then applies
// the DVTrim metadata policy (docs/V1_1_SPECIFICATION.md and
// docs/V1_1_DECISIONS.md):
//   * 3-byte (00 00 01) and 4-byte (00 00 00 01) Annex B start codes; bytes
//     before the first start code must be zero padding (non-zero data is an
//     RPU frame 0 parse error, never a silent frame shift).
//   * Per-frame parse/CRC errors throw std::runtime_error naming the
//     zero-based RPU frame index.
//   * FEL / profile 7 is accepted (no profile rejection here).
//   * Independent (uncompressed) DM frames without an L2 target 2081 keep
//     their L1 and use neutral trims locally (l2_blocks stays empty).
//   * Independent and compressed DM frames must carry L1 metadata; a missing
//     L1 is an error naming the zero-based RPU frame index.
//   * Duplicate L2 target_max_pq 2081 in one frame is an error; a stream with
//     no effective 2081 block in any active frame is an error.
//   * Dynamic L5 is copied per frame verbatim, never cropped or clamped.
//   * Compressed DM inherits the previous frame's base matrices/offsets and
//     source PQ/diagonal fields, does not inherit the previous frame's
//     extension blocks (L1/L2/L5), and is rejected when no previous base
//     metadata exists.
//   * A frame with vdr_dm_metadata_present_flag == 0 inherits the previous
//     fully resolved frame (base + extensions); the first frame must carry
//     DM metadata.
//   * Shorter RPU than the video: repeat the last fully resolved frame's
//     effective metadata (including L5, even if the tail frame is neutral),
//     emit exactly one warning carrying video_frames, rpu_frames and
//     padded_frames.
//   * Longer RPU than the video: only the first min(nals.size(),
//     video_frames) NALs are parsed; trailing NALs (including damaged or
//     duplicate ones) are ignored.  Empty NALs are never skipped.
//
// Errors are reported by throwing std::runtime_error (bad file, empty or
// damaged RPU, missing base metadata, duplicate 2081, no effective 2081,
// bad video frame count).  No silent fallback is added.

#include "cm29_types.hpp"

#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <optional>
#include <string>
#include <vector>

namespace dvtrim::cm29 {

// Single warning emitted when the RPU has fewer frames than the video.
struct RpuWarning {
    std::size_t video_frames = 0;
    std::size_t rpu_frames = 0;
    std::size_t padded_frames = 0;
};

// Parsed timeline: one fully resolved FrameMetadata per video frame
// (video_frames entries, zero-based frame_index).  warning is present only
// when video_frames > rpu_frames (padded_frames == video_frames - rpu_frames);
// message is the same information as a single human-readable line.
struct RpuTimeline {
    std::vector<FrameMetadata> frames;
    std::optional<RpuWarning> warning;
    std::string message;  // empty when there is no warning
};

// Internal C ABI mirror of rpu_bridge/src/lib.rs DvtRpuInfo (repr(C)).
struct BridgeRpuInfo {
    std::uint8_t has_dm;
    std::uint8_t dm_compressed;
    std::uint8_t has_l1;
    std::uint8_t has_l5;
    std::uint16_t source_min_pq;
    std::uint16_t source_max_pq;
    std::uint16_t source_diagonal;
    std::uint16_t l1_min_pq;
    std::uint16_t l1_max_pq;
    std::uint16_t l1_avg_pq;
    std::int16_t ycc_to_rgb_coef[9];
    std::uint32_t ycc_to_rgb_offset[3];
    std::int16_t rgb_to_lms_coef[9];
    std::uint16_t l5_top;
    std::uint16_t l5_bottom;
    std::uint16_t l5_left;
    std::uint16_t l5_right;
    std::uint32_t l2_2081_count;
    std::uint16_t trim_slope;
    std::uint16_t trim_offset;
    std::uint16_t trim_power;
    std::uint16_t trim_chroma_weight;
    std::uint16_t trim_saturation_gain;
    std::int32_t ms_weight;
};

static_assert(sizeof(BridgeRpuInfo) == 96, "BridgeRpuInfo ABI must be 96 bytes");
static_assert(offsetof(BridgeRpuInfo, has_dm) == 0, "BridgeRpuInfo.has_dm offset");
static_assert(offsetof(BridgeRpuInfo, source_min_pq) == 4, "BridgeRpuInfo.source_min_pq offset");
static_assert(offsetof(BridgeRpuInfo, ycc_to_rgb_coef) == 16, "BridgeRpuInfo.ycc_to_rgb_coef offset");
static_assert(offsetof(BridgeRpuInfo, ycc_to_rgb_offset) == 36, "BridgeRpuInfo.ycc_to_rgb_offset offset");
static_assert(offsetof(BridgeRpuInfo, rgb_to_lms_coef) == 48, "BridgeRpuInfo.rgb_to_lms_coef offset");
static_assert(offsetof(BridgeRpuInfo, l5_top) == 66, "BridgeRpuInfo.l5_top offset");
static_assert(offsetof(BridgeRpuInfo, l2_2081_count) == 76, "BridgeRpuInfo.l2_2081_count offset");
static_assert(offsetof(BridgeRpuInfo, trim_slope) == 80, "BridgeRpuInfo.trim_slope offset");
static_assert(offsetof(BridgeRpuInfo, ms_weight) == 92, "BridgeRpuInfo.ms_weight offset");

// The bridge's numeric status codes (see rpu_bridge/src/lib.rs).
inline constexpr int kBridgeOk = 0;
inline constexpr int kBridgeEArg = -1;
inline constexpr int kBridgeEParse = -2;
inline constexpr int kBridgeEPanic = -3;

// Convenience overloads for the std::filesystem::path required by the API.
RpuTimeline parse_rpu_file(const std::filesystem::path &rpu_path, std::size_t video_frames);

// Parse an RPU buffer given as raw bytes: Annex B start codes (3 or 4 bytes)
// between NALs, or a single start-code-less NAL (passed through to
// dvt_rpu_parse_nal, which accepts an optional start code).
RpuTimeline parse_rpu_bytes(const std::uint8_t *data, std::size_t size, std::size_t video_frames);

RpuTimeline parse_rpu_bytes(const std::vector<std::uint8_t> &data, std::size_t video_frames);

// Internal helpers exposed for tests and future layers.
std::vector<std::vector<std::uint8_t>> split_annexb_nals(const std::uint8_t *data, std::size_t size);

// Parse exactly one NAL (with or without its start code) through the bridge.
// Throws std::runtime_error with the bridge message on failure.
BridgeRpuInfo parse_one_nal(const std::uint8_t *nal, std::size_t len);

// Resolve a list of parsed NAL infos into a timeline (no file I/O).  Used by
// the byte overloads and directly testable.
RpuTimeline build_timeline(const std::vector<std::vector<std::uint8_t>> &nals,
                           std::size_t video_frames);

}  // namespace dvtrim::cm29
