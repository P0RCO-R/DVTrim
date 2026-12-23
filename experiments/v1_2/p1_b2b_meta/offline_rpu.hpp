// DVTrim 1.2.0 P1-B2b — offline RPU reader (bridge v2 -> OfflineRawFrame).
//
// Prototype only.  It reuses the P1-B2a bridge v2 staticlib
// (`dvt_rpu_parse_nal_v2`, 444-byte BridgeRpuInfoV2) and the same Annex B
// splitting rules as 1.1.0 `cm29_rpu.cpp`.  Per-frame parse/CRC errors are
// carried as `OfflineRawFrame::parse_error` so `build_offline_timeline()` can
// report them with the 1.1.0 "RPU frame <k>: <message>" text and ignore them
// when the NAL is outside the active prefix (long RPU tail).
//
// In the real integration this file replaces the DEE `parse_one_nal` path in
// `cm_offline_rpu.cpp`; the DEE reader (`cm29_rpu.cpp`) stays untouched.

#pragma once

#include "cm_offline_rpu.hpp"  // P1-B2a bridge v2 mirror (-I ../p1_bridge_v2)
#include "offline_meta.hpp"

#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <string>
#include <vector>

namespace dvtrim::offline {

// Converts one successful bridge v2 result into an OfflineRawFrame.  The
// overflow flags are unreachable with libdovi 3.3.2 (L2 <= 8, L8 <= 5 are
// enforced by validate); if they ever appear the frame gets a parse_error and
// is rejected by the timeline (defensive, tested synthetically).
OfflineRawFrame raw_from_bridge(const BridgeRpuInfoV2 &info, std::uint32_t frame_index = 0);

// Annex B splitter identical to 1.1.0 `split_impl` (cm29_rpu.cpp): a 4-byte
// start code is preferred over the overlapping 3-byte form, bytes before the
// first start code are ignored, empty payloads are preserved.
std::vector<std::vector<std::uint8_t>> split_annexb_nals_v2(const std::uint8_t *data,
                                                            std::size_t size);

// Parses every NAL; bridge/empty-NAL failures are stored in parse_error, not
// thrown.  Throws "RPU file is empty" for null/zero-size input.  With no start
// code the whole buffer is passed as one bare NAL (same as 1.1.0).
std::vector<OfflineRawFrame> parse_rpu_nals_v2(const std::uint8_t *data, std::size_t size);
std::vector<OfflineRawFrame> parse_rpu_bytes_v2(const std::vector<std::uint8_t> &data);

// File errors throw std::runtime_error with the 1.1.0 texts:
// "cannot open RPU file: ...", "cannot determine RPU file size: ...",
// "cannot read RPU file: ...", "RPU file is empty".
std::vector<OfflineRawFrame> parse_rpu_file_v2(const std::filesystem::path &rpu_path);

// ---------------------------------------------------------------------------
// Prototype of the dvt_create_ex() flow (no dvt_clip / rendering here).
// ---------------------------------------------------------------------------

struct PrototypeCreateResult {
    // 0 = DVT_OK, 1 = DVT_E_ARG, 2 = DVT_E_RPU (numeric values of dvt_status).
    int status = 0;
    std::string error;
    OfflineTimeline timeline;
};

// Validates opts, parses the RPU file, builds the timeline and dispatches the
// warning events through `warn` (if non-null).  Mirrors the proposed
// dvt_create_ex contract; see warning_collector.hpp for the option validation
// and the full call flow (including where the immutable clip/timeline and the
// per-clip params cache would be stored in production).
PrototypeCreateResult prototype_create_ex(const char *rpu_path_utf8, std::uint64_t video_frames,
                                          const dvt_create_opts *opts, dvt_warning_fn2 warn,
                                          void *warn_user);

}  // namespace dvtrim::offline
