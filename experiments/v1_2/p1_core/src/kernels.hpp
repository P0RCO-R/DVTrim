// Kernel A (RGB16 -> pre-tone IPT) and kernel B (tone/chroma -> LUT coords),
// scalar float32, mirroring cm_offline_input_exact.py / cm_offline_tone_exact.py.
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>

#include "assets.hpp"
#include "cm29_params.hpp"
#include "p1_common.hpp"

namespace p1 {

struct Ipt {
    float I = 0.0f, P = 0.0f, T = 0.0f;
};
struct LutCoord {
    float I = 0.0f, P = 0.0f, T = 0.0f;
    float If = 0.0f;     // raw tone output before the LUT-domain I clamp
    float I_adj = 0.0f;  // unclamped I_adj (chroma gain input)
};

// ---------------------------------------------------------------- kernel A
inline float fast_ln_A(float x) {
    const std::uint32_t bits = fbits(x);
    const std::uint32_t mant = bits & 0x7FFFFFu;
    const std::uint32_t edx = (mant >> 22) ^ 0x7Fu;
    const int E = static_cast<int>(bits >> 23) - static_cast<int>(edx);
    const float y = ffrom((edx << 23) | mant);
    const float t = y + (-1.0f);
    const float t2 = t * t;
    const float P = fma_py(c::A_LN_C5, t2, c::A_LN_C4);
    const float Pt2 = P * t2;
    const float c117t2 = c::A_LN_C8 * t2;
    const float a0 = c::A_LN_C6 - c117t2;
    const float b0 = fma_py(a0, t2, c::A_LN_C4B);
    const float c0 = fma_py(b0, t2, c::A_LN_C2);
    const float d1 = Pt2 + c::A_LN_C_DEAD;
    const float b1 = fma_py(d1, t2, c::A_LN_C3);
    const float c1 = fma_py(b1, t2, c::A_LN_C1);
    const float even = c0 * t2;
    const float odd = c1 * t;
    return fma_py(static_cast<float>(E), c::A_LN2, even) + odd;
}

inline float decode_pq_A(const KernelAConsts& k, float v) {
    float idx = v * c::A_SCALE930;
    if (v > 1.1f) idx = 1024.0f;
    if (v <= c::A_FLOOR_V) idx = 0.0f;
    int i = static_cast<int>(std::trunc(idx));
    const float frac = idx - static_cast<float>(i);
    i = std::min(std::max(i, 0), 1023);
    return fma_py(k.lut0[i + 1] - k.lut0[i], frac, k.lut0[i]);
}

inline float nonlinearity_A(const KernelAConsts& k, float c) {
    c = std::min(std::max(c, 0.0f), 10000.0f);
    c = std::fabs(c);
    const float x = fma_py(c::A_EIGHT, c, 1.0f);
    const float u = fast_ln_A(x) * c::A_SCALE_U;
    const int j0 = static_cast<int>(std::trunc(u));
    const float fr = (j0 < 1024) ? (u - static_cast<float>(j0)) : 0.0f;
    const int jj = std::min(std::max(j0, 0), 1023);
    const float z0 = fma_py(k.lut1[jj + 1] - k.lut1[jj], fr, k.lut1[jj]);

    const int j = static_cast<int>(std::trunc(z0));
    auto L2 = [&](int idx) -> float {
        return k.lut2[std::min(std::max(idx, 0), 1024)];
    };
    const float a = L2(j);
    const float b = L2(j + 1);
    int idx;
    float lo, hi;
    if (c <= a) {
        idx = j - 1;
        lo = L2(j - 1);
        hi = a;
    } else if (c > b) {
        idx = j + 1;
        lo = b;
        hi = L2(j + 2);
    } else {
        idx = j;
        lo = a;
        hi = b;
    }
    float z;
    if (fr <= c::A_FB_LO || fr >= c::A_FB_HI) {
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

inline Ipt rgb16_to_ipt(const KernelAConsts& k, std::uint16_t r16, std::uint16_t g16,
                        std::uint16_t b16) {
    const float r = static_cast<float>(r16) * c::A_INV65535;
    const float g = static_cast<float>(g16) * c::A_INV65535;
    const float b = static_cast<float>(b16) * c::A_INV65535;
    const float R = decode_pq_A(k, r);
    const float G = decode_pq_A(k, g);
    const float B = decode_pq_A(k, b);

    // RGB -> XYZ (BT.2020), JIT FMA order; matrices column-major.
    const float Z = fma_py(k.rgb2xyz[8], B, k.rgb2xyz[5] * G);
    const float X = fma_py(k.rgb2xyz[6], B, fma_py(k.rgb2xyz[0], R, k.rgb2xyz[3] * G));
    const float Y = fma_py(k.rgb2xyz[7], B, fma_py(k.rgb2xyz[4], G, k.rgb2xyz[1] * R));

    // XYZ -> LMS (Dolby), JIT FMA order; M is NOT fused.
    const float L = fma_py(k.xyz2lms[3], Y, fma_py(k.xyz2lms[0], X, k.xyz2lms[6] * Z));
    const float M = fma_py(k.xyz2lms[4], Y, (k.xyz2lms[1] * X) + (k.xyz2lms[7] * Z));
    const float S = k.xyz2lms[8] * Z;

    const float Lp = nonlinearity_A(k, L);
    const float Mp = nonlinearity_A(k, M);
    const float Sp = nonlinearity_A(k, S);

    // IPT matrix pre-scaled by S_IPT; accumulation order S, then L, then M.
    const float P = fma_py(k.ipt[4], Mp, fma_py(k.ipt[3], Lp, k.ipt[5] * Sp));
    const float T = fma_py(k.ipt[7], Mp, fma_py(k.ipt[6], Lp, k.ipt[8] * Sp));
    const float I = fma_py(k.ipt[1], Mp, fma_py(k.ipt[0], Lp, k.ipt[2] * Sp));
    return {I, P, T};
}

// ---------------------------------------------------------------- kernel B
inline float fast_ln_B(float x) {
    const std::uint32_t bits = fbits(x);
    const std::uint32_t mant = bits & 0x7FFFFFu;
    const std::uint32_t edx = (mant >> 22) ^ 0x7Fu;
    // Python: bits is an int32 view; arithmetic shift for negative x.
    const int E = (static_cast<std::int32_t>(bits) >> 23) - static_cast<int>(edx);
    const float y = ffrom((edx << 23) | mant);
    const float t = y - 1.0f;
    const float t2 = t * t;
    float P = fma_py(c::B_LN_C1, t2, c::B_LN_C3);
    P = fma_py(P, t2, c::B_LN_C5);
    P = fma_py(P, t2, c::B_LN_C7);
    P = fma_py(P, t2, 1.0f);
    float Q = fma_py(c::B_LN_C8, t2, c::B_LN_C6);
    Q = fma_py(-Q, t2, c::B_LN_C4);
    Q = fma_py(Q, t2, c::B_LN_C2);
    const float E_ln2 = static_cast<float>(E) * c::B_LN2;
    return fma_py(t, P, fma_py(t2, Q, E_ln2));
}

inline float exp_poly_B(float r) {
    const float r2 = r * r;
    float pe = fma_py(c::B_EXP_E1, r2, c::B_EXP_E2);
    pe = fma_py(pe, r2, c::B_EXP_E3);
    pe = fma_py(pe, r2, 1.0f);
    float po = fma_py(c::B_EXP_O1, r2, c::B_EXP_O2);
    po = fma_py(po, r2, c::B_EXP_O3);
    po = fma_py(po, r2, 1.0f);
    return fma_py(r, po, pe);
}

inline float two_n_B(float n) {
    const std::int32_t ni = static_cast<std::int32_t>(n);
    const std::uint32_t bits = (static_cast<std::uint32_t>(ni) << 23) + 0x3F800000u;
    return ffrom(bits);
}

inline float fast_pow_B(float x, float p) {
    const float ln = fast_ln_B(x);
    const float y = p * ln;
    const float n = std::floor(y * c::B_LOG2E);
    const float r = fma_py(-n, c::B_LN2, y);
    const float e = exp_poly_B(r);
    const float res = e * two_n_B(n);
    return x > 0.0f ? res : 0.0f;
}

inline float fast_cbrt_B(float x) {
    const float ln = fast_ln_B(x);
    const float n = std::floor(ln * c::B_INV3LN2);
    const float r = fma_py(c::B_INV3, ln, -(n * c::B_LN2));
    const float e = exp_poly_B(r);
    const float res = e * two_n_B(n);
    return x > 0.0f ? res : 0.0f;
}

inline LutCoord tone_ipt(const Cm29Params& p, const Ipt& in, float i_min, float i_max,
                         float pt_max) {
    const float I = in.I, P = in.P, T = in.T;
    const float rad = std::sqrt(fma_py(T, T, P * P));
    const float I_adj = fma_py(p.chroma_weight, rad, I);

    // Kernel B clamps the base-curve input to [0,1]; chroma gain uses the
    // unclamped I_adj.
    const float tone_in = std::min(std::max(I_adj, 0.0f), 1.0f);
    const float x = fast_pow_B(tone_in, p.sor);
    const float num = fma_py(p.c2, x, p.c1);
    const float den = fma_py(x, p.c3, 1.0f);
    float rat = num / den;
    rat = std::max(rat, 0.0f);
    const float z = fast_cbrt_B(rat);
    float y = fma_py(z, p.slope, p.offset);
    y = std::max(y, 0.0f);
    const float If = fast_pow_B(y, p.power);  // unconditional, even power == 1

    const float half = 0.5f;
    const float num_s = fma_py(half * I_adj, If, If);
    float den_s = fma_py(half * If, I_adj, I_adj);
    den_s = std::max(den_s, c::B_CHROMA_EPS);
    float s = num_s / den_s;
    s = std::min(std::max(s, 0.5f), 2.0f);
    s = s * p.edge_weight;
    const float Pg = s * P;
    const float Tg = s * T;
    const float m = std::max(std::fabs(Pg), std::fabs(Tg));
    const float scale =
        (m <= pt_max) ? c::B_PT_SCALE : (32.0f / std::max(m, c::B_CHROMA_EPS));
    const float Ps = std::min(std::max(Pg * scale, -32.0f), 32.0f);
    const float Ts = std::min(std::max(Tg * scale, -32.0f), 32.0f);
    const float Il = std::min(std::max(If, i_min), i_max);
    return {Il, Ps, Ts, If, I_adj};
}

}  // namespace p1
