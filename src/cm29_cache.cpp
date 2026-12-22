// DVTrim 1.1 native core: CM 2.9 dynamic tone-table cache and the
// reusable floating-point environment guard.  See cm29_cache.hpp.

#include "cm29_cache.hpp"
#include "cm29_tables.hpp"

#include <exception>
#include <stdexcept>

#if defined(__x86_64__) || defined(__i386__) || defined(_M_X64) || defined(_M_IX86)
#include <xmmintrin.h>
#define DVT_CM29_HAS_MXCSR 1
#else
#define DVT_CM29_HAS_MXCSR 0
#endif

namespace dvtrim::cm29 {

// ---------------------------------------------------------------------------
// ScopedFpEnv
// ---------------------------------------------------------------------------

ScopedFpEnv::ScopedFpEnv() noexcept {
    // Save the caller's complete x87/SSE environment and the exact MXCSR
    // before changing anything.
    if (std::fegetenv(&fenv_) == 0) has_fenv_ = true;
#if DVT_CM29_HAS_MXCSR
    mxcsr_ = _mm_getcsr();
    has_mxcsr_ = true;
#endif
    // Install the default environment first: it masks every caller-enabled
    // floating-point exception trap (x87 and SSE) and clears status flags, so
    // guarded arithmetic cannot raise an uncontrolled SIGFPE.
    std::fesetenv(FE_DFL_ENV);
    // Round to nearest even for x87 (and SSE where libm touches it).
    std::fesetround(FE_TONEAREST);
#if DVT_CM29_HAS_MXCSR
    // MXCSR: RC=00 (nearest), clear FTZ (bit 15) and DAZ (bit 6).
    std::uint32_t csr = _mm_getcsr();
    csr &= ~(0x6000u | 0x8000u | 0x0040u);
    _mm_setcsr(csr);
#endif
}

ScopedFpEnv::~ScopedFpEnv() {
    if (has_fenv_) std::fesetenv(&fenv_);
#if DVT_CM29_HAS_MXCSR
    if (has_mxcsr_) _mm_setcsr(mxcsr_);
#endif
}

// ---------------------------------------------------------------------------
// ToneCache
// ---------------------------------------------------------------------------

ToneCache::Key ToneCache::make_key(const FrameMetadata &frame) {
    // select_trims() applies the no-L5 trim_offset clamp, so the cache key and
    // build_tone_tables(frame) share the same effective trims.
    const TrimInputs trims = select_trims(frame);
    Key k;
    k.l1_min_pq = frame.l1_min_pq;
    k.l1_avg_pq = frame.l1_avg_pq;
    k.l1_max_pq = frame.l1_max_pq;
    k.source_min_pq = frame.source_min_pq;
    k.source_max_pq = frame.source_max_pq;
    k.trim_slope = trims.trim_slope;
    k.trim_offset = trims.trim_offset;
    k.trim_power = trims.trim_power;
    k.trim_saturation_gain = trims.trim_saturation_gain;
    return k;
}

ToneCache::ToneCache(std::size_t capacity_bytes) : capacity_(capacity_bytes) {}

ToneCache::~ToneCache() = default;

void ToneCache::evict_locked() {
    while (payload_ > capacity_ && !lru_.empty()) {
        const Key victim = lru_.back();
        lru_.pop_back();
        auto it = map_.find(victim);
        if (it != map_.end()) {
            if (it->second->ready) payload_ -= sizeof(ToneTables);
            map_.erase(it);
        }
    }
}

std::shared_ptr<const ToneTables> ToneCache::get(const FrameMetadata &frame) {
    const Key key = make_key(frame);

    std::shared_ptr<std::promise<std::shared_ptr<const ToneTables>>> new_promise;
    std::shared_ptr<Node> new_node;
    std::shared_future<std::shared_ptr<const ToneTables>> wait_future;
    bool wait = false;
    bool cacheable = false;

    {
        std::lock_guard<std::mutex> lk(mu_);
        auto it = map_.find(key);
        if (it != map_.end()) {
            const std::shared_ptr<Node> &n = it->second;
            if (n->ready) {
                lru_.splice(lru_.begin(), lru_, n->lru_it);
                return n->tables;
            }
            wait_future = n->pending;
            wait = true;
        } else if (capacity_ >= sizeof(ToneTables)) {
            auto p = std::make_shared<std::promise<std::shared_ptr<const ToneTables>>>();
            auto n = std::make_shared<Node>();
            n->key = key;
            n->pending = p->get_future().share();
            map_.emplace(key, n);
            new_promise = std::move(p);
            new_node = std::move(n);
            cacheable = true;
        }
    }

    if (wait) return wait_future.get();

    if (!cacheable) {
        // Capacity cannot hold even one table: build under the guard without caching.
        ScopedFpEnv fp;
        return std::make_shared<const ToneTables>(build_tone_tables(frame));
    }

    std::shared_ptr<const ToneTables> result;
    try {
        ScopedFpEnv fp;
        result = std::make_shared<const ToneTables>(build_tone_tables(frame));

        // Publish inside the same try so an allocation failure from
        // lru_.push_front() takes the existing catch path: the pending entry
        // is removed and every waiter is notified with the exception.  Only
        // mark the node ready after push_front has succeeded.
        std::lock_guard<std::mutex> lk(mu_);
        auto it = map_.find(key);
        if (it != map_.end() && it->second == new_node) {
            lru_.push_front(key);
            new_node->lru_it = lru_.begin();
            new_node->tables = result;
            new_node->ready = true;
            // The node no longer needs to keep the shared state alive; waiters
            // that already observed the pending future hold their own copies.
            new_node->pending = {};
            payload_ += sizeof(ToneTables);
            evict_locked();
        }
    } catch (...) {
        const std::exception_ptr ep = std::current_exception();
        {
            std::lock_guard<std::mutex> lk(mu_);
            auto it = map_.find(key);
            if (it != map_.end() && it->second == new_node) map_.erase(it);
        }
        new_promise->set_exception(ep);
        std::rethrow_exception(ep);
    }

    new_promise->set_value(result);
    return result;
}

std::size_t ToneCache::capacity_bytes() const {
    std::lock_guard<std::mutex> lk(mu_);
    return capacity_;
}

void ToneCache::set_capacity(std::size_t capacity_bytes) {
    std::lock_guard<std::mutex> lk(mu_);
    capacity_ = capacity_bytes;
    evict_locked();
}

std::size_t ToneCache::payload_bytes() const {
    std::lock_guard<std::mutex> lk(mu_);
    return payload_;
}

std::size_t ToneCache::size() const {
    std::lock_guard<std::mutex> lk(mu_);
    return lru_.size();
}

void ToneCache::clear() {
    std::lock_guard<std::mutex> lk(mu_);
    map_.clear();
    lru_.clear();
    payload_ = 0;
}

}  // namespace dvtrim::cm29
