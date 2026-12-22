// Self-contained tests for the CM 2.9 dynamic tone-table cache
// (DVTrim/src/cm29_cache.hpp / cm29_cache.cpp).
//
// Build and run directly:
//   g++ -std=c++20 -O3 -mavx2 -fno-fast-math -ffp-contract=off -I src \
//       tests/native/test_cache.cpp src/cm29_tables.cpp src/cm29_cache.cpp \
//       -pthread -o /tmp/test_cache && /tmp/test_cache

#include "cm29_cache.hpp"
#include "cm29_tables.hpp"

#include <atomic>
#include <cfenv>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <limits>
#include <memory>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#if defined(__x86_64__) || defined(__i386__)
#include <xmmintrin.h>
#define DVT_TEST_HAS_MXCSR 1
#else
#define DVT_TEST_HAS_MXCSR 0
#endif

namespace {

using namespace dvtrim::cm29;

int g_checks = 0;
int g_failures = 0;

void check(bool cond, const std::string &what) {
    ++g_checks;
    if (!cond) {
        ++g_failures;
        std::printf("FAIL: %s\n", what.c_str());
    }
}

template <typename Fn>
void check_throws(Fn &&fn, const std::string &what, const std::string &needle = "") {
    ++g_checks;
    try {
        fn();
    } catch (const std::invalid_argument &e) {
        if (needle.empty() || std::string(e.what()).find(needle) != std::string::npos) return;
        ++g_failures;
        std::printf("FAIL: %s (message missing '%s': %s)\n", what.c_str(), needle.c_str(), e.what());
        return;
    } catch (...) {
        ++g_failures;
        std::printf("FAIL: %s (wrong exception type)\n", what.c_str());
        return;
    }
    ++g_failures;
    std::printf("FAIL: %s (did not throw)\n", what.c_str());
}

bool tables_equal(const ToneTables &a, const ToneTables &b) {
    return std::memcmp(a.t1.data(), b.t1.data(), sizeof a.t1) == 0 &&
           std::memcmp(a.t2.data(), b.t2.data(), sizeof a.t2) == 0 &&
           std::memcmp(a.t3.data(), b.t3.data(), sizeof a.t3) == 0 &&
           std::memcmp(&a.constants, &b.constants, sizeof(ToneConstants)) == 0;
}

FrameMetadata base_frame() {
    FrameMetadata f;
    f.frame_index = 0;
    f.has_dm = true;
    f.has_l1 = true;
    f.has_l5 = true;
    f.l1_min_pq = 0;
    f.l1_avg_pq = 1000;
    f.l1_max_pq = 3079;
    f.source_min_pq = 7;
    f.source_max_pq = 3079;
    f.l5 = L5ActiveArea{0, 1080, 0, 1920};
    return f;
}

void add_2081(FrameMetadata &f, std::uint16_t slope = 2048, std::uint16_t offset = 2048,
              std::uint16_t power = 2048, std::uint16_t sat = 2048,
              std::uint16_t chroma = 2048, std::int32_t ms = 2048) {
    L2Block b;
    b.target_max_pq = 2081;
    b.trim_slope = slope;
    b.trim_offset = offset;
    b.trim_power = power;
    b.trim_chroma_weight = chroma;
    b.trim_saturation_gain = sat;
    b.ms_weight = ms;
    f.l2_blocks.push_back(b);
}

// ---------------------------------------------------------------------------

void test_basic_and_key_scope() {
    ToneCache cache;
    check(cache.capacity_bytes() == kDefaultToneCachePayloadBytes, "default capacity 32 MiB");
    check(kDefaultToneCachePayloadBytes == std::size_t{32} * 1024 * 1024, "32 MiB constant");

    FrameMetadata local_neutral = base_frame();  // no L2 block at all
    FrameMetadata explicit_neutral = base_frame();
    add_2081(explicit_neutral, 2048, 2048, 2048, 2048, 1234, 999);

    auto p1 = cache.get(local_neutral);
    check(p1 != nullptr, "get returns non-null");
    check(cache.size() == 1, "one entry cached");
    check(cache.payload_bytes() == sizeof(ToneTables), "payload is sizeof(ToneTables)");
    check(tables_equal(*p1, build_tone_tables(local_neutral)), "cached tables match direct build");

    auto p2 = cache.get(explicit_neutral);
    check(p2 == p1, "local neutral and explicit neutral share key/pointer");
    check(cache.size() == 1, "still one entry after neutral alias");

    // A non-2081 L2 block is ignored by select_trims and must not affect the key.
    FrameMetadata other_l2 = base_frame();
    L2Block other;
    other.target_max_pq = 1000;
    other.trim_slope = 1500;
    other.trim_offset = 1700;
    other_l2.l2_blocks.push_back(other);
    auto p3 = cache.get(other_l2);
    check(p3 == p1, "non-2081 L2 block does not change key");

    // Matrix coefficients, input bias and L5 are caller-owned per-frame state.
    FrameMetadata renderer_state = base_frame();
    renderer_state.l5 = L5ActiveArea{4, 1076, 8, 1912};
    renderer_state.ycc_to_rgb_coef[0] = 123;
    renderer_state.ycc_to_rgb_offset[0] = 999999;
    renderer_state.rgb_to_lms_coef[3] = -321;
    auto p4 = cache.get(renderer_state);
    check(p4 == p1, "matrix/bias/L5 are not part of the key");

    // L1 and source PQ endpoints are part of the key.
    FrameMetadata l1_changed = base_frame();
    l1_changed.l1_avg_pq = 1500;
    auto p5 = cache.get(l1_changed);
    check(p5 != p1, "L1 change misses");
    check(tables_equal(*p5, build_tone_tables(l1_changed)), "L1 variant matches direct build");

    FrameMetadata src_changed = base_frame();
    src_changed.source_max_pq = 3000;
    auto p6 = cache.get(src_changed);
    check(p6 != p1 && p6 != p5, "source PQ change misses");
    check(tables_equal(*p6, build_tone_tables(src_changed)), "source variant matches direct build");

    check(cache.size() == 3, "three distinct keys cached");
    check(cache.payload_bytes() == 3 * sizeof(ToneTables), "payload accounting exact");
}

void test_saturation_only_change() {
    ToneCache cache;
    FrameMetadata a = base_frame();
    add_2081(a, 2100, 2048, 2100, 2048);
    FrameMetadata b = base_frame();
    add_2081(b, 2100, 2048, 2100, 2300);  // only saturation_gain differs

    auto pa = cache.get(a);
    auto pb = cache.get(b);
    check(pa != pb, "saturation-only change is a distinct key");
    check(cache.size() == 2, "both saturation variants cached");
    check(pa->constants.sat_gain != pb->constants.sat_gain, "sat_gain constant differs");
    check(tables_equal(*pa, build_tone_tables(a)), "sat A matches direct build");
    check(tables_equal(*pb, build_tone_tables(b)), "sat B matches direct build");

    FrameMetadata c = base_frame();
    add_2081(c, 2101, 2048, 2100, 2048);  // only slope differs
    auto pc = cache.get(c);
    check(pc != pa && pc != pb, "slope-only change is a distinct key");

    FrameMetadata d = base_frame();
    add_2081(d, 2100, 2048, 2100, 2048, 777, -5);  // unused fields differ
    auto pd = cache.get(d);
    check(pd == pa, "unused chroma_weight/ms_weight do not change key");
}


void test_no_l5_effective_offset_cache_isolation() {
    ToneCache cache;
    FrameMetadata raw = base_frame();
    add_2081(raw, 3000, 2500, 2000, 2500);
    raw.has_l5 = true;
    raw.l5 = L5ActiveArea{0, 0, 0, 0};

    FrameMetadata no_l5 = raw;
    no_l5.has_l5 = false;

    const ToneCache::Key k_l5 = ToneCache::make_key(raw);
    const ToneCache::Key k_no = ToneCache::make_key(no_l5);
    check(k_l5.trim_offset == 2500, "cache key keeps raw positive offset with L5");
    check(k_no.trim_offset == 2048, "cache key clamps positive offset without L5");
    check(!(k_l5 == k_no), "cache key differs for same raw L2 with/without L5");
    check(raw.l2_blocks[0].trim_offset == 2500 && no_l5.l2_blocks[0].trim_offset == 2500,
          "cache key extraction leaves raw L2 unchanged");

    auto p_l5 = cache.get(raw);
    auto p_no = cache.get(no_l5);
    check(p_l5 != p_no, "same raw L2 with/without L5 are isolated cache entries");
    check(cache.size() == 2 && cache.payload_bytes() == 2 * sizeof(ToneTables),
          "both L5/no-L5 variants cached separately");
    check(tables_equal(*p_l5, build_tone_tables(raw)), "L5 variant matches direct build");
    check(tables_equal(*p_no, build_tone_tables(no_l5)), "no-L5 variant matches direct build");
    check(!tables_equal(*p_l5, *p_no), "L5/no-L5 tables differ for positive offset");
    check(raw.has_l5 && raw.l5.offset_top == 0 && raw.l5.offset_bottom == 0 &&
              raw.l5.offset_left == 0 && raw.l5.offset_right == 0 &&
              raw.l2_blocks[0].trim_offset == 2500 && !no_l5.has_l5 &&
              no_l5.l2_blocks[0].trim_offset == 2500,
          "cache get/make_key leaves raw frame unchanged");

    // no-L5 raw 2500 shares effective key with explicit L5 2048.
    FrameMetadata l5_2048 = raw;
    l5_2048.l2_blocks[0].trim_offset = 2048;
    auto p_2048 = cache.get(l5_2048);
    check(p_2048 == p_no, "effective 2048 shares cache entry regardless of L5");
    check(cache.size() == 2, "effective-key alias does not add an entry");

    // Has -> no-L5 -> has returns to the original pointer.
    auto p_back = cache.get(raw);
    check(p_back == p_l5, "has->no->has returns to original cache entry");
    check(cache.size() == 2, "has->no->has keeps two effective keys");

    // Negative offset (raw < 2048) is identical with and without L5.
    FrameMetadata neg = raw;
    neg.l2_blocks[0].trim_offset = 1500;
    FrameMetadata neg_no = neg;
    neg_no.has_l5 = false;
    const ToneCache::Key kn1 = ToneCache::make_key(neg);
    const ToneCache::Key kn2 = ToneCache::make_key(neg_no);
    check(kn1.trim_offset == 1500 && kn2.trim_offset == 1500,
          "negative offset unchanged with/without L5");
    check(kn1 == kn2, "negative offset key identical with/without L5");
    auto pn1 = cache.get(neg);
    auto pn2 = cache.get(neg_no);
    check(pn1 == pn2, "negative offset shares cache entry with/without L5");
    check(cache.size() == 3, "negative-offset entry adds one key");
    check(neg.l2_blocks[0].trim_offset == 1500 && neg_no.l2_blocks[0].trim_offset == 1500,
          "negative raw offsets unchanged");

    // Explicit all-zero L5 with raw 2500 stays distinct from no-L5.
    FrameMetadata l5z = raw;
    l5z.has_l5 = true;
    l5z.l5 = L5ActiveArea{0, 0, 0, 0};
    auto p_l5z = cache.get(l5z);
    check(p_l5z == p_l5, "explicit zero L5 uses raw positive offset entry");
}

void test_exceptions() {
    ToneCache cache;
    FrameMetadata good = base_frame();
    auto pg = cache.get(good);
    check(cache.size() == 1, "good entry cached");

    FrameMetadata dup = base_frame();
    add_2081(dup);
    add_2081(dup);
    check_throws([&] { (void)cache.get(dup); }, "duplicate 2081 throws", "duplicate");
    check(cache.size() == 1, "duplicate failure leaves cache unchanged");

    FrameMetadata bad = base_frame();
    bad.source_min_pq = 3000;
    bad.source_max_pq = 100;
    check_throws([&] { (void)cache.get(bad); }, "invalid source PQ throws", "source_min_pq");
    check(cache.size() == 1, "failed build leaves no entry");
    check(cache.payload_bytes() == sizeof(ToneTables), "payload unchanged after failure");

    check_throws([&] { (void)cache.get(bad); }, "repeated failure still throws", "source_min_pq");
    check(cache.size() == 1, "no negative cache entry");

    FrameMetadata good_again = base_frame();
    good_again.frame_index = 42;
    auto pg2 = cache.get(good_again);
    check(pg2 == pg, "cache healthy after exceptions");

    FrameMetadata fixed = base_frame();
    fixed.l1_avg_pq = 1200;
    auto pf = cache.get(fixed);
    check(pf != nullptr && tables_equal(*pf, build_tone_tables(fixed)),
          "valid frame builds after failures");
    check(cache.size() == 2, "only valid entries cached");
}

void test_multi_clip() {
    ToneCache clip_a;
    ToneCache clip_b;
    FrameMetadata f = base_frame();
    auto pa = clip_a.get(f);
    auto pb = clip_b.get(f);
    check(pa != pb, "separate clips have independent cache entries");
    check(tables_equal(*pa, *pb), "same frame gives equal table contents in both clips");
    check(clip_a.size() == 1 && clip_b.size() == 1, "each clip holds its own entry");

    clip_a.clear();
    check(clip_a.size() == 0 && clip_a.payload_bytes() == 0, "clip A cleared");
    check(clip_b.size() == 1, "clip B unaffected by clip A clear");
    auto pb2 = clip_b.get(f);
    check(pb2 == pb, "clip B still hits after clip A clear");

    clip_b.set_capacity(sizeof(ToneTables));
    check(clip_b.size() == 1 && clip_b.payload_bytes() <= clip_b.capacity_bytes(),
          "capacity applied to clip B independently");
    check(clip_a.capacity_bytes() == kDefaultToneCachePayloadBytes, "clip A capacity untouched");
}

void test_capacity_eviction() {
    const std::size_t unit = sizeof(ToneTables);
    ToneCache cache(2 * unit);
    check(cache.capacity_bytes() == 2 * unit, "explicit capacity stored");

    auto make = [](int i) {
        FrameMetadata f = base_frame();
        f.l1_avg_pq = static_cast<std::uint16_t>(900 + i * 17);
        return f;
    };
    const FrameMetadata f0 = make(0), f1 = make(1), f2 = make(2), f3 = make(3);

    auto p0 = cache.get(f0);
    auto p1 = cache.get(f1);
    check(cache.size() == 2 && cache.payload_bytes() == 2 * unit, "two entries fill capacity");

    auto p0b = cache.get(f0);  // touch f0; f1 becomes LRU
    check(p0b == p0, "hit returns same pointer");

    auto p2 = cache.get(f2);  // evicts f1
    check(cache.size() == 2 && cache.payload_bytes() == 2 * unit, "eviction keeps payload at cap");

    auto p0c = cache.get(f0);
    check(p0c == p0, "recently used entry retained");
    auto p1b = cache.get(f1);  // evicts f2
    check(p1b != p1, "evicted entry rebuilt on next request");
    check(tables_equal(*p1, *p1b), "rebuilt table identical to evicted one");

    // p2 is now evicted from the cache but the caller's pointer stays valid.
    const ToneTables before = *p2;
    check(tables_equal(*p2, before), "in-use pointer unchanged after eviction");
    check(tables_equal(*p2, build_tone_tables(f2)), "in-use pointer contents still correct");

    (void)cache.get(f3);  // evicts f0 (LRU order [f1, f0] -> insert f3)
    check(tables_equal(*p0, build_tone_tables(f0)), "p0 still valid after eviction");
    auto p0d = cache.get(f0);
    check(p0d != p0, "p0 was evicted as LRU");

    // Capacity smaller than one table: builds but caches nothing.
    ToneCache tiny(unit - 1);
    auto pt = tiny.get(f0);
    check(pt != nullptr && tables_equal(*pt, build_tone_tables(f0)),
          "tiny capacity still returns correct tables");
    check(tiny.size() == 0 && tiny.payload_bytes() == 0, "tiny capacity caches nothing");

    tiny.set_capacity(0);
    auto pt2 = tiny.get(f1);
    check(pt2 != nullptr && tiny.size() == 0, "zero capacity builds without caching");

    // Growing and shrinking capacity.
    ToneCache grow(unit);
    (void)grow.get(f0);
    (void)grow.get(f1);
    check(grow.size() == 1, "unit capacity holds one entry");
    grow.set_capacity(2 * unit);
    (void)grow.get(f0);
    (void)grow.get(f1);
    check(grow.size() == 2, "grown capacity holds two entries");
    grow.set_capacity(unit);
    check(grow.size() == 1 && grow.payload_bytes() == unit, "shrink evicts LRU to fit");
}

void test_fp_env() {
    FrameMetadata f = base_frame();
    add_2081(f, 2200, 2000, 2100, 2300);
    const ToneTables ref = build_tone_tables(f);  // built under normal environment

    std::fenv_t saved_env;
    std::fegetenv(&saved_env);
#if DVT_TEST_HAS_MXCSR
    const std::uint32_t saved_mxcsr = _mm_getcsr();

    std::fesetround(FE_TOWARDZERO);
    const std::uint32_t weird = (_mm_getcsr() & ~0x6000u) | 0x6000u | 0x8000u | 0x0040u;
    _mm_setcsr(weird);
    check(std::fegetround() == FE_TOWARDZERO, "setup: x87 round toward zero");
    check((_mm_getcsr() & 0x8040u) == 0x8040u, "setup: FTZ/DAZ enabled");

    {
        ScopedFpEnv guard;
        check(std::fegetround() == FE_TONEAREST, "guard sets round-to-nearest-even");
        const std::uint32_t csr = _mm_getcsr();
        check((csr & 0x8040u) == 0, "guard clears FTZ/DAZ");
        check((csr & 0x6000u) == 0, "guard clears MXCSR rounding bits");
    }
    check(std::fegetround() == FE_TOWARDZERO, "guard restores x87 rounding");
    check(_mm_getcsr() == weird, "guard restores MXCSR exactly");

    bool caught = false;
    try {
        ScopedFpEnv guard;
        throw std::runtime_error("boom");
    } catch (const std::runtime_error &) {
        caught = true;
    }
    check(caught, "exception inside guard propagated");
    check(std::fegetround() == FE_TOWARDZERO && _mm_getcsr() == weird,
          "guard restores environment on exception");

    ToneCache cache;
    auto p = cache.get(f);
    check(tables_equal(*p, ref), "build under hostile FP env matches normal build bitwise");
    check(std::fegetround() == FE_TOWARDZERO, "cache get restores x87 rounding");
    check(_mm_getcsr() == weird, "cache get restores MXCSR");

    FrameMetadata bad = base_frame();
    bad.source_min_pq = 3000;
    bad.source_max_pq = 100;
    check_throws([&] { (void)cache.get(bad); }, "hostile env failure throws", "source_min_pq");
    check(std::fegetround() == FE_TOWARDZERO && _mm_getcsr() == weird,
          "cache get restores environment after exception");

    std::fesetenv(&saved_env);
    _mm_setcsr(saved_mxcsr);
#else
    (void)ref;
    std::fesetenv(&saved_env);
#endif
}

void test_concurrency() {
    std::vector<FrameMetadata> frames;
    for (int i = 0; i < 6; ++i) {
        FrameMetadata f = base_frame();
        f.frame_index = static_cast<std::uint32_t>(i);
        f.l1_avg_pq = static_cast<std::uint16_t>(800 + i * 100);
        if (i % 2) add_2081(f, 2100 + i, 2048, 2100, 2200 + i);
        frames.push_back(f);
    }
    std::vector<ToneTables> refs;
    for (const auto &f : frames) refs.push_back(build_tone_tables(f));

    constexpr int kThreads = 8;
    ToneCache cache;
    std::atomic<int> ready{0};
    std::atomic<bool> go{false};
    std::atomic<int> mismatches{0};
    std::vector<std::thread> threads;
    for (int t = 0; t < kThreads; ++t) {
        threads.emplace_back([&, t]() {
            ready.fetch_add(1);
            while (!go.load(std::memory_order_acquire)) {
            }
            for (int iter = 0; iter < 300; ++iter) {
                for (int j = 0; j < static_cast<int>(frames.size()); ++j) {
                    const int idx = (j * 5 + t * 3 + iter) % static_cast<int>(frames.size());
                    auto p = cache.get(frames[idx]);
                    if (!p || !tables_equal(*p, refs[idx])) mismatches.fetch_add(1);
                }
            }
        });
    }
    while (ready.load() != kThreads) {
    }
    go.store(true, std::memory_order_release);
    for (auto &th : threads) th.join();
    check(mismatches.load() == 0, "out-of-order concurrent requests match reference");
    check(cache.size() == frames.size(), "one entry per distinct key");
    check(cache.payload_bytes() == cache.size() * sizeof(ToneTables),
          "payload accounting consistent after concurrency");

    // Concurrent same-key requests must share a single built table.
    ToneCache dedup;
    FrameMetadata shared = base_frame();
    shared.l1_avg_pq = 1300;
    std::atomic<int> ready2{0};
    std::atomic<bool> go2{false};
    std::vector<const ToneTables *> ptrs(kThreads, nullptr);
    threads.clear();
    for (int t = 0; t < kThreads; ++t) {
        threads.emplace_back([&, t]() {
            ready2.fetch_add(1);
            while (!go2.load(std::memory_order_acquire)) {
            }
            ptrs[t] = dedup.get(shared).get();
        });
    }
    while (ready2.load() != kThreads) {
    }
    go2.store(true, std::memory_order_release);
    for (auto &th : threads) th.join();
    bool all_same = ptrs[0] != nullptr;
    for (int t = 1; t < kThreads; ++t) all_same = all_same && (ptrs[t] == ptrs[0]);
    check(all_same, "concurrent same-key requests share one built table");
    check(dedup.size() == 1, "one cache entry after concurrent same-key requests");

    // Concurrent failures all surface the same error and leave no entry.
    ToneCache failcache;
    FrameMetadata bad = base_frame();
    bad.source_min_pq = 3000;
    bad.source_max_pq = 100;
    std::atomic<int> ready3{0};
    std::atomic<bool> go3{false};
    std::vector<int> ok(kThreads, 0);
    threads.clear();
    for (int t = 0; t < kThreads; ++t) {
        threads.emplace_back([&, t]() {
            ready3.fetch_add(1);
            while (!go3.load(std::memory_order_acquire)) {
            }
            try {
                (void)failcache.get(bad);
            } catch (const std::invalid_argument &) {
                ok[t] = 1;
            } catch (...) {
                ok[t] = -1;
            }
        });
    }
    while (ready3.load() != kThreads) {
    }
    go3.store(true, std::memory_order_release);
    for (auto &th : threads) th.join();
    bool all_threw = true;
    for (int v : ok) all_threw = all_threw && (v == 1);
    check(all_threw, "concurrent failing requests all receive invalid_argument");
    check(failcache.size() == 0 && failcache.payload_bytes() == 0,
          "concurrent failure leaves no cache entry");
}

}  // namespace

int main() {
    test_basic_and_key_scope();
    test_saturation_only_change();
    test_no_l5_effective_offset_cache_isolation();
    test_exceptions();
    test_multi_clip();
    test_capacity_eviction();
    test_fp_env();
    test_concurrency();
    std::printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures == 0 ? 0 : 1;
}
