// General acceptance probe for the native CM 2.9 pipeline.
//
// Usage:
//   render_probe input.yuv rpu.bin output.yuv width height frames [10|12]
//   render_probe input.yuv rpu.bin output.yuv width height frames \
//       [--input-bits 10|12 | --bits 10|12 | --10bit | --12bit]
//
// Input is little-endian YUV420P 16-bit words (10-bit or 12-bit, default 12).
// 10-bit input samples are shifted left by 2 into the native 12-bit domain.
// Each frame is rendered with parse_rpu_file + ToneCache + render_frame_12to16.
// The 16-bit renderer output is checked for zero low 6 bits and converted
// back to 10-bit (>> 6), written as little-endian 16-bit words.

#include "cm29_cache.hpp"
#include "cm29_frame.hpp"
#include "cm29_rpu.hpp"
#include "cm29_types.hpp"

#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

namespace cm = dvtrim::cm29;

namespace {

const char *kUsage =
    "usage: render_probe input.yuv rpu.bin output.yuv width height frames "
    "[10|12]\n";

std::uint16_t rd16(const std::uint8_t *p) {
    return static_cast<std::uint16_t>(
        static_cast<std::uint16_t>(p[0]) |
        (static_cast<std::uint16_t>(p[1]) << 8));
}

void wr16(std::uint8_t *p, std::uint16_t v) {
    p[0] = static_cast<std::uint8_t>(v & 0xFFu);
    p[1] = static_cast<std::uint8_t>((v >> 8) & 0xFFu);
}

std::size_t parse_size(const std::string &s, const char *name) {
    if (s.empty()) throw std::invalid_argument(std::string(name) + " is empty");
    std::size_t pos = 0;
    unsigned long long v = 0;
    try {
        v = std::stoull(s, &pos, 10);
    } catch (const std::exception &) {
        throw std::invalid_argument(std::string(name) + " is not a number");
    }
    if (pos != s.size()) {
        throw std::invalid_argument(std::string(name) + " has trailing characters");
    }
    if (v > std::numeric_limits<std::size_t>::max()) {
        throw std::invalid_argument(std::string(name) + " is too large");
    }
    return static_cast<std::size_t>(v);
}

std::size_t checked_mul(std::size_t a, std::size_t b, const char *what) {
    if (a != 0 && b > std::numeric_limits<std::size_t>::max() / a) {
        throw std::invalid_argument(std::string("size overflow: ") + what);
    }
    return a * b;
}

struct Args {
    std::string input;
    std::string rpu;
    std::string output;
    std::size_t width = 0;
    std::size_t height = 0;
    std::size_t frames = 0;
    std::size_t input_bits = 12;
};

Args parse_args(int argc, char **argv) {
    std::vector<std::string> pos;
    std::size_t flag_bits = 0;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        if (a == "-h" || a == "--help") {
            std::cout << kUsage;
            std::exit(0);
        }
        if (a == "--bits" || a == "--input-bits") {
            if (++i >= argc) throw std::invalid_argument("missing value for " + a);
            flag_bits = parse_size(argv[i], "input bits");
        } else if (a == "--10bit") {
            flag_bits = 10;
        } else if (a == "--12bit") {
            flag_bits = 12;
        } else if (!a.empty() && a[0] == '-' && a != "-") {
            throw std::invalid_argument("unknown option: " + a);
        } else {
            pos.push_back(a);
        }
    }
    if (pos.size() < 6 || pos.size() > 7) {
        throw std::invalid_argument("expected 6 or 7 positional arguments");
    }
    Args out;
    out.input = pos[0];
    out.rpu = pos[1];
    out.output = pos[2];
    out.width = parse_size(pos[3], "width");
    out.height = parse_size(pos[4], "height");
    out.frames = parse_size(pos[5], "frames");
    if (pos.size() == 7) out.input_bits = parse_size(pos[6], "input bits");
    if (flag_bits != 0) {
        if (pos.size() == 7 && out.input_bits != flag_bits) {
            throw std::invalid_argument("conflicting input bit-depth arguments");
        }
        out.input_bits = flag_bits;
    }
    if (out.input_bits != 10 && out.input_bits != 12) {
        throw std::invalid_argument("input bits must be 10 or 12");
    }
    if (out.width < 2 || out.height < 2 || (out.width & 1u) != 0 ||
        (out.height & 1u) != 0) {
        throw std::invalid_argument("width and height must be even and >= 2");
    }
    if (out.width > static_cast<std::size_t>(std::numeric_limits<int>::max()) ||
        out.height > static_cast<std::size_t>(std::numeric_limits<int>::max())) {
        throw std::invalid_argument("width and height must not exceed INT_MAX");
    }
    if (out.frames == 0) throw std::invalid_argument("frames must be >= 1");
    return out;
}

std::vector<std::uint8_t> read_input(const std::string &path,
                                     std::size_t expected_bytes) {
    std::ifstream f(path, std::ios::binary);
    if (!f) throw std::runtime_error("cannot open input file");
    f.seekg(0, std::ios::end);
    const std::streamoff len = f.tellg();
    if (len < 0) throw std::runtime_error("cannot determine input size");
    if (static_cast<unsigned long long>(len) <
        static_cast<unsigned long long>(expected_bytes)) {
        throw std::runtime_error("input file is smaller than expected");
    }
    f.seekg(0, std::ios::beg);
    std::vector<std::uint8_t> data(expected_bytes);
    if (expected_bytes != 0) {
        f.read(reinterpret_cast<char *>(data.data()),
               static_cast<std::streamsize>(expected_bytes));
        if (!f) throw std::runtime_error("failed to read input file");
    }
    return data;
}

