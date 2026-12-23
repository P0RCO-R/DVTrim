// DVTrim 1.2.0 offline core: AVX2 row kernels.  See the header.
//
// This translation unit is compiled with -mavx2 -mfma -mf16c -mno-avx512f
// -fno-fast-math -ffp-contract=off (MSVC: /arch:AVX2 /fp:precise).  Every
// helper below mirrors one scalar operation sequence; see the comments at
// each function for the scalar source it reproduces.

#include "cm_offline_avx2.hpp"

#include <immintrin.h>

#include <cstddef>
#include <cstdint>

#include "cm_offline_constants.hpp"
#include "cm_offline_data.hpp"
#include "cm_offline_frame.hpp"

namespace dvtrim::offline {
namespace {

using V = __m256;

inline V splat(float x) noexcept { return _mm256_set1_ps(x); }
inline __m256i splati(std::int32_t x) noexcept { return _mm256_set1_epi32(x); }

// Scalar std::min/std::max semantics: on NaN or a tie the first scalar
// argument wins.  vminps/vmaxps return their second source operand on NaN or
// a tie, so the operands are swapped (same convention as cm29_avx2.cpp).
inline V vmin(V a, V b) noexcept { return _mm256_min_ps(b, a); }
inline V vmax(V a, V b) noexcept { return _mm256_max_ps(b, a); }

// Explicit single-rounding FMA: fma(a, b, c) == a * b + c (vfmadd213ps).
inline V fma(V a, V b, V c) noexcept { return _mm256_fmadd_ps(a, b, c); }
inline V neg(V a) noexcept { return _mm256_sub_ps(_mm256_setzero_ps(), a); }
inline V fabsv(V a) noexcept { return _mm256_andnot_ps(splat(-0.0f), a); }
inline V clampf(V x, float lo, float hi) noexcept {
    return vmin(vmax(x, splat(lo)), splat(hi));
}
inline __m256i clampi(__m256i x, int lo, int hi) noexcept {
    return _mm256_min_epi32(_mm256_max_epi32(x, splati(lo)), splati(hi));
}

// select(mask, a, b): a where the mask sign bit is set, else b.
inline V select(V mask, V a, V b) noexcept { return _mm256_blendv_ps(b, a, mask); }
// All-ones / all-zeros integer masks are valid sign masks for blendv.
inline V imask(__m256i m) noexcept { return _mm256_castsi256_ps(m); }

inline V gather(const float *base, __m256i idx) noexcept {
    return _mm256_i32gather_ps(base, idx, 4);
}

// ---------------------------------------------------------------- RGB16 I/O
// Interleaved RGB16 (8 pixels = 24 uint16 = 48 bytes) -> three 8-lane uint32
// vectors.  Three 128-bit loads cover pixels 0..7; pshufb gathers each channel
// (0x80 zeroes the byte).  Masks are indexed by output byte position.
alignas(16) constexpr std::uint8_t kR0[16] = {0,    1,    6,    7,    12,   13,   0x80, 0x80,
                                              0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80};
alignas(16) constexpr std::uint8_t kR1[16] = {0x80, 0x80, 0x80, 0x80, 0x80, 0x80,
                                              2,    3,    8,    9,    14,   15,
                                              0x80, 0x80, 0x80, 0x80};
alignas(16) constexpr std::uint8_t kR2[16] = {0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80,
                                              0x80, 0x80, 0x80, 0x80, 4,    5,    10,   11};
alignas(16) constexpr std::uint8_t kG0[16] = {2,    3,    8,    9,    14,   15,   0x80, 0x80,
                                              0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80};
alignas(16) constexpr std::uint8_t kG1[16] = {0x80, 0x80, 0x80, 0x80, 0x80, 0x80,
                                              4,    5,    10,   11,   0x80, 0x80,
                                              0x80, 0x80, 0x80, 0x80};
alignas(16) constexpr std::uint8_t kG2[16] = {0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80,
                                              0x80, 0x80, 0,    1,    6,    7,    12,   13};
alignas(16) constexpr std::uint8_t kB0[16] = {4,    5,    10,   11,   0x80, 0x80, 0x80, 0x80,
                                              0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80};
alignas(16) constexpr std::uint8_t kB1[16] = {0x80, 0x80, 0x80, 0x80, 0,    1,    6,    7,
                                              12,   13,   0x80, 0x80, 0x80, 0x80, 0x80, 0x80};
alignas(16) constexpr std::uint8_t kB2[16] = {0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80,
                                              0x80, 0x80, 2,    3,    8,    9,    14,   15};

inline __m128i mask128(const std::uint8_t *m) noexcept {
    return _mm_load_si128(reinterpret_cast<const __m128i *>(m));
}

inline void load_rgb16_vec8(const std::uint16_t *p, __m256i &r, __m256i &g,
                            __m256i &b) noexcept {
    const __m128i l0 = _mm_loadu_si128(reinterpret_cast<const __m128i *>(p));
    const __m128i l1 = _mm_loadu_si128(reinterpret_cast<const __m128i *>(p + 8));
    const __m128i l2 = _mm_loadu_si128(reinterpret_cast<const __m128i *>(p + 16));
    const __m128i r16 = _mm_or_si128(
        _mm_or_si128(_mm_shuffle_epi8(l0, mask128(kR0)), _mm_shuffle_epi8(l1, mask128(kR1))),
        _mm_shuffle_epi8(l2, mask128(kR2)));
    const __m128i g16 = _mm_or_si128(
        _mm_or_si128(_mm_shuffle_epi8(l0, mask128(kG0)), _mm_shuffle_epi8(l1, mask128(kG1))),
        _mm_shuffle_epi8(l2, mask128(kG2)));
    const __m128i b16 = _mm_or_si128(
        _mm_or_si128(_mm_shuffle_epi8(l0, mask128(kB0)), _mm_shuffle_epi8(l1, mask128(kB1))),
        _mm_shuffle_epi8(l2, mask128(kB2)));
    r = _mm256_cvtepu16_epi32(r16);
    g = _mm256_cvtepu16_epi32(g16);
    b = _mm256_cvtepu16_epi32(b16);
}

inline void store_rgb16_vec8(std::uint16_t *out, __m256i r, __m256i g,
                             __m256i b) noexcept {
    const __m128i r16 =
        _mm_packus_epi32(_mm256_castsi256_si128(r), _mm256_extracti128_si256(r, 1));
    const __m128i g16 =
        _mm_packus_epi32(_mm256_castsi256_si128(g), _mm256_extracti128_si256(g, 1));
    const __m128i b16 =
        _mm_packus_epi32(_mm256_castsi256_si128(b), _mm256_extracti128_si256(b, 1));
    alignas(16) std::uint16_t tmp[24];
    _mm_store_si128(reinterpret_cast<__m128i *>(tmp), r16);
    _mm_store_si128(reinterpret_cast<__m128i *>(tmp + 8), g16);
    _mm_store_si128(reinterpret_cast<__m128i *>(tmp + 16), b16);
    for (int k = 0; k < 8; ++k) {
        out[3 * k] = tmp[k];
        out[3 * k + 1] = tmp[8 + k];
        out[3 * k + 2] = tmp[16 + k];
    }
}

inline V load_u16x8(const std::uint16_t *p) noexcept {
    return _mm256_cvtepi32_ps(
        _mm256_cvtepu16_epi32(_mm_loadu_si128(reinterpret_cast<const __m128i *>(p))));
}

// quantize_rgb16: trunc(x * 65535 + 0.5), clamp [0, 65535] (two roundings,
// separate multiply and add; never fused).
inline __m256i quantize_rgb16_vec8(V x) noexcept {
    V t = _mm256_add_ps(_mm256_mul_ps(x, splat(65535.0f)), splat(0.5f));
    t = _mm256_round_ps(t, _MM_FROUND_TO_ZERO | _MM_FROUND_NO_EXC);
    t = vmin(vmax(t, splat(0.0f)), splat(65535.0f));
    return _mm256_cvttps_epi32(t);
}

// quantize10: trunc(x + 0.5), clamp [0, 1023].
inline __m256i quantize10_vec8(V x) noexcept {
    V t = _mm256_round_ps(_mm256_add_ps(x, splat(0.5f)),
                          _MM_FROUND_TO_ZERO | _MM_FROUND_NO_EXC);
    t = vmin(vmax(t, splat(0.0f)), splat(1023.0f));
    return _mm256_cvttps_epi32(t);
}

// ---------------------------------------------------------------- kernel A
// fast_ln_A: scalar fast_ln_A in cm_offline_kernels.cpp, operation by
// operation.  The bit manipulation is identical: E = (bits >> 23) - edx,
// y = ((edx << 23) | mant) as float.
inline V fast_ln_A(V x) noexcept {
    const __m256i bits = _mm256_castps_si256(x);
    const __m256i mant = _mm256_and_si256(bits, splati(0x7FFFFF));
    const __m256i edx = _mm256_xor_si256(_mm256_srli_epi32(mant, 22), splati(0x7F));
    const __m256i E = _mm256_sub_epi32(_mm256_srli_epi32(bits, 23), edx);
    const __m256i ybits = _mm256_or_si256(_mm256_slli_epi32(edx, 23), mant);
    const V y = _mm256_castsi256_ps(ybits);
    const V t = _mm256_add_ps(y, splat(-1.0f));
    const V t2 = _mm256_mul_ps(t, t);
    const V P = fma(splat(c::A_LN_C5), t2, splat(c::A_LN_C4));
    const V Pt2 = _mm256_mul_ps(P, t2);
    const V c117t2 = _mm256_mul_ps(splat(c::A_LN_C8), t2);
    const V a0 = _mm256_sub_ps(splat(c::A_LN_C6), c117t2);
    const V b0 = fma(a0, t2, splat(c::A_LN_C4B));
    const V c0 = fma(b0, t2, splat(c::A_LN_C2));
    const V d1 = _mm256_add_ps(Pt2, splat(c::A_LN_C_DEAD));
    const V b1 = fma(d1, t2, splat(c::A_LN_C3));
    const V c1 = fma(b1, t2, splat(c::A_LN_C1));
    const V even = _mm256_mul_ps(c0, t2);
    const V odd = _mm256_mul_ps(c1, t);
    return _mm256_add_ps(fma(_mm256_cvtepi32_ps(E), splat(c::A_LN2), even), odd);
}

// decode_pq_A: idx = v * A_SCALE930; v > 1.1 -> 1024; v <= A_FLOOR_V -> 0;
// i = trunc(idx) clamped to [0,930] (kPqLut0 has 932 entries; reachable
// v <= 1.0 gives i <= 930, and the 930 bound keeps the defensive v > 1.0
// paths in bounds; mirrors the scalar kernel); frac uses the unclamped
// truncation; result = fma(lut0[i+1] - lut0[i], frac, lut0[i]).
inline V decode_pq_A(V v) noexcept {
    V idx = _mm256_mul_ps(v, splat(c::A_SCALE930));
    idx = select(_mm256_cmp_ps(v, splat(1.1f), _CMP_GT_OQ), splat(1024.0f), idx);
    idx = select(_mm256_cmp_ps(v, splat(c::A_FLOOR_V), _CMP_LE_OQ),
                 _mm256_setzero_ps(), idx);
    const __m256i tr = _mm256_cvttps_epi32(idx);
    const V frac = _mm256_sub_ps(idx, _mm256_cvtepi32_ps(tr));
    const __m256i i = clampi(tr, 0, 930);
    const float *lut0 = data::kPqLut0;
    const V t0 = gather(lut0, i);
    const V t1 = gather(lut0 + 1, i);
    return fma(_mm256_sub_ps(t1, t0), frac, t0);
}

// nonlinearity_A: scalar nonlinearity_A.  The LUT2 inversion branch chain is
// reproduced with the same priority (c <= a first, then c > b), the
// idx == 1024 frac reset, the z clamp and the frac(u) fallback select.
inline V nonlinearity_A(V c) noexcept {
    c = clampf(c, 0.0f, 10000.0f);
    c = fabsv(c);
    const V x = fma(splat(c::A_EIGHT), c, splat(1.0f));
    const V u = _mm256_mul_ps(fast_ln_A(x), splat(c::A_SCALE_U));

    const __m256i j0 = _mm256_cvttps_epi32(u);
    const V j0f = _mm256_cvtepi32_ps(j0);
    const __m256i j0_lt_1024 = _mm256_cmpgt_epi32(splati(1024), j0);
    const V fr = select(imask(j0_lt_1024), _mm256_sub_ps(u, j0f), _mm256_setzero_ps());
    const __m256i jj = clampi(j0, 0, 1023);
    const float *lut1 = data::kPqLut1;
    const V l1_0 = gather(lut1, jj);
    const V l1_1 = gather(lut1 + 1, jj);
    const V z0 = fma(_mm256_sub_ps(l1_1, l1_0), fr, l1_0);

    const __m256i j = _mm256_cvttps_epi32(z0);
    const float *lut2 = data::kPqLut2;
    const V a = gather(lut2, clampi(j, 0, 1024));
    const V b = gather(lut2, clampi(_mm256_add_epi32(j, splati(1)), 0, 1024));
    const V lprev = gather(lut2, clampi(_mm256_sub_epi32(j, splati(1)), 0, 1024));
    const V lnext = gather(lut2, clampi(_mm256_add_epi32(j, splati(2)), 0, 1024));

    const __m256i m_le = _mm256_castps_si256(_mm256_cmp_ps(c, a, _CMP_LE_OQ));
    const __m256i m_gt = _mm256_castps_si256(_mm256_cmp_ps(c, b, _CMP_GT_OQ));
    const __m256i m_gt_eff = _mm256_andnot_si256(m_le, m_gt);
    const V lo = select(imask(m_le), lprev, select(imask(m_gt_eff), b, a));
    const V hi = select(imask(m_le), a, select(imask(m_gt_eff), lnext, b));
    __m256i idx = _mm256_blendv_epi8(j, _mm256_sub_epi32(j, splati(1)), m_le);
    idx = _mm256_blendv_epi8(idx, _mm256_add_epi32(j, splati(1)), m_gt_eff);

    const V den = _mm256_sub_ps(hi, lo);
    const V cmlo = _mm256_sub_ps(c, lo);
    V frac = _mm256_div_ps(cmlo, den);
    frac = select(_mm256_cmp_ps(den, _mm256_setzero_ps(), _CMP_NEQ_OQ), frac,
                  _mm256_setzero_ps());
    frac = select(imask(_mm256_cmpeq_epi32(idx, splati(1024))), _mm256_setzero_ps(), frac);
    V z = _mm256_add_ps(_mm256_cvtepi32_ps(idx), frac);
    z = clampf(z, 0.0f, 1024.0f);

    const V fallback = _mm256_or_ps(
        _mm256_cmp_ps(fr, splat(c::A_FB_LO), _CMP_LE_OQ),
        _mm256_cmp_ps(fr, splat(c::A_FB_HI), _CMP_GE_OQ));
    return select(fallback, z0, z);
}

// Kernel A vector body: scalar rgb16_to_ipt operation sequence.
inline void kernel_a_vec8(const std::uint16_t *rgb, V &I, V &P, V &T) noexcept {
    __m256i ri, gi, bi;
    load_rgb16_vec8(rgb, ri, gi, bi);
    const V r = _mm256_mul_ps(_mm256_cvtepi32_ps(ri), splat(c::A_INV65535));
    const V g = _mm256_mul_ps(_mm256_cvtepi32_ps(gi), splat(c::A_INV65535));
    const V b = _mm256_mul_ps(_mm256_cvtepi32_ps(bi), splat(c::A_INV65535));
    const V R = decode_pq_A(r);
    const V G = decode_pq_A(g);
    const V B = decode_pq_A(b);

    const float *rgb2xyz = data::kRgb2Xyz;
    const float *xyz2lms = data::kXyz2Lms;
    const float *ipt = data::kIptScaled;

    // RGB -> XYZ (BT.2020), JIT FMA order.
    const V Z = fma(splat(rgb2xyz[8]), B, _mm256_mul_ps(splat(rgb2xyz[5]), G));
    const V X =
        fma(splat(rgb2xyz[6]), B, fma(splat(rgb2xyz[0]), R, _mm256_mul_ps(splat(rgb2xyz[3]), G)));
    const V Y =
        fma(splat(rgb2xyz[7]), B, fma(splat(rgb2xyz[4]), G, _mm256_mul_ps(splat(rgb2xyz[1]), R)));

    // XYZ -> LMS (Dolby); M is deliberately NOT fused.
    const V L = fma(splat(xyz2lms[3]), Y,
                    fma(splat(xyz2lms[0]), X, _mm256_mul_ps(splat(xyz2lms[6]), Z)));
    const V M = fma(splat(xyz2lms[4]), Y,
                    _mm256_add_ps(_mm256_mul_ps(splat(xyz2lms[1]), X),
                                  _mm256_mul_ps(splat(xyz2lms[7]), Z)));
    const V S = _mm256_mul_ps(splat(xyz2lms[8]), Z);

    const V Lp = nonlinearity_A(L);
    const V Mp = nonlinearity_A(M);
    const V Sp = nonlinearity_A(S);

    // IPT matrix pre-scaled by S_IPT; accumulation order S, then L, then M.
    P = fma(splat(ipt[4]), Mp, fma(splat(ipt[3]), Lp, _mm256_mul_ps(splat(ipt[5]), Sp)));
    T = fma(splat(ipt[7]), Mp, fma(splat(ipt[6]), Lp, _mm256_mul_ps(splat(ipt[8]), Sp)));
    I = fma(splat(ipt[1]), Mp, fma(splat(ipt[0]), Lp, _mm256_mul_ps(splat(ipt[2]), Sp)));
}

// ---------------------------------------------------------------- kernel B
// fast_ln_B: scalar fast_ln_B.  The exponent uses an arithmetic shift of the
// signed bit pattern, exactly like the scalar int32 cast.
inline V fast_ln_B(V x) noexcept {
    const __m256i bits = _mm256_castps_si256(x);
    const __m256i mant = _mm256_and_si256(bits, splati(0x7FFFFF));
    const __m256i edx = _mm256_xor_si256(_mm256_srli_epi32(mant, 22), splati(0x7F));
    const __m256i E = _mm256_sub_epi32(_mm256_srai_epi32(bits, 23), edx);
    const __m256i ybits = _mm256_or_si256(_mm256_slli_epi32(edx, 23), mant);
    const V y = _mm256_castsi256_ps(ybits);
    const V t = _mm256_sub_ps(y, splat(1.0f));
    const V t2 = _mm256_mul_ps(t, t);
    V P = fma(splat(c::B_LN_C1), t2, splat(c::B_LN_C3));
    P = fma(P, t2, splat(c::B_LN_C5));
    P = fma(P, t2, splat(c::B_LN_C7));
    P = fma(P, t2, splat(1.0f));
    V Q = fma(splat(c::B_LN_C8), t2, splat(c::B_LN_C6));
    Q = fma(neg(Q), t2, splat(c::B_LN_C4));
    Q = fma(Q, t2, splat(c::B_LN_C2));
    const V E_ln2 = _mm256_mul_ps(_mm256_cvtepi32_ps(E), splat(c::B_LN2));
    return fma(t, P, fma(t2, Q, E_ln2));
}

inline V exp_poly_B(V r) noexcept {
    const V r2 = _mm256_mul_ps(r, r);
    V pe = fma(splat(c::B_EXP_E1), r2, splat(c::B_EXP_E2));
    pe = fma(pe, r2, splat(c::B_EXP_E3));
    pe = fma(pe, r2, splat(1.0f));
    V po = fma(splat(c::B_EXP_O1), r2, splat(c::B_EXP_O2));
    po = fma(po, r2, splat(c::B_EXP_O3));
    po = fma(po, r2, splat(1.0f));
    return fma(r, po, pe);
}

// two_n_B: ni = int32(n); bits = (uint32(ni) << 23) + 0x3F800000.
inline V two_n_B(V n) noexcept {
    const __m256i ni = _mm256_cvttps_epi32(n);
    const __m256i bits = _mm256_add_epi32(_mm256_slli_epi32(ni, 23), splati(0x3F800000));
    return _mm256_castsi256_ps(bits);
}

inline V fast_pow_B(V x, V p) noexcept {
    const V ln = fast_ln_B(x);
    const V y = _mm256_mul_ps(p, ln);
    const V n = _mm256_floor_ps(_mm256_mul_ps(y, splat(c::B_LOG2E)));
    const V r = fma(neg(n), splat(c::B_LN2), y);
    const V e = exp_poly_B(r);
    const V res = _mm256_mul_ps(e, two_n_B(n));
    return select(_mm256_cmp_ps(x, _mm256_setzero_ps(), _CMP_GT_OQ), res,
                  _mm256_setzero_ps());
}

inline V fast_cbrt_B(V x) noexcept {
    const V ln = fast_ln_B(x);
    const V n = _mm256_floor_ps(_mm256_mul_ps(ln, splat(c::B_INV3LN2)));
    const V nln2 = _mm256_mul_ps(n, splat(c::B_LN2));
    const V r = fma(splat(c::B_INV3), ln, neg(nln2));
    const V e = exp_poly_B(r);
    const V res = _mm256_mul_ps(e, two_n_B(n));
    return select(_mm256_cmp_ps(x, _mm256_setzero_ps(), _CMP_GT_OQ), res,
                  _mm256_setzero_ps());
}

// Kernel B vector body: scalar tone_ipt operation sequence.  clamp(I_adj,0,1)
// feeds the base curve; the chroma gain uses the unclamped I_adj.  The P/T
// scale branch is a masked select with the scalar comparison priority.
inline void kernel_b_vec8(const Cm29Params &p, V I, V P, V T, V &Il, V &Ps, V &Ts,
                          V &If, V &I_adj) noexcept {
    const V rad = _mm256_sqrt_ps(fma(T, T, _mm256_mul_ps(P, P)));
    I_adj = fma(splat(p.chroma_weight), rad, I);

    const V tone_in = vmin(vmax(I_adj, _mm256_setzero_ps()), splat(1.0f));
    const V x = fast_pow_B(tone_in, splat(p.sor));
    const V num = fma(splat(p.c2), x, splat(p.c1));
    const V den = fma(x, splat(p.c3), splat(1.0f));
    V rat = _mm256_div_ps(num, den);
    rat = vmax(rat, _mm256_setzero_ps());
    const V z = fast_cbrt_B(rat);
    V y = fma(z, splat(p.slope), splat(p.offset));
    y = vmax(y, _mm256_setzero_ps());
    If = fast_pow_B(y, splat(p.power));

    const V half = splat(0.5f);
    const V num_s = fma(_mm256_mul_ps(half, I_adj), If, If);
    V den_s = fma(_mm256_mul_ps(half, If), I_adj, I_adj);
    den_s = vmax(den_s, splat(c::B_CHROMA_EPS));
    V s = _mm256_div_ps(num_s, den_s);
    s = vmin(vmax(s, splat(0.5f)), splat(2.0f));
    s = _mm256_mul_ps(s, splat(p.edge_weight));
    const V Pg = _mm256_mul_ps(s, P);
    const V Tg = _mm256_mul_ps(s, T);
    const V m = vmax(fabsv(Pg), fabsv(Tg));
    const V scale_hi = splat(c::B_PT_SCALE);
    const V scale_lo =
        _mm256_div_ps(splat(32.0f), vmax(m, splat(c::B_CHROMA_EPS)));
    const V scale =
        select(_mm256_cmp_ps(m, splat(data::kLutPtMax), _CMP_LE_OQ), scale_hi, scale_lo);
    Ps = clampf(_mm256_mul_ps(Pg, scale), -32.0f, 32.0f);
    Ts = clampf(_mm256_mul_ps(Tg, scale), -32.0f, 32.0f);
    Il = clampf(If, data::kLutIMin, data::kLutIMax);
}

// ---------------------------------------------------------------- 65^3 LUT
// One channel of the sampler.  R/G use fma(lo, 1-frac, hi*frac); B uses
// fma(hi, frac, lo*(1-frac)) at every stage (scalar cm_offline_lut.cpp).
template <bool BOrder>
inline __m256i lut_channel(const float *d, __m256i base, __m256i offA, __m256i offB,
                           __m256i offC, __m256i offD, __m256i offE, __m256i offF,
                           __m256i offG, __m256i offH, V wT_lo, V wT_hi, V wP_lo,
                           V wP_hi, V wI_lo, V wI_hi) noexcept {
    const V A = gather(d, _mm256_add_epi32(base, offA));
    const V B = gather(d, _mm256_add_epi32(base, offB));
    const V C = gather(d, _mm256_add_epi32(base, offC));
    const V D = gather(d, _mm256_add_epi32(base, offD));
    const V E = gather(d, _mm256_add_epi32(base, offE));
    const V F = gather(d, _mm256_add_epi32(base, offF));
    const V Gc = gather(d, _mm256_add_epi32(base, offG));
    const V H = gather(d, _mm256_add_epi32(base, offH));
    V v;
    if constexpr (!BOrder) {
        const V PL_TI = fma(A, wT_lo, _mm256_mul_ps(B, wT_hi));
        const V PL_T1I = fma(C, wT_lo, _mm256_mul_ps(D, wT_hi));
        const V PL_TI1 = fma(E, wT_lo, _mm256_mul_ps(F, wT_hi));
        const V PL_T1I1 = fma(Gc, wT_lo, _mm256_mul_ps(H, wT_hi));
        const V TL_I = fma(PL_TI, wP_lo, _mm256_mul_ps(PL_T1I, wP_hi));
        const V TL_I1 = fma(PL_TI1, wP_lo, _mm256_mul_ps(PL_T1I1, wP_hi));
        v = fma(TL_I, wI_lo, _mm256_mul_ps(TL_I1, wI_hi));
    } else {
        const V PL_TI = fma(A, wT_lo, _mm256_mul_ps(B, wT_hi));
        const V PL_T1I = fma(D, wT_hi, _mm256_mul_ps(C, wT_lo));
        const V PL_TI1 = fma(F, wT_hi, _mm256_mul_ps(E, wT_lo));
        const V PL_T1I1 = fma(H, wT_hi, _mm256_mul_ps(Gc, wT_lo));
        const V TL_I = fma(PL_T1I, wP_hi, _mm256_mul_ps(PL_TI, wP_lo));
        const V TL_I1 = fma(PL_T1I1, wP_hi, _mm256_mul_ps(PL_TI1, wP_lo));
        v = fma(TL_I1, wI_hi, _mm256_mul_ps(TL_I, wI_lo));
    }
    // Scalar: v = std::max(0.0f, v) (first argument wins on a tie).
    v = vmax(_mm256_setzero_ps(), v);
    V q = _mm256_add_ps(_mm256_mul_ps(v, splat(65535.0f)), splat(0.5f));
    q = _mm256_round_ps(q, _MM_FROUND_TO_ZERO | _MM_FROUND_NO_EXC);
    q = clampf(q, 0.0f, 65535.0f);
    return _mm256_cvttps_epi32(q);
}

// Sampler vector body: scalar OfflineLut::sample.  Table layout is
// [channel][T][P][I] with 65 entries per axis; the 8 corners are gathered
// with 32-bit element indices.
inline void lut_sample_vec8(const float *d, V I, V P, V T,
                            std::uint16_t *out) noexcept {
    const V tc = clampf(T, -32.0f, 32.0f);
    const __m256i tidx = _mm256_cvttps_epi32(_mm256_add_ps(tc, splat(32.0f)));
    const V t_fm32 = _mm256_sub_ps(tc, _mm256_cvtepi32_ps(tidx));
    const V pc = clampf(P, -32.0f, 32.0f);
    const __m256i pidx = _mm256_cvttps_epi32(_mm256_add_ps(pc, splat(32.0f)));
    const V p_fm32 = _mm256_sub_ps(pc, _mm256_cvtepi32_ps(pidx));

    V s = _mm256_mul_ps(I, splat(c::L_SCALE));
    s = vmin(s, splat(c::L_IMAX));
    s = vmax(s, splat(c::L_IMIN));
    const V cc = _mm256_sub_ps(s, splat(c::L_IMIN));
    const __m256i iI = _mm256_cvttps_epi32(cc);
    const V fracI_p = _mm256_sub_ps(s, _mm256_cvtepi32_ps(iI));
    const V wI_lo = _mm256_sub_ps(splat(c::L_IDIFF), fracI_p);
    const V wI_hi = _mm256_add_ps(splat(-c::L_IMIN), fracI_p);
    const V wP_lo = _mm256_sub_ps(splat(-31.0f), p_fm32);
    const V wP_hi = _mm256_add_ps(splat(32.0f), p_fm32);
    const V wT_lo = _mm256_sub_ps(splat(-31.0f), t_fm32);
    const V wT_hi = _mm256_add_ps(splat(32.0f), t_fm32);

    const __m256i one = splati(1);
    const __m256i hi0 = _mm256_min_epi32(_mm256_add_epi32(tidx, one), splati(64));
    const __m256i hi1 = _mm256_min_epi32(_mm256_add_epi32(pidx, one), splati(64));
    const __m256i hi2 = _mm256_min_epi32(_mm256_add_epi32(iI, one), splati(64));

    // Element index = ch * 65^3 + t * 65^2 + p * 65 + i.
    const __m256i base = _mm256_add_epi32(_mm256_mullo_epi32(tidx, splati(4225)),
                                          _mm256_mullo_epi32(pidx, splati(65)));
    const __m256i dtv = _mm256_mullo_epi32(_mm256_sub_epi32(hi0, tidx), splati(4225));
    const __m256i dpv = _mm256_mullo_epi32(_mm256_sub_epi32(hi1, pidx), splati(65));
    const __m256i dtdp = _mm256_add_epi32(dtv, dpv);
    const __m256i offA = iI;
    const __m256i offB = _mm256_add_epi32(dtv, iI);
    const __m256i offC = _mm256_add_epi32(dpv, iI);
    const __m256i offD = _mm256_add_epi32(dtdp, iI);
    const __m256i offE = hi2;
    const __m256i offF = _mm256_add_epi32(dtv, hi2);
    const __m256i offG = _mm256_add_epi32(dpv, hi2);
    const __m256i offH = _mm256_add_epi32(dtdp, hi2);

    const __m256i qr =
        lut_channel<false>(d, base, offA, offB, offC, offD, offE, offF, offG, offH,
                           wT_lo, wT_hi, wP_lo, wP_hi, wI_lo, wI_hi);
    const __m256i qg =
        lut_channel<false>(d, _mm256_add_epi32(base, splati(274625)), offA, offB, offC,
                           offD, offE, offF, offG, offH, wT_lo, wT_hi, wP_lo, wP_hi,
                           wI_lo, wI_hi);
    const __m256i qb =
        lut_channel<true>(d, _mm256_add_epi32(base, splati(549250)), offA, offB, offC,
                          offD, offE, offF, offG, offH, wT_lo, wT_hi, wP_lo, wP_hi,
                          wI_lo, wI_hi);
    store_rgb16_vec8(out, qr, qg, qb);
}

}  // namespace

// ---------------------------------------------------------------- row APIs
void rgb16_to_ipt_row_avx2(const std::uint16_t *rgb_in, Ipt *out,
                           std::size_t width) {
    const std::size_t n_vec = width & ~std::size_t{7};
    for (std::size_t i = 0; i < n_vec; i += 8) {
        V I, P, T;
        kernel_a_vec8(rgb_in + 3 * i, I, P, T);
        alignas(32) float fi[8], fp[8], ft[8];
        _mm256_store_ps(fi, I);
        _mm256_store_ps(fp, P);
        _mm256_store_ps(ft, T);
        for (int k = 0; k < 8; ++k) {
            out[i + static_cast<std::size_t>(k)] = {fi[k], fp[k], ft[k]};
        }
    }
    for (std::size_t i = n_vec; i < width; ++i) {
        out[i] = rgb16_to_ipt(rgb_in[3 * i], rgb_in[3 * i + 1], rgb_in[3 * i + 2]);
    }
}

void tone_ipt_row_avx2(const Cm29Params &params, const Ipt *in, LutCoord *out,
                       std::size_t width) {
    const std::size_t n_vec = width & ~std::size_t{7};
    for (std::size_t i = 0; i < n_vec; i += 8) {
        const V I = _mm256_setr_ps(in[i + 0].I, in[i + 1].I, in[i + 2].I, in[i + 3].I,
                                   in[i + 4].I, in[i + 5].I, in[i + 6].I, in[i + 7].I);
        const V P = _mm256_setr_ps(in[i + 0].P, in[i + 1].P, in[i + 2].P, in[i + 3].P,
                                   in[i + 4].P, in[i + 5].P, in[i + 6].P, in[i + 7].P);
        const V T = _mm256_setr_ps(in[i + 0].T, in[i + 1].T, in[i + 2].T, in[i + 3].T,
                                   in[i + 4].T, in[i + 5].T, in[i + 6].T, in[i + 7].T);
        V Il, Ps, Ts, If, I_adj;
        kernel_b_vec8(params, I, P, T, Il, Ps, Ts, If, I_adj);
        alignas(32) float f_il[8], f_ps[8], f_ts[8], f_if[8], f_ia[8];
        _mm256_store_ps(f_il, Il);
        _mm256_store_ps(f_ps, Ps);
        _mm256_store_ps(f_ts, Ts);
        _mm256_store_ps(f_if, If);
        _mm256_store_ps(f_ia, I_adj);
        for (int k = 0; k < 8; ++k) {
            out[i + static_cast<std::size_t>(k)] = {f_il[k], f_ps[k], f_ts[k], f_if[k],
                                                    f_ia[k]};
        }
    }
    for (std::size_t i = n_vec; i < width; ++i) {
        out[i] = tone_ipt(params, in[i]);
    }
}

void lut_sample_row_avx2(const OfflineLut &lut, const float *I, const float *P,
                         const float *T, std::uint16_t *rgb_out, std::size_t width) {
    const std::size_t n_vec = width & ~std::size_t{7};
    const float *d = lut.data().data();
    for (std::size_t i = 0; i < n_vec; i += 8) {
        const V vI = _mm256_loadu_ps(I + i);
        const V vP = _mm256_loadu_ps(P + i);
        const V vT = _mm256_loadu_ps(T + i);
        lut_sample_vec8(d, vI, vP, vT, rgb_out + 3 * i);
    }
    for (std::size_t i = n_vec; i < width; ++i) {
        lut.sample(I[i], P[i], T[i], rgb_out + 3 * i);
    }
}

void rgb16_core_row_avx2(const Cm29Params &params, const OfflineLut &lut,
                         const std::uint16_t *rgb_in, std::uint16_t *rgb_out,
                         std::size_t width) {
    const std::size_t n_vec = width & ~std::size_t{7};
    const float *d = lut.data().data();
    for (std::size_t i = 0; i < n_vec; i += 8) {
        V I, P, T;
        kernel_a_vec8(rgb_in + 3 * i, I, P, T);
        V Il, Ps, Ts, If, I_adj;
        kernel_b_vec8(params, I, P, T, Il, Ps, Ts, If, I_adj);
        (void)If;
        (void)I_adj;
        lut_sample_vec8(d, Il, Ps, Ts, rgb_out + 3 * i);
    }
    for (std::size_t i = n_vec; i < width; ++i) {
        const Ipt ipt = rgb16_to_ipt(rgb_in[3 * i], rgb_in[3 * i + 1], rgb_in[3 * i + 2]);
        const LutCoord c = tone_ipt(params, ipt);
        lut.sample(c.I, c.P, c.T, rgb_out + 3 * i);
    }
}

// ---------------------------------------------------------------- YUV rows
void yuv_to_rgb16_row_avx2(const ColorTransform &ct, const std::uint16_t *y,
                           const std::uint16_t *u, const std::uint16_t *v,
                           std::uint16_t *rgb16, std::size_t width) {
    const std::size_t n_vec = width & ~std::size_t{7};
    for (std::size_t i = 0; i < n_vec; i += 8) {
        const V yv = _mm256_sub_ps(load_u16x8(y + i), splat(ct.y_off));
        const V uv = _mm256_sub_ps(load_u16x8(u + i), splat(ct.u_off));
        const V vv = _mm256_sub_ps(load_u16x8(v + i), splat(ct.v_off));

        // YUV -> RGB (RPU ycc_to_rgb / 8192).
        V R = _mm256_mul_ps(yv, splat(ct.ycc_to_rgb[0][0]));
        V G = _mm256_mul_ps(yv, splat(ct.ycc_to_rgb[1][0]));
        V B = _mm256_mul_ps(yv, splat(ct.ycc_to_rgb[2][0]));
        R = fma(uv, splat(ct.ycc_to_rgb[0][1]), R);
        G = fma(uv, splat(ct.ycc_to_rgb[1][1]), G);
        B = fma(uv, splat(ct.ycc_to_rgb[2][1]), B);
        R = fma(vv, splat(ct.ycc_to_rgb[0][2]), R);
        G = fma(vv, splat(ct.ycc_to_rgb[1][2]), G);
        B = fma(vv, splat(ct.ycc_to_rgb[2][2]), B);

        // Normalize, clamp [0, 1.5], quantize to RGB16.
        R = _mm256_mul_ps(_mm256_sub_ps(R, splat(c::IN_NORM_OFF)), splat(c::IN_NORM_SCALE));
        G = _mm256_mul_ps(_mm256_sub_ps(G, splat(c::IN_NORM_OFF)), splat(c::IN_NORM_SCALE));
        B = _mm256_mul_ps(_mm256_sub_ps(B, splat(c::IN_NORM_OFF)), splat(c::IN_NORM_SCALE));
        R = vmax(vmin(R, splat(c::IN_RGB_MAX)), splat(c::IN_RGB_MIN));
        G = vmax(vmin(G, splat(c::IN_RGB_MAX)), splat(c::IN_RGB_MIN));
        B = vmax(vmin(B, splat(c::IN_RGB_MAX)), splat(c::IN_RGB_MIN));
        store_rgb16_vec8(rgb16 + 3 * i, quantize_rgb16_vec8(R), quantize_rgb16_vec8(G),
                         quantize_rgb16_vec8(B));
    }
    if (n_vec < width) {
        yuv_to_rgb16_row(ct, y + n_vec, u + n_vec, v + n_vec, rgb16 + 3 * n_vec,
                         width - n_vec);
    }
}

void rgb16_to_yuv_row_avx2(const std::uint16_t *rgb16, std::uint16_t *yo,
                           std::uint16_t *uo, std::uint16_t *vo, std::size_t width) {
    const std::size_t n_vec = width & ~std::size_t{7};
    const float *M = data::kRgbToYuv;
    for (std::size_t i = 0; i < n_vec; i += 8) {
        __m256i ri, gi, bi;
        load_rgb16_vec8(rgb16 + 3 * i, ri, gi, bi);
        // RGB16 -> 0..1023: a single float32 multiply.
        const V Rv = _mm256_mul_ps(_mm256_cvtepi32_ps(ri), splat(data::kRgbToYuvScale));
        const V Gv = _mm256_mul_ps(_mm256_cvtepi32_ps(gi), splat(data::kRgbToYuvScale));
        const V Bv = _mm256_mul_ps(_mm256_cvtepi32_ps(bi), splat(data::kRgbToYuvScale));

        // RGB -> YUV (BT.709 narrow), 1.1.0 matrix and operation order.
        V Yf = _mm256_mul_ps(Rv, splat(M[0]));
        V Uf = _mm256_mul_ps(Rv, splat(M[3]));
        V Vf = _mm256_mul_ps(Rv, splat(M[6]));
        Yf = fma(Gv, splat(M[1]), Yf);
        Uf = fma(Gv, splat(M[4]), Uf);
        Vf = fma(Gv, splat(M[7]), Vf);
        Yf = fma(Bv, splat(M[2]), Yf);
        Uf = fma(Bv, splat(M[5]), Uf);
        Vf = fma(Bv, splat(M[8]), Vf);
        Yf = _mm256_add_ps(Yf, splat(data::kOutYOffset));
        Uf = _mm256_add_ps(Uf, splat(data::kOutUOffset));
        Vf = _mm256_add_ps(Vf, splat(data::kOutVOffset));
        Yf = vmax(vmin(Yf, splat(data::kOutMax)), splat(data::kOutMin));
        Uf = vmax(vmin(Uf, splat(data::kOutMax)), splat(data::kOutMin));
        Vf = vmax(vmin(Vf, splat(data::kOutMax)), splat(data::kOutMin));

        const __m256i qy = quantize10_vec8(Yf);
        const __m256i qu = quantize10_vec8(Uf);
        const __m256i qv = quantize10_vec8(Vf);
        _mm_storeu_si128(
            reinterpret_cast<__m128i *>(yo + i),
            _mm_packus_epi32(_mm256_castsi256_si128(qy), _mm256_extracti128_si256(qy, 1)));
        _mm_storeu_si128(
            reinterpret_cast<__m128i *>(uo + i),
            _mm_packus_epi32(_mm256_castsi256_si128(qu), _mm256_extracti128_si256(qu, 1)));
        _mm_storeu_si128(
            reinterpret_cast<__m128i *>(vo + i),
            _mm_packus_epi32(_mm256_castsi256_si128(qv), _mm256_extracti128_si256(qv, 1)));
    }
    if (n_vec < width) {
        rgb16_to_yuv_row(rgb16 + 3 * n_vec, yo + n_vec, uo + n_vec, vo + n_vec,
                         width - n_vec);
    }
}

}  // namespace dvtrim::offline
