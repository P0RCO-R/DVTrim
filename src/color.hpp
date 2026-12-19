#pragma once

#include <algorithm>
#include <bit>
#include <cmath>
#include <stdint.h>

// Compile with -ffp-contract=off and without fast-math to preserve NumPy's
// separate multiply/add rounding at each stage. MSVC: /fp:precise only; do not
// add /fp:fast or /fp:contract, and do not use /arch:AVX512.
// GCC/MinGW: -fno-fast-math -ffp-contract=off.
// Only standard <cmath> functions are used; no platform intrinsics are needed.
inline void map_rgb(uint16_t &r, uint16_t &g, uint16_t &b, const float* const* t) {
    const float *eotf = t[0], *grid = t[1], *pq = t[2], *slope = t[3];
    const float *matrix = t[4], *cube = t[5], *ranges = t[6];
    const float *tone = t[7], *params = t[8];
    const auto mix = [](float a, float b, float fraction) {
        return a + fraction * (b - a);
    };
    const auto encode = [&](float x) {
        constexpr unsigned count = 31744;
        if (x <= 0.f) return pq[0];
        const auto bits = std::bit_cast<uint32_t>(4.f * x);
        const unsigned exponent = bits >> 23, m = bits & 0x7fffffu;
        unsigned index = 0;
        if (exponent >= 143) return pq[count - 1];
        if (exponent >= 113) {
            index = ((exponent - 112) << 10) + ((m + ((m >> 13) & 1u) + 4095u) >> 13);
        } else if (exponent >= 103) {
            const unsigned shift = 126 - exponent, mantissa = m | 0x800000u;
            index = (mantissa + (1u << (shift - 1)) - 1 + ((mantissa >> shift) & 1u)) >> shift;
        }
        if (index >= count) return pq[count - 1];
        index = std::min(index, count - 2);
        const float xi = grid[index] * .25f;
        if (x > xi)
            return mix(pq[index], pq[index+1], (x - xi) * slope[index+1]);
        if (x < xi && index) {
            const float xp = grid[index-1] * .25f;
            return mix(pq[index-1], pq[index], (x - xp) / (xi - xp));
        }
        return pq[index];
    };

    const float nr = eotf[r], ng = eotf[g], nb = eotf[b];
    const auto lms = [&](const float* row) {
        return encode((row[0] * nr + row[1] * ng) + row[2] * nb);
    };
    const double L = lms(matrix), M = lms(matrix + 3), S = lms(matrix + 6);
    // IPT uses double accumulation. The half-offset round trip is significant.
    const float I = float((.4 * L + .4 * M) + .2 * S);
    const float P = (float((4.455 * L - 4.851 * M) + .396 * S) + .5f) - .5f;
    const float T = (float((.8056 * L + .3572 * M) - 1.1628 * S) + .5f) - .5f;
    const float intensity = I + params[0] * std::sqrt(P * P + T * T);
    // Non-finite inputs collapse deterministically via fmin/fmax (M-4).
    const float pos = std::fmin(1.f, std::fmax(0.f, intensity)) * 4095.f;
    const int idx = std::clamp(int(pos), 0, 4094);
    const float mapped = mix(tone[idx], tone[idx+1], pos - idx);
    const float ratio = intensity > 0.f ? mapped / intensity : 0.f;
    const float num = (params[1] * intensity + params[2]) * ratio;
    const float den = params[1] * mapped + params[2];
    const float hunt = intensity > 0.f ? num / den : (mapped > 0.f ? 2.f : 0.f);
    const float gain = std::fmin(2.f, std::fmax(.5f, hunt)) * params[3];
    const float p = P * gain, q = T * gain;
    const float peak = std::max(std::abs(p), std::abs(q)), limit = std::abs(ranges[4]);
    const float scale = peak > limit ? limit / peak : 1.f;

    // Shared offsets into the planar [channel][z][y][x] cube.
    struct Axis { int offset, step; float fraction; };
    const auto axis = [](float v, const float* range, int stride) {
        const float f = std::fmin(64.f, std::fmax(0.f, ((v - range[0]) / range[2]) * 64.f));
        const int i = int(f);
        return Axis{i * stride, i == 64 ? 0 : stride, f - i};
    };
    const Axis x = axis(mapped, ranges, 1), y = axis(p * scale, ranges + 3, 65),
               z = axis(q * scale, ranges + 6, 65 * 65);
    const auto channel = [&](int c) {
        const float* base = cube + c * 65 * 65 * 65 + x.offset + y.offset + z.offset;
        const auto along_z = [&](int i) { return mix(base[i], base[i + z.step], z.fraction); };
        const float a = mix(along_z(0), along_z(y.step), y.fraction);
        const float d = mix(along_z(x.step), along_z(x.step + y.step), y.fraction);
        const float value = std::fmin(1.f, std::fmax(0.f, mix(a, d, x.fraction)));
        return uint16_t(std::nearbyint(value * 65535.f));
    };
    r = channel(0);
    g = channel(1);
    b = channel(2);
}
