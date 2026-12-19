#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <vector>
#include <atomic>
#include <charconv>
#include <cstdlib>
#include <cstring>
#include <system_error>
#include <thread>
#if defined(_WIN32)
// Keep the Windows headers from defining min/max macros that break std::min
// and std::max, and skip rarely used subsystems. NOMINMAX is also passed on
// the compiler command line for toolchains that predefine it.
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#else
#include <link.h>
#endif
#include "color.hpp"
#include "export.hpp"
#include "kernel.hpp"

namespace {
// Float32 order matches the reference. Compile with -ffp-contract=off.
inline uint16_t quantize(float v) {
    return static_cast<uint16_t>(std::fmin(65535.f, std::fmax(0.f, v + 0.5f)));
}

// Out-of-range uint16 samples in a 12-bit plane saturate to 4095 (M-3).
inline uint16_t clamp12(uint16_t v) {
    return std::min<uint16_t>(v, 4095);
}

// Upsample a single row, selecting the vertical phase from the output row.
void upsample(const uint16_t *src, int stride, int cw, int ch, int y,
              float *tmp, float *out) {
    constexpr float coeff[] = {8, -48, 260, 888, -100, 16};
    const int phase = y & 1;
    std::fill_n(tmp, cw, 0.f);
    for (int j = 0; j < 6; ++j) {
        int row = std::clamp(y / 2 - 3 + phase + j, 0, ch - 1);
        const auto *p = src + std::ptrdiff_t(row) * stride;
        // Fold the exact x16 input shift into the power-of-two divisor.
        const float weight = coeff[phase ? 5 - j : j] / 64.f;
        for (int x = 0; x < cw; ++x) tmp[x] += float(clamp12(p[x])) * weight;
    }
    std::fill_n(tmp - 3, 3, tmp[0]);
    std::fill_n(tmp + cw, 4, tmp[cw - 1]);
    for (int x = 0; x < cw; ++x) {
        const float *p = tmp + x;
        float v = (p[3] + p[-2]) * (94.f / 4096);
        v += (p[4] + p[-3]) * (22.f / 4096);
        v += (p[2] + p[-1]) * (-524.f / 4096);
        v += (p[0] + p[1]) * (2456.f / 4096);
        out[2*x] = quantize(p[0]);
        out[2*x+1] = quantize(v);
    }
}

inline float normalized(float code) {
    return (code / 65535.f) * 65535.f;
}

void map_row(int w, const uint16_t *src, uint16_t *dst, float *u, float *v,
             const float *const *tables) {
    for (int x = 0; x < w; ++x) {
        float y = (normalized(clamp12(src[x]) * 16.f) - 4096.f) / 56064.f;
        float cb = (normalized(u[x]) - 32768.f) / 57344.f;
        float cr = (normalized(v[x]) - 32768.f) / 57344.f;
        float red = y + cr * 1.474600076675415f;
        float blue = y + cb * 1.8813999891281128f;
        float green = ((y - red * 0.26269999146461487f) - blue * 0.059300001710653305f)
                      / 0.6780000329017639f;
        uint16_t r = quantize(red * 65535.f);
        uint16_t g = quantize(green * 65535.f);
        uint16_t b = quantize(blue * 65535.f);
        map_rgb(r, g, b, tables);
        red = r / 65535.f;
        green = g / 65535.f;
        blue = b / 65535.f;
        y = (0.7152f * green + 0.2126f * red) + 0.0722f * blue;
        cb = (blue - y) / 1.8556f;
        cr = (red - y) / 1.5748f;
        if (dst) dst[x] = quantize(normalized(56064.f * y + 4096.f));
        u[x] = quantize(normalized(57344.f * cb + 32768.f));
        v[x] = quantize(normalized(57344.f * cr + 32768.f));
    }
}

void horizontal(float *p, int w, float *out) {
    std::fill_n(p - 7, 7, p[0]);
    std::fill_n(p + w, 7, p[w - 1]);
    for (int x = 0; x < w; x += 2) {
        // The first four output samples use zero-filled right padding for W < 14.
        auto pair = [&](int d) {
            return p[x-d] + ((w < 14 && x < 8 && x+d >= w) ? 0.f : p[x+d]);
        };
        float acc = pair(7) * 11.f;
        acc += pair(5) * 47.f;
        acc += pair(3) * -262.f;
        acc += pair(1) * 1228.f;
        acc += p[x] * 2048.f;
        out[x / 2] = acc / 4096.f;
    }
}

void vertical(const float *ring, int cw, int h, int m, uint16_t *dst) {
    constexpr float coeff[] = {2, 6, -16, -30, 69, 225, 225, 69, -30, -16, 6, 2};
    const float *rows[12];
    for (int j = 0; j < 12; ++j) {
        int y = std::clamp(2*m - 5 + j, 0, h-1);
        rows[j] = ring + (y % 12) * std::ptrdiff_t(cw);
    }
    for (int x = 0; x < cw; ++x) {
        float acc = rows[0][x] * (coeff[0] / 512.f);
        for (int j = 1; j < 12; ++j) acc += rows[j][x] * (coeff[j] / 512.f);
        dst[x] = quantize(acc);
    }
}

// Strict decimal parse (L-4): invalid text returns 0; an out-of-range
// all-digit value saturates to 8 instead of overflowing.
int parse_threads(const char *s) {
    if (!s || !*s) return 0;
    const char *end = s;
    while (*end) ++end;
    int n = 0;
    const auto [ptr, ec] = std::from_chars(s, end, n);
    if (ec == std::errc::result_out_of_range) {
        for (const char *p = s; p != end; ++p)
            if (*p < '0' || *p > '9') return 0;
        return 8;
    }
    return ec == std::errc() && ptr == end ? n : 0;
}

bool in_vapoursynth() {
#if defined(_WIN32)
    return GetModuleHandleA("vapoursynth.dll") != nullptr ||
           GetModuleHandleA("libvapoursynth.dll") != nullptr;
#else
    bool found = false;
    dl_iterate_phdr([](struct dl_phdr_info *info, std::size_t, void *data) {
        const char *name = info->dlpi_name;
        if (name) {
            const char *base = std::strrchr(name, '/');
            base = base ? base + 1 : name;
            if (std::strstr(base, "vapoursynth")) {
                *static_cast<bool *>(data) = true;
                return 1;
            }
        }
        return 0;
    }, &found);
    return found;
#endif
}

int configured_threads() {
    const char *env = std::getenv("DVTRIM_THREADS");
    if (!env || !*env) env = std::getenv("OMP_NUM_THREADS");
    int n = parse_threads(env);
    if (n <= 0) {
        // Under VapourSynth the frame threads already use the cores; extra
        // workers would oversubscribe. An explicit thread count still overrides.
        if (in_vapoursynth()) return 1;
        n = static_cast<int>(std::thread::hardware_concurrency());
    }
    if (n <= 0) n = 1;
    return std::min(8, n);
}

std::atomic<int>& spare_quota() {
    static std::atomic<int> spare{std::max(0, configured_threads() - 1)};
    return spare;
}

// Restores the spare worker quota on every exit path.
struct QuotaGuard {
    std::atomic<int> &spare;
    int extra;
    ~QuotaGuard() {
        if (extra > 0) spare.fetch_add(extra);
    }
};

void run_stripe(int id, int count, int w, int h,
                const uint16_t *const *src, uint16_t *const *dst,
                const int *strides, const float *const *t,
                float *storage, std::size_t size) {
    const int cw = w / 2, ch = h / 2;
    const int first = static_cast<int>(std::ptrdiff_t(ch) * id / count);
    const int last = static_cast<int>(std::ptrdiff_t(ch) * (id + 1) / count);
    if (first >= last) return;
    float *scratch = storage + id * size;
    float *tmp = scratch + 3;
    float *u = tmp + cw + 4 + 7;
    float *v = u + w + 14;
    float *ru = v + w + 7;
    float *rv = ru + 12 * std::ptrdiff_t(cw);
    // A stripe reads the halo needed by its first vertical filter.
    int y = std::max(0, 2 * first - 5);
    for (int m = first; m < last; ++m) {
        // Compute through the last tap needed by this output row, once only.
        while (y < h && y <= 2 * std::ptrdiff_t(m) + 6) {
            upsample(src[1], strides[1], cw, ch, y, tmp, u);
            upsample(src[2], strides[2], cw, ch, y, tmp, v);
            map_row(w, src[0] + std::ptrdiff_t(y) * strides[0],
                    (y >= 2 * first && y < 2 * last)
                        ? dst[0] + std::ptrdiff_t(y) * strides[3]
                        : nullptr,
                    u, v, t);
            const auto offset = (y % 12) * std::ptrdiff_t(cw);
            horizontal(u, w, ru + offset);
            horizontal(v, w, rv + offset);
            ++y;
        }
        vertical(ru, cw, h, m, dst[1] + std::ptrdiff_t(m) * strides[4]);
        vertical(rv, cw, h, m, dst[2] + std::ptrdiff_t(m) * strides[5]);
    }
}
} // namespace

