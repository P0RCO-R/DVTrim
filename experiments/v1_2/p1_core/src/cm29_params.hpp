// CM29Params builder, mirroring cm_offline_reverse/python/cm29_params.py.
#pragma once

#include <cstdint>

namespace p1 {

// 32 float32, cm_offline CM29Params layout (P0-2 / P1 design section 4.1).
struct Cm29Params {
    float target_min = 0.0f, target_mid = 0.0f, target_max = 0.0f;
    float target_min_pq = 0.0f, target_max_pq = 0.0f;
    float source_min = 0.0f, source_mid = 0.0f, source_max = 0.0f;
    float source_min2 = 0.0f, source_mid2 = 0.0f, source_max2 = 0.0f;
    float slope_min = 0.0f, slope_mid = 0.0f, slope_max = 0.0f;
    float sor = 0.0f, c1 = 0.0f, c2 = 0.0f, c3 = 0.0f;
    float slope = 1.0f, offset = 0.0f, power = 1.0f;
    float chroma_weight = 0.0f, edge_weight = 1.0f;
    float field_5c = 4.0f;
    float ms_weight = 0.0f;
    float field_64 = 0.5f;
    float reserved[6] = {};
};
static_assert(sizeof(Cm29Params) == 128, "CM29Params layout");

struct ParamsInput {
    double l1[3] = {0.0, 0.0, 0.0};  // normalized, or 12-bit codes if l1_is_codes
    bool l1_is_codes = false;
    double source_min_nits = 0.0001;
    double source_max_nits = 1000.0;
    bool use_source_pq = false;
    int source_min_pq = 0;
    int source_max_pq = 4095;
    double target_min_nits = 0.005;
    double target_max_nits = 100.0;
    double trim[9] = {0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0};
};

// PQ OETF (ST.2084) nits -> code, double precision, as cm29_params.pq_oetf_nits.
double pq_oetf_nits(double nits);

// Build CM29Params.  Throws std::invalid_argument on invalid input.
Cm29Params build_cm29_params(const ParamsInput& in);

}  // namespace p1
