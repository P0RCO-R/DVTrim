// DVTrim 1.1 native core, part 1: CM 2.9 dynamic tone mathematics.
// Port of tests/reference/dee_renderer_cm29.py:
//   compute_cm_params()  -> compute_cm_params()
//   build_tone_tables()  -> build_tone_tables()
//   _curve_a / _t2_eval / _pq_eotf_f32 / _pq_oetf_f32 / fma32
// See cm29_types.hpp for the numerical model (double order, explicit FMA,
// libm pow/powf, _vmin/_vmax operand semantics).  Float32 helpers/tables
// match the reference; the binary64 LU solve matches numpy to float32 on
// well-conditioned systems but is not claimed bit-exact in double precision.

#include "cm29_tables.hpp"

#include <algorithm>
#include <bit>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <limits>
#include <stdexcept>
#include <string>
#include <utility>

namespace dvtrim::cm29 {
namespace {

// ---------------------------------------------------------------------------
// Float32 primitives with the reference's exact semantics
// ---------------------------------------------------------------------------

// x86 vminps A,B (AT&T order A,B): NaN in either operand -> A.
inline float vmin(float a, float b) noexcept {
    if (std::isnan(a) || std::isnan(b)) return a;
    return a < b ? a : b;
}

// x86 vmaxps A,B: NaN in either operand -> A.
inline float vmax(float a, float b) noexcept {
    if (std::isnan(a) || std::isnan(b)) return a;
    return a > b ? a : b;
}

// Python float32 min/max for the double CM setup: first argument wins on
// NaN and on signed-zero ties (min(0.0, -0.0) == 0.0, max(-0.0, 0.0) == -0.0).
inline double py_min(double a, double b) noexcept {
    if (std::isnan(a) || std::isnan(b)) return a;
    return b < a ? b : a;
}

inline double py_max(double a, double b) noexcept {
    if (std::isnan(a) || std::isnan(b)) return a;
    return b > a ? b : a;
}

// Reference _powf: libm powf (not correctly rounded).
inline float powf_ref(float x, float y) noexcept {
    return std::pow(x, y);
}

// Reference _powd: libm pow in double, rounded once to float32.
inline float powd_ref(float x, float y) noexcept {
    return static_cast<float>(std::pow(static_cast<double>(x), static_cast<double>(y)));
}

// Python float ** float: libm pow in double.  Integer exponents in the
// reference (x**2, x**3) are evaluated with std::pow(x, 2.0/3.0), which
// matches CPython's float_pow (it differs from x*x*x in the last bit).
inline double powd(double x, double y) noexcept {
    return std::pow(x, y);
}

// Correctly-rounded binary32 FMA via double TwoSum + exact residual
// comparison, identical to the reference fma32.
float fma32_impl(float a, float b, float c) {
    const double ad = a, bd = b, cd = c;
    const double p = ad * bd;  // exact 48-bit product
    const double s = p + cd;
    const double v = s - p;
    const double e = (p - (s - v)) + (cd - v);
    float f = static_cast<float>(s);
    const double fd = f;
    const double t = s - fd;
    const double u_hi = t + e;
    const double vv = u_hi - t;
    const double u_lo = (t - (u_hi - vv)) + (e - vv);
    const float fn = std::nextafter(f, std::numeric_limits<float>::infinity());
    const float fp = std::nextafter(f, -std::numeric_limits<float>::infinity());
    const double up_ulp = double(fn) - fd;
    const double dn_ulp = fd - double(fp);
    const double half = (u_hi >= 0.0 ? up_ulp : dn_ulp) * 0.5;
    const bool gt = (u_hi > half) || (u_hi == half && u_lo > 0.0);
    const bool lt = (u_hi < -half) || (u_hi == -half && u_lo < 0.0);
    const bool tie = (u_hi == half || u_hi == -half) && u_lo == 0.0;
    const bool even = (std::bit_cast<std::uint32_t>(f) & 1u) == 0u;
    const bool step_up = gt || (tie && !even && u_hi > 0.0);
    const bool step_dn = lt || (tie && !even && u_hi < 0.0);
    float out = step_up ? fn : (step_dn ? fp : f);
    if (std::isnan(s)) out = std::numeric_limits<float>::quiet_NaN();
    return out;
}

// ---------------------------------------------------------------------------
// Float32 curve / PQ helpers (reference _curve_a, _pq_eotf_f32, _pq_oetf_f32)
// ---------------------------------------------------------------------------

// T2 builder uses std::pow(double, double) (reference _powd).
float pq_eotf_core(float v) {
    const float m = powf_ref(v, 0.012683313339948654f);
    const float num = m - 0.8359375f;
    const float den = 18.8515625f - (m * 18.6875f);
    float q = num / den;
    q = vmax(q, 0.0f);
    return powf_ref(q, 6.277394771575928f) * 10000.0f;
}

// ---------------------------------------------------------------------------
// Double-precision CM setup helpers (reference compute_cm_params)
// ---------------------------------------------------------------------------

constexpr double kPqM1 = 2610.0 / 16384.0;
constexpr double kPqM2 = 2523.0 / 32.0;
constexpr double kPqC1 = 3424.0 / 4096.0;
constexpr double kPqC2 = 2413.0 / 128.0;
constexpr double kPqC3 = 2392.0 / 128.0;
constexpr double kDbB37X0 = 0.006105006;
constexpr double kDbB37K = 4.68;
constexpr double kOneThird = 1.0 / 3.0;

constexpr double kCmSrcMatrix[3][3] = {
    {0.3344926168182536, 0.5763604254798446, 0.08914695770190123},
    {0.15845074775941304, 0.7135356265581042, 0.12801362568248154},
    {0.020539306857402746, 0.09171788228439087, 0.8877428108582062},
};
constexpr double kCmTgtMatrix[3][3] = {
    {0.2957621432802954, 0.6230677751567322, 0.08117008156297208},
    {0.15619176691649045, 0.727249275765359, 0.11655895731814973},
    {0.03510228298992487, 0.1565901962390557, 0.8083075207710191},
};
constexpr double kCmIptMatrix[3][3] = {
    {0.5, 0.5, 0.0},
    {0.806884765625, -1.6617431640625, 0.8548583984375},
    {4.378173828125, -4.24560546875, -0.132568359375},
};

// PQ OETF (nits -> code) in double.
double cm_pq_oetf_nits(double nits) {
    const double x = py_max(nits, 0.0) / 10000.0;
    const double y = powd(x, kPqM1);
    return powd((kPqC1 + kPqC2 * y) / (1.0 + kPqC3 * y), kPqM2);
}

// PQ EOTF (code -> nits) in double.
double cm_pq_eotf_code(double code) {
    const double v = py_min(py_max(code, 0.0), 1.0);
    const double y = powd(v, 1.0 / kPqM2);
    const double n = py_max(y - kPqC1, 0.0) / (kPqC2 - kPqC3 * y);
    return n > 0.0 ? powd(n, 1.0 / kPqM1) * 10000.0 : 0.0;
}

// CM radial IPT: matrix @ (nits, 0, 0) -> PQ OETF -> IPT matrix.
std::array<double, 3> cm_radial(const double matrix[3][3], double nits) {
    const double v0 = matrix[0][0] * nits;
    const double v1 = matrix[1][0] * nits;
    const double v2 = matrix[2][0] * nits;
    const double pq0 = cm_pq_oetf_nits(py_max(v0, 0.0));
    const double pq1 = cm_pq_oetf_nits(py_max(v1, 0.0));
    const double pq2 = cm_pq_oetf_nits(py_max(v2, 0.0));
    std::array<double, 3> out{};
    for (int r = 0; r < 3; ++r) {
        // Sum order: (M0*pq0 + M1*pq1) + M2*pq2, as Python's left-associative +.
        out[r] = (kCmIptMatrix[r][0] * pq0 + kCmIptMatrix[r][1] * pq1) +
                 kCmIptMatrix[r][2] * pq2;
    }
    return out;
}

// Solve (c1 + c2*X) / (1 + c3*X) = T^3 at X = S^SoR, in double.
// The reference calls numpy.linalg.solve (OpenBLAS/LAPACK dgesv:
// partial-pivoting LU).  This uses partial-pivoting Gaussian elimination in
// binary64.  After rounding to float32 the two agree on well-conditioned
// systems (including the L2 offset sweep and captured RPU samples), but the
// binary64 solutions can differ in the last bits, which can surface in
// float32 outputs on extremely ill-conditioned systems (condition number
// ~1e12+).  No bit-exact double-precision agreement with a particular BLAS
// build is claimed.  Non-finite / singular systems throw.
std::array<double, 3> cm_solve_rat(const std::array<double, 3> &S,
                                   const std::array<double, 3> &T, double SoR) {
    double X[3], Y[3];
    for (int i = 0; i < 3; ++i) {
        X[i] = powd(S[i], SoR);
        Y[i] = powd(T[i], 3.0);
    }
    double a[3][3];
    for (int i = 0; i < 3; ++i) {
        a[i][0] = 1.0;
        a[i][1] = X[i];
        a[i][2] = -X[i] * Y[i];
    }
    double b[3] = {Y[0], Y[1], Y[2]};
    for (int j = 0; j < 3; ++j) {
        int piv = j;
        double best = std::fabs(a[j][j]);
        for (int r = j + 1; r < 3; ++r) {
            const double cand = std::fabs(a[r][j]);
            if (cand > best) {
                best = cand;
                piv = r;
            }
        }
        if (!(best > 0.0) || !std::isfinite(best)) {
            throw std::invalid_argument(
                "compute_cm_params: singular or non-finite CM base-curve system");
        }
        if (piv != j) {
            for (int k = j; k < 3; ++k) std::swap(a[j][k], a[piv][k]);
            std::swap(b[j], b[piv]);
        }
        for (int i = j + 1; i < 3; ++i) {
            const double f = a[i][j] / a[j][j];
            for (int k = j; k < 3; ++k) a[i][k] -= f * a[j][k];
            b[i] -= f * b[j];
        }
    }
    double x[3] = {0.0, 0.0, 0.0};
    for (int i = 2; i >= 0; --i) {
        double s = b[i];
        for (int k = i + 1; k < 3; ++k) s -= a[i][k] * x[k];
        x[i] = s / a[i][i];
    }
    return {x[0], x[1], x[2]};
}

// DVTrim-style CM base curve in double.
double cm_base(double t, double c1, double c2, double c3, double SoR) {
    const double X = t <= 0.0 ? 0.0 : powd(t, SoR);
    const double Y = (c1 + c2 * X) / (1.0 + c3 * X);
    return Y > 0.0 ? powd(Y, kOneThird) : 0.0;
}

// L2 user trim: (base(t)*slope + offset)^power, clamped at 0.
double cm_trim(double t, double c1, double c2, double c3, double SoR, double slope,
               double offset, double power) {
    const double q = cm_base(t, c1, c2, c3, SoR) * slope + offset;
    return q > 0.0 ? powd(q, power) : 0.0;
}

// Inverse of the trimmed CM curve (output -> input).
double cm_inv(double y, double c1, double c2, double c3, double SoR, double slope,
              double offset, double power) {
    const double q = y > 0.0 ? powd(y, 1.0 / power) : 0.0;
    const double pp = (q - offset) / slope;
    const double Y = powd(pp, 3.0);
    const double X = (Y - c1) / (c2 - c3 * Y);
    return X > 0.0 ? powd(X, 1.0 / SoR) : 0.0;
}

// 0xb37ed0 (float32): the sat_gain / smoothstep helper used for chroma_min.
double cm_b37ed0(double x0, double x1, double x2, double sat_gain) {
    x0 = py_min(py_max(static_cast<double>(static_cast<float>(x0)), 0.0), 1.0);
    x1 = py_min(py_max(static_cast<double>(static_cast<float>(x1)), 0.0), 1.0);
    x2 = static_cast<double>(static_cast<float>(x2));
    const double v = 4095.0 * py_max(1.0 / 4095.0, x1 - 0.015076399042367938);
    const double vv = py_min(1.0, v);
    const double s1 = vv * (2.0 - vv);
    const double u = py_max(0.0, x0 - kDbB37X0) * kDbB37K;
    const double uu = py_min(1.0, u);
    const double s2 = uu * (2.0 - uu);
    const double w = s2 * x2;
    double s3;
    if (w > 1.0) {
        s3 = static_cast<double>(static_cast<float>(w));
    } else if (x2 < 1.0) {
        s3 = x2;
    } else {
        s3 = 1.0;
    }
    return static_cast<double>(static_cast<float>(sat_gain * s1 * s3));
}

std::string fmt_double(double v) {
    char buf[64];
    std::snprintf(buf, sizeof(buf), "%.17g", v);
    return buf;
}

std::string fmt_float(float v) {
    char buf[64];
    std::snprintf(buf, sizeof(buf), "%.9g", static_cast<double>(v));
    return buf;
}

void validate_all_params_finite(const Cm29Params &p, const char *ctx) {
    for (std::size_t i = 0; i < p.t1_coef.size(); ++i) {
        if (!std::isfinite(p.t1_coef[i])) {
            throw std::invalid_argument(std::string(ctx) + ": non-finite t1_coef[" +
                                        std::to_string(i) + "]=" + fmt_float(p.t1_coef[i]));
        }
    }
    for (std::size_t i = 0; i < p.curve2.size(); ++i) {
        if (!std::isfinite(p.curve2[i])) {
            throw std::invalid_argument(std::string(ctx) + ": non-finite curve2[" +
                                        std::to_string(i) + "]=" + fmt_float(p.curve2[i]));
        }
    }
    const std::pair<const char *, float> scalars[] = {
        {"t2_gamma", p.t2_gamma}, {"t2_tmin", p.t2_tmin}, {"t2_tmax", p.t2_tmax},
        {"t2_sc", p.t2_sc}, {"t2_s10", p.t2_s10}, {"t2_s18", p.t2_s18},
        {"t2_sub", p.t2_sub}, {"sat_gain", p.sat_gain}, {"luma_max", p.luma_max},
        {"luma_min", p.luma_min}, {"luma_slope", p.luma_slope},
        {"tone_mul0", p.tone_mul0}, {"tone_mul1", p.tone_mul1},
        {"chroma_min", p.chroma_min}, {"chroma_slope", p.chroma_slope},
        {"tone_mul2", p.tone_mul2}, {"pq_tmin", p.pq_tmin}, {"c4095", p.c4095},
        {"tone_s_off", p.tone_s_off}, {"tone_s_slope", p.tone_s_slope},
    };
    for (const auto &[name, v] : scalars) {
        if (!std::isfinite(v)) {
            throw std::invalid_argument(std::string(ctx) + ": non-finite parameter " + name +
                                        "=" + fmt_float(v));
        }
    }
}

void validate_t2_params(const Cm29Params &p, const char *ctx) {
    for (std::size_t i = 0; i < p.curve2.size(); ++i) {
        if (!std::isfinite(p.curve2[i])) {
            throw std::invalid_argument(std::string(ctx) + ": non-finite curve2[" +
                                        std::to_string(i) + "]=" + fmt_float(p.curve2[i]));
        }
    }
    const std::pair<const char *, float> scalars[] = {
        {"t2_gamma", p.t2_gamma}, {"t2_tmin", p.t2_tmin}, {"t2_tmax", p.t2_tmax},
        {"t2_sc", p.t2_sc}, {"t2_s10", p.t2_s10}, {"t2_s18", p.t2_s18},
        {"t2_sub", p.t2_sub},
    };
    for (const auto &[name, v] : scalars) {
        if (!std::isfinite(v)) {
            throw std::invalid_argument(std::string(ctx) + ": non-finite T2 parameter " +
                                        std::string(name) + "=" + fmt_float(v));
        }
    }
    if (!(p.t2_tmin < p.t2_tmax)) {
        throw std::invalid_argument(
            std::string(ctx) + ": illegal T2 range t2_tmin=" + fmt_float(p.t2_tmin) +
            " t2_tmax=" + fmt_float(p.t2_tmax) + " (require t2_tmin < t2_tmax)");
    }
    if (p.t2_s18 > (1.0f / 4096.0f)) {
        throw std::invalid_argument(
            std::string(ctx) + ": non-zero b378c0 trim threshold ([S+0x18]=" +
            fmt_double(static_cast<double>(p.t2_s18)) +
            "); this sub-path has not been reversed (docs/V1_1_DECISIONS.md R10)");
    }
}

// Unchecked T2 chain used inside build_t2's loop and after t2_eval validates.
float t2_eval_impl(float x, const Cm29Params &p) {
    x = vmax(vmin(x, 1.0f), 0.0f);
    const float t = (x - p.t2_tmin) / (p.t2_tmax - p.t2_tmin);
    float y;
    if (t > 0.0f) {
        y = powd_ref(t, p.t2_gamma);
    } else if (t < 0.0f) {
        y = -powd_ref(-t, p.t2_gamma);
    } else {
        y = 0.0f;
    }
    float z = p.t2_tmin + ((p.t2_tmax - p.t2_tmin) * y);
    z = curve_a_eval(z, p.curve2);
    z = pq_eotf_f32(z);
    z = z - p.t2_sub;
    z = pq_oetf_f32(z);
    return vmax(vmin(z, 1.0f), 0.0f);
}

}  // namespace

// ---------------------------------------------------------------------------
// Public float32 helpers
// ---------------------------------------------------------------------------

float fma32(float a, float b, float c) { return fma32_impl(a, b, c); }

float pq_eotf_f32(float x) {
    constexpr float kBlack = 7.309558895940427e-07f;
    constexpr float kMaxCode = 1.9920501708984375f;
    constexpr float kC = 1.4619117791880853e-06f;
    constexpr float kBig = 90618.8125f;
    if (x < kBlack) {
        const float d = kC - x;
        if (d < 0.0f) return 0.0f;
        if (kMaxCode < d) {
            return -(powf_ref(kBig, 6.277394771575928f) * 10000.0f);
        }
        return -pq_eotf_core(d);
    }
    if (kMaxCode < x) return powf_ref(kBig, 6.277394771575928f) * 10000.0f;
    return pq_eotf_core(x);
}

float pq_oetf_f32(float x) {
    const bool neg = x < 0.0f;
    const float v = neg ? -x : x;
    float m = v / 10000.0f;
    m = vmax(m, 0.0f);
    const float y = powf_ref(m, 0.1593017578125f);
    const float num = (18.8515625f * y) + 0.8359375f;
    const float den = (18.6875f * y) + 1.0f;
    const float r = powf_ref(num / den, 78.84375f);
    return neg ? -r : r;
}

float curve_a_eval(float x, const CurveCoefficients &coef) {
    const float x0 = coef[0], x1 = coef[1], x2 = coef[2];
    const float c0 = coef[3], c1 = coef[4], c2 = coef[5];
    const float lin1 = coef[6], lin2 = coef[7], lin3 = coef[8];
    const float q1 = coef[9], cu1 = coef[10], q2 = coef[11], cu2 = coef[12];
    x = vmax(vmin(x, 1.5f), 0.0f);
    if (x <= x1) {
        const float t = x - x0;
        float y = lin1 * t + c0;
        if (t > 0.0f) {
            const float t2 = t * t;
            const float t3 = t * t2;
            y = y + (t3 * cu1 + t2 * q1);
        }
        return y;
    }
    float t = x - x2;
    if (t >= 0.0f) return lin3 * t + c2;
    t = x - x1;
    const float t2 = t * t;
    const float t3 = t * t2;
    float y = lin2 * t + c1;
    y = y + t2 * q2;
    y = y + t3 * cu2;
    return y;
}

float t2_eval(float x, const Cm29Params &p) {
    if (!std::isfinite(x)) {
        throw std::invalid_argument("t2_eval: non-finite input x");
    }
    validate_t2_params(p, "t2_eval");
    const float out = t2_eval_impl(x, p);
    if (!std::isfinite(out)) {
        throw std::invalid_argument("t2_eval: non-finite result for x=" +
                                    fmt_double(static_cast<double>(x)));
    }
    return out;
}

// ---------------------------------------------------------------------------
// L1/L2 -> CM parameter block
// ---------------------------------------------------------------------------

std::array<double, 3> l1_codes(const FrameMetadata &frame) {
    return {static_cast<double>(frame.l1_min_pq), static_cast<double>(frame.l1_avg_pq),
            static_cast<double>(frame.l1_max_pq)};
}

TrimInputs select_trims(const FrameMetadata &frame) {
    int found = -1;
    for (std::size_t i = 0; i < frame.l2_blocks.size(); ++i) {
        if (frame.l2_blocks[i].target_max_pq == kTargetMaxPq100Nit) {
            if (found >= 0) {
                throw std::invalid_argument(
                    "select_trims: frame " + std::to_string(frame.frame_index) +
                    " has duplicate L2 blocks with target_max_pq 2081");
            }
            found = static_cast<int>(i);
        }
    }
    if (found < 0) {
        // No 2081 block in this local list: neutral trims.  Whole-frame L2
        // policy checks belong to the upper layer.
        return TrimInputs{};
    }
    const L2Block &b = frame.l2_blocks[static_cast<std::size_t>(found)];
    TrimInputs trims{b.trim_slope,        b.trim_offset, b.trim_power,
                     b.trim_chroma_weight, b.trim_saturation_gain, b.ms_weight};
    // Effective trim_offset policy: an L5 block (even all-zero geometry)
    // keeps the raw offset; without L5, positive offsets above neutral 2048
    // clamp to 2048 while negative offsets (raw < 2048) are unchanged.  Only
    // the returned effective trims are adjusted; frame and b stay untouched.
    if (!frame.has_l5 && trims.trim_offset > 2048) {
        trims.trim_offset = 2048;
    }
    return trims;
}

Cm29Params compute_cm_params(const std::array<double, 3> &l1, double source_min_pq,
                             double source_max_pq, const TrimInputs &trims,
                             double tmin_nits, double tmax_nits) {
    for (double v : l1) {
        if (!std::isfinite(v)) {
            throw std::invalid_argument(
                "compute_cm_params: non-finite or malformed L1 codes (min=" +
                fmt_double(l1[0]) + ", avg=" + fmt_double(l1[1]) +
                ", max=" + fmt_double(l1[2]) + ")");
        }
    }
    const double src_min = source_min_pq;
    const double src_max = source_max_pq;
    const double tmin_n = tmin_nits;
    const double tmax_n = tmax_nits;
    const double slope = static_cast<double>(trims.trim_slope) / 4096.0 + 0.5;
    const double offset = static_cast<double>(trims.trim_offset) / 4096.0 - 0.5;
    const double power = static_cast<double>(trims.trim_power) / 4096.0 + 0.5;
    const double sat_gain = static_cast<double>(trims.trim_saturation_gain) / 4096.0 + 0.5;
    if (!std::isfinite(src_min) || !std::isfinite(src_max) || !std::isfinite(tmin_n) ||
        !std::isfinite(tmax_n) || !std::isfinite(slope) || !std::isfinite(offset) ||
        !std::isfinite(power) || !std::isfinite(sat_gain)) {
        throw std::invalid_argument("compute_cm_params: non-finite numeric metadata");
    }
    if (!(0.0 <= src_min && src_min < src_max && src_max <= 4095.0)) {
        throw std::invalid_argument(
            "compute_cm_params: invalid source PQ endpoints source_min_pq=" +
            fmt_double(src_min) + ", source_max_pq=" + fmt_double(src_max) +
            " (require 0 <= source_min_pq < source_max_pq <= 4095)");
    }
    if (tmin_n <= 0.0 || tmax_n <= tmin_n) {
        throw std::invalid_argument(
            "compute_cm_params: degenerate target PQ range tmin_nits=" +
            fmt_double(tmin_n) + ", tmax_nits=" + fmt_double(tmax_n));
    }
    const double s_min = l1[0] / 4095.0;
    const double s_mid = l1[1] / 4095.0;
    const double s_max = l1[2] / 4095.0;
    const double spq0 = src_min / 4095.0;
    const double spq1 = src_max / 4095.0;
    const double tpq0 = cm_pq_oetf_nits(tmin_n);
    const double tpq1 = cm_pq_oetf_nits(tmax_n);

    // 1) DVTrim-style control points and base curve.
    const double r = std::sqrt((tpq0 + tpq1) / (spq0 + spq1));
    double slope_cm;
    double delta;
    if (r < 1.0) {
        slope_cm = std::sqrt(1.0 / r);
        delta = 2.0 * ((s_mid - spq0) / (spq1 - spq0)) * (1.0 - r) * s_mid;
    } else {
        slope_cm = 1.0;
        delta = 0.0;
    }
    const double SoR = slope_cm / kOneThird;
    const double TMin = py_max(tpq0, s_min - delta);
    const double TMax = py_max(tpq0, py_min(tpq1, s_max - delta));
    const double TMid = py_min(py_max(s_mid - delta, TMin), TMax);
    const std::array<double, 3> c = cm_solve_rat({s_min, s_mid, s_max}, {TMin, TMid, TMax}, SoR);
    const double c1 = c[0], c2 = c[1], c3 = c[2];

    // 2) L2-trimmed target control points T' = clamp(trimmed(x), TPQ0, TPQ1).
    //    L1 min/max constrain the base solve, not the domain of the spline.
    const auto clamp_tp = [&](double v) { return py_min(py_max(v, tpq0), tpq1); };
    const double raw_trim0 = cm_trim(0.0, c1, c2, c3, SoR, slope, offset, power);
    double t_min_p = clamp_tp(raw_trim0);
    double t_mid_p = clamp_tp(cm_trim(s_mid, c1, c2, c3, SoR, slope, offset, power));
    double t_max_p = clamp_tp(cm_trim(1.0, c1, c2, c3, SoR, slope, offset, power));

    // 3) T1 piecewise-cubic knots/values/slopes.
    const double rng = t_max_p - t_min_p;
    double x0, x1, x2, c0, c1v, c2v, lin1, lin2, lin3, quad1, cubic1, quad2, cubic2;
    if (rng <= 0.0 && t_min_p == t_max_p && t_mid_p == t_max_p && t_max_p == tpq1 &&
        raw_trim0 >= tpq1) {
        // Validated flat-top degenerate curve (official zero-diff run_flat.py):
        // all clamped control points coincide at TPQ1 and the unclamped
        // trim(0) is >= TPQ1.  T1 is identically raw trim(0), x2 = 0, T2 keeps
        // the identity curve built from the same constant knots, and the
        // radial tone constants are still computed below.
        t_min_p = t_mid_p = t_max_p = raw_trim0;
        x0 = x1 = x2 = 0.0;
        c0 = c1v = c2v = raw_trim0;
        lin1 = lin2 = lin3 = 0.0;
        quad1 = cubic1 = quad2 = cubic2 = 0.0;
    } else if (rng <= 0.0) {
        throw std::invalid_argument(
            "compute_cm_params: degenerate CM tone curve (TMax' <= TMin') for trim_offset=" +
            std::to_string(trims.trim_offset) + " (T'=" + fmt_double(t_min_p) + ", " +
            fmt_double(t_mid_p) + ", " + fmt_double(t_max_p) + ")");
    } else {
        c0 = t_min_p + 0.05 * rng;
        c2v = t_min_p + 0.97 * rng;
        const double rr = rng / 0.9;
        double f1;
        if (rng < 0.0) {
            f1 = 0.55;
        } else if (rr <= 0.5) {
            f1 = 0.55 - 0.8 * powd(rr, 3.0);
        } else {
            f1 = 0.35 - 0.8 * powd(rr - 1.0, 3.0);
        }
        c1v = c0 + f1 * (c2v - c0);
        x0 = cm_inv(c0, c1, c2, c3, SoR, slope, offset, power);
        x1 = cm_inv(c1v, c1, c2, c3, SoR, slope, offset, power);
        x2 = cm_inv(c2v, c1, c2, c3, SoR, slope, offset, power);
        const double D = rng / 1024.0;
        const double den1 = cm_inv(c0 + D, c1, c2, c3, SoR, slope, offset, power) - x0;
        const double den2 = cm_inv(c1v + D, c1, c2, c3, SoR, slope, offset, power) - x1;
        const double den3 = cm_inv(t_max_p, c1, c2, c3, SoR, slope, offset, power) - x2;
        if (den1 == 0.0 || den2 == 0.0 || den3 == 0.0) {
            throw std::invalid_argument(
                "compute_cm_params: degenerate CM curve (zero knot spacing) for trim_offset=" +
                std::to_string(trims.trim_offset));
        }
        lin1 = D / den1;
        lin2 = D / den2;
        lin3 = (t_max_p - c2v) / den3;
        const double h = x1 - x0;
        const double k = x2 - x1;
        if (h == 0.0 || k == 0.0) {
            throw std::invalid_argument(
                "compute_cm_params: degenerate CM curve (zero knot spacing) for trim_offset=" +
                std::to_string(trims.trim_offset));
        }
        const double L1f = static_cast<double>(static_cast<float>(lin1));
        const double L2f = static_cast<double>(static_cast<float>(lin2));
        const double L3f = static_cast<double>(static_cast<float>(lin3));
        quad1 = (-3.0 * (c0 - c1v) / h - 2.0 * L1f - L2f) / h;
        cubic1 = (L1f + 2.0 * (c0 - c1v) / h + L2f) / (h * h);
        quad2 = (-3.0 * (c1v - c2v) / k - 2.0 * L2f - L3f) / k;
        cubic2 = (2.0 * (c1v - c2v) / k + L2f + L3f) / (k * k);
    }
    for (double v : {x0, x1, x2, c0, c1v, c2v, lin1, lin2, lin3, quad1, cubic1, quad2, cubic2}) {
        if (!std::isfinite(v)) {
            throw std::invalid_argument(
                "compute_cm_params: non-finite CM curve coefficients for trim_offset=" +
                std::to_string(trims.trim_offset));
        }
    }

    // 4) Tone constants from the source/target radial IPT values.
    const double src_nits = py_max(5.0, cm_pq_eotf_code(py_min(x2, 1.0)));
    const double dst_nits = py_max(5.0, cm_pq_eotf_code(py_min(tpq1, 1.0)));
    const std::array<double, 3> s_ipt = cm_radial(kCmSrcMatrix, src_nits);
    const std::array<double, 3> t_ipt = cm_radial(kCmTgtMatrix, dst_nits);
    const double x_s = s_ipt[0];
    const double r_max = std::sqrt(powd(s_ipt[1], 2.0) + powd(s_ipt[2], 2.0));
    const double x_t = t_ipt[0];
    const double r_t = std::sqrt(powd(t_ipt[1], 2.0) + powd(t_ipt[2], 2.0));

    Cm29Params params;
    params.t1_coef = {static_cast<float>(x0),   static_cast<float>(x1),   static_cast<float>(x2),
                      static_cast<float>(c0),   static_cast<float>(c1v),  static_cast<float>(c2v),
                      static_cast<float>(lin1), static_cast<float>(lin2), static_cast<float>(lin3),
                      static_cast<float>(quad1), static_cast<float>(cubic1),
                      static_cast<float>(quad2), static_cast<float>(cubic2)};
    params.curve2 = {static_cast<float>(t_min_p), static_cast<float>(t_mid_p),
                     static_cast<float>(t_max_p), static_cast<float>(t_min_p),
                     static_cast<float>(t_mid_p), static_cast<float>(t_max_p),
                     1.0f, 1.0f, 1.0f, 0.0f, 0.0f, 0.0f, 0.0f};
    params.t2_gamma = 1.0f;
    params.t2_tmin = static_cast<float>(tpq0);
    params.t2_tmax = static_cast<float>(tpq1);
    params.t2_sc = 0.0f;
    params.t2_s10 = 0.0f;
    params.t2_s18 = 0.0f;
    params.t2_sub = 0.0f;
    params.sat_gain = static_cast<float>(sat_gain);
    params.luma_max = 1.0f;
    params.luma_min = 1.0f;
    params.luma_slope = 0.0f;
    params.tone_mul0 = 0.0f;
    params.tone_mul1 = 1.0f;
    params.chroma_min = 1.0f;
    params.chroma_slope = 0.0f;
    params.tone_mul2 = 0.0f;
    params.pq_tmin = static_cast<float>(tpq0);
    params.c4095 = 4095.0f;
    params.tone_s_off = static_cast<float>(kDbB37X0);
    params.tone_s_slope = static_cast<float>(kDbB37K);
    // Check the float32 casts (finite doubles can overflow to +/-inf) and the
    // T2 range before evaluating T2(T1(x_s)).
    validate_all_params_finite(params, "compute_cm_params");
    validate_t2_params(params, "compute_cm_params");

    // T2(T1(x_s)) with the float32 curve evaluators.
    const float t2_val = t2_eval(curve_a_eval(static_cast<float>(x_s), params.t1_coef), params);
    const double t2v = static_cast<double>(t2_val);
    const double luma_min = py_min(1.0, x_t / py_max(t2v, 1.0 / 4095.0));
    const double ratio =
        (1.0 + powd(t2v - 1.0, 3.0)) / (1.0 + powd(py_max(x_s, 1.0 / 4095.0) - 1.0, 3.0));
    const double b37 = cm_b37ed0(x_s, t2v, ratio, sat_gain);
    const double chroma_min = py_min(1.0, r_t / py_max(b37 * r_max, 1.0 / 4095.0));
    const double luma_slope = -(1.0 - luma_min) / powd(r_max, 3.0);
    const double luma_slope_limited = py_max(luma_slope, -60.0);
    const double chroma_slope = -(1.0 - chroma_min) / powd(r_max, 3.0);

    params.luma_min = static_cast<float>(luma_min);
    params.luma_slope = static_cast<float>(luma_slope_limited);
    params.chroma_min = static_cast<float>(chroma_min);
    params.chroma_slope = static_cast<float>(chroma_slope);
    validate_all_params_finite(params, "compute_cm_params");
    return params;
}

Cm29Params compute_cm_params(const FrameMetadata &frame) {
    return compute_cm_params(l1_codes(frame), static_cast<double>(frame.source_min_pq),
                             static_cast<double>(frame.source_max_pq), select_trims(frame));
}

// ---------------------------------------------------------------------------
// T1/T2/T3 tables
// ---------------------------------------------------------------------------

std::array<float, kToneTableSize> build_t1(const Cm29Params &params) {
    for (std::size_t i = 0; i < params.t1_coef.size(); ++i) {
        if (!std::isfinite(params.t1_coef[i])) {
            throw std::invalid_argument("build_t1: non-finite t1_coef[" +
                                        std::to_string(i) + "]=" + fmt_float(params.t1_coef[i]));
        }
    }
    std::array<float, kToneTableSize> t1{};
    for (int i = 0; i < kToneTableSize; ++i) {
        const float x = static_cast<float>(i) / 1022.0f;
        const float v = curve_a_eval(x, params.t1_coef);
        if (!std::isfinite(v)) {
            throw std::invalid_argument("build_t1: non-finite table entry at index " +
                                        std::to_string(i));
        }
        t1[static_cast<std::size_t>(i)] = v;
    }
    return t1;
}

std::array<float, kToneTableSize> build_t2(const Cm29Params &params) {
    validate_t2_params(params, "build_t2");  // validate once, outside the hot loop
    std::array<float, kToneTableSize> t2{};
    for (int i = 0; i < kToneTableSize; ++i) {
        const float x = static_cast<float>(i) / 1022.0f;
        const float v = t2_eval_impl(x, params);
        if (!std::isfinite(v)) {
            throw std::invalid_argument("build_t2: non-finite table entry at index " +
                                        std::to_string(i));
        }
        t2[static_cast<std::size_t>(i)] = v;
    }
    return t2;
}

std::array<float, kToneTableSize> build_t3() {
    std::array<float, kToneTableSize> t3{};
    for (int i = 0; i < kToneTableSize; ++i) {
        const float x = static_cast<float>(i) / 1022.0f;
        const float xc = vmax(x, kInv4095);
        const float d = xc - 1.0f;
        const float v = 1.0f / (1.0f + (d * d * d));
        if (!std::isfinite(v)) {
            throw std::invalid_argument("build_t3: non-finite table entry at index " +
                                        std::to_string(i));
        }
        t3[static_cast<std::size_t>(i)] = v;
    }
    return t3;
}

ToneTables build_tone_tables(const Cm29Params &params) {
    validate_all_params_finite(params, "build_tone_tables");
    validate_t2_params(params, "build_tone_tables");
    ToneTables out;
    out.t1 = build_t1(params);
    out.t2 = build_t2(params);
    out.t3 = build_t3();
    out.constants.sat_gain = params.sat_gain;
    out.constants.luma_max = params.luma_max;
    out.constants.luma_min = params.luma_min;
    out.constants.luma_slope = params.luma_slope;
    out.constants.tone_mul0 = params.tone_mul0;
    out.constants.tone_mul1 = params.tone_mul1;
    out.constants.chroma_min = params.chroma_min;
    out.constants.chroma_slope = params.chroma_slope;
    out.constants.tone_mul2 = params.tone_mul2;
    out.constants.pq_tmin = params.pq_tmin;
    out.constants.c4095 = params.c4095;
    out.constants.tone_s_off = params.tone_s_off;
    out.constants.tone_s_slope = params.tone_s_slope;
    return out;
}

ToneTables build_tone_tables(const FrameMetadata &frame) {
    return build_tone_tables(compute_cm_params(frame));
}

}  // namespace dvtrim::cm29
