#include <atomic>
#include <cstddef>
#include <cstdint>
#include <cstring>

#include "dvtrim_embedded_data.hpp"
#include "export.hpp"
#include "kernel.hpp"

namespace {

constexpr std::uint32_t kSha256Round[64] = {
    0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u,
    0x3956c25bu, 0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u,
    0xd807aa98u, 0x12835b01u, 0x243185beu, 0x550c7dc3u,
    0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u, 0xc19bf174u,
    0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu,
    0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau,
    0x983e5152u, 0xa831c66du, 0xb00327c8u, 0xbf597fc7u,
    0xc6e00bf3u, 0xd5a79147u, 0x06ca6351u, 0x14292967u,
    0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu, 0x53380d13u,
    0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,
    0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u,
    0xd192e819u, 0xd6990624u, 0xf40e3585u, 0x106aa070u,
    0x19a4c116u, 0x1e376c08u, 0x2748774cu, 0x34b0bcb5u,
    0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu, 0x682e6ff3u,
    0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u,
    0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u,
};

inline std::uint32_t rotr(std::uint32_t value, unsigned count) noexcept {
    return (value >> count) | (value << (32u - count));
}

void sha256(const std::uint8_t *data, std::size_t size, std::uint8_t out[32]) noexcept {
    std::uint32_t state[8] = {
        0x6a09e667u, 0xbb67ae85u, 0x3c6ef372u, 0xa54ff53au,
        0x510e527fu, 0x9b05688cu, 0x1f83d9abu, 0x5be0cd19u,
    };
    const auto process = [&](const std::uint8_t *block) noexcept {
        std::uint32_t w[64];
        for (int i = 0; i < 16; ++i) {
            w[i] = (std::uint32_t(block[4 * i]) << 24) |
                   (std::uint32_t(block[4 * i + 1]) << 16) |
                   (std::uint32_t(block[4 * i + 2]) << 8) |
                   std::uint32_t(block[4 * i + 3]);
        }
        for (int i = 16; i < 64; ++i) {
            const std::uint32_t s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >> 3);
            const std::uint32_t s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16] + s0 + w[i - 7] + s1;
        }
        std::uint32_t a = state[0], b = state[1], c = state[2], d = state[3];
        std::uint32_t e = state[4], f = state[5], g = state[6], h = state[7];
        for (int i = 0; i < 64; ++i) {
            const std::uint32_t s1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
            const std::uint32_t ch = (e & f) ^ (~e & g);
            const std::uint32_t t1 = h + s1 + ch + kSha256Round[i] + w[i];
            const std::uint32_t s0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
            const std::uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
            const std::uint32_t t2 = s0 + maj;
            h = g;
            g = f;
            f = e;
            e = d + t1;
            d = c;
            c = b;
            b = a;
            a = t1 + t2;
        }
        state[0] += a;
        state[1] += b;
        state[2] += c;
        state[3] += d;
        state[4] += e;
        state[5] += f;
        state[6] += g;
        state[7] += h;
    };

    std::size_t offset = 0;
    while (size - offset >= 64) {
        process(data + offset);
        offset += 64;
    }
    std::uint8_t block[64];
    std::size_t remaining = size - offset;
    std::memcpy(block, data + offset, remaining);
    block[remaining++] = 0x80;
    if (remaining > 56) {
        std::memset(block + remaining, 0, 64 - remaining);
        process(block);
        remaining = 0;
    }
    std::memset(block + remaining, 0, 56 - remaining);
    const std::uint64_t bits = static_cast<std::uint64_t>(size) * 8u;
    for (int i = 0; i < 8; ++i)
        block[63 - i] = static_cast<std::uint8_t>(bits >> (8 * i));
    process(block);
    for (int i = 0; i < 8; ++i) {
        out[4 * i] = static_cast<std::uint8_t>(state[i] >> 24);
        out[4 * i + 1] = static_cast<std::uint8_t>(state[i] >> 16);
        out[4 * i + 2] = static_cast<std::uint8_t>(state[i] >> 8);
        out[4 * i + 3] = static_cast<std::uint8_t>(state[i]);
    }
}

bool digest_matches(const std::uint8_t *data, std::size_t size,
                    const std::uint8_t expected[32]) noexcept {
    std::uint8_t digest[32];
    sha256(data, size, digest);
    std::uint8_t difference = 0;
    for (int i = 0; i < 32; ++i) difference |= static_cast<std::uint8_t>(digest[i] ^ expected[i]);
    return difference == 0;
}

int verify_images() noexcept {
    const std::uint8_t *lut65 = dvtrim::embedded::lut65_bytes();
    const std::uint8_t *ranges = dvtrim::embedded::ranges_bytes();
    if (!lut65 || !ranges) return -1;
    if (!digest_matches(lut65, dvtrim::embedded::kLut65Size,
                        dvtrim::embedded::kLut65Sha256)) return -1;
    if (!digest_matches(ranges, dvtrim::embedded::kRangesSize,
                        dvtrim::embedded::kRangesSha256)) return -1;
    return 0;
}

// The embedded images are constant, so an atomic flag publishes the result
// of the single verification pass to concurrent callers.
enum : int { kVerifyPending = 0, kVerifyOk = 1, kVerifyFailed = -1 };
std::atomic<int> g_verify_state{kVerifyPending};

int ensure_verified() noexcept {
    int state = g_verify_state.load(std::memory_order_acquire);
    if (state == kVerifyPending) {
        const int result = verify_images() == 0 ? kVerifyOk : kVerifyFailed;
        state = g_verify_state.exchange(result, std::memory_order_acq_rel);
        if (state == kVerifyPending) state = result;
    }
    return state == kVerifyOk ? 0 : -1;
}

}  // namespace

// Verify size and SHA-256 of both embedded images. Returns 0 on success, -1 on mismatch.
DVTRIM_EXPORT int dvtrim_verify_embedded(void) {
    return ensure_verified();
}

// Read-only pointer to the embedded builtin_lut_65.bin image; length in bytes.
DVTRIM_EXPORT const unsigned char *dvtrim_lut65_data(std::size_t *size) {
    if (ensure_verified() != 0) {
        if (size) *size = 0;
        return nullptr;
    }
    if (size) *size = dvtrim::embedded::kLut65Size;
    return dvtrim::embedded::lut65_bytes();
}

// Read-only pointer to the embedded lutobj_0x300.bin image; length in bytes.
DVTRIM_EXPORT const unsigned char *dvtrim_ranges_data(std::size_t *size) {
    if (ensure_verified() != 0) {
        if (size) *size = 0;
        return nullptr;
    }
    if (size) *size = dvtrim::embedded::kRangesSize;
    return dvtrim::embedded::ranges_bytes();
}
