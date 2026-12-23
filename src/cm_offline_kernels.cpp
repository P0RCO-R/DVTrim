// DVTrim 1.2.0 offline core: kernel A/B.  See the header.

#include "cm_offline_kernels.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>

#include "cm_offline_constants.hpp"
#include "cm_offline_data.hpp"

namespace dvtrim::offline {

#ifdef DVTRIM_OFFLINE_TEST_HOOKS
namespace testhooks {
std::uint64_t fallback_low = 0;
std::uint64_t fallback_high = 0;
std::uint64_t inv_low = 0;
std::uint64_t inv_high = 0;
std::uint64_t inv_mid = 0;
}  // namespace testhooks
#endif

namespace {

inline std::uint32_t fbits(float x) noexcept {
    std::uint32_t u;
    std::memcpy(&u, &x, 4);
    return u;
}
inline float ffrom(std::uint32_t u) noexcept {
    float x;
    std::memcpy(&x, &u, 4);
    return x;
}

// ---------------------------------------------------------------- kernel A
float fast_ln_A(float x) noexcept {
    const std::uint32_t bits = fbits(x);
    const std::uint32_t mant = bits & 0x7FFFFFu;
    const std::uint32_t edx = (mant >> 22) ^ 0x7Fu;
    const int E = static_cast<int>(bits >> 23) - static_cast<int>(edx);
    const float y = ffrom((edx << 23) | mant);
    const float t = y + (-1.0f);
    const float t2 = t * t;
    const float P = fma_hw(c::A_LN_C5, t2, c::A_LN_C4);
    const float Pt2 = P * t2;
    const float c117t2 = c::A_LN_C8 * t2;
    const float a0 = c::A_LN_C6 - c117t2;
    const float b0 = fma_hw(a0, t2, c::A_LN_C4B);
    const float c0 = fma_hw(b0, t2, c::A_LN_C2);
    const float d1 = Pt2 + c::A_LN_C_DEAD;
    const float b1 = fma_hw(d1, t2, c::A_LN_C3);
    const float c1 = fma_hw(b1, t2, c::A_LN_C1);
    const float even = c0 * t2;
    const float odd = c1 * t;
    return fma_hw(static_cast<float>(E), c::A_LN2, even) + odd;
}

float decode_pq_A(float v) noexcept {
    float idx = v * c::A_SCALE930;
    if (v > 1.1f) idx = 1024.0f;
    if (v <= c::A_FLOOR_V) idx = 0.0f;
    int i = static_cast<int>(std::trunc(idx));
    const float frac = idx - static_cast<float>(i);
    // kPqLut0 has 932 entries.  The reachable domain (rgb16/65535 <= 1.0)
    // gives idx <= 930.909, so i <= 930 and i + 1 <= 931.  Clamping to 930
    // keeps the defensive v > 1.0 paths (1.0 < v <= 1.1 and the v > 1.1
    // idx = 1024 path) inside the table; the old 1023 bound read
    // lut0[932..1024] out of bounds there.  The reachable output is unchanged
    // (and the JIT reference never sees v > 1.0).
    i = std::min(std::max(i, 0), 930);
    const float *lut0 = data::kPqLut0;
    return fma_hw(lut0[i + 1] - lut0[i], frac, lut0[i]);
}

float nonlinearity_A(float c) noexcept {
    c = std::min(std::max(c, 0.0f), 10000.0f);
    c = std::fabs(c);
    const float x = fma_hw(c::A_EIGHT, c, 1.0f);
    const float u = fast_ln_A(x) * c::A_SCALE_U;
    const int j0 = static_cast<int>(std::trunc(u));
    const float fr = (j0 < 1024) ? (u - static_cast<float>(j0)) : 0.0f;
    const int jj = std::min(std::max(j0, 0), 1023);
    const float *lut1 = data::kPqLut1;
    const float z0 = fma_hw(lut1[jj + 1] - lut1[jj], fr, lut1[jj]);

    const int j = static_cast<int>(std::trunc(z0));
    const float *lut2 = data::kPqLut2;
    auto L2 = [&](int idx) -> float {
        return lut2[std::min(std::max(idx, 0), 1024)];
    };
    const float a = L2(j);
    const float b = L2(j + 1);
    int idx;
    float lo, hi;
    if (c <= a) {
#ifdef DVTRIM_OFFLINE_TEST_HOOKS
        ++testhooks::inv_low;
#endif
        idx = j - 1;
        lo = L2(j - 1);
        hi = a;
    } else if (c > b) {
#ifdef DVTRIM_OFFLINE_TEST_HOOKS
        ++testhooks::inv_high;
#endif
        idx = j + 1;
        lo = b;
        hi = L2(j + 2);
    } else {
#ifdef DVTRIM_OFFLINE_TEST_HOOKS
        ++testhooks::inv_mid;
#endif
        idx = j;
        lo = a;
        hi = b;
    }
    float z;
    if (fr <= c::A_FB_LO || fr >= c::A_FB_HI) {
#ifdef DVTRIM_OFFLINE_TEST_HOOKS
        if (fr <= c::A_FB_LO) {
            ++testhooks::fallback_low;
        } else {
            ++testhooks::fallback_high;
        }
#endif
        z = z0;
    } else {
        const float den = hi - lo;
        float frac = (den != 0.0f) ? ((c - lo) / den) : 0.0f;
        if (idx == 1024) frac = 0.0f;
        z = static_cast<float>(idx) + frac;
        z = std::min(std::max(z, 0.0f), 1024.0f);
    }
    return z;
}

// ---------------------------------------------------------------- kernel B
float fast_ln_B(float x) noexcept {
    const std::uint32_t bits = fbits(x);
    const std::uint32_t mant = bits & 0x7FFFFFu;
    const std::uint32_t edx = (mant >> 22) ^ 0x7Fu;
    // Python: bits is an int32 view; arithmetic shift for negative x.
    const int E = (static_cast<std::int32_t>(bits) >> 23) - static_cast<int>(edx);
    const float y = ffrom((edx << 23) | mant);
    const float t = y - 1.0f;
    const float t2 = t * t;
    float P = fma_hw(c::B_LN_C1, t2, c::B_LN_C3);
    P = fma_hw(P, t2, c::B_LN_C5);
    P = fma_hw(P, t2, c::B_LN_C7);
    P = fma_hw(P, t2, 1.0f);
    float Q = fma_hw(c::B_LN_C8, t2, c::B_LN_C6);
    Q = fma_hw(-Q, t2, c::B_LN_C4);
    Q = fma_hw(Q, t2, c::B_LN_C2);
    const float E_ln2 = static_cast<float>(E) * c::B_LN2;
    return fma_hw(t, P, fma_hw(t2, Q, E_ln2));
}

float exp_poly_B(float r) noexcept {
    const float r2 = r * r;
    float pe = fma_hw(c::B_EXP_E1, r2, c::B_EXP_E2);
    pe = fma_hw(pe, r2, c::B_EXP_E3);
    pe = fma_hw(pe, r2, 1.0f);
    float po = fma_hw(c::B_EXP_O1, r2, c::B_EXP_O2);
    po = fma_hw(po, r2, c::B_EXP_O3);
    po = fma_hw(po, r2, 1.0f);
    return fma_hw(r, po, pe);
}

float two_n_B(float n) noexcept {
    const std::int32_t ni = static_cast<std::int32_t>(n);
    const std::uint32_t bits = (static_cast<std::uint32_t>(ni) << 23) + 0x3F800000u;
    return ffrom(bits);
}

float fast_pow_B(float x, float p) noexcept {
    const float ln = fast_ln_B(x);
    const float y = p * ln;
    const float n = std::floor(y * c::B_LOG2E);
    const float r = fma_hw(-n, c::B_LN2, y);
    const float e = exp_poly_B(r);
    const float res = e * two_n_B(n);
    return x > 0.0f ? res : 0.0f;
}

float fast_cbrt_B(float x) noexcept {
    const float ln = fast_ln_B(x);
    const float n = std::floor(ln * c::B_INV3LN2);
    const float r = fma_hw(c::B_INV3, ln, -(n * c::B_LN2));
    const float e = exp_poly_B(r);
    const float res = e * two_n_B(n);
    return x > 0.0f ? res : 0.0f;
}

}  // namespace

Ipt rgb16_to_ipt(std::uint16_t r16, std::uint16_t g16, std::uint16_t b16) noexcept {
    const float r = static_cast<float>(r16) * c::A_INV65535;
    const float g = static_cast<float>(g16) * c::A_INV65535;
    const float b = static_cast<float>(b16) * c::A_INV65535;
    const float R = decode_pq_A(r);
    const float G = decode_pq_A(g);
    const float B = decode_pq_A(b);

    const float *rgb2xyz = data::kRgb2Xyz;
    const float *xyz2lms = data::kXyz2Lms;
    const float *ipt = data::kIptScaled;

    // RGB -> XYZ (BT.2020), JIT FMA order; matrices column-major.
    const float Z = fma_hw(rgb2xyz[8], B, rgb2xyz[5] * G);
    const float X = fma_hw(rgb2xyz[6], B, fma_hw(rgb2xyz[0], R, rgb2xyz[3] * G));
    const float Y = fma_hw(rgb2xyz[7], B, fma_hw(rgb2xyz[4], G, rgb2xyz[1] * R));

    // XYZ -> LMS (Dolby), JIT FMA order; M is NOT fused.
    const float L = fma_hw(xyz2lms[3], Y, fma_hw(xyz2lms[0], X, xyz2lms[6] * Z));
    const float M = fma_hw(xyz2lms[4], Y, (xyz2lms[1] * X) + (xyz2lms[7] * Z));
    const float S = xyz2lms[8] * Z;

    const float Lp = nonlinearity_A(L);
    const float Mp = nonlinearity_A(M);
    const float Sp = nonlinearity_A(S);

    // IPT matrix pre-scaled by S_IPT; accumulation order S, then L, then M.
    const float P = fma_hw(ipt[4], Mp, fma_hw(ipt[3], Lp, ipt[5] * Sp));
    const float T = fma_hw(ipt[7], Mp, fma_hw(ipt[6], Lp, ipt[8] * Sp));
    const float I = fma_hw(ipt[1], Mp, fma_hw(ipt[0], Lp, ipt[2] * Sp));
    return {I, P, T};
}

LutCoord tone_ipt(const Cm29Params &p, const Ipt &in) noexcept {
    const float I = in.I, P = in.P, T = in.T;
    const float rad = std::sqrt(fma_hw(T, T, P * P));
    const float I_adj = fma_hw(p.chroma_weight, rad, I);

    // Kernel B clamps the base-curve input to [0,1]; chroma gain uses the
    // unclamped I_adj.
    const float tone_in = std::min(std::max(I_adj, 0.0f), 1.0f);
    const float x = fast_pow_B(tone_in, p.sor);
    const float num = fma_hw(p.c2, x, p.c1);
    const float den = fma_hw(x, p.c3, 1.0f);
    float rat = num / den;
    rat = std::max(rat, 0.0f);
    const float z = fast_cbrt_B(rat);
    float y = fma_hw(z, p.slope, p.offset);
    y = std::max(y, 0.0f);
    const float If = fast_pow_B(y, p.power);  // unconditional, even power == 1

    const float half = 0.5f;
    const float num_s = fma_hw(half * I_adj, If, If);
    float den_s = fma_hw(half * If, I_adj, I_adj);
    den_s = std::max(den_s, c::B_CHROMA_EPS);
    float s = num_s / den_s;
    s = std::min(std::max(s, 0.5f), 2.0f);
    s = s * p.edge_weight;
    const float Pg = s * P;
    const float Tg = s * T;
    const float m = std::max(std::fabs(Pg), std::fabs(Tg));
    const float scale =
        (m <= data::kLutPtMax) ? c::B_PT_SCALE : (32.0f / std::max(m, c::B_CHROMA_EPS));
    const float Ps = std::min(std::max(Pg * scale, -32.0f), 32.0f);
    const float Ts = std::min(std::max(Tg * scale, -32.0f), 32.0f);
    const float Il = std::min(std::max(If, data::kLutIMin), data::kLutIMax);
    return {Il, Ps, Ts, If, I_adj};
}

}  // namespace dvtrim::offline
