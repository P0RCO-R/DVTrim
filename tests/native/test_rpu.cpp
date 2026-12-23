// Self-contained unit tests for the DVTrim 1.1 native RPU reader
// (src/cm29_rpu.hpp, src/cm29_rpu.cpp) linked against the libdovi C bridge
// staticlib (rpu_bridge/src/lib.rs).
//
// Build and run directly (output in a fresh temp directory):
//   T=$(mktemp -d /tmp/dvt-rfix-XXXXXX)
//   g++ -std=c++20 -O2 -ffp-contract=off -fno-fast-math -I src
//       tests/native/test_rpu.cpp src/cm29_rpu.cpp
//       /tmp/dvt-rs-o0LANv/release/libdvt_rpu_bridge.a
//       -lpthread -ldl -lm -o "$T/test_rpu" && "$T/test_rpu"
//
// Synthetic RPU NALs are built bit-exactly in this file (header, identity
// mapping, DM payload, CM v2.9 blocks, MPEG-2 CRC32, emulation prevention).
// External reference data is opt-in through environment variables:
//   DVTRIM_RPU_ASSETS_DIR  assets directory (rpu_l2_neutral.bin, ...)
//   DVTRIM_R04_RPU_DIR     R04 reference RPU directory
//   DVTRIM_R05_RPU_DIR     R05 reference variants directory
// When a variable is unset the tests print SKIP and pass; when it is set to
// a wrong or incomplete path the tests fail.

#include "cm29_rpu.hpp"

#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <initializer_list>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

using namespace dvtrim::cm29;

int g_checks = 0;
int g_failures = 0;

void check(bool cond, const std::string &what) {
    ++g_checks;
    if (!cond) {
        ++g_failures;
        std::printf("FAIL: %s\n", what.c_str());
    }
}

template <typename Fn>
void check_throws(Fn &&fn, const std::string &what, const std::string &needle) {
    ++g_checks;
    try {
        fn();
    } catch (const std::runtime_error &e) {
        const std::string msg = e.what();
        if (needle.empty() || msg.find(needle) != std::string::npos) return;
        ++g_failures;
        std::printf("FAIL: %s (message '%s' missing '%s')\n", what.c_str(), msg.c_str(),
                    needle.c_str());
        return;
    } catch (const std::exception &e) {
        ++g_failures;
        std::printf("FAIL: %s (wrong exception: %s)\n", what.c_str(), e.what());
        return;
    }
    ++g_failures;
    std::printf("FAIL: %s (did not throw)\n", what.c_str());
}

// ---------------------------------------------------------------------------
// Bit writer + Annex B NAL builder for synthetic RPUs (libdovi-compatible)
// ---------------------------------------------------------------------------

struct BitWriter {
    std::string bits;

    void u(std::uint64_t v, int n) {
        for (int i = n - 1; i >= 0; --i) bits.push_back(((v >> i) & 1) ? '1' : '0');
    }
    void bit(bool b) { bits.push_back(b ? '1' : '0'); }
    void ue(std::uint64_t v) {
        const std::uint64_t x = v + 1;
        int len = 0;
        for (std::uint64_t t = x; t; t >>= 1) ++len;
        for (int i = 1; i < len; ++i) bits.push_back('0');
        for (int i = len - 1; i >= 0; --i) bits.push_back(((x >> i) & 1) ? '1' : '0');
    }
    void se(std::int64_t v) { ue(v > 0 ? 2 * static_cast<std::uint64_t>(v) - 1 : static_cast<std::uint64_t>(-2 * v)); }
    void align_zero() {
        while (bits.size() % 8) bits.push_back('0');
    }
    std::vector<std::uint8_t> bytes() const {
        std::vector<std::uint8_t> out;
        for (std::size_t i = 0; i < bits.size(); i += 8) {
            std::uint8_t b = 0;
            for (std::size_t j = 0; j < 8; ++j) b = static_cast<std::uint8_t>((b << 1) | (bits[i + j] == '1'));
            out.push_back(b);
        }
        return out;
    }
};

std::uint32_t crc32_mpeg2(const std::uint8_t *data, std::size_t n) {
    std::uint32_t crc = 0xFFFFFFFFu;
    for (std::size_t i = 0; i < n; ++i) {
        crc ^= static_cast<std::uint32_t>(data[i]) << 24;
        for (int k = 0; k < 8; ++k) {
            if (crc & 0x80000000u)
                crc = (crc << 1) ^ 0x04C11DB7u;
            else
                crc <<= 1;
        }
    }
    return crc;
}

std::vector<std::uint8_t> escape_rbsp(const std::vector<std::uint8_t> &u) {
    std::vector<std::uint8_t> out;
    int zeros = 0;
    for (std::uint8_t b : u) {
        if (zeros >= 2 && b < 4) {
            out.push_back(3);
            zeros = 0;
        }
        out.push_back(b);
        zeros = (b == 0) ? zeros + 1 : 0;
    }
    return out;
}

struct SynthL2 {
    std::uint16_t target = 2081;
    std::uint16_t slope = 2048, offset = 2048, power = 2048;
    std::uint16_t chroma = 2048, sat = 2048;
    std::int32_t ms = 2048;
};

struct SynthL1 {
    bool present = true;
    std::uint16_t min_pq = 0, max_pq = 3079, avg_pq = 1229;
};

struct SynthL5 {
    bool present = true;
    std::uint16_t top = 0, bottom = 0, left = 0, right = 0;
};

struct SynthFrame {
    bool dm_present = true;
    bool compressed = false;  // header.reserved_zero_3bits == 1
    bool use_prev_mapping = false;
    std::uint8_t vdr_profile = 1;  // 0 => profile 5 (full range), 1 => profile 8 / FEL 7
    bool full_range = false;
    bool el_resample = false;
    bool disable_residual = true;
    std::uint8_t vdr_bit_depth_minus8 = 4;  // profile 7 when el_resample && !disable_residual
    std::array<std::int16_t, 9> ycc{9574, 0, 13802, 9574, -1540, -5348, 9574, 17610, 0};
    std::array<std::uint32_t, 3> off{16777216, 134217728, 134217728};
    std::array<std::int16_t, 9> lms{7222, 8771, 390, 2654, 12430, 1300, 0, 422, 15962};
    std::uint16_t source_min = 7, source_max = 3079, source_diag = 42;
    SynthL1 l1;
    std::vector<SynthL2> l2;  // empty => no L2 blocks (with L1 if present)
    SynthL5 l5;
    bool include_l8 = false;  // CM v2.9 L8 is invalid; used for error checks only
    int scene_refresh = 1;
};

void write_block_bits(BitWriter &w, const SynthFrame &f) {
    int count = (f.l1.present ? 1 : 0) + static_cast<int>(f.l2.size()) + (f.l5.present ? 1 : 0);
    w.ue(static_cast<std::uint64_t>(count));
    w.align_zero();
    if (f.l1.present) {
        w.ue(5);           // length bytes: 36 payload bits + 4 reserved
        w.u(1, 8);         // level 1
        w.u(f.l1.min_pq, 12);
        w.u(f.l1.max_pq, 12);
        w.u(f.l1.avg_pq, 12);
        w.u(0, 4);
    }
    for (const SynthL2 &b : f.l2) {
        w.ue(11);          // 85 payload bits + 3 reserved
        w.u(2, 8);
        w.u(b.target, 12);
        w.u(b.slope, 12);
        w.u(b.offset, 12);
        w.u(b.power, 12);
        w.u(b.chroma, 12);
        w.u(b.sat, 12);
        w.u(static_cast<std::uint64_t>(b.ms) & 0x1FFFu, 13);
        w.u(0, 3);
    }
    if (f.l5.present) {
        w.ue(7);           // 52 payload bits + 4 reserved
        w.u(5, 8);
        w.u(f.l5.left, 13);
        w.u(f.l5.right, 13);
        w.u(f.l5.top, 13);
        w.u(f.l5.bottom, 13);
        w.u(0, 4);
    }
}

