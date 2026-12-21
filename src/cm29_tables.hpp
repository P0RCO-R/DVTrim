#pragma once

// DVTrim 1.1 native core, part 1: public entry points of the CM 2.9
// dynamic tone mathematics.  See cm29_types.hpp for the data contract and
// the numerical model.  The implementation lives in cm29_tables.cpp.

#include "cm29_types.hpp"

namespace dvtrim::cm29 {

// Scalar evaluation of the float32 piecewise cubic (reference _curve_a,
// 0xb37a20).  Exposed so the colour kernel and tests use the same code.
float curve_a_eval(float x, const CurveCoefficients &coef);

// Scalar evaluation of the float32 T2 builder chain (reference _t2_eval,
// 0xb37af0 + 0xb378c0 + 0xb3f5b0 + 0xb3f700 + 0xb37a20).
// Validates x and the T2 parameters (finite values, t2_tmin < t2_tmax) and
// throws std::invalid_argument when params.t2_s18 > 1/4096 (the
// un-reversed b378c0 threshold sub-path; docs/V1_1_DECISIONS.md R10).
float t2_eval(float x, const Cm29Params &params);

// Float32 PQ EOTF/OETF helpers used by T2 (reference _pq_eotf_f32 /
// _pq_oetf_f32, 0xb3f5b0 / 0xb3f700).
float pq_eotf_f32(float x);
float pq_oetf_f32(float x);

// Correctly-rounded binary32 fma(a, b, c) (reference fma32): one rounding of
// the exact product plus addend, independent of host FMA behaviour.
float fma32(float a, float b, float c);

}  // namespace dvtrim::cm29
