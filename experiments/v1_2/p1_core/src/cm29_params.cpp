#include "cm29_params.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace p1 {
namespace {

constexpr double M1 = 2610.0 / 16384.0;
constexpr double M2 = 2523.0 / 32.0;
constexpr double C1 = 3424.0 / 4096.0;
constexpr double C2 = 2413.0 / 128.0;
constexpr double C3 = 2392.0 / 128.0;

// 3x3 Gaussian elimination with partial pivoting, double precision.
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

}  // namespace

double pq_oetf_nits(double nits) {
    const double x = std::max(nits, 0.0) / 10000.0;
    const double y = std::pow(x, M1);
    return std::pow((C1 + C2 * y) / (1.0 + C3 * y), M2);
}

Cm29Params build_cm29_params(const ParamsInput& in) {
    double l1[3];
    for (int i = 0; i < 3; ++i) {
        if (!std::isfinite(in.l1[i])) throw std::invalid_argument("cm29: non-finite L1");
        if (in.l1_is_codes) {
            if (in.l1[i] < 0.0 || in.l1[i] > 4095.0)
                throw std::invalid_argument("cm29: L1 code out of range");
            l1[i] = static_cast<double>(to_f32(in.l1[i] / 4095.0));
        } else {
            l1[i] = static_cast<double>(to_f32(in.l1[i]));
        }
    }
    const double raw_min = l1[0], raw_mid = l1[1], raw_max = l1[2];
    if (!(raw_min <= raw_mid && raw_mid <= raw_max))
        throw std::invalid_argument("cm29: L1 must be non-decreasing");
    const double rng = raw_max - raw_min;
    const double smin = raw_min;
    const double smax = raw_max;
    const double smid =
        std::min(std::max(raw_mid, raw_min + 0.25 * rng), raw_min + 0.75 * rng);

    double spq0, spq1;
    if (in.use_source_pq) {
        if (in.source_min_pq < 0 || in.source_max_pq > 4095 ||
            in.source_min_pq >= in.source_max_pq)
            throw std::invalid_argument("cm29: invalid source PQ range");
        spq0 = static_cast<double>(to_f32(in.source_min_pq / 4095.0));
        spq1 = static_cast<double>(to_f32(in.source_max_pq / 4095.0));
    } else {
        spq0 = pq_oetf_nits(in.source_min_nits);
        spq1 = pq_oetf_nits(in.source_max_nits);
    }
    const double tpq0 = pq_oetf_nits(in.target_min_nits);
    const double tpq1 = pq_oetf_nits(in.target_max_nits);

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

    const double lift = in.trim[3];
    const double gain = in.trim[4];
    const double gamma = in.trim[5];
    const double chroma = in.trim[6];
    const double sat = in.trim[7];
    const double ms = in.trim[8];
    const double slope = (1.0 - lift / 2.0) * (1.0 + gain / 2.0);
    const double offset = (lift / 2.0) * (1.0 + gain / 2.0);
    const double power = 1.0 / (1.0 + gamma / 2.0);
    const double chroma_weight = chroma / 2.0;
    const double edge_weight = 1.0 + sat / 2.0;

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
    p.ms_weight = to_f32(ms);
    p.field_64 = 0.5f;
    for (int i = 0; i < 6; ++i) p.reserved[i] = 0.0f;
    return p;
}

}  // namespace p1
