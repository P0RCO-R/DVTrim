#pragma once

// DVTrim 1.2.0 offline core: the 65^3 gamut LUT (cm_offline block 4).
//
// Data layout: [channel][T][P][I], channel 0=R, 1=G, 2=B; T/P/I each 65.
// The embedded uint16 payload is converted once to float32 (u16 / 65535.0f)
// when the global instance is first used; the conversion is thread-safe
// (function-local static) and the instance is read-only afterwards.
//
// Sampling follows cm29_lut.py exactly: T -> P -> I trilinear interpolation
// with explicit hardware FMA and the R/G vs B operand orders, then
//   q = trunc(max(0, v) * 65535.0f + 0.5f)   (two float32 roundings)
// clamped to [0, 65535].  The two-rounding quantization matches the validated
// P1-B1 prototype and the cm_offline references (P1-B1 scanned it against
// single-rounding FMA over all 823,875 LUT values plus 2M random values with
// zero differences).

#include <array>
#include <cstdint>

#include "cm_offline_data.hpp"

namespace dvtrim::offline {

class OfflineLut {
public:
    static constexpr int kSize = 65;

    // Global read-only instance.  Thread-safe first-use initialization.
    static const OfflineLut &instance();

    // Domain constants (65^3 header values, see cm_offline_data.hpp).
    static constexpr float kIMin = data::kLutIMin;
    static constexpr float kIMax = data::kLutIMax;
    static constexpr float kPtMax = data::kLutPtMax;

    // Sample at (I, P, T) and write the quantized RGB16 triple.
    void sample(float I, float P, float T, std::uint16_t rgb16[3]) const noexcept;

    const std::array<float, data::kLut4Count> &data() const noexcept { return data_; }

private:
    OfflineLut() noexcept;
    std::array<float, data::kLut4Count> data_{};
};

}  // namespace dvtrim::offline
