// P1-B2a test harness: calls the Rust bridge v2 C ABI (dvt_rpu_parse_nal_v2)
// and the legacy v1 entry point (dvt_rpu_parse_nal) on every Annex B NAL of an
// RPU file, and prints one JSON document with both results per frame.
//
// This is the "C ABI caller" for the prototype: it exercises the exact struct
// layout the future `cm_offline_rpu.cpp` will use (via cm_offline_rpu.hpp) and
// the untouched 1.1.0 layout (via cm29_rpu.hpp).
//
// Build (see build.sh):
//   g++ -std=c++17 -O2 -I <workdir> -I <DVTrim/src>
//       bridge_v2_dump.cpp <libdvt_rpu_bridge.a> -lpthread -ldl -lm -o bridge_v2_dump
//
// Usage:
//   bridge_v2_dump dump <rpu-file>
//   bridge_v2_dump meta

#include "cm_offline_rpu.hpp"
#include "cm29_rpu.hpp"

#include <chrono>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

extern "C" int dvt_rpu_parse_nal(const std::uint8_t *nal, std::size_t len,
                                 dvtrim::cm29::BridgeRpuInfo *out, char *err,
                                 std::size_t err_cap);

namespace {

constexpr std::size_t kErrCap = 1024;

struct Start {
    std::size_t pos;
    std::size_t len;
};

// Same Annex B split as cm29_rpu.cpp: 4-byte start code preferred over the
// overlapping 3-byte form; empty payloads between start codes are preserved.
std::vector<std::vector<std::uint8_t>> split_annexb(const std::uint8_t *data, std::size_t size) {
    std::vector<std::vector<std::uint8_t>> out;
    if (data == nullptr || size == 0) return out;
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

std::string json_escape(const std::string &s) {
    std::string o;
    o.reserve(s.size() + 8);
    for (unsigned char c : s) {
        switch (c) {
            case '"': o += "\\\""; break;
            case '\\': o += "\\\\"; break;
            case '\n': o += "\\n"; break;
            case '\r': o += "\\r"; break;
            case '\t': o += "\\t"; break;
            default:
                if (c < 0x20) {
                    char buf[8];
                    std::snprintf(buf, sizeof buf, "\\u%04x", c);
                    o += buf;
                } else {
                    o += static_cast<char>(c);
                }
        }
    }
    return o;
}

void emit_u8s(const char *name, const std::uint8_t *v, std::size_t n) {
    std::printf("\"%s\":[", name);
    for (std::size_t i = 0; i < n; ++i) std::printf("%s%u", i ? "," : "", v[i]);
    std::printf("]");
}

void emit_old(const dvtrim::cm29::BridgeRpuInfo &o) {
    std::printf("\"has_dm\":%u,\"dm_compressed\":%u,\"has_l1\":%u,\"has_l5\":%u,",
                o.has_dm, o.dm_compressed, o.has_l1, o.has_l5);
    std::printf("\"source_min_pq\":%u,\"source_max_pq\":%u,\"source_diagonal\":%u,",
                o.source_min_pq, o.source_max_pq, o.source_diagonal);
    std::printf("\"l1_min_pq\":%u,\"l1_max_pq\":%u,\"l1_avg_pq\":%u,",
                o.l1_min_pq, o.l1_max_pq, o.l1_avg_pq);
    std::printf("\"ycc_to_rgb_coef\":[");
    for (int i = 0; i < 9; ++i) std::printf("%s%d", i ? "," : "", o.ycc_to_rgb_coef[i]);
    std::printf("],\"ycc_to_rgb_offset\":[");
    for (int i = 0; i < 3; ++i) std::printf("%s%u", i ? "," : "", o.ycc_to_rgb_offset[i]);
    std::printf("],\"rgb_to_lms_coef\":[");
    for (int i = 0; i < 9; ++i) std::printf("%s%d", i ? "," : "", o.rgb_to_lms_coef[i]);
    std::printf("],");
    std::printf("\"l5_top\":%u,\"l5_bottom\":%u,\"l5_left\":%u,\"l5_right\":%u,",
                o.l5_top, o.l5_bottom, o.l5_left, o.l5_right);
    std::printf("\"l2_2081_count\":%u,", o.l2_2081_count);
    std::printf("\"trim_slope\":%u,\"trim_offset\":%u,\"trim_power\":%u,",
                o.trim_slope, o.trim_offset, o.trim_power);
    std::printf("\"trim_chroma_weight\":%u,\"trim_saturation_gain\":%u,\"ms_weight\":%d",
                o.trim_chroma_weight, o.trim_saturation_gain, o.ms_weight);
}

void emit_v2(const dvtrim::offline::BridgeRpuInfoV2 &v) {
    std::printf("\"has_dm\":%u,\"dm_compressed\":%u,\"has_v29\":%u,\"has_v40\":%u,",
                v.has_dm, v.dm_compressed, v.has_v29, v.has_v40);
    std::printf("\"has_l1\":%u,\"l1_count\":%u,\"has_l5\":%u,\"l5_count\":%u,",
                v.has_l1, v.l1_count, v.has_l5, v.l5_count);
    std::printf("\"source_min_pq\":%u,\"source_max_pq\":%u,\"source_diagonal\":%u,",
                v.source_min_pq, v.source_max_pq, v.source_diagonal);
    std::printf("\"l1_min_pq\":%u,\"l1_max_pq\":%u,\"l1_avg_pq\":%u,",
                v.l1_min_pq, v.l1_max_pq, v.l1_avg_pq);
    std::printf("\"ycc_to_rgb_coef\":[");
    for (int i = 0; i < 9; ++i) std::printf("%s%d", i ? "," : "", v.ycc_to_rgb_coef[i]);
    std::printf("],\"ycc_to_rgb_offset\":[");
    for (int i = 0; i < 3; ++i) std::printf("%s%u", i ? "," : "", v.ycc_to_rgb_offset[i]);
    std::printf("],\"rgb_to_lms_coef\":[");
    for (int i = 0; i < 9; ++i) std::printf("%s%d", i ? "," : "", v.rgb_to_lms_coef[i]);
    std::printf("],");
    std::printf("\"l5_top\":%u,\"l5_bottom\":%u,\"l5_left\":%u,\"l5_right\":%u,",
                v.l5_top, v.l5_bottom, v.l5_left, v.l5_right);
    std::printf("\"l2_count\":%u,\"l8_count\":%u,\"l2_overflow\":%u,\"l8_overflow\":%u,",
                v.l2_count, v.l8_count, v.l2_overflow, v.l8_overflow);
    std::printf("\"affected_dm_metadata_id\":%u,\"current_dm_metadata_id\":%u,\"scene_refresh_flag\":%u,",
                v.affected_dm_metadata_id, v.current_dm_metadata_id, v.scene_refresh_flag);
    std::printf("\"l2\":[");
    for (std::uint32_t i = 0; i < v.l2_count; ++i) {
        const auto &b = v.l2[i];
        std::printf("%s{\"target_max_pq\":%u,\"trim_slope\":%u,\"trim_offset\":%u,\"trim_power\":%u,"
                    "\"trim_chroma_weight\":%u,\"trim_saturation_gain\":%u,\"ms_weight\":%d}",
                    i ? "," : "", b.target_max_pq, b.trim_slope, b.trim_offset, b.trim_power,
                    b.trim_chroma_weight, b.trim_saturation_gain, b.ms_weight);
    }
    std::printf("],\"l8\":[");
    for (std::uint32_t i = 0; i < v.l8_count; ++i) {
        const auto &b = v.l8[i];
        std::printf("%s{\"target_display_index\":%u,\"length\":%u,\"trim_slope\":%u,"
                    "\"trim_offset\":%u,\"trim_power\":%u,\"trim_chroma_weight\":%u,"
                    "\"trim_saturation_gain\":%u,\"ms_weight\":%u,\"target_mid_contrast\":%u,"
                    "\"clip_trim\":%u,",
                    i ? "," : "", b.target_display_index, b.length, b.trim_slope, b.trim_offset,
                    b.trim_power, b.trim_chroma_weight, b.trim_saturation_gain, b.ms_weight,
                    b.target_mid_contrast, b.clip_trim);
        emit_u8s("saturation_vector_field", b.saturation_vector_field, 6);
        std::printf(",");
        emit_u8s("hue_vector_field", b.hue_vector_field, 6);
        std::printf("}");
    }
    std::printf("]");
}

void emit_meta() {
    using V2 = dvtrim::offline::BridgeRpuInfoV2;
    using L2 = dvtrim::offline::BridgeL2BlockV2;
    using L8 = dvtrim::offline::BridgeL8BlockV2;
    std::printf("{\"rust_constants\":{\"DVT_RPU_MAX_L2\":8,\"DVT_RPU_MAX_L8\":5},");
    std::printf("\"sizeof\":{\"DvtRpuInfoV2\":%zu,\"DvtL2BlockV2\":%zu,\"DvtL8BlockV2\":%zu},",
                sizeof(V2), sizeof(L2), sizeof(L8));
    std::printf("\"alignof\":{\"DvtRpuInfoV2\":%zu,\"DvtL2BlockV2\":%zu,\"DvtL8BlockV2\":%zu},",
                alignof(V2), alignof(L2), alignof(L8));
#define OFF(st, f) std::printf("\"" #f "\":%zu,", offsetof(st, f))
    std::printf("\"offsets\":{");
    OFF(V2, has_dm); OFF(V2, dm_compressed); OFF(V2, has_v29); OFF(V2, has_v40);
    OFF(V2, has_l1); OFF(V2, l1_count); OFF(V2, has_l5); OFF(V2, l5_count);
    OFF(V2, source_min_pq); OFF(V2, source_max_pq); OFF(V2, source_diagonal);
    OFF(V2, l1_min_pq); OFF(V2, l1_max_pq); OFF(V2, l1_avg_pq);
    OFF(V2, ycc_to_rgb_coef); OFF(V2, ycc_to_rgb_offset); OFF(V2, rgb_to_lms_coef);
    OFF(V2, l5_top); OFF(V2, l5_bottom); OFF(V2, l5_left); OFF(V2, l5_right);
    OFF(V2, l2_count); OFF(V2, l8_count); OFF(V2, l2_overflow); OFF(V2, l8_overflow);
    OFF(V2, affected_dm_metadata_id); OFF(V2, current_dm_metadata_id);
    OFF(V2, scene_refresh_flag); OFF(V2, l2);
    std::printf("\"l8\":%zu},", offsetof(V2, l8));
    std::printf("\"l2_offsets\":{");
    OFF(L2, target_max_pq); OFF(L2, trim_slope); OFF(L2, trim_offset); OFF(L2, trim_power);
    OFF(L2, trim_chroma_weight); OFF(L2, trim_saturation_gain); OFF(L2, ms_weight);
    std::printf("\"reserved\":%zu},", offsetof(L2, reserved));
    std::printf("\"l8_offsets\":{");
    OFF(L8, target_display_index); OFF(L8, length); OFF(L8, reserved0);
    OFF(L8, trim_slope); OFF(L8, trim_offset); OFF(L8, trim_power);
    OFF(L8, trim_chroma_weight); OFF(L8, trim_saturation_gain); OFF(L8, ms_weight);
    OFF(L8, target_mid_contrast); OFF(L8, clip_trim);
    OFF(L8, saturation_vector_field); OFF(L8, hue_vector_field);
    std::printf("\"reserved1\":%zu},", offsetof(L8, reserved1));
#undef OFF
    std::printf("\"legacy_sizeof\":{\"BridgeRpuInfo\":%zu}}\n",
                sizeof(dvtrim::cm29::BridgeRpuInfo));
}

int dump(const std::string &path) {
    std::ifstream f(path, std::ios::binary);
    if (!f) {
        std::fprintf(stderr, "cannot open %s\n", path.c_str());
        return 2;
    }
    std::vector<std::uint8_t> data((std::istreambuf_iterator<char>(f)),
                                   std::istreambuf_iterator<char>());
    const auto nals = split_annexb(data.data(), data.size());

    std::printf("{\"file\":\"%s\",\"bytes\":%zu,\"nal_count\":%zu,\"frames\":[",
                json_escape(path).c_str(), data.size(), nals.size());
    for (std::size_t i = 0; i < nals.size(); ++i) {
        char err_old[kErrCap] = {0};
        char err_v2[kErrCap] = {0};
        dvtrim::cm29::BridgeRpuInfo old_info{};
        dvtrim::offline::BridgeRpuInfoV2 v2_info{};
        // Fill the outputs with a sentinel to prove they are only written on
        // success (the ABI promises "out is only written on success").
        std::memset(&old_info, 0xA5, sizeof old_info);
        std::memset(&v2_info, 0x5A, sizeof v2_info);
        const int rc_old = dvt_rpu_parse_nal(nals[i].data(), nals[i].size(), &old_info, err_old,
                                             sizeof err_old);
        const int rc_v2 = dvt_rpu_parse_nal_v2(nals[i].data(), nals[i].size(), &v2_info, err_v2,
                                               sizeof err_v2);
        std::printf("%s{\"index\":%zu,\"nal_len\":%zu,", i ? "," : "", i, nals[i].size());
        std::printf("\"old\":{\"rc\":%d,\"err\":\"%s\"", rc_old, json_escape(err_old).c_str());
        if (rc_old == 0) {
            std::printf(",\"info\":{");
            emit_old(old_info);
            std::printf("}");
        }
        std::printf("},\"v2\":{\"rc\":%d,\"err\":\"%s\"", rc_v2, json_escape(err_v2).c_str());
        if (rc_v2 == 0) {
            std::printf(",\"info\":{");
            emit_v2(v2_info);
            std::printf("}");
        }
        std::printf("}}");
    }
    std::printf("]}\n");
    return 0;
}


void emit_args() {
    const std::uint8_t byte = 0;
    dvtrim::cm29::BridgeRpuInfo old_info{};
    dvtrim::offline::BridgeRpuInfoV2 v2_info{};
    struct R {
        const char *name;
        int rc;
        std::string msg;
    };
    std::vector<R> out;
    auto run = [&](const char *name, bool null_nal, bool null_out, std::size_t len) {
        char e[128] = {0};
        const std::uint8_t *p = null_nal ? nullptr : &byte;
        std::memset(&v2_info, 0x5A, sizeof v2_info);
        int rc = dvt_rpu_parse_nal_v2(p, len, null_out ? nullptr : &v2_info, e, sizeof e);
        bool untouched = true;
        const auto *raw = reinterpret_cast<const std::uint8_t *>(&v2_info);
        for (std::size_t i = 0; i < sizeof v2_info; ++i) {
            if (raw[i] != 0x5A) { untouched = false; break; }
        }
        std::string msg = e;
        out.push_back(R{name, rc, msg + (untouched ? "" : " [OUT-WRITTEN]")});
    };
    run("v2_null_nal", true, false, 8);
    run("v2_null_out", false, true, 1);
    run("v2_empty_nal", false, false, 0);
    std::printf("{\"cases\":[");
    for (std::size_t i = 0; i < out.size(); ++i) {
        std::printf("%s{\"name\":\"%s\",\"rc\":%d,\"err\":\"%s\"}", i ? "," : "", out[i].name,
                    out[i].rc, json_escape(out[i].msg).c_str());
    }
    std::printf("],");
    // Same three cases through the legacy entry point.
    std::vector<R> lo;
    {
        char e[128] = {0};
        std::memset(&old_info, 0xA5, sizeof old_info);
        int rc = dvt_rpu_parse_nal(nullptr, 8, &old_info, e, sizeof e);
        lo.push_back(R{"old_null_nal", rc, e});
    }
    {
        char e[128] = {0};
        int rc = dvt_rpu_parse_nal(&byte, 1, nullptr, e, sizeof e);
        lo.push_back(R{"old_null_out", rc, e});
    }
    {
        char e[128] = {0};
        int rc = dvt_rpu_parse_nal(&byte, 0, &old_info, e, sizeof e);
        lo.push_back(R{"old_empty_nal", rc, e});
    }
    std::printf("\"legacy_cases\":[");
    for (std::size_t i = 0; i < lo.size(); ++i) {
        std::printf("%s{\"name\":\"%s\",\"rc\":%d,\"err\":\"%s\"}", i ? "," : "", lo[i].name,
                    lo[i].rc, json_escape(lo[i].msg).c_str());
    }
    std::printf("]}\n");
}

int bench(const std::string &path, long iters) {
    std::ifstream f(path, std::ios::binary);
    if (!f) return 2;
    std::vector<std::uint8_t> data((std::istreambuf_iterator<char>(f)),
                                   std::istreambuf_iterator<char>());
    const auto nals = split_annexb(data.data(), data.size());
    if (nals.empty()) return 2;
    auto timeit = [&](bool v2) {
        dvtrim::cm29::BridgeRpuInfo oi{};
        dvtrim::offline::BridgeRpuInfoV2 vi{};
        char e[256] = {0};
        // Warm up.
        for (const auto &n : nals) {
            if (v2) dvt_rpu_parse_nal_v2(n.data(), n.size(), &vi, e, sizeof e);
            else dvt_rpu_parse_nal(n.data(), n.size(), &oi, e, sizeof e);
        }
        const auto t0 = std::chrono::steady_clock::now();
        for (long it = 0; it < iters; ++it) {
            for (const auto &n : nals) {
                if (v2) dvt_rpu_parse_nal_v2(n.data(), n.size(), &vi, e, sizeof e);
                else dvt_rpu_parse_nal(n.data(), n.size(), &oi, e, sizeof e);
            }
        }
        const auto t1 = std::chrono::steady_clock::now();
        return std::chrono::duration<double, std::nano>(t1 - t0).count() /
               static_cast<double>(iters * static_cast<long>(nals.size()));
    };
    const double v2 = timeit(true);
    const double old = timeit(false);
    std::printf("{\"file\":\"%s\",\"nal_count\":%zu,\"iters\":%ld,"
                "\"v2_ns_per_nal\":%.1f,\"old_ns_per_nal\":%.1f}\n",
                json_escape(path).c_str(), nals.size(), iters, v2, old);
    return 0;
}

}  // namespace

int main(int argc, char **argv) {
    if (argc < 2) {
        std::fprintf(stderr, "usage: bridge_v2_dump <dump <rpu> | meta | args | bench <rpu> [iters]>\n");
        return 2;
    }
    if (std::strcmp(argv[1], "meta") == 0) {
        emit_meta();
        return 0;
    }
    if (std::strcmp(argv[1], "args") == 0) {
        emit_args();
        return 0;
    }
    if (std::strcmp(argv[1], "dump") == 0 && argc >= 3) {
        return dump(argv[2]);
    }
    if (std::strcmp(argv[1], "bench") == 0 && argc >= 3) {
        return bench(argv[2], argc >= 4 ? std::atol(argv[3]) : 2000);
    }
    std::fprintf(stderr, "usage: bridge_v2_dump <dump <rpu> | meta | args | bench <rpu> [iters]>\n");
    return 2;
}
