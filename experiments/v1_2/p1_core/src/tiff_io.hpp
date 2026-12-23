// Minimal uncompressed 16-bit RGB TIFF I/O for the P1-B1 test path.
// Reads single- and multi-strip images (cm_offline inputs/outputs use both);
// writes a single-strip little-endian TIFF compatible with the Python harness.
#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace p1 {

struct Image {
    int width = 0;
    int height = 0;
    std::vector<std::uint16_t> data;  // RGB interleaved, row-major
};

Image read_rgb16_tiff(const std::string& path);
void write_rgb16_tiff(const std::string& path, const Image& img);

}  // namespace p1