// Strides are in uint16 samples, source Y/U/V followed by destination Y/U/V.
DVTRIM_EXPORT int convert(int w, int h, const uint16_t *const *src, uint16_t *const *dst,
                          const int *strides, const float *const *t) {
    if (w <= 0 || h <= 0 || (w & 1) || (h & 1) || !src || !dst || !strides || !t)
        return -1;
    // The embedded LUT images are checked once; a mismatch rejects conversion.
    if (dvtrim_verify_embedded() != 0) return -1;
    for (int i = 0; i < 3; ++i) {
        int width = i ? w / 2 : w;
        if (!src[i] || !dst[i] || strides[i] < width || strides[i+3] < width) return -1;
    }
    for (int i = 0; i < 9; ++i)
        if (!t[i]) return -1;
    const int cw = w / 2;
    // Reject widths whose padded-row size cannot be represented (H-3).
    if (std::size_t(cw) > (std::size_t(-1) - 35) / 29) return -1;
    try {
        // One padded row per plane, one vertical scratch row and two 12-row rings.
        // Reserve spare workers across concurrent VapourSynth requests.
        std::atomic<int> &spare = spare_quota();
        int extra = h >= 256 ? spare.exchange(0) : 0;
        QuotaGuard quota{spare, extra};
        const auto size = std::size_t(cw) * 29 + 35;
        const int count = 1 + extra;
        // Guard the per-request workspace multiplication against size_t wrap (H-3).
        if (size > std::size_t(-1) / std::size_t(count)) return -2;
        std::vector<float> storage(size * std::size_t(count));
        std::vector<std::thread> workers;
        workers.reserve(extra);
        try {
            for (int id = 1; id < count; ++id) {
                workers.emplace_back(run_stripe, id, count, w, h, src, dst,
                                     strides, t, storage.data(), size);
            }
        } catch (...) {
            for (auto &worker : workers) worker.join();
            return -2;
        }
        run_stripe(0, count, w, h, src, dst, strides, t, storage.data(), size);
        for (auto &worker : workers) worker.join();
        return 0;
    } catch (...) {
        return -2;
    }
}
