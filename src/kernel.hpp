#pragma once

#include <cstddef>
#include <cstdint>

#include "export.hpp"

// The Python loader resolves these C ABI symbol names on every platform.
extern "C" {
DVTRIM_EXPORT int convert(int w, int h, const uint16_t *const *src, uint16_t *const *dst,
                          const int *strides, const float *const *t);
DVTRIM_EXPORT int dvtrim_verify_embedded(void);
DVTRIM_EXPORT const unsigned char *dvtrim_lut65_data(std::size_t *size);
DVTRIM_EXPORT const unsigned char *dvtrim_ranges_data(std::size_t *size);
}
