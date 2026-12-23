#pragma once

// DVTrim 1.2.0 offline (CM 2.9) RPU bridge v2 mirror.
//
// C++ mirror of the `dvt_rpu_parse_nal_v2` ABI in
// `rpu_bridge/src/lib.rs` (Bridge v2).  The legacy 96-byte
// `dvtrim::cm29::BridgeRpuInfo` / `dvt_rpu_parse_nal` used by the DEE path are
// unchanged and live in `cm29_rpu.hpp`.
//
// Scope of this header (P1-B2a prototype): types + `static_assert` layout
// checks + the C ABI declaration.  The offline RPU reader that turns these
// blocks into `OfflineRawFrame` / warnings (design §3.1 `cm_offline_rpu.cpp`)
// is a later task; see the integration notes at the bottom.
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
// Integration notes (P1-B2a, not implemented here; see REPORT_p1_bridge_v2.md)
//
// 1. `cm_offline_rpu.cpp` (new, offline engine) replaces the DEE
//    `parse_one_nal` -> `dvt_rpu_parse_nal` path with:
//        BridgeRpuInfoV2 raw{};
//        int rc = dvt_rpu_parse_nal_v2(nal, len, &raw, err, sizeof err);
//    Map `rc != 0` to a `std::runtime_error` naming the zero-based RPU frame
//    index (same text style as the 1.1.0 reader: "RPU frame <k>: <bridge
//    message>").  `DVT_RPU_E_ARG` is a programming error; `_E_PARSE` carries
//    libdovi's `{e:#}` text; `_E_PANIC` should be surfaced verbatim.
// 2. Reject `raw.l2_overflow || raw.l8_overflow` (unreachable with libdovi
//    3.3.2) before reading the arrays.
// 3. `raw.has_dm == 0` keeps the 1.1.0 no-DM inheritance rule (inherit the
//    previous fully resolved frame; first frame without DM is an error).
// 4. `raw.has_v29 == 0` means no CM v2.9 container: treat as no L2/L1/L5;
//    `raw.has_v40 == 0` means no L8.  `l2[]` / `l8[]` are already in RPU
//    bitstream order, so the selection layer must NOT sort them (the old
//    2081-only helper `l2_2081_count` is replaced by scanning `raw.l2`).
// 5. The legacy DEE reader (`cm29_rpu.cpp`) stays on `dvt_rpu_parse_nal` /
//    `BridgeRpuInfo`; the two symbols coexist in the same staticlib.  No
//    change to `cm29_rpu.hpp` is required.
// 6. L1/L5 first-block values keep the 1.1.0 "first block wins" semantics;
//    `l1_count` / `l5_count` are exposed so the offline layer can raise the
//    duplicate warnings if the lead decides to (libdovi validate currently
//    allows at most one L1 and one L5, so counts are 0 or 1).
// ---------------------------------------------------------------------------
