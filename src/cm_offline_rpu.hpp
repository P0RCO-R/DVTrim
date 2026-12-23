#pragma once

// DVTrim 1.2.0 offline (CM 2.9) RPU bridge v2 mirror and offline RPU reader.
//
// C++ mirror of the `dvt_rpu_parse_nal_v2` ABI in `rpu_bridge/src/lib.rs`
// (Bridge v2).  The legacy 96-byte `dvtrim::cm29::BridgeRpuInfo` /
// `dvt_rpu_parse_nal` used by the DEE path are unchanged and live in
// `cm29_rpu.hpp`.
//
// Layout contract (also asserted on the Rust side in `rpu_bridge/src/lib.rs`):
//   BridgeL2BlockV2   20 bytes, align 4
//   BridgeL8BlockV2   36 bytes, align 2
//   BridgeRpuInfoV2  444 bytes, align 4
//
// `has_dm == 0` (no DM metadata in the frame) returns an all-zero struct.
// `l2[]` holds every CM v2.9 Level 2 block in RPU bitstream order (NOT sorted);
// `l8[]` holds every CM v4.0 Level 8 block in RPU bitstream order (NOT
// sorted).  `l2_count` / `l8_count` are the number of valid entries in
// `l2[]` / `l8[]` and never exceed the array sizes; `l2_overflow` /
// `l8_overflow` is set if more blocks existed and were dropped.  With libdovi
// 3.3.2 (`level2_count <= 8`, `level8_count <= 5` enforced by validate) the
// overflow flags are unreachable through the parser.
//
// L8 blocks whose `length` omits trailing fields carry the libdovi defaults
// (target_mid_contrast / clip_trim = 2048, vectors = 128), never zero.
// L2 `ms_weight` is 13-bit signed (validated [-1, 4095]); L8 `ms_weight` is
// 12-bit unsigned [0, 4095].
//
// The reader below (Annex B split -> bridge v2 -> OfflineRawFrame) is the
// offline replacement for the DEE `parse_one_nal` path; `cm29_rpu.cpp` is
// untouched.  Production parses only the active prefix min(nals, video_frames)
// so long-RPU tail errors are ignored, exactly like the 1.1.0 DEE reader.

#include <cstddef>
#include <cstdint>

