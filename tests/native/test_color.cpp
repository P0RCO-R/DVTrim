// Native harness for the CM 2.9 colour kernel scalar row.
//
// Driven by tests/native/test_color.py.  The harness reads a binary request
// containing frame metadata (L1/L2, matrices, input offsets) and 16-bit
// left-justified 4:4:4 planes, builds ColorTransform and ToneTables, runs
// color_row_scalar, and writes the three output planes back for the Python
// driver to compare pixel by pixel against the repository reference
// color_kernel_row.
//
// Usage: test_color <request.bin> <output.bin>

#include "cm29_color.hpp"
#include "cm29_tables.hpp"
#include "cm29_types.hpp"

#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

using namespace dvtrim::cm29;

std::vector<std::uint8_t> read_file(const std::string &path) {
    std::ifstream in(path, std::ios::binary);
    if (!in) throw std::runtime_error("cannot open request file: " + path);
    in.seekg(0, std::ios::end);
    const std::streamoff len = in.tellg();
    if (len < 0) throw std::runtime_error("cannot determine request file size: " + path);
    in.seekg(0, std::ios::beg);
    std::vector<std::uint8_t> data(static_cast<std::size_t>(len));
    if (!data.empty() &&
        !in.read(reinterpret_cast<char *>(data.data()), static_cast<std::streamsize>(data.size()))) {
        throw std::runtime_error("cannot read request file: " + path);
    }
    return data;
}

void write_file(const std::string &path, const std::vector<std::uint8_t> &data) {
    std::ofstream out(path, std::ios::binary);
    if (!out) throw std::runtime_error("cannot open output file: " + path);
    if (!data.empty()) {
        out.write(reinterpret_cast<const char *>(data.data()),
                  static_cast<std::streamsize>(data.size()));
    }
    if (!out) throw std::runtime_error("cannot write output file: " + path);
}

class Reader {
public:
    explicit Reader(const std::vector<std::uint8_t> &data) : data_(data), pos_(0) {}

    void need(std::size_t n) const {
        if (pos_ + n > data_.size()) throw std::runtime_error("truncated request file");
    }
    std::uint8_t u8() {
        need(1);
        return data_[pos_++];
    }
    std::uint16_t u16() {
        need(2);
        const std::uint16_t v = static_cast<std::uint16_t>(
            data_[pos_] | (static_cast<std::uint16_t>(data_[pos_ + 1]) << 8));
        pos_ += 2;
        return v;
    }
    std::int16_t i16() { return static_cast<std::int16_t>(u16()); }
    std::uint32_t u32() {
        need(4);
        const std::uint32_t v = static_cast<std::uint32_t>(data_[pos_]) |
                                (static_cast<std::uint32_t>(data_[pos_ + 1]) << 8) |
                                (static_cast<std::uint32_t>(data_[pos_ + 2]) << 16) |
                                (static_cast<std::uint32_t>(data_[pos_ + 3]) << 24);
        pos_ += 4;
        return v;
    }
    std::vector<std::uint16_t> u16_array(std::size_t n) {
        need(n * 2);
        std::vector<std::uint16_t> out(n);
        for (std::size_t i = 0; i < n; ++i) out[i] = u16();
        return out;
    }
    bool at_end() const { return pos_ == data_.size(); }

private:
    const std::vector<std::uint8_t> &data_;
    std::size_t pos_;
};

int run(const std::string &req_path, const std::string &out_path) {
    const std::vector<std::uint8_t> raw = read_file(req_path);
    Reader r(raw);

    const std::uint32_t magic = r.u32();
    if (magic != 0x43544D32u) throw std::runtime_error("bad request magic");
    const std::uint32_t width = r.u32();
    if (width == 0) throw std::runtime_error("request width must be non-zero");

    FrameMetadata frame;
    frame.has_dm = true;
    frame.has_l1 = true;
    // The color cases exercise explicit positive L2 trim offsets; an explicit
    // zero L5 block keeps them raw, matching the Python reference FrameSpec.
    frame.has_l5 = true;
    frame.l1_min_pq = r.u16();
    frame.l1_avg_pq = r.u16();
    frame.l1_max_pq = r.u16();
    frame.source_min_pq = r.u16();
    frame.source_max_pq = r.u16();
    frame.source_diagonal = r.u16();
    for (int i = 0; i < 9; ++i) frame.ycc_to_rgb_coef[static_cast<std::size_t>(i)] = r.i16();
    for (int i = 0; i < 3; ++i) frame.ycc_to_rgb_offset[static_cast<std::size_t>(i)] = r.u32();
    for (int i = 0; i < 9; ++i) frame.rgb_to_lms_coef[static_cast<std::size_t>(i)] = r.i16();

    const std::uint8_t has_l2 = r.u8();
    if (has_l2) {
        L2Block l2;
        l2.target_max_pq = r.u16();
        l2.trim_slope = r.u16();
        l2.trim_offset = r.u16();
        l2.trim_power = r.u16();
        l2.trim_chroma_weight = r.u16();
        l2.trim_saturation_gain = r.u16();
        l2.ms_weight = static_cast<std::int32_t>(r.u32());
        frame.l2_blocks.push_back(l2);
    }

    const std::vector<std::uint16_t> y = r.u16_array(width);
    const std::vector<std::uint16_t> u = r.u16_array(width);
    const std::vector<std::uint16_t> v = r.u16_array(width);
    if (!r.at_end()) throw std::runtime_error("trailing bytes in request file");

    const ColorTransform ct(frame);
    const ToneTables tables = build_tone_tables(frame);

    std::vector<std::uint16_t> yo(width), uo(width), vo(width);
    color_row_scalar(ct, tables, y.data(), u.data(), v.data(), yo.data(), uo.data(), vo.data(),
                     width);

    std::vector<std::uint8_t> out;
    out.reserve(static_cast<std::size_t>(width) * 6);
    for (int plane = 0; plane < 3; ++plane) {
        const std::vector<std::uint16_t> &src = plane == 0 ? yo : (plane == 1 ? uo : vo);
        for (std::size_t i = 0; i < src.size(); ++i) {
            out.push_back(static_cast<std::uint8_t>(src[i] & 0xFFu));
            out.push_back(static_cast<std::uint8_t>((src[i] >> 8) & 0xFFu));
        }
    }
    write_file(out_path, out);
    return 0;
}

}  // namespace

int main(int argc, char **argv) {
    if (argc != 3) {
        std::fprintf(stderr, "usage: %s <request.bin> <output.bin>\n", argv[0]);
        return 2;
    }
    try {
        return run(argv[1], argv[2]);
    } catch (const std::exception &e) {
        std::fprintf(stderr, "error: %s\n", e.what());
        return 1;
    }
}
