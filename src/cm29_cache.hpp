#pragma once

// DVTrim 1.1 native core: per-clip LRU cache for the CM 2.9 dynamic tone
// tables (T1/T2/T3 + ToneConstants).  Only the dynamic tables are cached.
// The key contains L1, source PQ endpoints and the actually effective 2081
// trim block (slope/offset/power/saturation_gain).  Matrix coefficients,
// input bias and L5 geometry are per-frame renderer state: they are not
// part of the key and are deliberately left to the caller.  Fixed tables
// live outside this layer.

#include "cm29_types.hpp"

#include <cfenv>
#include <cstddef>
#include <cstdint>
#include <future>
#include <list>
#include <memory>
#include <mutex>
#include <unordered_map>

namespace dvtrim::cm29 {

// Default net payload budget: 32 MiB of cached ToneTables objects.  Only
// sizeof(ToneTables) per cached table counts; keys, LRU/map nodes and
// shared_ptr control blocks are not part of the net payload.
inline constexpr std::size_t kDefaultToneCachePayloadBytes =
    std::size_t{32} * 1024 * 1024;

// RAII guard for floating-point builds (reusable by the render kernel).
// Saves the caller's x87/SSE floating-point environment, selects
// round-to-nearest-even with FTZ and DAZ disabled, and restores the saved
// environment on scope exit, including stack unwinding from exceptions.
class ScopedFpEnv {
public:
    ScopedFpEnv() noexcept;
    ~ScopedFpEnv();
    ScopedFpEnv(const ScopedFpEnv &) = delete;
    ScopedFpEnv &operator=(const ScopedFpEnv &) = delete;
    ScopedFpEnv(ScopedFpEnv &&) = delete;
    ScopedFpEnv &operator=(ScopedFpEnv &&) = delete;

private:
    std::fenv_t fenv_{};
    std::uint32_t mxcsr_ = 0;
    bool has_fenv_ = false;
    bool has_mxcsr_ = false;
};

// Thread-safe LRU cache of dynamic tone tables, one instance per clip.
// get() returns shared_ptr<const ToneTables>.  Concurrent requests for the
// same key share one build.  A failed build (e.g. std::invalid_argument from
// compute_cm_params / build_tone_tables) leaves no entry behind.  Eviction
// only drops the cache's reference, so pointers already handed out stay
// valid for as long as the caller holds them.
class ToneCache {
public:
    struct Key {
        std::uint16_t l1_min_pq = 0;
        std::uint16_t l1_avg_pq = 0;
        std::uint16_t l1_max_pq = 0;
        std::uint16_t source_min_pq = 0;
        std::uint16_t source_max_pq = 0;
        std::uint16_t trim_slope = 2048;
        std::uint16_t trim_offset = 2048;
        std::uint16_t trim_power = 2048;
        std::uint16_t trim_saturation_gain = 2048;

        bool operator==(const Key &o) const noexcept {
            return l1_min_pq == o.l1_min_pq && l1_avg_pq == o.l1_avg_pq &&
                   l1_max_pq == o.l1_max_pq && source_min_pq == o.source_min_pq &&
                   source_max_pq == o.source_max_pq && trim_slope == o.trim_slope &&
                   trim_offset == o.trim_offset && trim_power == o.trim_power &&
                   trim_saturation_gain == o.trim_saturation_gain;
        }
    };

    struct KeyHash {
        std::size_t operator()(const Key &k) const noexcept {
            std::uint64_t h = 1469598103934665603ull;
            const auto mix = [&h](std::uint16_t v) {
                h ^= static_cast<std::uint64_t>(v);
                h *= 1099511628211ull;
            };
            mix(k.l1_min_pq);
            mix(k.l1_avg_pq);
            mix(k.l1_max_pq);
            mix(k.source_min_pq);
            mix(k.source_max_pq);
            mix(k.trim_slope);
            mix(k.trim_offset);
            mix(k.trim_power);
            mix(k.trim_saturation_gain);
            return static_cast<std::size_t>(h ^ (h >> 32));
        }
    };

    // Extracts the cache key.  Uses select_trims(), so duplicate 2081 L2
    // blocks throw std::invalid_argument and are never cached.
    static Key make_key(const FrameMetadata &frame);

    explicit ToneCache(std::size_t capacity_bytes = kDefaultToneCachePayloadBytes);
    ~ToneCache();
    ToneCache(const ToneCache &) = delete;
    ToneCache &operator=(const ToneCache &) = delete;

    std::shared_ptr<const ToneTables> get(const FrameMetadata &frame);

    std::size_t capacity_bytes() const;
    void set_capacity(std::size_t capacity_bytes);
    std::size_t payload_bytes() const;
    std::size_t size() const;
    void clear();

private:
    struct Node {
        Key key{};
        std::shared_ptr<const ToneTables> tables;
        std::shared_future<std::shared_ptr<const ToneTables>> pending;
        std::list<Key>::iterator lru_it{};
        bool ready = false;
    };

    void evict_locked();

    mutable std::mutex mu_;
    std::size_t capacity_ = kDefaultToneCachePayloadBytes;
    std::size_t payload_ = 0;
    std::list<Key> lru_;  // front = most recently used (ready entries only)
    std::unordered_map<Key, std::shared_ptr<Node>, KeyHash> map_;
};

}  // namespace dvtrim::cm29