std::vector<std::uint8_t> make_nal(const SynthFrame &f, int corruption = 0) {
    BitWriter w;
    w.u(0x19, 8);                       // rpu_nal_prefix
    w.u(2, 6);                          // rpu_type
    w.u(18, 11);                        // rpu_format (0x012)
    w.u(f.vdr_profile, 4);
    w.u(0, 4);                          // vdr_rpu_level
    w.bit(true);                        // vdr_seq_info_present_flag
    w.bit(false);                       // chroma_resampling_explicit_filter_flag
    w.u(0, 2);                          // coefficient_data_type
    w.ue(23);                           // coefficient_log2_denom
    w.u(1, 2);                          // vdr_rpu_normalized_idc
    w.bit(f.full_range);                // bl_video_full_range_flag
    w.ue(2);                            // bl_bit_depth_minus8
    w.ue(2);                            // el_bit_depth_minus8
    w.ue(f.vdr_bit_depth_minus8);       // vdr_bit_depth_minus8
    w.bit(false);                       // spatial_resampling_filter_flag
    w.u(f.compressed ? 1 : 0, 3);       // reserved_zero_3bits (1 => compressed DM)
    w.bit(f.el_resample);               // el_spatial_resampling_filter_flag
    w.bit(f.disable_residual);          // disable_residual_flag
    w.bit(f.dm_present);                // vdr_dm_metadata_present_flag
    w.bit(f.use_prev_mapping);          // use_prev_vdr_rpu_flag
    if (f.use_prev_mapping) w.ue(0);    // prev_vdr_rpu_id

    if (!f.use_prev_mapping) {
        // Identity polynomial mapping for 3 components.
        w.ue(0);                        // vdr_rpu_id
        w.ue(0);                        // mapping_color_space
        w.ue(0);                        // mapping_chroma_format_idc
        for (int c = 0; c < 3; ++c) {
            w.ue(0);                    // num_pivots_minus2
            w.u(0, 10);                 // pivot 0 (bl_bit_depth = 10)
            w.u(1023, 10);              // pivot 1
        }
        // Profile 7 (FEL) carries NLQ parameters between the curves and the
        // partition counts: nlq_method_idc (3 bits), nlq_num_pivots_minus2
        // (not in the bitstream; libdovi forces 0), nlq_pred_pivot_value[2] (10 bits
        // each, summing to 1023).
        // libdovi reads NLQ fields whenever rpu_format & 0x700 == 0 and
        // disable_residual_flag is false (profile 7 FEL / MEL).
        const bool fel = (!f.disable_residual);
        if (fel) {
            w.u(0, 3);                  // nlq_method_idc = LinearDeadzone
            // libdovi sets nlq_num_pivots_minus2 = 0 without reading bits.
            // NLQ_NUM_PIVOTS = 2 pivot values, summing to 1023.
            w.u(1023, 10);              // nlq_pred_pivot_value[0]
            w.u(0, 10);                 // nlq_pred_pivot_value[1]
        }
        w.ue(0);                        // num_x_partitions_minus1
        w.ue(0);                        // num_y_partitions_minus1
        for (int c = 0; c < 3; ++c) {
            // Chroma components use MMR (mapping_idc 1) in real profile 7
            // streams; luma uses the identity polynomial.  libdovi rejects
            // mapping_idc values outside {0,1} via unreachable!().
            if (fel && c > 0) {
                w.ue(1);                // mapping_idc = MMR
                w.u(0, 2);              // mmr_order_minus1
                w.se(0);                // mmr_constant_int
                w.u(0, 23);             // mmr_constant
                for (int j = 0; j < 1; ++j) {  // mmr_orders_count = order_minus1 + 1
                    for (int k = 0; k < 7; ++k) {  // MMR_MAX_COEFFS
                        w.se(0);        // mmr_coef_int
                        w.u(0, 23);     // mmr_coef
                    }
                }
            } else {
                w.ue(0);                // mapping_idc polynomial
                w.ue(0);                // poly_order_minus1
                w.bit(false);           // linear_interp_flag
                w.se(0);                // coef_int 0
                w.u(0, 23);             // coef 0
                w.se(1);                // coef_int 1
                w.u(0, 23);             // coef 1
            }
        }
        if (fel) {
            // rpu_data_nlq_param for 3 components.
            for (int c = 0; c < 3; ++c) {
                w.u(0, 10);             // nlq_offset (el_bit_depth = 10)
                w.ue(0);                // vdr_in_max_int
                w.u(0, 23);             // vdr_in_max
                w.ue(0);                // linear_deadzone_slope_int
                w.u(0, 23);             // linear_deadzone_slope
                w.ue(0);                // linear_deadzone_threshold_int
                w.u(0, 23);             // linear_deadzone_threshold
            }
        }
    }

    if (f.dm_present) {
        w.ue(0);                        // affected_dm_metadata_id
        w.ue(0);                        // current_dm_metadata_id
        w.ue(static_cast<std::uint64_t>(f.scene_refresh));
        if (!f.compressed) {
            for (int i = 0; i < 9; ++i) w.u(static_cast<std::uint16_t>(f.ycc[i]), 16);
            for (int i = 0; i < 3; ++i) w.u(f.off[i], 32);
            for (int i = 0; i < 9; ++i) w.u(static_cast<std::uint16_t>(f.lms[i]), 16);
            w.u(65535, 16);             // signal_eotf
            w.u(0, 16);                 // signal_eotf_param0
            w.u(0, 16);                 // signal_eotf_param1
            w.u(0, 32);                 // signal_eotf_param2
            w.u(12, 5);                 // signal_bit_depth
            w.u(0, 2);                  // signal_color_space
            w.u(0, 2);                  // signal_chroma_format
            w.u(1, 2);                  // signal_full_range_flag
            w.u(f.source_min, 12);
            w.u(f.source_max, 12);
            w.u(f.source_diag, 10);
        }
        write_block_bits(w, f);
    }
    w.align_zero();
    std::vector<std::uint8_t> u = w.bytes();
    std::uint32_t crc = crc32_mpeg2(u.data() + 1, u.size() - 1);
    if (corruption == 1) crc ^= 0x1u;  // CRC mismatch
    u.push_back(static_cast<std::uint8_t>((crc >> 24) & 0xFF));
    u.push_back(static_cast<std::uint8_t>((crc >> 16) & 0xFF));
    u.push_back(static_cast<std::uint8_t>((crc >> 8) & 0xFF));
    u.push_back(static_cast<std::uint8_t>(crc & 0xFF));
    u.push_back(0x80);
    if (corruption == 2) u.back() = 0x81;  // bad trailing byte
    return escape_rbsp(u);
}

std::vector<std::uint8_t> annexb(const std::vector<std::vector<std::uint8_t>> &nals, bool three_byte = false) {
    std::vector<std::uint8_t> out;
    for (const auto &n : nals) {
        if (three_byte) {
            out.push_back(0);
            out.push_back(0);
            out.push_back(1);
        } else {
            out.push_back(0);
            out.push_back(0);
            out.push_back(0);
            out.push_back(1);
        }
        out.insert(out.end(), n.begin(), n.end());
    }
    return out;
}

// Change the first Annex B start code's 0x01 byte to 0x02.  The following
// records then become the first start code seen by the splitter.
void corrupt_first_start_code(std::vector<std::uint8_t> &bytes) {
    for (std::size_t i = 0; i + 2 < bytes.size(); ++i) {
        if (bytes[i] == 0 && bytes[i + 1] == 0 && bytes[i + 2] == 1) {
            bytes[i + 2] = 2;
            return;
        }
    }
}

