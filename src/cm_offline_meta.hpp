// DVTrim 1.2.0 offline metadata timeline + selection layer.
//
// Pure C++20 logic (no rendering, no DEE math, no file I/O).  It implements the user's final "decision C" rules for target 1
// (CM 2.9 only):
//
//   * Any L2 block in a frame (any target, any value, including neutral)
//     disables L8 for that frame.
//   * L2 only recognises target_max_pq {2081, 2851, 3079} = TID {1, 28, 49};
//     priority TID1 > TID28 > TID49; the last block of the selected TID wins.
//     L2_UNKNOWN_TARGET fires whenever ANY non-whitelisted target exists in
//     the frame, even if a known target wins.  If no known target exists the
//     frame uses neutral trim and L8 stays disabled.
//   * Without L2, L8 fallback locks the TID of the FIRST L8 block in RPU
//     bitstream order; the last block with that TID wins; the 6 trim fields
//     are used 1:1 for ANY TID (not restricted to {1,28,49}); mid/clip/vectors
//     are ignored.  L8_TID_FALLBACK fires for any selected TID != 1;
//     L8_UNKNOWN_TID (informational, trim still used) for TID not in
//     {1,28,49}.
//   * Without L2 and L8: neutral trim + NEUTRAL_NO_TRIM.
//   * Missing/duplicate/fallback/unknown-target conditions are warnings, never
//     errors.  Only RPU parse/CRC, missing L1, no-DM on the first frame and
//     compressed DM without a previous frame are errors (1.1.0 semantics).
//
// Layout of the long-lived per-frame metadata follows P1_design.md §2.5.
// `OfflineRawFrame::parse_error` carries a per-NAL bridge/empty-NAL error so the
// timeline can report it with the 1.1.0 "RPU frame <k>: ..." text and ignore it
// when the NAL is outside the active prefix (long RPU tail).

#pragma once

#include "cm29_api.h"

#include <array>
#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

