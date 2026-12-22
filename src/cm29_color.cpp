// CM 2.9 colour kernel: scalar C++20 port of color_kernel_row from
// tests/reference/dee_renderer_cm29.py (lines 1520-1703).
//
// Every float operation is binary32 and follows the reference order exactly.
// Explicit std::fma(float, float, float) is used wherever the reference calls
// fma32().  No F16C is required: the float32 -> fp16 round-to-nearest-even
// conversion is implemented with integer bit manipulation.

#include "cm29_color.hpp"

#include <bit>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>

#include "cm29_fixed.hpp"

namespace dvtrim::cm29 {

namespace {

// x86 vminps/vmaxps operand order A,B: NaN in either operand yields A; ties
// yield A (matches reference _vmin/_vmax wrapping np.minimum/np.maximum).
inline float vmin(float a, float b) noexcept {
    if (std::isnan(a) || std::isnan(b)) return a;
    return (a <= b) ? a : b;
}

inline float vmax(float a, float b) noexcept {
    if (std::isnan(a) || std::isnan(b)) return a;
    return (a >= b) ? a : b;
}

// vcvttps2dq: truncate toward zero; NaN or out-of-range -> INT_MIN.
inline std::int32_t trunc_i32(float x) noexcept {
    if (!(x >= -2147483648.0f && x < 2147483648.0f)) {
        return std::numeric_limits<std::int32_t>::min();
    }
    return static_cast<std::int32_t>(std::trunc(x));
}

// _interp_lut: idx = trunc(x), clamp to [0, idx_max], linear interpolation
// with a single-rounded FMA on (t1 - t0).
inline float interp_lut(float x, const float *table, std::int32_t idx_max) noexcept {
    const std::int32_t tr = trunc_i32(x);
    const float frac = x - static_cast<float>(tr);
    std::int32_t idx = tr;
    if (idx < 0) idx = 0;
    if (idx > idx_max) idx = idx_max;
    const float t0 = table[idx];
    const float t1 = table[idx + 1];
    return std::fma(frac, t1 - t0, t0);
}

// IEEE-754 binary32 -> binary16 bit pattern, round-to-nearest-even, without
// F16C (matches numpy float32.astype(np.float16)).
inline std::uint16_t float_to_half_bits(float f) noexcept {
    const std::uint32_t bits = std::bit_cast<std::uint32_t>(f);
    const std::uint32_t sign = (bits >> 16) & 0x8000u;
    const std::uint32_t exp = (bits >> 23) & 0xFFu;
    const std::uint32_t mant = bits & 0x7FFFFFu;

    if (exp == 0xFFu) {  // infinity or NaN
        if (mant == 0) return static_cast<std::uint16_t>(sign | 0x7C00u);
        return static_cast<std::uint16_t>(sign | 0x7E00u | (mant >> 13));
    }

    const std::int32_t e = static_cast<std::int32_t>(exp) - 127;
    if (e > 15) return static_cast<std::uint16_t>(sign | 0x7C00u);

    if (e >= -14) {  // normal half
        std::uint32_t h_exp = static_cast<std::uint32_t>(e + 15) << 10;
        std::uint32_t h_mant = mant >> 13;
        const std::uint32_t rem = mant & 0x1FFFu;
        if (rem > 0x1000u || (rem == 0x1000u && (h_mant & 1u) != 0)) {
            ++h_mant;
            if (h_mant == 0x400u) {
                h_mant = 0;
                h_exp += 0x400u;
                if (h_exp >= 0x7C00u) {
                    return static_cast<std::uint16_t>(sign | 0x7C00u);
                }
            }
        }
        return static_cast<std::uint16_t>(sign | h_exp | h_mant);
    }

    // Subnormal half or underflow to signed zero.
    if (e < -25) return static_cast<std::uint16_t>(sign);
    const std::uint32_t full = 0x800000u | mant;
    const int shift = -e - 1;  // 14..24
    std::uint32_t q = full >> shift;
    const std::uint32_t rem = full & ((1u << shift) - 1u);
    const std::uint32_t half = 1u << (shift - 1);
    if (rem > half || (rem == half && (q & 1u) != 0)) ++q;
    return static_cast<std::uint16_t>(sign | q);
}

// _pq_oetf_lookup: fp32 -> fp16 (RNE) -> bits >> 1 -> direct table lookup.
inline float pq_oetf_lookup(float x, const float *table) noexcept {
    const std::uint16_t bits = float_to_half_bits(x);
    return table[static_cast<std::size_t>(bits >> 1)];
}

// +0.5 in float32, truncate, vcvttps2dq, vpackusdw (unsigned saturate).
inline std::uint16_t quantize(float x) noexcept {
    const float t = std::trunc(x + 0.5f);
    const std::int32_t q32 = trunc_i32(t);
    if (q32 < 0) return 0;
    if (q32 > 65535) return 65535;
    return static_cast<std::uint16_t>(q32);
}

}  // namespace

ColorTransform::ColorTransform(const FrameMetadata &frame) {
    for (int r = 0; r < 3; ++r) {
        for (int c = 0; c < 3; ++c) {
            const double v =
                static_cast<double>(frame.ycc_to_rgb_coef[3 * r + c]) / 8192.0;
            ycc_to_rgb[r][c] = static_cast<float>(v);
        }
    }

    static constexpr double kX[3][3] = {
        {0.92, 0.04, 0.04},
        {0.04, 0.92, 0.04},
        {0.04, 0.04, 0.92},
    };
    double lms[3][3];
    for (int r = 0; r < 3; ++r) {
        for (int c = 0; c < 3; ++c) {
            lms[r][c] =
                static_cast<double>(frame.rgb_to_lms_coef[3 * r + c]) / 16384.0;
        }
    }
    for (int r = 0; r < 3; ++r) {
        for (int c = 0; c < 3; ++c) {
            const double p0 = kX[r][0] * lms[0][c];
            const double p1 = kX[r][1] * lms[1][c];
            const double p2 = kX[r][2] * lms[2][c];
            rgb_to_lms[r][c] = static_cast<float>((p0 + p1) + p2);
        }
    }

    y_off = static_cast<float>(frame.ycc_to_rgb_offset[0]) / 4096.0f;
    u_off = static_cast<float>(frame.ycc_to_rgb_offset[1]) / 4096.0f;
    v_off = static_cast<float>(frame.ycc_to_rgb_offset[2]) / 4096.0f;
}

namespace {

// Shared implementation of the CM 2.9 colour row kernel.  ToneMap == true is
// color_row_scalar (full L2 tone map); ToneMap == false is the L5 margin
// path that bypasses only step 7 (R01).  The compiler folds the constant
// condition, so each entry point is a single specialised loop and the bypass
// path carries no tone-map work at all.
template <bool ToneMap>
void color_row_impl(const ColorTransform &ct, const ToneTables &tables,
                    const std::uint16_t *y, const std::uint16_t *u,
                    const std::uint16_t *v, std::uint16_t *yo,
                    std::uint16_t *uo, std::uint16_t *vo, std::size_t width) {
    const FixedTables &ft = fixed_tables();
    const FixedTables::Scalars &c = ft.c;
    const ToneConstants &k = tables.constants;

    for (std::size_t i = 0; i < width; ++i) {
        const float yv = static_cast<float>(y[i]) - ct.y_off;
        const float uv = static_cast<float>(u[i]) - ct.u_off;
        const float vv = static_cast<float>(v[i]) - ct.v_off;

        // 1. YUV -> RGB (RPU ycc_to_rgb / 8192)
        const auto &M = ct.ycc_to_rgb;
        float R = yv * M[0][0];
        float G = yv * M[1][0];
        float B = yv * M[2][0];
        R = std::fma(uv, M[0][1], R);
        G = std::fma(uv, M[1][1], G);
        B = std::fma(uv, M[2][1], B);
        R = std::fma(vv, M[0][2], R);
        G = std::fma(vv, M[1][2], G);
        B = std::fma(vv, M[2][2], B);

        // 2. normalize and clamp [rgb_min, rgb_max]
        const float sc = c.norm_scale;
        const float off = c.norm_off;
        R = (R - off) * sc;
        G = (G - off) * sc;
        B = (B - off) * sc;
        R = vmax(vmin(R, c.rgb_max), c.rgb_min);
        G = vmax(vmin(G, c.rgb_max), c.rgb_min);
        B = vmax(vmin(B, c.rgb_max), c.rgb_min);

        // 3. PQ EOTF (16384-entry table, nits)
        const float s = c.pq_in_scale;
        const float o = c.pq_in_off;
        R = interp_lut((R - o) * s, ft.t_pq_in.data(), c.idx_max);
        G = interp_lut((G - o) * s, ft.t_pq_in.data(), c.idx_max);
        B = interp_lut((B - o) * s, ft.t_pq_in.data(), c.idx_max);

        // 4. RGB -> LMS = (X * RPU/16384) * RGB
        const auto &ML = ct.rgb_to_lms;
        float L = R * ML[0][0];
        float M_ = R * ML[1][0];
        float S = R * ML[2][0];
        L = std::fma(G, ML[0][1], L);
        M_ = std::fma(G, ML[1][1], M_);
        S = std::fma(G, ML[2][1], S);
        L = std::fma(B, ML[0][2], L);
        M_ = std::fma(B, ML[1][2], M_);
        S = std::fma(B, ML[2][2], S);

        // 5. LMS *= lms_scale, fp16 RNE, >>1, PQ OETF table
        const float ls = c.lms_scale;
        const float Lp = pq_oetf_lookup(L * ls, ft.t_oetf.data());
        const float Mp = pq_oetf_lookup(M_ * ls, ft.t_oetf.data());
        const float Sp = pq_oetf_lookup(S * ls, ft.t_oetf.data());

        // 6. LMS' -> IPT
        const auto &MI = ft.lms_to_ipt;
        float I = Lp * MI[0][0];
        float P = Lp * MI[1][0];
        float T = Lp * MI[2][0];
        I = std::fma(Mp, MI[0][1], I);
        P = std::fma(Mp, MI[1][1], P);
        T = std::fma(Mp, MI[2][1], T);
        I = std::fma(Sp, MI[0][2], I);
        P = std::fma(Sp, MI[1][2], P);
        T = std::fma(Sp, MI[2][2], T);
        I = vmax(vmin(I, c.lms_to_ipt_imax), c.lms_to_ipt_imin);
        P = vmax(vmin(P, c.lms_to_ipt_pmax), c.lms_to_ipt_pmin);
        T = vmax(vmin(T, c.lms_to_ipt_pmax), c.lms_to_ipt_pmin);

        // 7. L2 tone map (bypassed for L5 margins: If = I, Pf = P, Tf = T)
        float If;
        float Pf;
        float Tf;
        if constexpr (ToneMap) {
            const float I1 = interp_lut(I * c.t1_scale, tables.t1.data(), c.idx1022);
            const float I1p = std::fma(I1, c.tone_prescale, c.tone_preoff);
            const float t2v = interp_lut(I1p * c.t2_scale, tables.t2.data(), c.idx1022);
            const float t3v = interp_lut(I * c.t3_scale, tables.t3.data(), c.idx1022);

            const float p2 = P * P;
            const float sum_r2 = std::fma(T, T, p2);
            const float Rr = std::sqrt(sum_r2);
            const float R3 = sum_r2 * Rr;

            const float t2c = vmax(vmin(t2v, 1.0f), 0.0f);
            const float a = vmax(kInv4095, t2c) - 1.0f;
            const float a3 = std::fma(a, a * a, 1.0f);
            const float t3a3 = t3v * a3;
            const float u_ = vmin(t3a3, 1.0f);
            const float Ic = vmax(vmin(I, 1.0f), 0.0f);
            const float s_ =
                vmin(1.0f, vmax(0.0f, Ic - k.tone_s_off) * k.tone_s_slope);
            const float Iout = vmax(u_, t3a3 * (s_ * (2.0f - s_)));
            const float c_ =
                vmin(1.0f, vmax(kInv4095, t2c - k.pq_tmin) * k.c4095);
            const float c2 = c_ * (2.0f - c_);
            const float cg = Iout * (c2 * k.sat_gain);
            const float fac = vmax(
                vmin(std::fma(k.chroma_slope, R3, 1.0f), k.tone_mul1), k.chroma_min);
            const float chroma = cg * fac;
            const float luma = vmax(
                vmin(std::fma(k.luma_slope, R3, 1.0f), k.luma_max), k.luma_min);
            If = luma * t2v;
            Pf = chroma * P;
            Tf = chroma * T;
        } else {
            (void)tables;
            (void)k;
            If = I;
            Pf = P;
            Tf = T;
        }

        // 8. IPT -> LMS'
        const auto &MB = ft.ipt_to_lms;
        float L2 = If * MB[0][0];
        float M2 = If * MB[1][0];
        float S2 = If * MB[2][0];
        L2 = std::fma(Pf, MB[0][1], L2);
        M2 = std::fma(Pf, MB[1][1], M2);
        S2 = std::fma(Pf, MB[2][1], S2);
        L2 = std::fma(Tf, MB[0][2], L2);
        M2 = std::fma(Tf, MB[1][2], M2);
        S2 = std::fma(Tf, MB[2][2], S2);

        // 9. PQ EOTF
        const float so = c.pq_out_scale;
        const float oo = c.pq_out_off;
        const float Ln = interp_lut((L2 - oo) * so, ft.t_pq_out.data(), c.idx_max_out);
        const float Mn = interp_lut((M2 - oo) * so, ft.t_pq_out.data(), c.idx_max_out);
        const float Sn = interp_lut((S2 - oo) * so, ft.t_pq_out.data(), c.idx_max_out);

        // 10. LMS -> target RGB, clamp [rgb_lo, rgb_hi]
        const auto &MR = ft.lms_to_rgb;
        float R3_ = Ln * MR[0][0];
        float G3 = Ln * MR[1][0];
        float B3 = Ln * MR[2][0];
        R3_ = std::fma(Mn, MR[0][1], R3_);
        G3 = std::fma(Mn, MR[1][1], G3);
        B3 = std::fma(Mn, MR[2][1], B3);
        R3_ = std::fma(Sn, MR[0][2], R3_);
        G3 = std::fma(Sn, MR[1][2], G3);
        B3 = std::fma(Sn, MR[2][2], B3);
        R3_ = vmax(vmin(R3_ - c.rgb_off, c.rgb_hi), c.rgb_lo);
        G3 = vmax(vmin(G3 - c.rgb_off, c.rgb_hi), c.rgb_lo);
        B3 = vmax(vmin(B3 - c.rgb_off, c.rgb_hi), c.rgb_lo);

        // 11. BT.1886 encode (table 0x76918)
        const float bs = c.bt1886_scale;
        const float bo = c.bt1886_off;
        float Rv = interp_lut((R3_ - bo) * bs, ft.t_bt1886.data(), c.idx_max_out);
        float Gv = interp_lut((G3 - bo) * bs, ft.t_bt1886.data(), c.idx_max_out);
        float Bv = interp_lut((B3 - bo) * bs, ft.t_bt1886.data(), c.idx_max_out);

        // 12. *1023, RGB -> YUV (BT.709 narrow), + offsets, clamp
        const float os_ = c.out_scale;
        const float oo_ = c.out_off;
        Rv = std::fma(Rv, os_, oo_);
        Gv = std::fma(Gv, os_, oo_);
        Bv = std::fma(Bv, os_, oo_);
        const auto &MY = ft.rgb_to_yuv;
        float Yf = Rv * MY[0][0];
        float Uf = Rv * MY[1][0];
        float Vf = Rv * MY[2][0];
        Yf = std::fma(Gv, MY[0][1], Yf);
        Uf = std::fma(Gv, MY[1][1], Uf);
        Vf = std::fma(Gv, MY[2][1], Vf);
        Yf = std::fma(Bv, MY[0][2], Yf);
        Uf = std::fma(Bv, MY[1][2], Uf);
        Vf = std::fma(Bv, MY[2][2], Vf);
        Yf = Yf + c.y_off_out;
        Uf = Uf + c.u_off_out;
        Vf = Vf + c.v_off_out;
        Yf = vmax(vmin(Yf, c.out_max), c.out_min);
        Uf = vmax(vmin(Uf, c.out_max), c.out_min);
        Vf = vmax(vmin(Vf, c.out_max), c.out_min);

        // 13. +0.5, truncate, saturate to unsigned 16-bit
        yo[i] = quantize(Yf);
        uo[i] = quantize(Uf);
        vo[i] = quantize(Vf);
    }
}

}  // namespace

void color_row_scalar(const ColorTransform &ct, const ToneTables &tables,
                      const std::uint16_t *y, const std::uint16_t *u,
                      const std::uint16_t *v, std::uint16_t *yo,
                      std::uint16_t *uo, std::uint16_t *vo, std::size_t width) {
    color_row_impl<true>(ct, tables, y, u, v, yo, uo, vo, width);
}

void color_row_scalar_bypass(const ColorTransform &ct, const ToneTables &tables,
                             const std::uint16_t *y, const std::uint16_t *u,
                             const std::uint16_t *v, std::uint16_t *yo,
                             std::uint16_t *uo, std::uint16_t *vo, std::size_t width) {
    color_row_impl<false>(ct, tables, y, u, v, yo, uo, vo, width);
}

}  // namespace dvtrim::cm29