namespace dvtrim::offline {

// Must match `DVT_RPU_MAX_L2` / `DVT_RPU_MAX_L8` in rpu_bridge/src/lib.rs.
inline constexpr std::size_t kBridgeMaxL2 = 8;
inline constexpr std::size_t kBridgeMaxL8 = 5;

// One CM v2.9 Level 2 block, in RPU bitstream order.
struct BridgeL2BlockV2 {
    std::uint16_t target_max_pq;
    std::uint16_t trim_slope;
    std::uint16_t trim_offset;
    std::uint16_t trim_power;
    std::uint16_t trim_chroma_weight;
    std::uint16_t trim_saturation_gain;
    std::int32_t ms_weight;  // 13-bit signed on the wire
    std::uint32_t reserved;
};

// One CM v4.0 Level 8 block, in RPU bitstream order.
struct BridgeL8BlockV2 {
    std::uint8_t target_display_index;
    std::uint8_t length;  // 10, 12, 13, 19 or 25
    std::uint16_t reserved0;
    std::uint16_t trim_slope;
    std::uint16_t trim_offset;
    std::uint16_t trim_power;
    std::uint16_t trim_chroma_weight;
    std::uint16_t trim_saturation_gain;
    std::uint16_t ms_weight;  // 12-bit unsigned on the wire
    std::uint16_t target_mid_contrast;
    std::uint16_t clip_trim;
    std::uint8_t saturation_vector_field[6];
    std::uint8_t hue_vector_field[6];
    std::uint8_t reserved1[4];
};

struct BridgeRpuInfoV2 {
    std::uint8_t has_dm;
    std::uint8_t dm_compressed;
    std::uint8_t has_v29;
    std::uint8_t has_v40;
    std::uint8_t has_l1;
    std::uint8_t l1_count;
    std::uint8_t has_l5;
    std::uint8_t l5_count;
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
    std::uint32_t l2_count;
    std::uint32_t l8_count;
    std::uint8_t l2_overflow;
    std::uint8_t l8_overflow;
    std::uint32_t affected_dm_metadata_id;
    std::uint32_t current_dm_metadata_id;
    std::uint32_t scene_refresh_flag;
    BridgeL2BlockV2 l2[kBridgeMaxL2];
    BridgeL8BlockV2 l8[kBridgeMaxL8];
};

static_assert(sizeof(BridgeL2BlockV2) == 20, "BridgeL2BlockV2 ABI must be 20 bytes");
static_assert(alignof(BridgeL2BlockV2) == 4, "BridgeL2BlockV2 alignment");
static_assert(offsetof(BridgeL2BlockV2, target_max_pq) == 0, "BridgeL2BlockV2.target_max_pq offset");
static_assert(offsetof(BridgeL2BlockV2, ms_weight) == 12, "BridgeL2BlockV2.ms_weight offset");
static_assert(offsetof(BridgeL2BlockV2, reserved) == 16, "BridgeL2BlockV2.reserved offset");

static_assert(sizeof(BridgeL8BlockV2) == 36, "BridgeL8BlockV2 ABI must be 36 bytes");
static_assert(alignof(BridgeL8BlockV2) == 2, "BridgeL8BlockV2 alignment");
static_assert(offsetof(BridgeL8BlockV2, target_display_index) == 0, "BridgeL8BlockV2.target_display_index offset");
static_assert(offsetof(BridgeL8BlockV2, length) == 1, "BridgeL8BlockV2.length offset");
static_assert(offsetof(BridgeL8BlockV2, trim_slope) == 4, "BridgeL8BlockV2.trim_slope offset");
static_assert(offsetof(BridgeL8BlockV2, ms_weight) == 14, "BridgeL8BlockV2.ms_weight offset");
static_assert(offsetof(BridgeL8BlockV2, target_mid_contrast) == 16, "BridgeL8BlockV2.target_mid_contrast offset");
static_assert(offsetof(BridgeL8BlockV2, clip_trim) == 18, "BridgeL8BlockV2.clip_trim offset");
static_assert(offsetof(BridgeL8BlockV2, saturation_vector_field) == 20, "BridgeL8BlockV2.saturation_vector_field offset");
static_assert(offsetof(BridgeL8BlockV2, hue_vector_field) == 26, "BridgeL8BlockV2.hue_vector_field offset");
static_assert(offsetof(BridgeL8BlockV2, reserved1) == 32, "BridgeL8BlockV2.reserved1 offset");

static_assert(sizeof(BridgeRpuInfoV2) == 444, "BridgeRpuInfoV2 ABI must be 444 bytes");
static_assert(alignof(BridgeRpuInfoV2) == 4, "BridgeRpuInfoV2 alignment");
static_assert(offsetof(BridgeRpuInfoV2, has_dm) == 0, "BridgeRpuInfoV2.has_dm offset");
static_assert(offsetof(BridgeRpuInfoV2, dm_compressed) == 1, "BridgeRpuInfoV2.dm_compressed offset");
static_assert(offsetof(BridgeRpuInfoV2, has_v29) == 2, "BridgeRpuInfoV2.has_v29 offset");
static_assert(offsetof(BridgeRpuInfoV2, has_v40) == 3, "BridgeRpuInfoV2.has_v40 offset");
static_assert(offsetof(BridgeRpuInfoV2, has_l1) == 4, "BridgeRpuInfoV2.has_l1 offset");
static_assert(offsetof(BridgeRpuInfoV2, l1_count) == 5, "BridgeRpuInfoV2.l1_count offset");
static_assert(offsetof(BridgeRpuInfoV2, has_l5) == 6, "BridgeRpuInfoV2.has_l5 offset");
static_assert(offsetof(BridgeRpuInfoV2, l5_count) == 7, "BridgeRpuInfoV2.l5_count offset");
static_assert(offsetof(BridgeRpuInfoV2, source_min_pq) == 8, "BridgeRpuInfoV2.source_min_pq offset");
static_assert(offsetof(BridgeRpuInfoV2, l1_min_pq) == 14, "BridgeRpuInfoV2.l1_min_pq offset");
static_assert(offsetof(BridgeRpuInfoV2, ycc_to_rgb_coef) == 20, "BridgeRpuInfoV2.ycc_to_rgb_coef offset");
static_assert(offsetof(BridgeRpuInfoV2, ycc_to_rgb_offset) == 40, "BridgeRpuInfoV2.ycc_to_rgb_offset offset");
static_assert(offsetof(BridgeRpuInfoV2, rgb_to_lms_coef) == 52, "BridgeRpuInfoV2.rgb_to_lms_coef offset");
static_assert(offsetof(BridgeRpuInfoV2, l5_top) == 70, "BridgeRpuInfoV2.l5_top offset");
static_assert(offsetof(BridgeRpuInfoV2, l5_right) == 76, "BridgeRpuInfoV2.l5_right offset");
static_assert(offsetof(BridgeRpuInfoV2, l2_count) == 80, "BridgeRpuInfoV2.l2_count offset");
static_assert(offsetof(BridgeRpuInfoV2, l8_count) == 84, "BridgeRpuInfoV2.l8_count offset");
static_assert(offsetof(BridgeRpuInfoV2, l2_overflow) == 88, "BridgeRpuInfoV2.l2_overflow offset");
static_assert(offsetof(BridgeRpuInfoV2, l8_overflow) == 89, "BridgeRpuInfoV2.l8_overflow offset");
static_assert(offsetof(BridgeRpuInfoV2, affected_dm_metadata_id) == 92, "BridgeRpuInfoV2.affected_dm_metadata_id offset");
static_assert(offsetof(BridgeRpuInfoV2, current_dm_metadata_id) == 96, "BridgeRpuInfoV2.current_dm_metadata_id offset");
static_assert(offsetof(BridgeRpuInfoV2, scene_refresh_flag) == 100, "BridgeRpuInfoV2.scene_refresh_flag offset");
static_assert(offsetof(BridgeRpuInfoV2, l2) == 104, "BridgeRpuInfoV2.l2 offset");
static_assert(offsetof(BridgeRpuInfoV2, l8) == 264, "BridgeRpuInfoV2.l8 offset");

// Convenience aliases mirroring the Rust type names.
using DvtL2BlockV2 = BridgeL2BlockV2;
using DvtL8BlockV2 = BridgeL8BlockV2;
using DvtRpuInfoV2 = BridgeRpuInfoV2;

// The bridge's numeric status codes (same values as the legacy bridge).
inline constexpr int kBridgeOk = 0;
inline constexpr int kBridgeEArg = -1;
inline constexpr int kBridgeEParse = -2;
inline constexpr int kBridgeEPanic = -3;

}  // namespace dvtrim::offline