namespace dvtrim::offline {

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

inline constexpr std::uint16_t kL2TargetPqTid1 = 2081;  // 100 nit
inline constexpr std::uint16_t kL2TargetPqTid28 = 2851; // 600 nit
inline constexpr std::uint16_t kL2TargetPqTid49 = 3079; // 1000 nit
inline constexpr std::uint16_t kNeutralTrim12 = 2048;
inline constexpr std::uint8_t kNeutralVec = 128;
inline constexpr std::uint32_t kNoBlockIndex = 0xFFFFFFFFu;

// Default per-frame event cap (DVT_WARN_TRUNCATED.value0).  The cap is an
// implementation constant; 0 in OfflineTimelineOptions means "no limit".
inline constexpr std::uint64_t kDefaultPerFrameEventCap = 65536;

inline constexpr bool is_known_l2_target(std::uint16_t target_max_pq) {
    return target_max_pq == kL2TargetPqTid1 || target_max_pq == kL2TargetPqTid28 ||
           target_max_pq == kL2TargetPqTid49;
}

// Nominal TID for a whitelisted target_max_pq, 0 for an unknown target.
// TID->target is many-to-one in libdovi (TID27/28 -> 2851, TID48/49 -> 3079),
// so this only recovers the nominal TID of a known target code.
inline constexpr std::uint8_t l2_tid_of_target(std::uint16_t target_max_pq) {
    return target_max_pq == kL2TargetPqTid1    ? 1
           : target_max_pq == kL2TargetPqTid28 ? 28
           : target_max_pq == kL2TargetPqTid49 ? 49
                                               : 0;
}

inline constexpr bool is_known_l8_tid(std::uint8_t tid) {
    return tid == 1 || tid == 28 || tid == 49;
}

// warning_mask bit for a code: bit (code - 1).
inline constexpr std::uint32_t warning_bit(std::uint32_t code) {
    return code >= 1 && code <= 32 ? (std::uint32_t{1} << (code - 1)) : 0u;
}

// Verbose-only codes (P1_design.md §2.7.2): 9, 12, 13, 14, 15.
inline constexpr bool is_verbose_warning_code(std::uint32_t code) {
    return code == 9 || code == 12 || code == 13 || code == 14 || code == 15;
}

// ---------------------------------------------------------------------------
// Raw blocks (RPU bitstream order; never sorted by this layer)
// ---------------------------------------------------------------------------

struct OfflineL2Block {
    std::uint16_t target_max_pq = 0;
    std::uint16_t trim_slope = kNeutralTrim12;
    std::uint16_t trim_offset = kNeutralTrim12;
    std::uint16_t trim_power = kNeutralTrim12;
    std::uint16_t trim_chroma_weight = kNeutralTrim12;
    std::uint16_t trim_saturation_gain = kNeutralTrim12;
    std::int32_t ms_weight = 2048;  // 13-bit signed on the wire (libdovi)
};

struct OfflineL8Block {
    std::uint8_t target_display_index = 0;  // TID
    std::uint8_t length = 0;                // 10/12/13/19/25
    std::uint16_t trim_slope = kNeutralTrim12;
    std::uint16_t trim_offset = kNeutralTrim12;
    std::uint16_t trim_power = kNeutralTrim12;
    std::uint16_t trim_chroma_weight = kNeutralTrim12;
    std::uint16_t trim_saturation_gain = kNeutralTrim12;
    std::uint16_t ms_weight = kNeutralTrim12;  // 12-bit unsigned
    // Absent fields carry libdovi Default values (2048 / 128), never zero.
    std::uint16_t target_mid_contrast = kNeutralTrim12;
    std::uint16_t clip_trim = kNeutralTrim12;
    std::array<std::uint8_t, 6> saturation_vector_field{kNeutralVec, kNeutralVec, kNeutralVec,
                                                        kNeutralVec, kNeutralVec, kNeutralVec};
    std::array<std::uint8_t, 6> hue_vector_field{kNeutralVec, kNeutralVec, kNeutralVec,
                                                 kNeutralVec, kNeutralVec, kNeutralVec};
};

// One parsed RPU NAL before inheritance/selection.  Short-lived.
struct OfflineRawFrame {
    std::uint32_t frame_index = 0;
    bool has_dm = false;
    bool dm_compressed = false;
    bool has_v29 = false;
    bool has_v40 = false;
    bool has_l1 = false;
    std::uint16_t l1_min_pq = 0;
    std::uint16_t l1_avg_pq = 0;
    std::uint16_t l1_max_pq = 0;
    bool has_l5 = false;
    std::uint16_t l5_top = 0;
    std::uint16_t l5_bottom = 0;
    std::uint16_t l5_left = 0;
    std::uint16_t l5_right = 0;
    std::uint16_t source_min_pq = 7;
    std::uint16_t source_max_pq = 3079;
    std::uint16_t source_diagonal = 42;
    std::array<std::int16_t, 9> ycc_to_rgb_coef{};
    std::array<std::uint32_t, 3> ycc_to_rgb_offset{};
    std::array<std::int16_t, 9> rgb_to_lms_coef{};
    std::vector<OfflineL2Block> l2;  // RPU order (cmv29)
    std::vector<OfflineL8Block> l8;  // RPU order (cmv40)
    std::uint32_t affected_dm_metadata_id = 0;
    std::uint32_t current_dm_metadata_id = 0;
    std::uint32_t scene_refresh_flag = 0;

