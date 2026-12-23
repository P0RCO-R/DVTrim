#include "tiff_io.hpp"

#include <cstring>
#include <fstream>
#include <stdexcept>

namespace p1 {
namespace {

std::vector<std::uint8_t> slurp(const std::string& path) {
    std::ifstream f(path, std::ios::binary);
    if (!f) throw std::runtime_error("cannot open " + path);
    f.seekg(0, std::ios::end);
    std::streamoff n = f.tellg();
    f.seekg(0, std::ios::beg);
    std::vector<std::uint8_t> b(static_cast<std::size_t>(n));
    if (n > 0 && !f.read(reinterpret_cast<char*>(b.data()), n))
        throw std::runtime_error("cannot read " + path);
    return b;
}

std::uint16_t u16le(const std::uint8_t* p) {
    return static_cast<std::uint16_t>(p[0] | (p[1] << 8));
}
std::uint32_t u32le(const std::uint8_t* p) {
    return static_cast<std::uint32_t>(p[0]) | (static_cast<std::uint32_t>(p[1]) << 8) |
           (static_cast<std::uint32_t>(p[2]) << 16) |
           (static_cast<std::uint32_t>(p[3]) << 24);
}

struct Tag {
    std::uint16_t type = 0;
    std::uint32_t count = 0;
    std::uint32_t value = 0;
};

}  // namespace

Image read_rgb16_tiff(const std::string& path) {
    std::vector<std::uint8_t> b = slurp(path);
    if (b.size() < 8) throw std::runtime_error("tiff: too small");
    if (b[0] != 'I' || b[1] != 'I') throw std::runtime_error("tiff: only little-endian supported");
    if (u16le(&b[2]) != 42) throw std::runtime_error("tiff: bad magic");
    std::uint32_t ifd = u32le(&b[4]);
    if (ifd + 2 > b.size()) throw std::runtime_error("tiff: bad IFD offset");
    std::uint16_t n = u16le(&b[ifd]);
    if (ifd + 2 + static_cast<std::size_t>(n) * 12 > b.size())
        throw std::runtime_error("tiff: truncated IFD");
    std::uint32_t width = 0, height = 0;
    std::vector<std::uint32_t> offs, counts;
    for (std::uint16_t i = 0; i < n; ++i) {
        const std::uint8_t* p = &b[ifd + 2 + static_cast<std::size_t>(i) * 12];
        std::uint16_t tag = u16le(p);
        Tag t;
        t.type = u16le(p + 2);
        t.count = u32le(p + 4);
        t.value = u32le(p + 8);
        switch (tag) {
            case 256: width = t.value; break;
            case 257: height = t.value; break;
            case 258: break;  // BitsPerSample: assumed 16
            case 259:
                if (t.value != 1) throw std::runtime_error("tiff: only uncompressed supported");
                break;
            case 262: break;  // Photometric: assumed RGB
            case 273:
            case 279: {
                std::vector<std::uint32_t> vals;
                if (t.count == 1) {
                    vals.push_back(t.value);
                } else {
                    if (t.value + static_cast<std::size_t>(t.count) * 4 > b.size())
                        throw std::runtime_error("tiff: bad strip array");
                    for (std::uint32_t k = 0; k < t.count; ++k)
                        vals.push_back(u32le(&b[t.value + static_cast<std::size_t>(k) * 4]));
                }
                (tag == 273 ? offs : counts) = vals;
                break;
            }
            default: break;
        }
    }
    if (width == 0 || height == 0) throw std::runtime_error("tiff: missing dimensions");
    if (offs.empty() || offs.size() != counts.size())
        throw std::runtime_error("tiff: missing strip arrays");
    std::size_t total = static_cast<std::size_t>(width) * height * 3;
    if (total > (static_cast<std::size_t>(1) << 32) / 2) throw std::runtime_error("tiff: too large");
    Image img;
    img.width = static_cast<int>(width);
    img.height = static_cast<int>(height);
    img.data.resize(total);
    std::size_t out = 0;
    for (std::size_t s = 0; s < offs.size(); ++s) {
        std::size_t off = offs[s];
        std::size_t cnt = counts[s];
        if (off + cnt > b.size()) throw std::runtime_error("tiff: strip out of range");
        if (cnt % 2 != 0) throw std::runtime_error("tiff: odd strip byte count");
        std::size_t nvals = cnt / 2;
        if (out + nvals > total) throw std::runtime_error("tiff: strip data too long");
        for (std::size_t k = 0; k < nvals; ++k)
            img.data[out + k] = u16le(&b[off + k * 2]);
        out += nvals;
    }
    if (out != total) throw std::runtime_error("tiff: pixel count mismatch");
    return img;
}

void write_rgb16_tiff(const std::string& path, const Image& img) {
    const std::uint32_t w = static_cast<std::uint32_t>(img.width);
    const std::uint32_t h = static_cast<std::uint32_t>(img.height);
    const std::uint32_t raw_bytes = static_cast<std::uint32_t>(img.data.size() * 2);
    const std::uint32_t ifd_off = 8 + raw_bytes;
    struct Entry {
        std::uint16_t tag, type;
        std::uint32_t count, value;
    };
    std::vector<Entry> e;
    e.push_back({256, 3, 1, w});
    e.push_back({257, 3, 1, h});
    e.push_back({258, 3, 3, 0});  // patched below
    e.push_back({259, 3, 1, 1});
    e.push_back({262, 3, 1, 2});
    e.push_back({273, 4, 1, 8});
    e.push_back({277, 3, 1, 3});
    e.push_back({279, 4, 1, raw_bytes});
    e.push_back({284, 3, 1, 1});
    const std::uint32_t bps_off = ifd_off + 2 + static_cast<std::uint32_t>(e.size()) * 12 + 4;
    e[2].value = bps_off;
    std::vector<std::uint8_t> out;
    out.reserve(8 + raw_bytes + 2 + e.size() * 12 + 4 + 6);
    auto put16 = [&](std::uint16_t v) {
        out.push_back(static_cast<std::uint8_t>(v & 0xFF));
        out.push_back(static_cast<std::uint8_t>(v >> 8));
    };
    auto put32 = [&](std::uint32_t v) {
        for (int i = 0; i < 4; ++i) out.push_back(static_cast<std::uint8_t>((v >> (8 * i)) & 0xFF));
    };
    out.push_back('I');
    out.push_back('I');
    put16(42);
    put32(ifd_off);
    for (std::uint16_t v : img.data) put16(v);
    put16(static_cast<std::uint16_t>(e.size()));
    for (const Entry& x : e) {
        put16(x.tag);
        put16(x.type);
        put32(x.count);
        put32(x.value);
    }
    put32(0);
    put16(16);
    put16(16);
    put16(16);
    std::ofstream f(path, std::ios::binary);
    if (!f) throw std::runtime_error("cannot write " + path);
    f.write(reinterpret_cast<const char*>(out.data()), static_cast<std::streamsize>(out.size()));
    if (!f) throw std::runtime_error("cannot write " + path);
}

}  // namespace p1