// Bridge v2 entry point exported by rpu_bridge/src/lib.rs (Rust staticlib).
// Declared at global scope with C linkage, mirroring how cm29_rpu.cpp declares
// the legacy `dvt_rpu_parse_nal`.
extern "C" int dvt_rpu_parse_nal_v2(const std::uint8_t *nal, std::size_t len,
                                    dvtrim::offline::BridgeRpuInfoV2 *out, char *err,
                                    std::size_t err_cap);

// ---------------------------------------------------------------------------
// Offline RPU reader (bridge v2 -> OfflineRawFrame)
// ---------------------------------------------------------------------------

#include "cm_offline_meta.hpp"

#include <filesystem>
#include <string>
#include <vector>

namespace dvtrim::offline {

// Result of parsing an RPU file: the parsed active frames plus the total NAL
// count in the file.  `active.size() == min(total_nals, video_frames)`.
struct ParsedRpu {
    std::vector<OfflineRawFrame> active;
    std::uint64_t total_nals = 0;
};

// Converts one successful bridge v2 result into an OfflineRawFrame.  The
// overflow flags are unreachable with libdovi 3.3.2 (L2 <= 8, L8 <= 5 are
// enforced by validate); if they ever appear the frame gets a parse_error and
// is rejected by the timeline (defensive).
OfflineRawFrame raw_from_bridge(const BridgeRpuInfoV2 &info, std::uint32_t frame_index = 0);

// Annex B splitter shared with the DEE reader (cm_annexb.hpp): a 4-byte start
// code is preferred over the overlapping 3-byte form, empty payloads are
// preserved, and bytes before the first start code must be zero padding.
std::vector<std::vector<std::uint8_t>> split_annexb_nals_v2(const std::uint8_t *data,
                                                            std::size_t size);

// Parses the first min(nals, video_frames) NALs; bridge/empty-NAL failures are
// stored in parse_error, not thrown (the timeline reports them with the 1.1.0
// "RPU frame <k>: ..." text).  Throws "RPU file is empty" for null/zero-size
// input.  With no start code the whole buffer is passed as one bare NAL.
// Non-zero bytes before the first start code produce a frame-0 parse error
// (the next record is never promoted to frame 0); zero padding is accepted.
// `video_frames == 0` means "parse every NAL" (used by tests only).
std::vector<OfflineRawFrame> parse_rpu_nals_v2(const std::uint8_t *data, std::size_t size,
                                               std::uint64_t video_frames);
std::vector<OfflineRawFrame> parse_rpu_bytes_v2(const std::vector<std::uint8_t> &data,
                                                std::uint64_t video_frames);

// File errors throw std::runtime_error with the 1.1.0 texts:
// "cannot open RPU file: ...", "cannot determine RPU file size: ...",
// "cannot read RPU file: ...", "RPU file is empty".
// Only the active prefix is parsed; tail NALs are counted but never passed to
// the bridge.
ParsedRpu parse_rpu_file_v2(const std::filesystem::path &rpu_path, std::uint64_t video_frames);

}  // namespace dvtrim::offline