    // Non-empty when the bridge failed for this NAL (or the
    // NAL was empty).  The timeline turns it into
    // "RPU frame <k>: <parse_error>" and ignores it when the NAL is outside the
    // active prefix (long RPU tail), exactly like 1.1.0.
    std::string parse_error;
};

// ---------------------------------------------------------------------------
// Resolved trim / per-frame metadata
// ---------------------------------------------------------------------------

struct OfflineTrim {
    std::uint16_t slope = kNeutralTrim12;
    std::uint16_t offset = kNeutralTrim12;
    std::uint16_t power = kNeutralTrim12;
    std::uint16_t chroma_weight = kNeutralTrim12;
    std::uint16_t saturation_gain = kNeutralTrim12;
    std::int32_t ms_weight = 2048;
};

enum class OfflineTrimSource : std::uint8_t { Neutral = 0, L2 = 1, L8 = 2 };

struct OfflineFrameMeta {
    std::uint32_t frame_index = 0;
    bool has_l1 = false;
    std::uint16_t l1_min_pq = 0;
    std::uint16_t l1_avg_pq = 0;
    std::uint16_t l1_max_pq = 0;
    bool has_l5 = false;
    std::uint16_t l5_top = 0;
    std::uint16_t l5_bottom = 0;
    std::uint16_t l5_left = 0;
    std::uint16_t l5_right = 0;
    std::uint16_t source_min_pq = 7;
    std::uint16_t source_max_pq = 3079;
    std::uint16_t source_diagonal = 42;
    std::array<std::int16_t, 9> ycc_to_rgb_coef{};
    std::array<std::uint32_t, 3> ycc_to_rgb_offset{};
    std::array<std::int16_t, 9> rgb_to_lms_coef{};
    OfflineTrimSource trim_source = OfflineTrimSource::Neutral;
    OfflineTrim trim{};
    std::uint8_t selected_tid = 0;  // 1/28/49 (L2) or any TID (L8) or 0
    std::uint32_t selected_block_index = kNoBlockIndex;
    std::uint32_t l2_block_count = 0;
    std::uint32_t l8_block_count = 0;
    std::uint32_t selected_block_count = 0;
    // Bits for every warning condition attributable to this frame, including
    // verbose-only codes and timeline-level SHORT_RPU (bit 0) / NO_DM_INHERIT
    // (bit 12).  Independent of the warning_mode used for callback events.
    std::uint32_t warning_mask = 0;
};

// ---------------------------------------------------------------------------
// Warning events
// ---------------------------------------------------------------------------

struct OfflineWarningEvent {
    std::uint32_t code = 0;
    std::uint32_t flags = 0;
    std::uint64_t frame_index = 0;
    std::uint64_t frame_end = 0;
    std::uint32_t tid = 0;
    std::uint32_t block_count = 0;
    std::uint64_t count = 0;
    std::uint64_t value0 = 0;
    std::uint64_t value1 = 0;
    std::uint64_t value2 = 0;
    std::string message;  // rebuilt by format_warning_message()
};

// Renders the §2.7.2 English message template for the event's current fields.
// Codes 10 and 11 have an extra variant required by the final decision:
//   * 10 with tid != 0: a known L2 TID was selected and the unknown target(s)
//     were ignored (the design template assumes the neutral case).
//   * 11: the unknown L8 TID's trim is still used (final decision A), so the
//     message must not claim neutral trim.
std::string format_warning_message(const OfflineWarningEvent &event);

// ---------------------------------------------------------------------------
// Selection (pure, per frame; raw must already be inheritance-resolved)
// ---------------------------------------------------------------------------

struct OfflineSelection {
    OfflineFrameMeta frame;
    // All warning conditions for this frame, including verbose-only codes,
    // sorted by (code, tid, flags, block_count, value0).  count == 1,
    // frame_index == frame_end == raw.frame_index.  SHORT_RPU / NO_DM_INHERIT
    // are timeline-level and never appear here.
    // message is filled by select_offline_frame() when format_messages is set;
    // the timeline disables that and formats only the events it delivers.
    std::vector<OfflineWarningEvent> events;
};

// Selection options.  Defaults preserve the public helper's full behaviour;
// the timeline disables event collection in NONE mode, filters verbose codes
// when the mode does not request them, and defers message formatting.
struct OfflineSelectOptions {
    bool collect_events = true;
    bool include_verbose = true;
    bool format_messages = true;
};

// L8 extras mask of one block: bit0 mid, bit1 clip, bit2 satvec, bit3 huevec.
// Non-neutral means mid/clip != 2048 or any vector entry != 128.  The libdovi
// defaults for absent fields are neutral, so no length gate is needed; the
// length is still recorded on the block.
std::uint32_t l8_extras_flags(const OfflineL8Block &block);

OfflineSelection select_offline_frame(const OfflineRawFrame &raw,
                                      const OfflineSelectOptions &options = {});

// ---------------------------------------------------------------------------
// Timeline
// ---------------------------------------------------------------------------

struct OfflineWarningMode {
    bool per_frame = false;  // DVT_WARN_MODE_PER_FRAME
    bool verbose = false;    // DVT_WARN_MODE_VERBOSE
    bool none = false;       // DVT_WARN_MODE_NONE (all events off)
};

struct OfflineTimelineOptions {
    OfflineWarningMode warning_mode{};
    // Per-frame mode event cap; 0 = unlimited.  Ignored in aggregate mode.
    std::uint64_t per_frame_event_cap = kDefaultPerFrameEventCap;
};

struct OfflineTimeline {
    std::vector<OfflineFrameMeta> frames;      // size == video_frames
    std::vector<OfflineWarningEvent> warnings; // selected by warning_mode
    std::uint64_t video_frames = 0;
    std::uint64_t rpu_frames = 0; // active RPU frames = min(rpu_nals, video_frames)
    std::uint64_t rpu_nals = 0;   // NALs supplied (may exceed rpu_frames)
    bool has_short_rpu = false;
    std::uint64_t short_rpu_padded_frames = 0;
    std::uint64_t per_frame_events_suppressed = 0; // per-frame cap only
};

// Builds the timeline and warnings.  Throws std::runtime_error with 1.1.0
// compatible messages on: video_frames == 0, no RPU frames, empty NAL, bridge
// parse/CRC error, first frame without DM, independent/compressed DM without
// L1, compressed DM without a previous frame.  The 1.1.0 whole-stream
// "no effective L2 2081" and duplicate-2081 errors do NOT apply to the offline
// path (decision C); they become neutral/L8 fallback or L2_DUPLICATE warnings.
//
// Semantics:
//   * rpu_frames = min(raw_frames.size(), video_frames); longer RPU tails are
//     ignored (including their parse errors).
//   * has_dm == 0: inherit the previous fully resolved frame (base, L1/L5,
//     trim selection, L5); verbose NO_DM_INHERIT.  First frame without DM is
//     an error.
//   * dm_compressed == 1: base (source PQ/diagonal, YCC->RGB, RGB->LMS)
//     inherits from the previous resolved frame; extension blocks (L1/L2/L5/L8)
//     come from this frame only.  Missing L1 / no previous frame is an error.
//   * Independent DM: missing L1 is an error.
//   * video_frames > rpu_frames: tail frames copy the last resolved frame's
//     effective metadata (including L5 and trim); one SHORT_RPU event
//     (value0/1/2 = video/rpu/padded); padded frames are not re-selected and
//     add no metadata warnings.
//   * warning_mask: metadata conditions from selection; bit 13 on inherited
//     no-DM frames; bit 0 on padded frames.
//   * Warning events:
//       - aggregate (default): group by (code, tid, flags, block_count,
//         value0); frame_index/frame_end = first/last frame, count = number of
//         frames.  SHORT_RPU is one event.  Sorted by (frame_index, code, tid,
//         flags, block_count, value0); SHORT_RPU therefore sorts last because
//         its frame_index is the first padded frame.
//       - per-frame: one event per condition with count=1 and
//         frame_index==frame_end; SHORT_RPU stays one clip-level event; cap
//         applies to metadata events, then one TRUNCATED event (value0=cap,
//         count=suppressed events, range = suppressed events).
//       - verbose adds codes 9/12/13/14/15; none suppresses everything
//         including SHORT_RPU (frames/masks are still computed).
OfflineTimeline build_offline_timeline(const std::vector<OfflineRawFrame> &rpu_frames,
                                       std::uint64_t video_frames,
                                       const OfflineTimelineOptions &options = {});

struct OfflineTimelineBuildResult {
    bool ok = false;
    std::string error;
    OfflineTimeline timeline;
};

// Non-throwing wrapper for C ABI use.
OfflineTimelineBuildResult try_build_offline_timeline(
    const std::vector<OfflineRawFrame> &rpu_frames, std::uint64_t video_frames,
    const OfflineTimelineOptions &options = {}) noexcept;

// ---------------------------------------------------------------------------
// ABI bridge
// ---------------------------------------------------------------------------

// Dispatches events through the C ABI callback.  message is materialized for
// the duration of each callback.  Exceptions thrown by a C++ callback are
// swallowed per event (the remaining events are still delivered).
void dispatch_offline_warnings(const std::vector<OfflineWarningEvent> &warnings,
                               dvt_warning_fn2 warn, void *warn_user);

}  // namespace dvtrim::offline
