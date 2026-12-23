// DVTrim 1.2.0 e2e tool: render one RGB16 frame through the offline clip's
// test-only RGB16 -> RGB16 path (render_rgb16_frame).
//
// Usage:
//   dvtrim_render_rgb16 --rpu PATH --video-frames N --frame K
//                       --width W --height H --in IN.raw --out OUT.raw
//                       [--kernel default|scalar]
//
// --kernel selects the row kernel: "default" (also "avx2") uses the AVX2
// kernels, "scalar" uses the scalar reference kernels.  Both are bit-exact;
// the option is used by the P1-B3b acceptance script to check both paths.
//
// IN.raw / OUT.raw are interleaved RGB16, little-endian, contiguous
// (width * height * 3 uint16 samples).  This tool is used by the acceptance
// script work/v1_2/p1_b3a/scripts/e2e_rgb16.py; it is not part of the public
// C ABI.

#include "cm_offline_clip.hpp"
#include "cm_offline_meta.hpp"

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

namespace {

void usage() {
    std::cerr << "usage: dvtrim_render_rgb16 --rpu PATH --video-frames N --frame K "
                 "--width W --height H --in IN.raw --out OUT.raw "
                 "[--kernel default|avx2|scalar]\n";
}

std::uint64_t parse_u64(const char *s) {
    char *end = nullptr;
    const unsigned long long v = std::strtoull(s, &end, 10);
    if (end == s || *end != '\0') throw std::runtime_error(std::string("bad number: ") + s);
    return static_cast<std::uint64_t>(v);
}

}  // namespace

int main(int argc, char **argv) {
    std::string rpu, in_path, out_path;
    std::uint64_t video_frames = 0, frame = 0;
    std::uint32_t width = 0, height = 0;
    dvtrim::offline::KernelMode kernel = dvtrim::offline::KernelMode::Default;
    try {
        for (int i = 1; i < argc; ++i) {
            const std::string a = argv[i];
            auto next = [&]() -> const char * {
                if (i + 1 >= argc) throw std::runtime_error("missing value for " + a);
                return argv[++i];
            };
            if (a == "--rpu") rpu = next();
            else if (a == "--video-frames") video_frames = parse_u64(next());
            else if (a == "--frame") frame = parse_u64(next());
            else if (a == "--width") width = static_cast<std::uint32_t>(parse_u64(next()));
            else if (a == "--height") height = static_cast<std::uint32_t>(parse_u64(next()));
            else if (a == "--in") in_path = next();
            else if (a == "--out") out_path = next();
            else if (a == "--kernel") {
                const std::string k = next();
                if (k == "default" || k == "avx2") {
                    kernel = dvtrim::offline::KernelMode::Default;
                } else if (k == "scalar") {
                    kernel = dvtrim::offline::KernelMode::Scalar;
                } else {
                    throw std::runtime_error("unknown kernel: " + k);
                }
            } else {
                usage();
                return 2;
            }
        }
        if (rpu.empty() || in_path.empty() || out_path.empty() || width == 0 || height == 0 ||
            video_frames == 0) {
            usage();
            return 2;
        }
        const std::size_t samples =
            static_cast<std::size_t>(width) * static_cast<std::size_t>(height) * 3u;
        std::vector<std::uint16_t> in(samples);
        {
            std::ifstream f(in_path, std::ios::binary);
            if (!f) throw std::runtime_error("cannot open " + in_path);
            if (!f.read(reinterpret_cast<char *>(in.data()),
                        static_cast<std::streamsize>(samples * 2))) {
                throw std::runtime_error("short read: " + in_path);
            }
        }
        auto clip = dvtrim::offline::create_offline_clip(
            std::filesystem::path(rpu), video_frames, dvtrim::offline::OfflineTimelineOptions{});
        std::vector<std::uint16_t> out(samples);
        dvtrim::offline::render_rgb16_frame(*clip, frame, width, height, in.data(), out.data(),
                                            kernel);
        std::ofstream f(out_path, std::ios::binary);
        if (!f) throw std::runtime_error("cannot write " + out_path);
        f.write(reinterpret_cast<const char *>(out.data()),
                static_cast<std::streamsize>(samples * 2));
        if (!f) throw std::runtime_error("short write: " + out_path);
    } catch (const std::exception &e) {
        std::cerr << "dvtrim_render_rgb16: " << e.what() << "\n";
        return 1;
    }
    return 0;
}
