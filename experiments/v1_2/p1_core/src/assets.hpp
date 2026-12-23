// Asset loading for the P1-B1 scalar core: PQ LUT0/1/2 + matrices, and the
// embedded 65^3 gamut LUT (cm_offline block 4).
#pragma once

#include <array>
#include <cstdint>
#include <string>
#include <vector>

namespace p1 {

// LUT0 (932), LUT1 (944), LUT2 (1025) and the three matrices, as float32.
struct KernelAConsts {
    std::array<float, 932> lut0{};
    std::array<float, 944> lut1{};
    std::array<float, 1025> lut2{};
    float rgb2xyz[9] = {};  // column-major, from mats_f32.json
    float xyz2lms[9] = {};  // column-major
    float ipt[9] = {};      // pre-scaled by S_IPT, row-major
    void load(const std::string& assets_dir);
};

// 65^3 gamut LUT, planar [channel][T][P][I].
class Lut {
public:
    static constexpr int kSize = 65;
    std::array<float, 3 * 65 * 65 * 65> data{};
    float i_min = 0.0f;  // domain min (header short / 32767), f32
    float i_max = 0.0f;  // domain max, f32 (also the P/T scaling threshold)
    float pt_max = 0.0f; // == i_max (cm_offline_tone_exact.TARGET_MAX_DEFAULT)

    // Load block 4 from the cm_offline binary.  Throws on any header/length
    // mismatch.  Verifies the 1,647,750-byte payload length.
    void load(const std::string& binary_path, std::uint64_t block_offset = 0x11c44a0);

    // Exact JIT trilinear sampler, matching cm29_lut.py (libm fmaf, R/G vs B
    // accumulation order, two-rounding output quantization).
    void sample(float I, float P, float T, std::uint16_t rgb16[3]) const;
};

// Read a little-endian float32 .npy (version 1.0/2.0, C-order) into a vector.
std::vector<float> load_npy_f32(const std::string& path);

}  // namespace p1
