#include "assets.hpp"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <fstream>
#include <stdexcept>

#include "json_min.hpp"
#include "p1_common.hpp"

namespace p1 {
namespace {

std::string slurp(const std::string& path) {
    std::ifstream f(path, std::ios::binary);
    if (!f) throw std::runtime_error("cannot open " + path);
    f.seekg(0, std::ios::end);
    std::streamoff n = f.tellg();
    f.seekg(0, std::ios::beg);
    std::string b(static_cast<std::size_t>(n), '\0');
    if (n > 0 && !f.read(&b[0], n)) throw std::runtime_error("cannot read " + path);
    return b;
}

std::uint16_t u16le(const unsigned char* p) {
    return static_cast<std::uint16_t>(p[0] | (p[1] << 8));
}
std::int16_t i16le(const unsigned char* p) { return static_cast<std::int16_t>(u16le(p)); }
std::uint32_t u32le(const unsigned char* p) {
    return static_cast<std::uint32_t>(p[0]) | (static_cast<std::uint32_t>(p[1]) << 8) |
           (static_cast<std::uint32_t>(p[2]) << 16) |
           (static_cast<std::uint32_t>(p[3]) << 24);
}

}  // namespace

std::vector<float> load_npy_f32(const std::string& path) {
    std::string b = slurp(path);
    if (b.size() < 10 || b[0] != '\x93' || b[1] != 'N' || b[2] != 'U' || b[3] != 'M' ||
        b[4] != 'P' || b[5] != 'Y')
        throw std::runtime_error("npy: bad magic in " + path);
    const int major = static_cast<unsigned char>(b[6]);
    std::size_t header_len;
    std::size_t data_off;
    if (major == 1) {
        header_len = u16le(reinterpret_cast<const unsigned char*>(&b[8]));
        data_off = 10 + header_len;
    } else {
        header_len = u32le(reinterpret_cast<const unsigned char*>(&b[8]));
        data_off = 12 + header_len;
    }
    if (data_off > b.size()) throw std::runtime_error("npy: bad header length in " + path);
    const std::string header = b.substr(major == 1 ? 10 : 12, header_len);
    if (header.find("'<f4'") == std::string::npos && header.find("\"<f4\"") == std::string::npos)
        throw std::runtime_error("npy: expected little-endian float32 in " + path);
    if (header.find("'fortran_order': False") == std::string::npos)
        throw std::runtime_error("npy: expected C-order in " + path);
    const std::size_t nbytes = b.size() - data_off;
    if (nbytes % 4 != 0) throw std::runtime_error("npy: size not a multiple of 4 in " + path);
    std::vector<float> out(nbytes / 4);
    std::memcpy(out.data(), b.data() + data_off, nbytes);
    return out;
}

void KernelAConsts::load(const std::string& assets_dir) {
    auto l0 = load_npy_f32(assets_dir + "/lut0.npy");
    auto l1 = load_npy_f32(assets_dir + "/lut1.npy");
    auto l2 = load_npy_f32(assets_dir + "/lut2.npy");
    if (l0.size() != lut0.size() || l1.size() != lut1.size() || l2.size() != lut2.size())
        throw std::runtime_error("assets: LUT0/1/2 size mismatch");
    std::copy(l0.begin(), l0.end(), lut0.begin());
    std::copy(l1.begin(), l1.end(), lut1.begin());
    std::copy(l2.begin(), l2.end(), lut2.begin());

    const Json m = parse_json(slurp(assets_dir + "/mats_f32.json"));
    const Json& j_rgb2xyz = m.at("rgb2xyz");
    const Json& j_xyz2lms = m.at("xyz2lms");
    const Json& j_ipt = m.at("ipt");
    if (j_rgb2xyz.array.size() != 9 || j_xyz2lms.array.size() != 9 || j_ipt.array.size() != 9)
        throw std::runtime_error("assets: matrix size mismatch");
    for (int i = 0; i < 9; ++i) {
        rgb2xyz[i] = static_cast<float>(j_rgb2xyz.array[i].num());
        xyz2lms[i] = static_cast<float>(j_xyz2lms.array[i].num());
        // Kernel A pre-scales the IPT matrix by S_IPT (float32 constant).
        ipt[i] = static_cast<float>(static_cast<double>(c::A_S_IPT) * j_ipt.array[i].num());
    }
}

void Lut::load(const std::string& binary_path, std::uint64_t block_offset) {
    std::ifstream f(binary_path, std::ios::binary);
    if (!f) throw std::runtime_error("cannot open " + binary_path);
    f.seekg(static_cast<std::streamoff>(block_offset), std::ios::beg);
    if (!f) throw std::runtime_error("lut: cannot seek to block 4");
    unsigned char hdr[31];
    if (!f.read(reinterpret_cast<char*>(hdr), 31)) throw std::runtime_error("lut: short header");
    const std::uint16_t dims[3] = {u16le(hdr + 13), u16le(hdr + 15), u16le(hdr + 17)};
    if (dims[0] != 65 || dims[1] != 65 || dims[2] != 65)
        throw std::runtime_error("lut: unexpected dimensions");
    const std::int16_t six[6] = {i16le(hdr + 19), i16le(hdr + 21), i16le(hdr + 23),
                                 i16le(hdr + 25), i16le(hdr + 27), i16le(hdr + 29)};
    constexpr std::size_t kPayload = 3u * 65u * 65u * 65u * 2u;
    std::vector<unsigned char> raw(kPayload);
    if (!f.read(reinterpret_cast<char*>(raw.data()), static_cast<std::streamsize>(kPayload)))
        throw std::runtime_error("lut: short payload");
    i_min = static_cast<float>(static_cast<double>(six[0]) / 32767.0);
    i_max = static_cast<float>(static_cast<double>(six[1]) / 32767.0);
    pt_max = i_max;  // cm_offline_tone_exact.TARGET_MAX_DEFAULT
    for (std::size_t k = 0; k < 3u * 65u * 65u * 65u; ++k)
        data[k] = static_cast<float>(u16le(&raw[k * 2])) / 65535.0f;
}

void Lut::sample(float I, float P, float T, std::uint16_t rgb16[3]) const {
    const float tc = std::min(std::max(T, -32.0f), 32.0f);
    const int tidx = static_cast<int>(tc + 32.0f);
    const float t_fm32 = tc - static_cast<float>(tidx);
    const float pc = std::min(std::max(P, -32.0f), 32.0f);
    const int pidx = static_cast<int>(pc + 32.0f);
    const float p_fm32 = pc - static_cast<float>(pidx);

    float s = I * c::L_SCALE;
    s = std::min(s, c::L_IMAX);
    s = std::max(s, c::L_IMIN);
    const float cc = s - c::L_IMIN;
    const int iI = static_cast<int>(cc);
    const float fracI_p = s - static_cast<float>(iI);
    const float wI_lo = c::L_IDIFF - fracI_p;
    const float wI_hi = -c::L_IMIN + fracI_p;
    const float wP_lo = -31.0f - p_fm32;
    const float wP_hi = 32.0f + p_fm32;
    const float wT_lo = -31.0f - t_fm32;
    const float wT_hi = 32.0f + t_fm32;

    const int i0 = tidx, i1 = pidx, i2 = iI;
    const int hi0 = std::min(i0 + 1, 64), hi1 = std::min(i1 + 1, 64),
              hi2 = std::min(i2 + 1, 64);
    auto G = [&](int ch, int t, int p, int i) -> float {
        return data[((ch * 65 + t) * 65 + p) * 65 + i];
    };
    for (int ch = 0; ch < 3; ++ch) {
        const float A = G(ch, i0, i1, i2), B = G(ch, hi0, i1, i2);
        const float C = G(ch, i0, hi1, i2), D = G(ch, hi0, hi1, i2);
        const float E = G(ch, i0, i1, hi2), F = G(ch, hi0, i1, hi2);
        const float Gc = G(ch, i0, hi1, hi2), H = G(ch, hi0, hi1, hi2);
        float v;
        if (ch < 2) {
            const float PL_TI = fma_hw(A, wT_lo, B * wT_hi);
            const float PL_T1I = fma_hw(C, wT_lo, D * wT_hi);
            const float PL_TI1 = fma_hw(E, wT_lo, F * wT_hi);
            const float PL_T1I1 = fma_hw(Gc, wT_lo, H * wT_hi);
            const float TL_I = fma_hw(PL_TI, wP_lo, PL_T1I * wP_hi);
            const float TL_I1 = fma_hw(PL_TI1, wP_lo, PL_T1I1 * wP_hi);
            v = fma_hw(TL_I, wI_lo, TL_I1 * wI_hi);
        } else {
            const float PL_TI = fma_hw(A, wT_lo, B * wT_hi);
            const float PL_T1I = fma_hw(D, wT_hi, C * wT_lo);
            const float PL_TI1 = fma_hw(F, wT_hi, E * wT_lo);
            const float PL_T1I1 = fma_hw(H, wT_hi, Gc * wT_lo);
            const float TL_I = fma_hw(PL_T1I, wP_hi, PL_TI * wP_lo);
            const float TL_I1 = fma_hw(PL_T1I1, wP_hi, PL_TI1 * wP_lo);
            v = fma_hw(TL_I1, wI_hi, TL_I * wI_lo);
        }
        v = std::max(0.0f, v);
        // cm29_lut.py quantizes with two float32 roundings (v*65535, then +0.5).
        float q = v * 65535.0f + 0.5f;
        q = std::trunc(q);
        if (q < 0.0f) q = 0.0f;
        if (q > 65535.0f) q = 65535.0f;
        rgb16[ch] = static_cast<std::uint16_t>(q);
    }
}

}  // namespace p1
