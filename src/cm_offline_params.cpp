// DVTrim 1.2.0 offline core: CM 2.9 parameter builder.  See the header.

#include "cm_offline_params.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>
#include <string>

#include "cm_offline_meta.hpp"

namespace dvtrim::offline {
namespace {

constexpr double kM1 = 2610.0 / 16384.0;
constexpr double kM2 = 2523.0 / 32.0;
constexpr double kC1 = 3424.0 / 4096.0;
constexpr double kC2 = 2413.0 / 128.0;
constexpr double kC3 = 2392.0 / 128.0;

// 3x3 Gaussian elimination with partial pivoting, double precision.  Same
// algorithm as the validated P1-B1 prototype.
bool solve3(double A[3][3], double b[3], double x[3]) {
    for (int k = 0; k < 3; ++k) {
        int p = k;
        double best = std::fabs(A[k][k]);
        for (int i = k + 1; i < 3; ++i) {
            if (std::fabs(A[i][k]) > best) {
                best = std::fabs(A[i][k]);
                p = i;
            }
        }
        if (best == 0.0) return false;
        if (p != k) {
            for (int j = 0; j < 3; ++j) std::swap(A[k][j], A[p][j]);
            std::swap(b[k], b[p]);
        }
        for (int i = k + 1; i < 3; ++i) {
            const double m = A[i][k] / A[k][k];
            for (int j = k; j < 3; ++j) A[i][j] -= m * A[k][j];
            b[i] -= m * b[k];
        }
    }
    for (int i = 2; i >= 0; --i) {
        double s = b[i];
        for (int j = i + 1; j < 3; ++j) s -= A[i][j] * x[j];
        x[i] = s / A[i][i];
    }
    return true;
}

inline float to_f32(double x) { return static_cast<float>(x); }

void check_trim_code(std::uint16_t code, const char *name) {
    if (code > 4095) {
        throw std::invalid_argument(std::string("cm29: ") + name + " code out of range");
    }
}

}  // namespace

double pq_oetf_nits(double nits) {
    const double x = std::max(nits, 0.0) / 10000.0;
    const double y = std::pow(x, kM1);
    return std::pow((kC1 + kC2 * y) / (1.0 + kC3 * y), kM2);
}

Cm29Params build_cm29_params(const ParamsInput &in) {
    // L1: float32(code / 4095), then held as double.
    if (in.l1_min_pq > 4095 || in.l1_avg_pq > 4095 || in.l1_max_pq > 4095) {
        throw std::invalid_argument("cm29: L1 code out of range");
    }
    const double raw_min = static_cast<double>(to_f32(static_cast<double>(in.l1_min_pq) / 4095.0));
    const double raw_mid = static_cast<double>(to_f32(static_cast<double>(in.l1_avg_pq) / 4095.0));
    const double raw_max = static_cast<double>(to_f32(static_cast<double>(in.l1_max_pq) / 4095.0));
    if (!(raw_min <= raw_mid && raw_mid <= raw_max)) {
        throw std::invalid_argument("cm29: L1 must be non-decreasing");
    }

    if (in.source_min_pq > 4095 || in.source_max_pq > 4095 ||
        in.source_min_pq >= in.source_max_pq) {
        throw std::invalid_argument("cm29: invalid source PQ range");
    }
    check_trim_code(in.trim_slope, "trim_slope");
    check_trim_code(in.trim_offset, "trim_offset");
    check_trim_code(in.trim_power, "trim_power");
    check_trim_code(in.trim_chroma_weight, "trim_chroma_weight");
    check_trim_code(in.trim_saturation_gain, "trim_saturation_gain");
    if (in.ms_weight < -4096 || in.ms_weight > 4095) {
        throw std::invalid_argument("cm29: ms_weight out of range");
    }

    const double rng = raw_max - raw_min;
    const double smin = raw_min;
    const double smax = raw_max;
    const double smid =
        std::min(std::max(raw_mid, raw_min + 0.25 * rng), raw_min + 0.75 * rng);

    const double spq0 =
        static_cast<double>(to_f32(static_cast<double>(in.source_min_pq) / 4095.0));
    const double spq1 =
        static_cast<double>(to_f32(static_cast<double>(in.source_max_pq) / 4095.0));
    const double tpq0 = pq_oetf_nits(0.005);
    const double tpq1 = pq_oetf_nits(100.0);

    const double r = std::sqrt((tpq0 + tpq1) / (spq0 + spq1));
    const double slope_base = (r < 1.0) ? std::sqrt(1.0 / r) : 1.0;
    const double sor = slope_base * 3.0;
    const double delta =
        (r < 1.0) ? 2.0 * ((smid - spq0) / (spq1 - spq0)) * (1.0 - r) * smid : 0.0;
    const double tmin = std::max(tpq0, smin - delta);
    const double tmax = std::max(tpq0, std::min(tpq1, smax - delta));
    const double tmid = std::min(std::max(smid - delta, tmin), tmax);

    double S[3] = {smin, smid, smax};
    double T[3] = {tmin, tmid, tmax};
    double X[3], Y[3];
    for (int i = 0; i < 3; ++i) {
        X[i] = std::pow(S[i], sor);
        Y[i] = std::pow(T[i], 3.0);
    }
    double A[3][3];
    double b[3];
    for (int i = 0; i < 3; ++i) {
        A[i][0] = 1.0;
        A[i][1] = X[i];
        A[i][2] = -X[i] * Y[i];
        b[i] = Y[i];
    }
    double c[3];
    if (!solve3(A, b, c)) throw std::invalid_argument("cm29: singular rational system");

    // Trim codes -> CM29Params fields (double formula, float32 result).
    const double trim_slope = static_cast<double>(in.trim_slope);
    const double trim_offset = static_cast<double>(in.trim_offset);
    const double trim_power = static_cast<double>(in.trim_power);
    const double slope = (trim_slope / 2048.0 + 1.0) / 2.0;
    const double offset = (trim_offset / 2048.0 - 1.0) / 2.0;
    const double power = (trim_power / 2048.0 + 1.0) / 2.0;
    const double chroma_weight =
        (static_cast<double>(in.trim_chroma_weight) - 2048.0) / 4096.0;
    const double edge_weight =
        1.0 + (static_cast<double>(in.trim_saturation_gain) - 2048.0) / 4096.0;
    const double ms_weight = (static_cast<double>(in.ms_weight) - 2048.0) / 2048.0;

    Cm29Params p;
    p.target_min = to_f32(tmin);
    p.target_mid = to_f32(tmid);
    p.target_max = to_f32(tmax);
    p.target_min_pq = to_f32(tpq0);
    p.target_max_pq = to_f32(tpq1);
    p.source_min = to_f32(smin);
    p.source_mid = to_f32(smid);
    p.source_max = to_f32(smax);
    p.source_min2 = to_f32(raw_min);
    p.source_mid2 = to_f32(raw_mid);
    p.source_max2 = to_f32(raw_max);
    p.slope_min = 0.0f;
    p.slope_mid = 0.0f;
    p.slope_max = 0.0f;
    p.sor = to_f32(sor);
    p.c1 = to_f32(c[0]);
    p.c2 = to_f32(c[1]);
    p.c3 = to_f32(c[2]);
    p.slope = to_f32(slope);
    p.offset = to_f32(offset);
    p.power = to_f32(power);
    p.chroma_weight = to_f32(chroma_weight);
    p.edge_weight = to_f32(edge_weight);
    p.field_5c = 4.0f;
    p.ms_weight = to_f32(ms_weight);
    p.field_64 = 0.5f;
    for (float &v : p.reserved) v = 0.0f;
    return p;
}

Cm29Params build_cm29_params(const OfflineFrameMeta &frame) {
    ParamsInput in;
    in.l1_min_pq = frame.l1_min_pq;
    in.l1_avg_pq = frame.l1_avg_pq;
    in.l1_max_pq = frame.l1_max_pq;
    in.source_min_pq = frame.source_min_pq;
    in.source_max_pq = frame.source_max_pq;
    in.trim_slope = frame.trim.slope;
    in.trim_offset = frame.trim.offset;
    in.trim_power = frame.trim.power;
    in.trim_chroma_weight = frame.trim.chroma_weight;
    in.trim_saturation_gain = frame.trim.saturation_gain;
    in.ms_weight = frame.trim.ms_weight;
    return build_cm29_params(in);
}

Cm29Params build_bypass_params(const OfflineFrameMeta &frame) {
    ParamsInput in;
    in.l1_min_pq = frame.l1_min_pq;
    in.l1_avg_pq = frame.l1_avg_pq;
    in.l1_max_pq = frame.l1_max_pq;
    in.source_min_pq = frame.source_min_pq;
    in.source_max_pq = frame.source_max_pq;
    // Neutral L2 trim: slope=1, offset=0, power=1, chroma=0, edge=1.
    in.trim_slope = 2048;
    in.trim_offset = 2048;
    in.trim_power = 2048;
    in.trim_chroma_weight = 2048;
    in.trim_saturation_gain = 2048;
    in.ms_weight = 2048;
    return build_cm29_params(in);
}

}  // namespace dvtrim::offline
