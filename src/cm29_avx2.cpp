// CM 2.9 colour kernel: AVX2/FMA/F16C port of color_row_impl (cm29_color.cpp).
// Compile this file alone with -mavx2 -mfma -mf16c -ffp-contract=off
// -fno-fast-math; cm29_avx2.hpp needs only -mavx2.

#include "cm29_avx2.hpp"

#if defined(_MSC_VER)
#include <intrin.h>
#elif (defined(__x86_64__) || defined(__i386__)) && (defined(__GNUC__) || defined(__clang__))
#include <cpuid.h>
#endif

#include <immintrin.h>

#include <cstddef>
#include <cstdint>

#include "cm29_fixed.hpp"

namespace dvtrim::cm29 {
namespace detail {
namespace {

using V = __m256;

inline V splat(float x) noexcept { return _mm256_set1_ps(x); }

// Scalar vmin/vmax: NaN in either operand yields a, ties yield a
// ((a <= b) ? a : b).  vminps/vmaxps return their second source operand on
// NaN or tie, so the operands are swapped to match the scalar semantics.
inline V vmin(V a, V b) noexcept { return _mm256_min_ps(b, a); }
inline V vmax(V a, V b) noexcept { return _mm256_max_ps(b, a); }

// Explicit fused multiply-add fma(a, b, c): vfmadd213ps, single rounding.
inline V fma(V a, V b, V c) noexcept { return _mm256_fmadd_ps(a, b, c); }

// Gather 8 float32 table entries from 32-bit element indices: one vgatherdps
// with scale 4 (the clamped indices are non-negative and fit in 32 bits).
inline V gather(const float *table, __m256i idx) noexcept {
    return _mm256_i32gather_ps(table, idx, 4);
}

// _interp_lut: idx = trunc(x), clamp to [0, idx_max], linear interpolation
// with a single-rounded FMA on (t1 - t0).
inline V interp_lut(V x, const float *table, std::int32_t idx_max) noexcept {
    const __m256i tr = _mm256_cvttps_epi32(x);  // trunc; NaN/out-of-range -> INT_MIN
    const V frac = _mm256_sub_ps(x, _mm256_cvtepi32_ps(tr));
    const __m256i idx = _mm256_min_epi32(
        _mm256_max_epi32(tr, _mm256_setzero_si256()), _mm256_set1_epi32(idx_max));
    const V t0 = gather(table, idx);
    const V t1 = gather(table + 1, idx);
    return fma(frac, _mm256_sub_ps(t1, t0), t0);
}

// _pq_oetf_lookup: fp32 -> fp16 (RNE) -> bits >> 1 -> direct table lookup.
// vcvtps2ph returns 8 packed halves in a __m128i; cvtepu16_epi32 restores
// the lane order {h0..h7}.  Table index is bits >> 1 (0..32767).
inline V pq_oetf_lookup(V x, const float *table) noexcept {
    const __m128i h = _mm256_cvtps_ph(x, _MM_FROUND_TO_NEAREST_INT | _MM_FROUND_NO_EXC);
    const __m256i bits = _mm256_cvtepu16_epi32(h);
    const __m256i idx = _mm256_srli_epi32(bits, 1);
    return gather(table, idx);
}

// +0.5 in float32, truncate, vcvttps2dq, vpackusdw (unsigned saturate).
inline __m128i quantize(V x) noexcept {
    const V t = _mm256_round_ps(_mm256_add_ps(x, splat(0.5f)),
                                _MM_FROUND_TO_ZERO | _MM_FROUND_NO_EXC);
    const __m256i q32 = _mm256_cvttps_epi32(t);
    return _mm_packus_epi32(_mm256_castsi256_si128(q32), _mm256_extracti128_si256(q32, 1));
}

inline __m256i load_u16(const std::uint16_t *p) noexcept {
    return _mm256_cvtepu16_epi32(_mm_loadu_si128(reinterpret_cast<const __m128i *>(p)));
}

inline void store_u16(std::uint16_t *p, __m128i v) noexcept {
    _mm_storeu_si128(reinterpret_cast<__m128i *>(p), v);
}

// Line-by-line 8-lane mirror of color_row_impl<ToneMap> in cm29_color.cpp.
template <bool ToneMap>
void color_row_vec8(const ColorTransform &ct, const ToneTables &tables, const FixedTables &ft,
                    const std::uint16_t *y, const std::uint16_t *u, const std::uint16_t *v,
                    std::uint16_t *yo, std::uint16_t *uo, std::uint16_t *vo) noexcept {
    const FixedTables::Scalars &c = ft.c;
    const ToneConstants &k = tables.constants;

    const V yv = _mm256_sub_ps(_mm256_cvtepi32_ps(load_u16(y)), splat(ct.y_off));
    const V uv = _mm256_sub_ps(_mm256_cvtepi32_ps(load_u16(u)), splat(ct.u_off));
    const V vv = _mm256_sub_ps(_mm256_cvtepi32_ps(load_u16(v)), splat(ct.v_off));

    // 1. YUV -> RGB (RPU ycc_to_rgb / 8192)
    const auto &M = ct.ycc_to_rgb;
    V R = _mm256_mul_ps(yv, splat(M[0][0]));
    V G = _mm256_mul_ps(yv, splat(M[1][0]));
    V B = _mm256_mul_ps(yv, splat(M[2][0]));
    R = fma(uv, splat(M[0][1]), R);
    G = fma(uv, splat(M[1][1]), G);
    B = fma(uv, splat(M[2][1]), B);
    R = fma(vv, splat(M[0][2]), R);
    G = fma(vv, splat(M[1][2]), G);
    B = fma(vv, splat(M[2][2]), B);

    // 2. normalize and clamp [rgb_min, rgb_max]
    const V sc = splat(c.norm_scale);
    const V off = splat(c.norm_off);
    R = _mm256_mul_ps(_mm256_sub_ps(R, off), sc);
    G = _mm256_mul_ps(_mm256_sub_ps(G, off), sc);
    B = _mm256_mul_ps(_mm256_sub_ps(B, off), sc);
    R = vmax(vmin(R, splat(c.rgb_max)), splat(c.rgb_min));
    G = vmax(vmin(G, splat(c.rgb_max)), splat(c.rgb_min));
    B = vmax(vmin(B, splat(c.rgb_max)), splat(c.rgb_min));

    // 3. PQ EOTF (16384-entry table, nits)
    const V s = splat(c.pq_in_scale);
    const V o = splat(c.pq_in_off);
    const float *t_pq_in = ft.t_pq_in.data();
    R = interp_lut(_mm256_mul_ps(_mm256_sub_ps(R, o), s), t_pq_in, c.idx_max);
    G = interp_lut(_mm256_mul_ps(_mm256_sub_ps(G, o), s), t_pq_in, c.idx_max);
    B = interp_lut(_mm256_mul_ps(_mm256_sub_ps(B, o), s), t_pq_in, c.idx_max);

    // 4. RGB -> LMS = (X * RPU/16384) * RGB
    const auto &ML = ct.rgb_to_lms;
    V L = _mm256_mul_ps(R, splat(ML[0][0]));
    V M_ = _mm256_mul_ps(R, splat(ML[1][0]));
    V S = _mm256_mul_ps(R, splat(ML[2][0]));
    L = fma(G, splat(ML[0][1]), L);
    M_ = fma(G, splat(ML[1][1]), M_);
    S = fma(G, splat(ML[2][1]), S);
    L = fma(B, splat(ML[0][2]), L);
    M_ = fma(B, splat(ML[1][2]), M_);
    S = fma(B, splat(ML[2][2]), S);

    // 5. LMS *= lms_scale, fp16 RNE, >>1, PQ OETF table
    const V ls = splat(c.lms_scale);
    const float *t_oetf = ft.t_oetf.data();
    const V Lp = pq_oetf_lookup(_mm256_mul_ps(L, ls), t_oetf);
    const V Mp = pq_oetf_lookup(_mm256_mul_ps(M_, ls), t_oetf);
    const V Sp = pq_oetf_lookup(_mm256_mul_ps(S, ls), t_oetf);

    // 6. LMS' -> IPT
    const auto &MI = ft.lms_to_ipt;
    V I = _mm256_mul_ps(Lp, splat(MI[0][0]));
    V P = _mm256_mul_ps(Lp, splat(MI[1][0]));
    V T = _mm256_mul_ps(Lp, splat(MI[2][0]));
    I = fma(Mp, splat(MI[0][1]), I);
    P = fma(Mp, splat(MI[1][1]), P);
    T = fma(Mp, splat(MI[2][1]), T);
    I = fma(Sp, splat(MI[0][2]), I);
    P = fma(Sp, splat(MI[1][2]), P);
    T = fma(Sp, splat(MI[2][2]), T);
    I = vmax(vmin(I, splat(c.lms_to_ipt_imax)), splat(c.lms_to_ipt_imin));
    P = vmax(vmin(P, splat(c.lms_to_ipt_pmax)), splat(c.lms_to_ipt_pmin));
    T = vmax(vmin(T, splat(c.lms_to_ipt_pmax)), splat(c.lms_to_ipt_pmin));

    // 7. L2 tone map (bypassed for L5 margins: If = I, Pf = P, Tf = T)
    V If, Pf, Tf;
    if constexpr (ToneMap) {
        const V I1 = interp_lut(_mm256_mul_ps(I, splat(c.t1_scale)), tables.t1.data(), c.idx1022);
        const V I1p = fma(I1, splat(c.tone_prescale), splat(c.tone_preoff));
        const V t2v = interp_lut(_mm256_mul_ps(I1p, splat(c.t2_scale)), tables.t2.data(), c.idx1022);
        const V t3v = interp_lut(_mm256_mul_ps(I, splat(c.t3_scale)), tables.t3.data(), c.idx1022);

        const V one = splat(1.0f);
        const V two = splat(2.0f);
        const V zero = splat(0.0f);
        const V p2 = _mm256_mul_ps(P, P);
        const V sum_r2 = fma(T, T, p2);
        const V Rr = _mm256_sqrt_ps(sum_r2);
        const V R3 = _mm256_mul_ps(sum_r2, Rr);

        const V t2c = vmax(vmin(t2v, one), zero);
        const V a = _mm256_sub_ps(vmax(splat(kInv4095), t2c), one);
        const V a3 = fma(a, _mm256_mul_ps(a, a), one);
        const V t3a3 = _mm256_mul_ps(t3v, a3);
        const V u_ = vmin(t3a3, one);
        const V Ic = vmax(vmin(I, one), zero);
        const V s_ = vmin(one, _mm256_mul_ps(vmax(zero, _mm256_sub_ps(Ic, splat(k.tone_s_off))),
                                             splat(k.tone_s_slope)));
        const V Iout = vmax(u_, _mm256_mul_ps(t3a3, _mm256_mul_ps(s_, _mm256_sub_ps(two, s_))));
        const V c_ = vmin(one, _mm256_mul_ps(vmax(splat(kInv4095), _mm256_sub_ps(t2c, splat(k.pq_tmin))),
                                             splat(k.c4095)));
        const V c2 = _mm256_mul_ps(c_, _mm256_sub_ps(two, c_));
        const V cg = _mm256_mul_ps(Iout, _mm256_mul_ps(c2, splat(k.sat_gain)));
        const V fac = vmax(vmin(fma(splat(k.chroma_slope), R3, one), splat(k.tone_mul1)),
                           splat(k.chroma_min));
        const V chroma = _mm256_mul_ps(cg, fac);
        const V luma = vmax(vmin(fma(splat(k.luma_slope), R3, one), splat(k.luma_max)),
                            splat(k.luma_min));
        If = _mm256_mul_ps(luma, t2v);
        Pf = _mm256_mul_ps(chroma, P);
        Tf = _mm256_mul_ps(chroma, T);
    } else {
        (void)tables;
        (void)k;
        If = I;
        Pf = P;
        Tf = T;
    }

    // 8. IPT -> LMS'
    const auto &MB = ft.ipt_to_lms;
    V L2 = _mm256_mul_ps(If, splat(MB[0][0]));
    V M2 = _mm256_mul_ps(If, splat(MB[1][0]));
    V S2 = _mm256_mul_ps(If, splat(MB[2][0]));
    L2 = fma(Pf, splat(MB[0][1]), L2);
    M2 = fma(Pf, splat(MB[1][1]), M2);
    S2 = fma(Pf, splat(MB[2][1]), S2);
    L2 = fma(Tf, splat(MB[0][2]), L2);
    M2 = fma(Tf, splat(MB[1][2]), M2);
    S2 = fma(Tf, splat(MB[2][2]), S2);

    // 9. PQ EOTF
    const V so = splat(c.pq_out_scale);
    const V oo = splat(c.pq_out_off);
    const float *t_pq_out = ft.t_pq_out.data();
    const V Ln = interp_lut(_mm256_mul_ps(_mm256_sub_ps(L2, oo), so), t_pq_out, c.idx_max_out);
    const V Mn = interp_lut(_mm256_mul_ps(_mm256_sub_ps(M2, oo), so), t_pq_out, c.idx_max_out);
    const V Sn = interp_lut(_mm256_mul_ps(_mm256_sub_ps(S2, oo), so), t_pq_out, c.idx_max_out);

    // 10. LMS -> target RGB, clamp [rgb_lo, rgb_hi]
    const auto &MR = ft.lms_to_rgb;
    V R3_ = _mm256_mul_ps(Ln, splat(MR[0][0]));
    V G3 = _mm256_mul_ps(Ln, splat(MR[1][0]));
    V B3 = _mm256_mul_ps(Ln, splat(MR[2][0]));
    R3_ = fma(Mn, splat(MR[0][1]), R3_);
    G3 = fma(Mn, splat(MR[1][1]), G3);
    B3 = fma(Mn, splat(MR[2][1]), B3);
    R3_ = fma(Sn, splat(MR[0][2]), R3_);
    G3 = fma(Sn, splat(MR[1][2]), G3);
    B3 = fma(Sn, splat(MR[2][2]), B3);
    const V rgo = splat(c.rgb_off);
    R3_ = vmax(vmin(_mm256_sub_ps(R3_, rgo), splat(c.rgb_hi)), splat(c.rgb_lo));
    G3 = vmax(vmin(_mm256_sub_ps(G3, rgo), splat(c.rgb_hi)), splat(c.rgb_lo));
    B3 = vmax(vmin(_mm256_sub_ps(B3, rgo), splat(c.rgb_hi)), splat(c.rgb_lo));

    // 11. BT.1886 encode (table 0x76918)
    const V bs = splat(c.bt1886_scale);
    const V bo = splat(c.bt1886_off);
    const float *t_bt1886 = ft.t_bt1886.data();
    V Rv = interp_lut(_mm256_mul_ps(_mm256_sub_ps(R3_, bo), bs), t_bt1886, c.idx_max_out);
    V Gv = interp_lut(_mm256_mul_ps(_mm256_sub_ps(G3, bo), bs), t_bt1886, c.idx_max_out);
    V Bv = interp_lut(_mm256_mul_ps(_mm256_sub_ps(B3, bo), bs), t_bt1886, c.idx_max_out);

    // 12. *1023, RGB -> YUV (BT.709 narrow), + offsets, clamp
    const V os_ = splat(c.out_scale);
    const V oo_ = splat(c.out_off);
    Rv = fma(Rv, os_, oo_);
    Gv = fma(Gv, os_, oo_);
    Bv = fma(Bv, os_, oo_);
    const auto &MY = ft.rgb_to_yuv;
    V Yf = _mm256_mul_ps(Rv, splat(MY[0][0]));
    V Uf = _mm256_mul_ps(Rv, splat(MY[1][0]));
    V Vf = _mm256_mul_ps(Rv, splat(MY[2][0]));
    Yf = fma(Gv, splat(MY[0][1]), Yf);
    Uf = fma(Gv, splat(MY[1][1]), Uf);
    Vf = fma(Gv, splat(MY[2][1]), Vf);
    Yf = fma(Bv, splat(MY[0][2]), Yf);
    Uf = fma(Bv, splat(MY[1][2]), Uf);
    Vf = fma(Bv, splat(MY[2][2]), Vf);
    Yf = _mm256_add_ps(Yf, splat(c.y_off_out));
    Uf = _mm256_add_ps(Uf, splat(c.u_off_out));
    Vf = _mm256_add_ps(Vf, splat(c.v_off_out));
    Yf = vmax(vmin(Yf, splat(c.out_max)), splat(c.out_min));
    Uf = vmax(vmin(Uf, splat(c.out_max)), splat(c.out_min));
    Vf = vmax(vmin(Vf, splat(c.out_max)), splat(c.out_min));

    // 13. +0.5, truncate, saturate to unsigned 16-bit
    store_u16(yo, quantize(Yf));
    store_u16(uo, quantize(Uf));
    store_u16(vo, quantize(Vf));
}

}  // namespace

bool avx2_fma_f16c_available() noexcept {
    static const bool available = []() noexcept -> bool {
#if defined(_MSC_VER) && (defined(_M_X64) || defined(_M_IX86))
        int info[4] = {0, 0, 0, 0};
        __cpuid(info, 0);
        if (info[0] < 7) return false;
        __cpuid(info, 1);
        const unsigned ecx = static_cast<unsigned>(info[2]);
        const bool fma = (ecx & (1u << 12)) != 0;
        const bool osxsave = (ecx & (1u << 27)) != 0;
        const bool avx = (ecx & (1u << 28)) != 0;
        const bool f16c = (ecx & (1u << 29)) != 0;
        if (!(fma && osxsave && avx && f16c)) return false;
        __cpuidex(info, 7, 0);
        const unsigned ebx = static_cast<unsigned>(info[1]);
        if ((ebx & (1u << 5)) == 0) return false;
        const unsigned long long xcr0 = _xgetbv(0);
        return (xcr0 & 0x6ull) == 0x6ull;
#elif (defined(__x86_64__) || defined(__i386__)) && (defined(__GNUC__) || defined(__clang__))
        unsigned a = 0, b = 0, c = 0, d = 0;
        if (__get_cpuid(0, &a, &b, &c, &d) == 0 || a < 7) return false;
        if (__get_cpuid(1, &a, &b, &c, &d) == 0) return false;
        const bool fma = (c & (1u << 12)) != 0;
        const bool osxsave = (c & (1u << 27)) != 0;
        const bool avx = (c & (1u << 28)) != 0;
        const bool f16c = (c & (1u << 29)) != 0;
        if (!(fma && osxsave && avx && f16c)) return false;
        unsigned ea = 0, eb = 0, ec = 0, ed = 0;
        if (__get_cpuid_count(7, 0, &ea, &eb, &ec, &ed) == 0) return false;
        if ((eb & (1u << 5)) == 0) return false;
        std::uint32_t xlo = 0, xhi = 0;  // XCR0: OS-enabled YMM state
        __asm__ __volatile__("xgetbv" : "=a"(xlo), "=d"(xhi) : "c"(0));
        return (xlo & 0x6u) == 0x6u;
#else
        return false;
#endif
    }();
    return available;
}

void color_row_avx2_dispatch(const ColorTransform &ct, const ToneTables &tables,
                             const std::uint16_t *y, const std::uint16_t *u,
                             const std::uint16_t *v, std::uint16_t *yo,
                             std::uint16_t *uo, std::uint16_t *vo, std::size_t width,
                             bool tone_map) {
    const FixedTables &ft = fixed_tables();
    const std::size_t n_vec = width & ~std::size_t{7};
    if (tone_map) {
        for (std::size_t i = 0; i < n_vec; i += 8) {
            color_row_vec8<true>(ct, tables, ft, y + i, u + i, v + i, yo + i, uo + i, vo + i);
        }
    } else {
        for (std::size_t i = 0; i < n_vec; i += 8) {
            color_row_vec8<false>(ct, tables, ft, y + i, u + i, v + i, yo + i, uo + i, vo + i);
        }
    }
    // Trailing width % 8 pixels: the scalar kernel on the caller's pointers.
    if (n_vec < width) {
        const std::size_t tail = width - n_vec;
        if (tone_map) {
            color_row_scalar(ct, tables, y + n_vec, u + n_vec, v + n_vec, yo + n_vec,
                             uo + n_vec, vo + n_vec, tail);
        } else {
            color_row_scalar_bypass(ct, tables, y + n_vec, u + n_vec, v + n_vec, yo + n_vec,
                                    uo + n_vec, vo + n_vec, tail);
        }
    }
}

}  // namespace detail
}  // namespace dvtrim::cm29