void check_low6(const std::vector<std::uint16_t> &p, const char *plane,
                std::size_t frame_index) {
    for (std::size_t i = 0; i < p.size(); ++i) {
        if ((p[i] & 0x3Fu) != 0) {
            throw std::runtime_error(
                std::string("low 6 bits nonzero in ") + plane + " frame " +
                std::to_string(frame_index) + " sample " + std::to_string(i));
        }
    }
}

}  // namespace

int main(int argc, char **argv) {
    try {
        const Args args = parse_args(argc, argv);
        const auto t_total_start = std::chrono::steady_clock::now();

        const std::size_t W = args.width;
        const std::size_t H = args.height;
        const std::size_t cw = W / 2;
        const std::size_t ch = H / 2;
        const std::size_t y_samples = checked_mul(W, H, "Y plane");
        const std::size_t c_samples = checked_mul(cw, ch, "U/V plane");
        const std::size_t frame_samples =
            y_samples + checked_mul(2, c_samples, "U+V planes");
        const std::size_t frame_bytes =
            checked_mul(frame_samples, 2, "frame bytes");
        const std::size_t total_bytes =
            checked_mul(frame_bytes, args.frames, "total bytes");

        std::vector<std::uint8_t> raw = read_input(args.input, total_bytes);
        std::vector<std::uint8_t> out_raw(total_bytes);

        const cm::RpuTimeline timeline =
            cm::parse_rpu_file(std::filesystem::path(args.rpu), args.frames);
        if (timeline.frames.size() != args.frames) {
            throw std::runtime_error("RPU timeline frame count mismatch");
        }

        cm::ToneCache cache;
        std::vector<std::uint16_t> iy(y_samples), iu(c_samples), iv(c_samples);
        std::vector<std::uint16_t> oy(y_samples), ou(c_samples), ov(c_samples);
        std::uint64_t render_ns = 0;

        const std::uint16_t max_in = (args.input_bits == 10) ? 1023u : 4095u;

        for (std::size_t fi = 0; fi < args.frames; ++fi) {
            const std::uint8_t *src = raw.data() + fi * frame_bytes;
            std::size_t pos = 0;
            const auto load_plane = [&](std::vector<std::uint16_t> &dst) {
                for (std::size_t i = 0; i < dst.size(); ++i) {
                    std::uint16_t v = rd16(src + pos);
                    pos += 2;
                    if (v > max_in) {
                        throw std::invalid_argument(
                            "input sample exceeds declared bit depth");
                    }
                    if (args.input_bits == 10) v = static_cast<std::uint16_t>(v << 2);
                    dst[i] = v;
                }
            };
            load_plane(iy);
            load_plane(iu);
            load_plane(iv);

            cm::FrameInput in;
            in.y = iy.data();
            in.u = iu.data();
            in.v = iv.data();
            in.y_stride = W * 2;
            in.u_stride = cw * 2;
            in.v_stride = cw * 2;

            cm::FrameOutput out;
            out.y = oy.data();
            out.u = ou.data();
            out.v = ov.data();
            out.y_stride = W * 2;
            out.u_stride = cw * 2;
            out.v_stride = cw * 2;

            std::shared_ptr<const cm::ToneTables> tables =
                cache.get(timeline.frames[fi]);
            if (!tables) throw std::runtime_error("ToneCache returned null");

            const auto t_render_start = std::chrono::steady_clock::now();
            cm::render_frame_12to16(W, H, in, out, timeline.frames[fi],
                                    *tables);
            const auto t_render_end = std::chrono::steady_clock::now();
            render_ns += static_cast<std::uint64_t>(
                std::chrono::duration_cast<std::chrono::nanoseconds>(
                    t_render_end - t_render_start)
                    .count());

            check_low6(oy, "Y", fi);
            check_low6(ou, "U", fi);
            check_low6(ov, "V", fi);

            std::uint8_t *dst = out_raw.data() + fi * frame_bytes;
            std::size_t opos = 0;
            const auto store_plane = [&](const std::vector<std::uint16_t> &p) {
                for (std::uint16_t v : p) {
                    wr16(dst + opos, static_cast<std::uint16_t>(v >> 6));
                    opos += 2;
                }
            };
            store_plane(oy);
            store_plane(ou);
            store_plane(ov);
        }

        {
            std::ofstream f(args.output, std::ios::binary);
            if (!f) throw std::runtime_error("cannot open output file");
            if (total_bytes != 0) {
                f.write(reinterpret_cast<const char *>(out_raw.data()),
                        static_cast<std::streamsize>(total_bytes));
            }
            if (!f) throw std::runtime_error("failed to write output file");
        }

        const auto t_total_end = std::chrono::steady_clock::now();
        const double total_ms =
            std::chrono::duration_cast<std::chrono::duration<double, std::milli>>(
                t_total_end - t_total_start)
                .count();
        const double render_ms = static_cast<double>(render_ns) / 1e6;

        std::cout << "OK width=" << W << " height=" << H
                  << " frames=" << args.frames
                  << " in_bits=" << args.input_bits
                  << " out_bits=10 low6=ok bytes=" << total_bytes
                  << " samples=" << (frame_samples * args.frames)
                  << " elapsed_ms=" << std::fixed << std::setprecision(3)
                  << total_ms << " render_ms=" << render_ms << "\n";
        return 0;
    } catch (const std::exception &e) {
        std::cerr << "ERROR: " << e.what() << "\n" << kUsage;
        return 1;
    }
}