bool file_exists(const std::filesystem::path &p) {
    std::error_code ec;
    return std::filesystem::exists(p, ec) && std::filesystem::is_regular_file(p, ec);
}

std::optional<std::filesystem::path> env_dir(const char *var, const char *what) {
    const char *v = std::getenv(var);
    if (v == nullptr || *v == '\0') {
        std::printf("SKIP: %s (%s not set)\n", what, var);
        return std::nullopt;
    }
    const std::filesystem::path p(v);
    if (!std::filesystem::is_directory(p)) {
        check(false, std::string(var) + " is not a directory: " + p.string());
        return std::nullopt;
    }
    return p;
}

std::optional<std::filesystem::path> require_file(const std::filesystem::path &dir, const char *name) {
    const std::filesystem::path p = dir / name;
    if (!file_exists(p)) {
        check(false, "configured directory is missing " + p.string());
        return std::nullopt;
    }
    return p;
}

// Base frame used by most synthetic tests: profile 8.1, L1 + neutral L2 2081 + zero L5.
SynthFrame base_frame() {
    SynthFrame f;
    f.l2.push_back(SynthL2{});
    return f;
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

void test_split_start_codes() {
    const std::vector<std::uint8_t> raw = {0, 0, 0, 1, 0xAA, 0xBB, 0, 0, 1, 0xCC, 0, 0, 0, 1, 0xDD, 0xEE};
    const auto nals = split_annexb_nals(raw.data(), raw.size());
    check(nals.size() == 3, "split: three NALs for mixed 3/4-byte start codes");
    if (nals.size() == 3) {
        check(nals[0] == std::vector<std::uint8_t>({0xAA, 0xBB}), "split: 4-byte start code payload");
        check(nals[1] == std::vector<std::uint8_t>({0xCC}), "split: 3-byte start code payload");
        check(nals[2] == std::vector<std::uint8_t>({0xDD, 0xEE}), "split: second 4-byte start code payload");
    }
    const std::vector<std::uint8_t> zero4 = {0, 0, 0, 0, 0, 1, 0xAB};
    const auto nals2 = split_annexb_nals(zero4.data(), zero4.size());
    check(nals2.size() == 1 && nals2[0] == std::vector<std::uint8_t>({0xAB}),
          "split: zero run before 3-byte start code is not part of payload");
    check(split_annexb_nals(nullptr, 0).empty(), "split: null/empty yields no NALs");
    const std::vector<std::uint8_t> with_empty = {0, 0, 0, 1, 0xAA, 0, 0, 0, 1, 0, 0, 1, 0xCC};
    const auto nals3 = split_annexb_nals(with_empty.data(), with_empty.size());
    check(nals3.size() == 3 && nals3[0] == std::vector<std::uint8_t>({0xAA}) && nals3[1].empty() &&
              nals3[2] == std::vector<std::uint8_t>({0xCC}),
          "split: empty NAL between start codes preserved (no shift)");
}

void test_annexb_leading_data() {
    SynthFrame a = base_frame();
    a.l1 = SynthL1{true, 0, 3079, 1229};
    a.l2[0] = SynthL2{2081, 3000, 2500, 2000, 2500, 2500, 2048};
    SynthFrame b = base_frame();
    b.l1 = SynthL1{true, 0, 2500, 1000};
    const std::vector<std::vector<std::uint8_t>> nals = {make_nal(a), make_nal(b)};

    // Legal zero padding before the first start code, with both forms.
    for (bool three : {false, true}) {
        std::vector<std::uint8_t> bytes = annexb(nals, three);
        bytes.insert(bytes.begin(), 3, 0);
        const RpuTimeline tl = parse_rpu_bytes(bytes, 2);
        check(tl.frames.size() == 2 && tl.frames[0].l1_max_pq == 3079 &&
                  tl.frames[1].l1_max_pq == 2500,
              three ? "leading zeros + 3-byte start codes keep frame order"
                    : "leading zeros + 4-byte start codes keep frame order");
    }

    // A single bare NAL (no start code at all) keeps the legacy path.
    const RpuTimeline bare = parse_rpu_bytes(make_nal(a), 1);
    check(bare.frames.size() == 1 && bare.frames[0].l1_max_pq == 3079,
          "single bare NAL without start code parses as frame 0");

    // Corrupt only the first start code.  Both records are DEE-acceptable
    // (L1 + L2 2081), so the old reader would silently use B as frame 0.
    std::vector<std::uint8_t> bad = annexb(nals);
    corrupt_first_start_code(bad);
    check_throws([&] { (void)parse_rpu_bytes(bad, 2); },
                 "non-zero data before first start code is a frame-0 error",
                 "RPU frame 0: non-zero data before the first Annex B start code");
    check_throws([&] { (void)parse_rpu_bytes(bad, 1); },
                 "damaged first start code is not padded as a short RPU",
                 "RPU frame 0: non-zero data before the first Annex B start code");

    // Genuine short RPU still pads after a valid prefix.
    const RpuTimeline short_tl = parse_rpu_bytes(annexb({make_nal(a)}), 3);
    check(short_tl.frames.size() == 3 && short_tl.warning.has_value(),
          "genuine short RPU still pads and warns");
}

void test_long_rpu_short_video() {
    SynthFrame a = base_frame();
    a.l1 = SynthL1{true, 0, 3079, 1229};
    a.l2[0] = SynthL2{2081, 3000, 2500, 2000, 2500, 2500, 2048};
    const std::size_t count = 500;
    std::vector<std::vector<std::uint8_t>> nals;
    nals.reserve(count);
    for (std::size_t i = 0; i < count; ++i) nals.push_back(make_nal(a));
    const std::vector<std::uint8_t> bytes = annexb(nals);

    // A short video only parses the active prefix.
    const RpuTimeline short_tl = parse_rpu_bytes(bytes, 1);
    check(short_tl.frames.size() == 1 && short_tl.frames[0].l1_max_pq == 3079,
          "long RPU: short video parses only frame 0");
    check(!short_tl.warning.has_value(), "long RPU: short video is not a short RPU");

    // A long video parses every NAL and keeps the same frame 0 metadata.
    const RpuTimeline full_tl = parse_rpu_bytes(bytes, count);
    check(full_tl.frames.size() == count, "long RPU: full parse keeps all frames");
    check(full_tl.frames[0].l1_max_pq == 3079 &&
              full_tl.frames[count - 1].l1_max_pq == 3079,
          "long RPU: full parse metadata unchanged");

    // A damaged tail is ignored while outside the active prefix and reports
    // its zero-based frame index once it becomes active.
    std::vector<std::uint8_t> with_tail = bytes;
    with_tail.insert(with_tail.end(), {0x00, 0x00, 0x00, 0x01, 0xDE, 0xAD, 0xBE, 0xEF});
    const RpuTimeline tail_short = parse_rpu_bytes(with_tail, count);
    check(tail_short.frames.size() == count, "long RPU: damaged tail ignored for short video");
    check_throws([&] { (void)parse_rpu_bytes(with_tail, count + 1); },
                 "long RPU: damaged active tail names frame 500",
                 "RPU frame 500");
}

void test_synthetic_basic_and_policies() {
    SynthFrame a = base_frame();
    a.l1 = SynthL1{true, 0, 3079, 1229};
    a.l2[0] = SynthL2{2081, 3000, 2500, 2000, 2500, 2500, 2048};
    a.l5 = SynthL5{true, 280, 280, 0, 0};
    a.ycc = {9574, 0, 13802, 9574, -1540, -5348, 9574, 17610, 0};
    a.off = {16777216, 134217728, 134217728};
    a.lms = {5845, 9702, 837, 2568, 12256, 1561, 0, 679, 15705};
    a.source_min = 7;
    a.source_max = 3079;
    a.source_diag = 42;

    SynthFrame b = base_frame();
    b.l1 = SynthL1{true, 0, 2500, 1000};
    b.l2[0] = SynthL2{2081, 2048, 2048, 2048, 2048, 2048, 2048};
    b.l5 = SynthL5{true, 0, 0, 0, 0};

    const auto bytes = annexb({make_nal(a), make_nal(b)});
    const RpuTimeline tl = parse_rpu_bytes(bytes, 2);
    check(tl.frames.size() == 2, "synthetic: two frames parsed");
    check(!tl.warning.has_value(), "synthetic: no warning when lengths match");
    check(tl.message.empty(), "synthetic: empty message without warning");
    if (tl.frames.size() == 2) {
        const FrameMetadata &f0 = tl.frames[0];
        check(f0.frame_index == 0 && tl.frames[1].frame_index == 1, "synthetic: zero-based frame indices");
        check(f0.has_dm && f0.has_l1 && f0.has_l5, "synthetic: f0 has DM/L1/L5");
        check(f0.l1_min_pq == 0 && f0.l1_max_pq == 3079 && f0.l1_avg_pq == 1229, "synthetic: f0 L1 values");
        check(f0.l2_blocks.size() == 1, "synthetic: f0 one 2081 L2 block");
        if (f0.l2_blocks.size() == 1) {
            const L2Block &l2 = f0.l2_blocks[0];
            check(l2.target_max_pq == 2081 && l2.trim_slope == 3000 && l2.trim_offset == 2500 &&
                      l2.trim_power == 2000 && l2.trim_chroma_weight == 2500 &&
                      l2.trim_saturation_gain == 2500 && l2.ms_weight == 2048,
                  "synthetic: f0 L2 2081 fields");
        }
        check(f0.l5.offset_top == 280 && f0.l5.offset_bottom == 280 && f0.l5.offset_left == 0 &&
                  f0.l5.offset_right == 0,
              "synthetic: f0 dynamic L5 geometry preserved");
        check(f0.source_min_pq == 7 && f0.source_max_pq == 3079 && f0.source_diagonal == 42,
              "synthetic: f0 source PQ fields");
        check(f0.ycc_to_rgb_coef[0] == 9574 && f0.ycc_to_rgb_coef[5] == -5348 &&
                  f0.ycc_to_rgb_offset[1] == 134217728 && f0.rgb_to_lms_coef[0] == 5845 &&
                  f0.rgb_to_lms_coef[8] == 15705,
              "synthetic: f0 matrices and offsets");
        const FrameMetadata &f1 = tl.frames[1];
        check(f1.l1_max_pq == 2500 && f1.l1_avg_pq == 1000, "synthetic: f1 L1 values");
        check(f1.l2_blocks.size() == 1 && f1.l2_blocks[0].trim_slope == 2048, "synthetic: f1 neutral L2");
        check(f1.l5.offset_top == 0 && f1.l5.offset_bottom == 0, "synthetic: f1 L5 differs per frame");
    }

    // Same NALs with 3-byte start codes must parse identically.
    const auto bytes3 = annexb({make_nal(a), make_nal(b)}, true);
    const RpuTimeline tl3 = parse_rpu_bytes(bytes3, 2);
    check(tl3.frames.size() == 2 && tl3.frames[0].l1_max_pq == 3079 && tl3.frames[1].l5.offset_top == 0,
          "synthetic: 3-byte start codes parse identically");

    // Longer RPU than video: tail ignored, no warning.
    const RpuTimeline long_tl = parse_rpu_bytes(bytes, 1);
    check(long_tl.frames.size() == 1 && long_tl.frames[0].l1_max_pq == 3079,
          "long RPU: tail ignored for 1-frame video");
    check(!long_tl.warning.has_value(), "long RPU: no warning");

    // Shorter RPU than video: repeat last fully resolved frame (including L5),
    // single warning listing video/RPU/padded counts.
    const RpuTimeline short_tl = parse_rpu_bytes(bytes, 4);
    check(short_tl.frames.size() == 4, "short RPU: padded to video frame count");
    if (short_tl.frames.size() == 4) {
        check(short_tl.frames[2].frame_index == 2 && short_tl.frames[3].frame_index == 3,
              "short RPU: padded frame indices zero-based");
        check(short_tl.frames[3].l1_max_pq == 2500 && short_tl.frames[3].l5.offset_top == 0,
              "short RPU: tail repeats last frame effective metadata including L5");
    }
    check(short_tl.warning.has_value(), "short RPU: warning present");
    if (short_tl.warning) {
        check(short_tl.warning->video_frames == 4 && short_tl.warning->rpu_frames == 2 &&
                  short_tl.warning->padded_frames == 2,
              "short RPU: warning counts video=4 rpu=2 padded=2");
    }
    check(short_tl.message.find("4") != std::string::npos &&
              short_tl.message.find("2") != std::string::npos,
          "short RPU: single warning message carries counts");
}

void test_neutral_tail_and_dynamic_l5() {
    // Tail frame is neutral L2 with a non-zero L5: padding must repeat the
    // neutral tail metadata (including L5), not an earlier non-neutral L2.
    SynthFrame a = base_frame();
    a.l2[0] = SynthL2{2081, 3000, 2500, 2000, 2500, 2500, 2048};
    a.l5 = SynthL5{true, 0, 0, 0, 0};
    SynthFrame n = base_frame();
    n.l2[0] = SynthL2{};
    n.l5 = SynthL5{true, 120, 120, 0, 0};
    const auto bytes = annexb({make_nal(a), make_nal(n)});
    const RpuTimeline tl = parse_rpu_bytes(bytes, 4);
    check(tl.frames.size() == 4, "neutral tail: padded to 4 frames");
    if (tl.frames.size() == 4) {
        check(tl.frames[2].l2_blocks.size() == 1 && tl.frames[2].l2_blocks[0].trim_slope == 2048 &&
                  tl.frames[2].l2_blocks[0].trim_offset == 2048,
              "neutral tail: padded frames repeat neutral L2, not earlier non-neutral L2");
        check(tl.frames[2].l5.offset_top == 120 && tl.frames[3].l5.offset_bottom == 120,
              "neutral tail: padded frames repeat tail L5");
    }
    check(tl.warning && tl.warning->padded_frames == 2, "neutral tail: single warning padded=2");

    // Dynamic L5 changes per frame and is never cropped or clamped.
    SynthFrame f0 = base_frame();
    f0.l5 = SynthL5{true, 280, 280, 0, 0};
    SynthFrame f1 = base_frame();
    f1.l5 = SynthL5{true, 0, 0, 240, 240};
    SynthFrame f2 = base_frame();
    f2.l5 = SynthL5{true, 120, 120, 0, 0};
    f2.l1 = SynthL1{true, 0, 2000, 800};
    const RpuTimeline dyn = parse_rpu_bytes(annexb({make_nal(f0), make_nal(f1), make_nal(f2)}), 3);
    check(dyn.frames.size() == 3, "dynamic L5: three frames");
    if (dyn.frames.size() == 3) {
        check(dyn.frames[0].l5.offset_top == 280 && dyn.frames[0].l5.offset_bottom == 280 &&
                  dyn.frames[0].l5.offset_left == 0 && dyn.frames[0].l5.offset_right == 0,
              "dynamic L5: frame 0 top/bottom");
        check(dyn.frames[1].l5.offset_left == 240 && dyn.frames[1].l5.offset_right == 240 &&
                  dyn.frames[1].l5.offset_top == 0 && dyn.frames[1].l5.offset_bottom == 0,
              "dynamic L5: frame 1 left/right");
        check(dyn.frames[2].l5.offset_top == 120 && dyn.frames[2].l5.offset_bottom == 120 &&
                  dyn.frames[2].l1_max_pq == 2000,
              "dynamic L5: frame 2 independent L5 and L1");
        // L5 offsets are 13-bit fields; large values pass through unchanged.
        check(dyn.frames[1].l5.offset_left == 240 && dyn.frames[1].l5.offset_right == 240,
              "dynamic L5: not auto-cropped or clamped");
    }
}

void test_local_missing_l2_and_whole_stream_rules() {
    // Independent DM frame without L2 keeps L1 and uses neutral trims locally.
    // It is tested beside a frame carrying 2081 because a whole stream with
    // no effective 2081 anywhere is rejected below.
    SynthFrame with_2081 = base_frame();
    with_2081.l2[0] = SynthL2{2081, 3000, 2500, 2000, 2500, 2500, 2048};
    SynthFrame no_l2 = base_frame();
    no_l2.l2.clear();
    no_l2.l1 = SynthL1{true, 10, 3000, 1000};
    no_l2.l5 = SynthL5{true, 50, 50, 0, 0};
    const RpuTimeline local = parse_rpu_bytes(annexb({make_nal(with_2081), make_nal(no_l2)}), 2);
    check(local.frames.size() == 2 && local.frames[1].has_l1, "missing local L2: L1 preserved");
    if (local.frames.size() == 2) {
        check(local.frames[1].l1_min_pq == 10 && local.frames[1].l1_max_pq == 3000,
              "missing local L2: L1 values");
        check(local.frames[1].l2_blocks.empty(), "missing local L2: l2_blocks empty (neutral trims)");
        check(local.frames[1].has_l5 && local.frames[1].l5.offset_top == 50,
              "missing local L2: L5 preserved");
    }
    check_throws([&] { parse_rpu_bytes(annexb({make_nal(no_l2)}), 1); },
                 "single frame without any 2081 rejected", "2081");

    // A -> missing L2 -> A: middle frame uses neutral, not carried trims.
    SynthFrame a = base_frame();
    a.l2[0] = SynthL2{2081, 3000, 2500, 2000, 2500, 2500, 2048};
    SynthFrame mid = base_frame();
    mid.l2.clear();
    const RpuTimeline aba = parse_rpu_bytes(annexb({make_nal(a), make_nal(mid), make_nal(a)}), 3);
    check(aba.frames.size() == 3, "R04 A-missing-A: three frames");
    if (aba.frames.size() == 3) {
        check(aba.frames[0].l2_blocks.size() == 1 && aba.frames[0].l2_blocks[0].trim_slope == 3000,
              "R04 A-missing-A: frame 0 trims A");
        check(aba.frames[1].l2_blocks.empty(), "R04 A-missing-A: frame 1 neutral (no carry from A)");
        check(aba.frames[2].l2_blocks.size() == 1 && aba.frames[2].l2_blocks[0].trim_slope == 3000,
              "R04 A-missing-A: frame 2 trims A");
    }

    // Whole stream with no 2081 anywhere is an error.
    SynthFrame other = base_frame();
    other.l2[0].target = 2672;
    check_throws([&] { parse_rpu_bytes(annexb({make_nal(other)}), 1); },
                 "whole stream without 2081 rejected", "2081");
    SynthFrame no_l2_b = base_frame();
    no_l2_b.l2.clear();
    check_throws([&] { parse_rpu_bytes(annexb({make_nal(no_l2_b), make_nal(other)}), 2); },
                 "whole stream with only non-2081 L2 rejected", "2081");

    // Duplicate 2081 in one frame is an error naming the frame.
    SynthFrame dup = base_frame();
    dup.l2.push_back(SynthL2{2081, 2048, 2048, 2048, 2048, 2048, 2048});
    check_throws([&] { parse_rpu_bytes(annexb({make_nal(base_frame()), make_nal(dup)}), 2); },
                 "duplicate 2081 rejected with frame number", "RPU frame 1");
    check_throws([&] { parse_rpu_bytes(annexb({make_nal(dup)}), 1); },
                 "duplicate 2081 in frame 0 rejected", "RPU frame 0");

    // A duplicate 2081 in a tail frame beyond video_frames is ignored: only
    // the first min(nals.size(), video_frames) NALs are active.
    const RpuTimeline tail_dup =
        parse_rpu_bytes(annexb({make_nal(base_frame()), make_nal(dup)}), 1);
    check(tail_dup.frames.size() == 1 && tail_dup.frames[0].l2_blocks.size() == 1,
          "duplicate 2081 in ignored tail frame ignored");

    // Independent DM without L1 is an explicit error naming the frame.
    SynthFrame indep_no_l1 = base_frame();
    indep_no_l1.l1.present = false;
    check_throws([&] { parse_rpu_bytes(annexb({make_nal(base_frame()), make_nal(indep_no_l1)}), 2); },
                 "independent DM without L1 rejected with frame number",
                 "RPU frame 1: independent DM frame has no L1 metadata");
    SynthFrame indep_no_l1_no_l2 = indep_no_l1;
    indep_no_l1_no_l2.l2.clear();
    check_throws([&] { parse_rpu_bytes(annexb({make_nal(base_frame()), make_nal(indep_no_l1_no_l2)}), 2); },
                 "independent DM without L1 or L2 rejected with frame number",
                 "RPU frame 1: independent DM frame has no L1 metadata");

    // Other L2 targets alongside 2081 are kept in raw order and ignored for
    // selection; only the 2081 block is stored in l2_blocks?  The parser
    // stores the single 2081 block and ignores other targets.
    SynthFrame mixed = base_frame();
    mixed.l2.clear();
    mixed.l2.push_back(SynthL2{2672, 2600, 2300, 2100, 2000, 2700, 2048});
    mixed.l2.push_back(SynthL2{2081, 3000, 2500, 2000, 2500, 2500, 2048});
    const RpuTimeline mt = parse_rpu_bytes(annexb({make_nal(mixed)}), 1);
    check(mt.frames.size() == 1 && mt.frames[0].l2_blocks.size() == 1 &&
              mt.frames[0].l2_blocks[0].target_max_pq == 2081 &&
              mt.frames[0].l2_blocks[0].trim_slope == 3000,
          "mixed targets: 2081 block selected regardless of order");
}

void test_inheritance_and_compressed_dm() {
    // vdr_dm_metadata_present_flag == 0 inherits the previous fully resolved
    // frame (base + extensions).
    SynthFrame a = base_frame();
    a.l1 = SynthL1{true, 5, 3000, 1200};
    a.l2[0] = SynthL2{2081, 3000, 2500, 2000, 2500, 2500, 2048};
    a.l5 = SynthL5{true, 100, 100, 0, 0};
    a.source_min = 10;
    a.source_diag = 55;
    SynthFrame nodm;
    nodm.dm_present = false;
    nodm.use_prev_mapping = false;  // keeps the NAL above libdovi's 25-byte minimum
    const RpuTimeline inh = parse_rpu_bytes(annexb({make_nal(a), make_nal(nodm)}), 2);
    check(inh.frames.size() == 2, "no-DM inheritance: two frames");
    if (inh.frames.size() == 2) {
        check(!inh.frames[1].has_dm, "no-DM inheritance: has_dm false on inherited frame");
        check(inh.frames[1].l1_max_pq == 3000 && inh.frames[1].l1_avg_pq == 1200,
              "no-DM inheritance: L1 inherited");
        check(inh.frames[1].l2_blocks.size() == 1 && inh.frames[1].l2_blocks[0].trim_slope == 3000,
              "no-DM inheritance: L2 inherited");
        check(inh.frames[1].l5.offset_top == 100, "no-DM inheritance: L5 inherited");
        check(inh.frames[1].source_min_pq == 10 && inh.frames[1].source_diagonal == 55,
              "no-DM inheritance: source fields inherited");
    }
    // First frame without DM has nothing to inherit.
    check_throws([&] { parse_rpu_bytes(annexb({make_nal(nodm)}), 1); },
                 "first frame without DM rejected", "RPU frame 0");

    // Compressed DM: inherits base matrices/offsets/source fields, does NOT
    // inherit extension blocks (L1/L2/L5 stay local to the compressed frame).
    SynthFrame base = base_frame();
    base.l1 = SynthL1{true, 0, 3079, 1229};
    base.l2[0] = SynthL2{2081, 3000, 2500, 2000, 2500, 2500, 2048};
    base.l5 = SynthL5{true, 280, 280, 0, 0};
    base.source_min = 12;
    base.source_max = 3000;
    base.source_diag = 60;
    base.off = {123456, 234567, 345678};
    base.ycc[0] = 9000;
    base.lms[0] = 7000;

    SynthFrame comp = base_frame();
    comp.compressed = true;
    comp.l1 = SynthL1{true, 2, 1800, 600};
    comp.l2.clear();
    comp.l5 = SynthL5{false, 0, 0, 0, 0};
    comp.ycc.fill(0);
    comp.lms.fill(0);
    comp.off.fill(0);
    comp.source_min = 0;
    comp.source_max = 0;
    comp.source_diag = 0;

    SynthFrame comp_no_l1 = comp;
    comp_no_l1.l1 = SynthL1{false, 0, 0, 0};
    check_throws([&] { parse_rpu_bytes(annexb({make_nal(base), make_nal(comp_no_l1)}), 2); },
                 "compressed DM without L1 rejected with frame number",
                 "RPU frame 1: compressed DM frame has no L1 metadata");

    const RpuTimeline ct = parse_rpu_bytes(annexb({make_nal(base), make_nal(comp)}), 2);
    check(ct.frames.size() == 2, "compressed DM: two frames");
    if (ct.frames.size() == 2) {
        const FrameMetadata &f1 = ct.frames[1];
        check(f1.has_dm, "compressed DM: has_dm true");
        check(f1.ycc_to_rgb_coef[0] == 9000 && f1.rgb_to_lms_coef[0] == 7000 &&
                  f1.ycc_to_rgb_offset[0] == 123456 && f1.ycc_to_rgb_offset[2] == 345678,
              "compressed DM: base matrices and offsets inherited from previous frame");
        check(f1.source_min_pq == 12 && f1.source_max_pq == 3000 && f1.source_diagonal == 60,
              "compressed DM: source PQ fields inherited from previous frame");
        check(f1.has_l1 && f1.l1_max_pq == 1800 && f1.l1_avg_pq == 600,
              "compressed DM: local L1 kept");
        check(f1.l2_blocks.empty(), "compressed DM: L2 not inherited");
        check(!f1.has_l5 && f1.l5.offset_top == 0, "compressed DM: L5 not inherited");
    }

    // Compressed DM with its own extension blocks keeps those local blocks
    // while still inheriting base fields.
    SynthFrame comp_local = comp;
    comp_local.l1 = SynthL1{true, 1, 2000, 700};
    comp_local.l2.push_back(SynthL2{2081, 2600, 2300, 2100, 2000, 2700, 2048});
    comp_local.l5 = SynthL5{true, 40, 40, 0, 0};
    const RpuTimeline cl = parse_rpu_bytes(annexb({make_nal(base), make_nal(comp_local)}), 2);
    check(cl.frames.size() == 2, "compressed DM local blocks: two frames");
    if (cl.frames.size() == 2) {
        const FrameMetadata &f1 = cl.frames[1];
        check(f1.ycc_to_rgb_coef[0] == 9000 && f1.source_diagonal == 60,
              "compressed DM local blocks: base inherited");
        check(f1.has_l1 && f1.l1_max_pq == 2000 && f1.l1_avg_pq == 700,
              "compressed DM local blocks: local L1 kept");
        check(f1.l2_blocks.size() == 1 && f1.l2_blocks[0].trim_slope == 2600,
              "compressed DM local blocks: local L2 2081 kept");
        check(f1.has_l5 && f1.l5.offset_top == 40, "compressed DM local blocks: local L5 kept");
    }

    // Compressed DM as the first frame has no base metadata to inherit.
    check_throws([&] { parse_rpu_bytes(annexb({make_nal(comp)}), 1); },
                 "compressed DM without previous base rejected", "RPU frame 0");

    // Compressed DM after a frame that had no DM (inherits the frame before it).
    const RpuTimeline cc = parse_rpu_bytes(
        annexb({make_nal(base), make_nal(nodm), make_nal(comp)}), 3);
    check(cc.frames.size() == 3, "compressed DM after inherited frame: three frames");
    if (cc.frames.size() == 3) {
        check(cc.frames[2].ycc_to_rgb_coef[0] == 9000 && cc.frames[2].has_l1 &&
                  cc.frames[2].l1_max_pq == 1800 && cc.frames[2].l2_blocks.empty() &&
                  !cc.frames[2].has_l5,
              "compressed DM after inherited frame: base inherited, extensions local");
    }

    // Compressed DM with duplicate 2081 is rejected.
    SynthFrame comp_dup = comp;
    comp_dup.l2.push_back(SynthL2{2081, 2048, 2048, 2048, 2048, 2048, 2048});
    comp_dup.l2.push_back(SynthL2{2081, 3000, 2500, 2000, 2500, 2500, 2048});
    check_throws([&] { parse_rpu_bytes(annexb({make_nal(base), make_nal(comp_dup)}), 2); },
                 "compressed DM duplicate 2081 rejected", "RPU frame 1");
}

void test_fel_and_profile_handling() {
    // FEL (profile 7: vdr_rpu_profile 1, el_spatial_resampling_filter_flag 1,
    // disable_residual_flag 0, vdr_bit_depth_minus8 4) must be accepted.
    SynthFrame fel = base_frame();
    fel.vdr_profile = 1;
    fel.el_resample = true;
    fel.disable_residual = false;
    fel.vdr_bit_depth_minus8 = 4;
    fel.l2[0] = SynthL2{2081, 3000, 2500, 2000, 2500, 2500, 2048};
    const RpuTimeline tl = parse_rpu_bytes(annexb({make_nal(fel)}), 1);
    check(tl.frames.size() == 1 && tl.frames[0].has_dm && tl.frames[0].has_l1,
          "FEL profile 7 accepted with metadata");
    if (!tl.frames.empty() && !tl.frames[0].l2_blocks.empty())
        check(tl.frames[0].l2_blocks[0].trim_slope == 3000, "FEL profile 7: L2 values parsed");

    // Profile 5 full-range stream is also accepted (no profile rejection here).
    SynthFrame p5 = base_frame();
    p5.vdr_profile = 0;
    p5.full_range = true;
    const RpuTimeline t5 = parse_rpu_bytes(annexb({make_nal(p5)}), 1);
    check(t5.frames.size() == 1 && t5.frames[0].has_l1, "profile 5 accepted");
}

void test_errors_and_frame_numbers() {
    SynthFrame a = base_frame();
    SynthFrame b = base_frame();
    const std::vector<std::uint8_t> bad_crc = make_nal(b, 1);
    const auto bytes = annexb({make_nal(a), bad_crc});
    check_throws([&] { parse_rpu_bytes(bytes, 2); },
                 "CRC failure reports zero-based frame number", "RPU frame 1");
    check_throws([&] { parse_rpu_bytes(annexb({make_nal(b, 1)}), 1); },
                 "CRC failure in frame 0 reports frame 0", "RPU frame 0");
    check_throws([&] { parse_rpu_bytes(annexb({make_nal(a), make_nal(b, 2)}), 2); },
                 "bad trailing byte reports frame number", "RPU frame 1");

    // Corruption cannot be repaired by padding: even if the video has more
    // frames than the RPU, the damaged frame is an error.
    check_throws([&] { parse_rpu_bytes(bytes, 5); },
                 "damaged RPU cannot be padded", "RPU frame 1");

    // Empty file / zero frames.
    const std::vector<std::uint8_t> empty;
    check_throws([&] { parse_rpu_bytes(empty, 1); }, "empty RPU rejected", "empty");
    check_throws([&] { parse_rpu_bytes(nullptr, 0, 1); }, "null/zero RPU rejected", "empty");
    check_throws([&] { parse_rpu_bytes(annexb({make_nal(a)}), 0); },
                 "zero video frames rejected", "video_frames");
    check_throws([&] { parse_rpu_bytes(std::vector<std::uint8_t>{0, 0, 0, 1}, 1); },
                 "start code with empty NAL rejected", "RPU frame 0: empty NAL");
    const std::vector<std::vector<std::uint8_t>> empty_mid = {make_nal(a), {}, make_nal(b)};
    check_throws([&] { parse_rpu_bytes(annexb(empty_mid), 3); },
                 "empty NAL in active prefix reports its frame index", "RPU frame 1: empty NAL");
    const std::vector<std::vector<std::uint8_t>> empty_first = {{}, make_nal(a)};
    check_throws([&] { parse_rpu_bytes(annexb(empty_first), 2); },
                 "empty first NAL rejected with frame 0", "RPU frame 0: empty NAL");
    const RpuTimeline tail_empty = parse_rpu_bytes(annexb({make_nal(a), {}}), 1);
    check(tail_empty.frames.size() == 1, "empty tail NAL ignored beyond video_frames");

    // Tail NALs beyond min(nals.size(), video_frames) are ignored even when
    // damaged, duplicated or uniquely carrying 2081.
    const RpuTimeline tail_corrupt =
        parse_rpu_bytes(annexb({make_nal(a), make_nal(b, 1), make_nal(b, 2)}), 1);
    check(tail_corrupt.frames.size() == 1 && tail_corrupt.frames[0].l1_max_pq == 3079,
          "damaged tail NALs ignored beyond video_frames");

    SynthFrame only_tail_2081 = base_frame();
    only_tail_2081.l2[0] = SynthL2{2081, 3000, 2500, 2000, 2500, 2500, 2048};
    SynthFrame no_l2_prefix = base_frame();
    no_l2_prefix.l2.clear();
    check_throws([&] { parse_rpu_bytes(annexb({make_nal(no_l2_prefix), make_nal(only_tail_2081)}), 1); },
                 "unique 2081 in ignored tail does not satisfy whole-stream check", "2081");
    const RpuTimeline tail_2081 =
        parse_rpu_bytes(annexb({make_nal(base_frame()), make_nal(only_tail_2081)}), 1);
    check(tail_2081.frames.size() == 1 && tail_2081.frames[0].l2_blocks.size() == 1 &&
              tail_2081.frames[0].l2_blocks[0].trim_slope == 2048,
          "unique 2081 in tail ignored when active prefix already has 2081");
}

void test_file_io_and_assets() {
    const auto asset_dir = env_dir("DVTRIM_RPU_ASSETS_DIR", "asset RPU tests");
    if (asset_dir) {
        if (const auto p = require_file(*asset_dir, "rpu_l2_neutral.bin")) {
            const RpuTimeline neutral = parse_rpu_file(*p, 2);
            check(neutral.frames.size() == 2 && !neutral.warning.has_value(),
                  "asset rpu_l2_neutral.bin: 2 frames, no warning");
            if (neutral.frames.size() == 2) {
                for (std::size_t k = 0; k < 2; ++k) {
                    const FrameMetadata &f = neutral.frames[k];
                    check(f.frame_index == k, "asset neutral: frame index");
                    check(f.has_dm && f.has_l1 && f.has_l5, "asset neutral: DM/L1/L5 flags");
                    check(f.l1_min_pq == 0 && f.l1_max_pq == 3079 && f.l1_avg_pq == 1229,
                          "asset neutral: L1 (0,1229,3079)");
                    check(f.l2_blocks.size() == 1 && f.l2_blocks[0].target_max_pq == 2081 &&
                              f.l2_blocks[0].trim_slope == 2048 && f.l2_blocks[0].trim_offset == 2048 &&
                              f.l2_blocks[0].trim_power == 2048 && f.l2_blocks[0].trim_chroma_weight == 2048 &&
                              f.l2_blocks[0].trim_saturation_gain == 2048 && f.l2_blocks[0].ms_weight == 2048,
                          "asset neutral: neutral L2 2081");
                    check(f.l5.offset_top == 0 && f.l5.offset_bottom == 0 && f.l5.offset_left == 0 &&
                              f.l5.offset_right == 0,
                          "asset neutral: zero L5");
                    check(f.source_min_pq == 7 && f.source_max_pq == 3079 && f.source_diagonal == 42,
                          "asset neutral: source fields");
                    const std::array<std::int16_t, 9> want_ycc = {9574, 0, 13802, 9574, -1540, -5348, 9574, 17610, 0};
                    const std::array<std::uint32_t, 3> want_off = {16777216, 134217728, 134217728};
                    const std::array<std::int16_t, 9> want_lms = {7222, 8771, 390, 2654, 12430, 1300, 0, 422, 15962};
                    check(f.ycc_to_rgb_coef == want_ycc && f.ycc_to_rgb_offset == want_off &&
                              f.rgb_to_lms_coef == want_lms,
                          "asset neutral: matrices and offsets");
                }
            }
            const RpuTimeline short_asset = parse_rpu_file(*p, 5);
            check(short_asset.frames.size() == 5 && short_asset.warning &&
                      short_asset.warning->video_frames == 5 && short_asset.warning->rpu_frames == 2 &&
                      short_asset.warning->padded_frames == 3,
                  "asset neutral short: warning counts 5/2/3");
            if (short_asset.frames.size() == 5) {
                check(short_asset.frames[4].frame_index == 4 && short_asset.frames[4].l1_max_pq == 3079,
                      "asset neutral short: padded frame repeats tail metadata");
            }
            const RpuTimeline long_asset = parse_rpu_file(*p, 1);
            check(long_asset.frames.size() == 1 && !long_asset.warning.has_value(),
                  "asset neutral long: tail ignored");
        }
        if (const auto p = require_file(*asset_dir, "rpu_l2_non_neutral.bin")) {
            const RpuTimeline nn = parse_rpu_file(*p, 2);
            check(nn.frames.size() == 2 && nn.frames[0].l2_blocks.size() == 1,
                  "asset rpu_l2_non_neutral.bin parsed");
            if (!nn.frames.empty() && !nn.frames[0].l2_blocks.empty()) {
                const L2Block &l2 = nn.frames[0].l2_blocks[0];
                check(l2.trim_slope == 3000 && l2.trim_offset == 2500 && l2.trim_power == 2000 &&
                          l2.trim_chroma_weight == 2500 && l2.trim_saturation_gain == 2500 &&
                          l2.ms_weight == 2048,
                      "asset non-neutral: L2 values (3000,2500,2000,2500,2500,2048)");
            }
        }
        if (const auto p = require_file(*asset_dir, "rpu_extra_l1.bin")) {
            const RpuTimeline xl1 = parse_rpu_file(*p, 2);
            check(xl1.frames.size() == 2 && xl1.frames[0].l1_min_pq == 0 &&
                      xl1.frames[0].l1_max_pq == 2500 && xl1.frames[0].l1_avg_pq == 1000,
                  "asset rpu_extra_l1.bin: L1 (0,1000,2500)");
        }
        if (const auto p = require_file(*asset_dir, "rpu_extra_l2.bin")) {
            const RpuTimeline xl2 = parse_rpu_file(*p, 2);
            check(xl2.frames.size() == 2 && xl2.frames[0].l2_blocks.size() == 1 &&
                      xl2.frames[0].l2_blocks[0].trim_slope == 2600 &&
                      xl2.frames[0].l2_blocks[0].trim_saturation_gain == 2700,
                  "asset rpu_extra_l2.bin: L2 (2600,2300,2100,2000,2700,2048)");
        }
        if (const auto p = require_file(*asset_dir, "rpu_p3.bin")) {
            const RpuTimeline p3 = parse_rpu_file(*p, 2);
            check(p3.frames.size() == 2 && p3.frames[0].l2_blocks.size() == 1 &&
                      p3.frames[0].l2_blocks[0].trim_slope == 2048,
                  "asset rpu_p3.bin: neutral L2");
            if (!p3.frames.empty()) {
                const std::array<std::int16_t, 9> want_lms = {5845, 9702, 837, 2568, 12256, 1561, 0, 679, 15705};
                check(p3.frames[0].rgb_to_lms_coef == want_lms, "asset rpu_p3.bin: P3 RGB->LMS matrix");
                check(p3.frames[0].ycc_to_rgb_coef[0] == 9574, "asset rpu_p3.bin: YCC->RGB unchanged");
            }
        }
    }

    const auto r04 = env_dir("DVTRIM_R04_RPU_DIR", "R04 reference RPU tests");
    if (r04) {
        if (const auto p = require_file(*r04, "mid_none_r111.bin")) {
            const RpuTimeline mid = parse_rpu_file(*p, 3);
            check(mid.frames.size() == 3, "R04 mid_none_r111: 3 frames");
            if (mid.frames.size() == 3) {
                check(mid.frames[0].l2_blocks.size() == 1 && mid.frames[0].l2_blocks[0].trim_slope == 3000,
                      "R04 mid_none_r111: f0 trims A (3000)");
                check(mid.frames[1].l2_blocks.empty() && mid.frames[1].has_l1 && mid.frames[1].has_l5,
                      "R04 mid_none_r111: f1 neutral L2 with L1/L5");
                check(mid.frames[1].l1_min_pq == 0 && mid.frames[1].l1_max_pq == 3079 &&
                          mid.frames[1].l1_avg_pq == 1229,
                      "R04 mid_none_r111: f1 L1 (0,1229,3079)");
                check(mid.frames[2].l2_blocks.size() == 1 && mid.frames[2].l2_blocks[0].trim_slope == 3000,
                      "R04 mid_none_r111: f2 trims A (3000)");
            }
            const RpuTimeline mid_pad = parse_rpu_file(*p, 5);
            check(mid_pad.frames.size() == 5 && mid_pad.warning &&
                      mid_pad.warning->padded_frames == 2,
                  "R04 mid_none_r111 short: padded=2");
            if (mid_pad.frames.size() == 5) {
                check(mid_pad.frames[4].l2_blocks.size() == 1 &&
                          mid_pad.frames[4].l2_blocks[0].trim_slope == 3000,
                      "R04 mid_none_r111 short: tail repeats f2 A metadata");
            }
        }
        if (const auto p = require_file(*r04, "head_none_r111.bin")) {
            const RpuTimeline head = parse_rpu_file(*p, 3);
            check(head.frames.size() == 3 && head.frames[0].l2_blocks.empty() &&
                      head.frames[0].has_l1 && head.frames[1].l2_blocks.size() == 1 &&
                      head.frames[1].l2_blocks[0].trim_slope == 3000,
                  "R04 head_none_r111: f0 neutral L2, f1/f2 A");
        }
        if (const auto p = require_file(*r04, "ctl_carryA_r111.bin")) {
            const RpuTimeline ctl = parse_rpu_file(*p, 3);
            check(ctl.frames.size() == 3 && ctl.frames[0].l2_blocks.size() == 1 &&
                      ctl.frames[1].l2_blocks.size() == 1 && ctl.frames[2].l2_blocks.size() == 1,
                  "R04 ctl_carryA_r111: all frames carry A");
            if (ctl.frames.size() == 3) {
                check(ctl.frames[0].l2_blocks[0].trim_slope == 3000 &&
                          ctl.frames[0].l2_blocks[0].trim_offset == 2500 &&
                          ctl.frames[0].l2_blocks[0].trim_power == 2000,
                      "R04 ctl_carryA_r111: L2 A values");
            }
        }
    }

    const auto r05 = env_dir("DVTRIM_R05_RPU_DIR", "R05 reference RPU tests");
    if (r05) {
        if (const auto p = require_file(*r05, "s400_B/rpu_s400_B.bin")) {
            check_throws([&] { parse_rpu_file(*p, 1); },
                         "R05 s400_B rejected as no effective 2081", "2081");
        }
        if (const auto p = require_file(*r05, "m2081A_400B/rpu_m2081A_400B.bin")) {
            const RpuTimeline m = parse_rpu_file(*p, 1);
            check(m.frames.size() == 1 && m.frames[0].l2_blocks.size() == 1 &&
                      m.frames[0].l2_blocks[0].trim_slope == 3000,
                  "R05 m2081A_400B: 2081 A block selected among mixed targets");
        }
        if (const auto p = require_file(*r05, "m400B_2081A/rpu_m400B_2081A.bin")) {
            const RpuTimeline m2 = parse_rpu_file(*p, 1);
            check(m2.frames.size() == 1 && m2.frames[0].l2_blocks.size() == 1 &&
                      m2.frames[0].l2_blocks[0].trim_slope == 3000,
                  "R05 m400B_2081A: 2081 A block selected regardless of order");
        }
        if (const auto p = require_file(*r05, "dup2081_A_A2/rpu_dup2081_A_A2.bin")) {
            check_throws([&] { parse_rpu_file(*p, 1); }, "R05 dup2081_A_A2 rejected", "RPU frame 0");
        }
        if (const auto p = require_file(*r05, "dup2081_A2_A/rpu_dup2081_A2_A.bin")) {
            check_throws([&] { parse_rpu_file(*p, 1); }, "R05 dup2081_A2_A rejected", "RPU frame 0");
        }
        if (const auto p = require_file(*r05, "o400B_600C/rpu_o400B_600C.bin")) {
            check_throws([&] { parse_rpu_file(*p, 1); }, "R05 o400B_600C rejected (no 2081)", "2081");
        }
        if (const auto p = require_file(*r05, "o400B_600C_1000D/rpu_o400B_600C_1000D.bin")) {
            check_throws([&] { parse_rpu_file(*p, 1); },
                         "R05 o400B_600C_1000D rejected (no 2081)", "2081");
        }
    }

    const std::filesystem::path missing =
        std::filesystem::temp_directory_path() / "dvt-rpu-definitely-missing-7f3a9c.bin";
    check(!file_exists(missing), "missing-file test path must not exist");
    check_throws([&] { parse_rpu_file(missing, 1); }, "missing RPU file rejected", "cannot open");
}

}  // namespace

int main() {
    test_split_start_codes();
    test_annexb_leading_data();
    test_long_rpu_short_video();
    test_synthetic_basic_and_policies();
    test_neutral_tail_and_dynamic_l5();
    test_local_missing_l2_and_whole_stream_rules();
    test_inheritance_and_compressed_dm();
    test_fel_and_profile_handling();
    test_errors_and_frame_numbers();
    test_file_io_and_assets();
    std::printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures == 0 ? 0 : 1;
}
