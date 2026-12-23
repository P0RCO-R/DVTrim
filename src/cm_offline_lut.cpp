// DVTrim 1.2.0 offline core: 65^3 LUT sampler.  See the header.

#include "cm_offline_lut.hpp"

#include <algorithm>
#include <cmath>

#include "cm_offline_constants.hpp"

namespace dvtrim::offline {

OfflineLut::OfflineLut() noexcept {
    for (std::size_t k = 0; k < data::kLut4Count; ++k) {
        data_[k] = static_cast<float>(data::kLut4[k]) / 65535.0f;
    }
}

const OfflineLut &OfflineLut::instance() {
    static const OfflineLut lut;
    return lut;
}

void OfflineLut::sample(float I, float P, float T, std::uint16_t rgb16[3]) const noexcept {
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
    const int hi0 = std::min(i0 + 1, 64);
    const int hi1 = std::min(i1 + 1, 64);
    const int hi2 = std::min(i2 + 1, 64);
    auto G = [&](int ch, int t, int p, int i) -> float {
        return data_[((static_cast<std::size_t>(ch) * 65 + static_cast<std::size_t>(t)) * 65 +
                      static_cast<std::size_t>(p)) * 65 + static_cast<std::size_t>(i)];
    };
    for (int ch = 0; ch < 3; ++ch) {
        const float A = G(ch, i0, i1, i2);
        const float B = G(ch, hi0, i1, i2);
        const float C = G(ch, i0, hi1, i2);
        const float D = G(ch, hi0, hi1, i2);
        const float E = G(ch, i0, i1, hi2);
        const float F = G(ch, hi0, i1, hi2);
        const float Gc = G(ch, i0, hi1, hi2);
        const float H = G(ch, hi0, hi1, hi2);
        float v;
        if (ch < 2) {
            // R/G: fma(lo, 1-frac, hi*frac).
            const float PL_TI = fma_hw(A, wT_lo, B * wT_hi);
            const float PL_T1I = fma_hw(C, wT_lo, D * wT_hi);
            const float PL_TI1 = fma_hw(E, wT_lo, F * wT_hi);
            const float PL_T1I1 = fma_hw(Gc, wT_lo, H * wT_hi);
            const float TL_I = fma_hw(PL_TI, wP_lo, PL_T1I * wP_hi);
            const float TL_I1 = fma_hw(PL_TI1, wP_lo, PL_T1I1 * wP_hi);
            v = fma_hw(TL_I, wI_lo, TL_I1 * wI_hi);
        } else {
            // B: fma(hi, frac, lo*(1-frac)) at every stage.
            const float PL_TI = fma_hw(A, wT_lo, B * wT_hi);
            const float PL_T1I = fma_hw(D, wT_hi, C * wT_lo);
            const float PL_TI1 = fma_hw(F, wT_hi, E * wT_lo);
            const float PL_T1I1 = fma_hw(H, wT_hi, Gc * wT_lo);
            const float TL_I = fma_hw(PL_T1I, wP_hi, PL_TI * wP_lo);
            const float TL_I1 = fma_hw(PL_T1I1, wP_hi, PL_TI1 * wP_lo);
            v = fma_hw(TL_I1, wI_hi, TL_I * wI_lo);
        }
        v = std::max(0.0f, v);
        float q = v * 65535.0f + 0.5f;
        q = std::trunc(q);
        if (q < 0.0f) q = 0.0f;
        if (q > 65535.0f) q = 65535.0f;
        rgb16[ch] = static_cast<std::uint16_t>(q);
    }
}

}  // namespace dvtrim::offline
