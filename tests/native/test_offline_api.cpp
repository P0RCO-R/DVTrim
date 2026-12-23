// DVTrim 1.2.0 offline tests: C ABI (dvt_create / dvt_create_ex / dvt_render),
// engine dispatch, warning modes and short-RPU behaviour.
//
// Links the production shared library (full build only).  RPU files are the
// small P1-B2b corpus files in tests/native/data/rpu/.

#include "cm29_api.h"

#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#ifndef DVTRIM_TEST_DATA_DIR
#error "DVTRIM_TEST_DATA_DIR must be defined"
#endif

namespace {

int g_failures = 0;

void expect(bool ok, const std::string &what) {
    if (!ok) {
        ++g_failures;
        std::cout << "FAIL: " << what << "\n";
    }
}

struct Collector {
    std::vector<dvt_warning_event> events;
    std::vector<std::string> messages;
};

void collect_cb(void *user, const dvt_warning_event *ev) {
    auto *c = static_cast<Collector *>(user);
    c->events.push_back(*ev);
    c->messages.push_back(ev->message != nullptr ? ev->message : "");
}

void throwing_cb(void *, const dvt_warning_event *) {
    throw std::runtime_error("callback exception");
}

struct LegacyWarning {
    bool called = false;
    dvt_warning w{};
    std::string message;
};

void legacy_cb(void *user, const dvt_warning *w) {
    auto *c = static_cast<LegacyWarning *>(user);
    c->called = true;
    c->w = *w;
    c->message = w->message != nullptr ? w->message : "";
}

dvt_create_opts make_opts(std::uint32_t engine, std::uint32_t mode) {
    dvt_create_opts o{};
    o.struct_size = sizeof(o);
    o.engine = engine;
    o.warning_mode = mode;
    return o;
}

std::string data_file(const char *rel) {
    return std::string(DVTRIM_TEST_DATA_DIR) + "/" + rel;
}

struct YuvFrame {
    std::vector<std::uint16_t> y, u, v;
    dvt_frame_input in{};
    dvt_frame_output out{};
};

YuvFrame make_yuv(std::uint32_t w, std::uint32_t h) {
    YuvFrame f;
    const std::size_t cw = w / 2, ch = h / 2;
    f.y.assign(w * h, 0);
    f.u.assign(cw * ch, 0);
    f.v.assign(cw * ch, 0);
    for (std::size_t i = 0; i < f.y.size(); ++i) f.y[i] = static_cast<std::uint16_t>(64 + (i * 97) % 3000);
    for (std::size_t i = 0; i < f.u.size(); ++i) f.u[i] = static_cast<std::uint16_t>(512 + (i * 53) % 400);
    for (std::size_t i = 0; i < f.v.size(); ++i) f.v[i] = static_cast<std::uint16_t>(512 + (i * 71) % 400);
    f.in.y = f.y.data();
    f.in.u = f.u.data();
    f.in.v = f.v.data();
    f.in.y_stride = w * 2;
    f.in.u_stride = cw * 2;
    f.in.v_stride = cw * 2;
    f.out.y = f.y.data();
    f.out.u = f.u.data();
    f.out.v = f.v.data();
    f.out.y_stride = w * 2;
    f.out.u_stride = cw * 2;
    f.out.v_stride = cw * 2;
    return f;
}

bool low6_zero(const YuvFrame &f) {
    for (std::uint16_t v : f.y) {
        if ((v & 0x3Fu) != 0) return false;
    }
    for (std::uint16_t v : f.u) {
        if ((v & 0x3Fu) != 0) return false;
    }
    for (std::uint16_t v : f.v) {
        if ((v & 0x3Fu) != 0) return false;
    }
    return true;
}

}  // namespace

int main() {
    expect(std::string(dvt_version()) == "1.2.0", "dvt_version() is 1.2.0");

    const std::string rpu_l2 = data_file("rpu/rv_l2_allfields.rpu");
    const std::string rpu_l8 = data_file("rpu/rv_l8_order_t49_t28_t1.rpu");
    const std::string rpu_unknown = data_file("rpu/rv_l2_t42_l8_t1.rpu");
    const std::string rpu_shot2 = data_file("rpu/rv_shot2_l8_t28.rpu");

    // ---- dvt_create: default offline engine + old short-RPU callback --------
    {
        dvt_clip *clip = nullptr;
        char err[512];
        LegacyWarning lw;
        int rc = dvt_create(rpu_l2.c_str(), 3, &legacy_cb, &lw, &clip, err, sizeof err);
        expect(rc == DVT_OK && clip != nullptr, "dvt_create short RPU ok");
        expect(lw.called, "legacy callback invoked");
        expect(lw.w.video_frames == 3 && lw.w.rpu_frames == 1 && lw.w.padded_frames == 2,
               "legacy short RPU fields");
        expect(lw.message ==
                   "RPU shorter than video: video frames=3, RPU frames=1, padded frames=2",
               "legacy short RPU message text");
        // render with a real frame
        YuvFrame f = make_yuv(8, 4);
        rc = dvt_render(clip, 0, 8, 4, &f.in, &f.out, nullptr, err, sizeof err);
        expect(rc == DVT_OK, std::string("dvt_render offline ok: ") + err);
        expect(low6_zero(f), "dvt_render offline output low 6 bits zero");
        dvt_destroy(clip);
    }

    // ---- dvt_create: no warning when frames match ----------------------------
    {
        dvt_clip *clip = nullptr;
        char err[512];
        LegacyWarning lw;
        int rc = dvt_create(rpu_l2.c_str(), 1, &legacy_cb, &lw, &clip, err, sizeof err);
        expect(rc == DVT_OK && !lw.called, "dvt_create no short-RPU callback when frames match");
        dvt_destroy(clip);
    }

    // ---- dvt_create_ex: metadata warnings ------------------------------------
    {
        Collector c;
        dvt_clip *clip = nullptr;
        char err[512];
        int rc = dvt_create_ex(rpu_l8.c_str(), 1, nullptr, &collect_cb, &c, &clip, err,
                               sizeof err);
        expect(rc == DVT_OK, std::string("create_ex l8 ok: ") + err);
        expect(c.events.size() == 2, "l8 aggregate has 2 events");
        if (c.events.size() == 2) {
            expect(c.events[0].code == DVT_WARN_L8_FALLBACK, "event 0 code 6");
            expect(c.events[1].code == DVT_WARN_L8_MULTIPLE, "event 1 code 8");
            expect(c.events[1].block_count == 3, "L8_MULTIPLE block_count 3");
        }
        dvt_destroy(clip);
    }
    {
        Collector c;
        dvt_clip *clip = nullptr;
        char err[512];
        int rc = dvt_create_ex(rpu_unknown.c_str(), 1, nullptr, &collect_cb, &c, &clip, err,
                               sizeof err);
        expect(rc == DVT_OK, "create_ex unknown target ok");
        expect(c.events.size() == 1 && c.events[0].code == DVT_WARN_L2_UNKNOWN_TARGET,
               "unknown target aggregate code 10");
        dvt_destroy(clip);
    }
    {
        // Per-frame + verbose: rv_l2_t42_l8_t1 -> codes 10 and 12.
        Collector c;
        dvt_clip *clip = nullptr;
        char err[512];
        dvt_create_opts o = make_opts(DVT_ENGINE_CM_OFFLINE,
                                      DVT_WARN_MODE_PER_FRAME | DVT_WARN_MODE_VERBOSE);
        int rc = dvt_create_ex(rpu_unknown.c_str(), 1, &o, &collect_cb, &c, &clip, err,
                               sizeof err);
        expect(rc == DVT_OK, "create_ex per-frame+verbose ok");
        expect(c.events.size() == 2 && c.events[0].code == DVT_WARN_L2_UNKNOWN_TARGET &&
                   c.events[1].code == DVT_WARN_L8_IGNORED_BY_L2,
               "per-frame+verbose codes 10,12");
        dvt_destroy(clip);
    }
    {
        // NONE suppresses everything, including SHORT_RPU.
        Collector c;
        dvt_clip *clip = nullptr;
        char err[512];
        dvt_create_opts o = make_opts(DVT_ENGINE_CM_OFFLINE, DVT_WARN_MODE_NONE);
        int rc = dvt_create_ex(rpu_l8.c_str(), 3, &o, &collect_cb, &c, &clip, err, sizeof err);
        expect(rc == DVT_OK && c.events.empty(), "warning_mode NONE suppresses all events");
        dvt_destroy(clip);
    }
    {
        // Short RPU in per-frame mode stays one clip-level event.
        Collector c;
        dvt_clip *clip = nullptr;
        char err[512];
        dvt_create_opts o = make_opts(DVT_ENGINE_CM_OFFLINE, DVT_WARN_MODE_PER_FRAME);
        int rc = dvt_create_ex(rpu_l2.c_str(), 3, &o, &collect_cb, &c, &clip, err, sizeof err);
        expect(rc == DVT_OK, "create_ex short RPU per-frame ok");
        bool found = false;
        for (const auto &ev : c.events) {
            if (ev.code == DVT_WARN_SHORT_RPU) {
                found = true;
                expect(ev.count == 2 && ev.frame_index == 1 && ev.frame_end == 2 &&
                           ev.value0 == 3 && ev.value1 == 1 && ev.value2 == 2,
                       "SHORT_RPU per-frame fields");
            }
        }
        expect(found, "SHORT_RPU delivered in per-frame mode");
        dvt_destroy(clip);
    }
    {
        // Aggregate SHORT_RPU: one event, count = padded frames.
        Collector c;
        dvt_clip *clip = nullptr;
        char err[512];
        int rc = dvt_create_ex(rpu_l2.c_str(), 3, nullptr, &collect_cb, &c, &clip, err,
                               sizeof err);
        expect(rc == DVT_OK && c.events.size() == 1 &&
                   c.events[0].code == DVT_WARN_SHORT_RPU && c.events[0].count == 2,
               "aggregate SHORT_RPU one event count 2");
        dvt_destroy(clip);
    }
    {
        // Two-frame RPU: aggregate L8 TID28 fallback over 2 frames.
        Collector c;
        dvt_clip *clip = nullptr;
        char err[512];
        int rc = dvt_create_ex(rpu_shot2.c_str(), 2, nullptr, &collect_cb, &c, &clip, err,
                               sizeof err);
        expect(rc == DVT_OK, "create_ex shot2 ok");
        expect(c.events.size() == 2, "shot2 aggregate 2 events");
        if (c.events.size() == 2) {
            expect(c.events[0].code == DVT_WARN_L8_TID_FALLBACK && c.events[0].count == 2 &&
                       c.events[0].tid == 28 && c.events[0].frame_index == 0 &&
                       c.events[0].frame_end == 1,
                   "L8_TID_FALLBACK aggregate fields");
            expect(c.events[1].code == DVT_WARN_L8_FALLBACK && c.events[1].count == 2,
                   "L8_FALLBACK aggregate fields");
        }
        dvt_destroy(clip);
    }

    // ---- DEE engine via dvt_create_ex: only SHORT_RPU ------------------------
    {
        Collector c;
        dvt_clip *clip = nullptr;
        char err[512];
        dvt_create_opts o = make_opts(DVT_ENGINE_DEE, 0);
        int rc = dvt_create_ex(rpu_l2.c_str(), 1, &o, &collect_cb, &c, &clip, err, sizeof err);
        expect(rc == DVT_OK, std::string("create_ex DEE ok: ") + err);
        expect(c.events.empty(), "DEE engine emits no metadata warnings");
        if (clip != nullptr) {
            YuvFrame f = make_yuv(8, 4);
            rc = dvt_render(clip, 0, 8, 4, &f.in, &f.out, nullptr, err, sizeof err);
            expect(rc == DVT_OK, std::string("DEE render ok: ") + err);
            expect(low6_zero(f), "DEE render low 6 bits zero");
        }
        dvt_destroy(clip);
    }
    {
        Collector c;
        dvt_clip *clip = nullptr;
        char err[512];
        dvt_create_opts o = make_opts(DVT_ENGINE_DEE, 0);
        int rc = dvt_create_ex(rpu_l2.c_str(), 3, &o, &collect_cb, &c, &clip, err, sizeof err);
        expect(rc == DVT_OK && c.events.size() == 1 &&
                   c.events[0].code == DVT_WARN_SHORT_RPU && c.events[0].count == 2,
               "DEE engine short-RPU event");
        dvt_destroy(clip);
    }

    // ---- callback exceptions are swallowed -----------------------------------
    {
        dvt_clip *clip = nullptr;
        char err[512];
        int rc = dvt_create_ex(rpu_l8.c_str(), 1, nullptr, &throwing_cb, nullptr, &clip, err,
                               sizeof err);
        expect(rc == DVT_OK && clip != nullptr, "throwing callback swallowed, create succeeds");
        dvt_destroy(clip);
    }

    // ---- error mapping --------------------------------------------------------
    {
        char err[512];
        dvt_clip *clip = reinterpret_cast<dvt_clip *>(0x1);
        int rc = dvt_create_ex(nullptr, 1, nullptr, nullptr, nullptr, &clip, err, sizeof err);
        expect(rc == DVT_E_ARG && clip == nullptr, "create_ex null path -> E_ARG");
        expect(std::string(err) == "dvt_create_ex: RPU path is null or empty",
               "null path message");
        rc = dvt_create_ex(rpu_l2.c_str(), 0, nullptr, nullptr, nullptr, &clip, err, sizeof err);
        expect(rc == DVT_E_ARG, "create_ex video_frames=0 -> E_ARG");
        rc = dvt_create_ex(rpu_l2.c_str(), 1, nullptr, nullptr, nullptr, nullptr, err,
                           sizeof err);
        expect(rc == DVT_E_ARG, "create_ex null out_clip -> E_ARG");
        dvt_create_opts bad = make_opts(7, 0);
        rc = dvt_create_ex(rpu_l2.c_str(), 1, &bad, nullptr, nullptr, &clip, err, sizeof err);
        expect(rc == DVT_E_ARG, "create_ex unknown engine -> E_ARG");
        bad = make_opts(DVT_ENGINE_CM_OFFLINE, DVT_WARN_MODE_PER_FRAME | DVT_WARN_MODE_NONE);
        rc = dvt_create_ex(rpu_l2.c_str(), 1, &bad, nullptr, nullptr, &clip, err, sizeof err);
        expect(rc == DVT_E_ARG, "create_ex PER_FRAME|NONE -> E_ARG");
        bad = make_opts(DVT_ENGINE_CM_OFFLINE, 8);
        rc = dvt_create_ex(rpu_l2.c_str(), 1, &bad, nullptr, nullptr, &clip, err, sizeof err);
        expect(rc == DVT_E_ARG, "create_ex unknown warning_mode bit -> E_ARG");
        bad = make_opts(DVT_ENGINE_CM_OFFLINE, 0);
        bad.reserved[1] = 1;
        rc = dvt_create_ex(rpu_l2.c_str(), 1, &bad, nullptr, nullptr, &clip, err, sizeof err);
        expect(rc == DVT_E_ARG, "create_ex non-zero reserved -> E_ARG");
        bad = make_opts(DVT_ENGINE_CM_OFFLINE, 0);
        bad.struct_size = 4;
        rc = dvt_create_ex(rpu_l2.c_str(), 1, &bad, nullptr, nullptr, &clip, err, sizeof err);
        expect(rc == DVT_E_ARG, "create_ex small struct_size -> E_ARG");
        rc = dvt_create_ex("/nonexistent/dvtrim_missing.rpu", 1, nullptr, nullptr, nullptr,
                           &clip, err, sizeof err);
        expect(rc == DVT_E_RPU, "create_ex missing file -> E_RPU");
        expect(std::string(err).rfind("dvt_create_ex: cannot open RPU file: ", 0) == 0,
               "create_ex missing file text");
        rc = dvt_create("/nonexistent/dvtrim_missing.rpu", 1, nullptr, nullptr, &clip, err,
                        sizeof err);
        expect(rc == DVT_E_RPU, "dvt_create missing file -> E_RPU");
        expect(std::string(err).rfind("dvt_create: cannot open RPU file: ", 0) == 0,
               "dvt_create missing file text");
    }

    // ---- render errors and frame index ---------------------------------------
    {
        dvt_clip *clip = nullptr;
        char err[512];
        int rc = dvt_create_ex(rpu_l2.c_str(), 1, nullptr, nullptr, nullptr, &clip, err,
                               sizeof err);
        expect(rc == DVT_OK, "create for render-error tests");
        YuvFrame f = make_yuv(8, 4);
        rc = dvt_render(clip, 5, 8, 4, &f.in, &f.out, nullptr, err, sizeof err);
        expect(rc == DVT_E_FRAME_INDEX, "render frame index out of range -> E_FRAME_INDEX");
        expect(std::string(err) == "frame 5: index out of range (video_frames=1)",
               "frame index error text");
        rc = dvt_render(nullptr, 0, 8, 4, &f.in, &f.out, nullptr, err, sizeof err);
        expect(rc == DVT_E_ARG, "render null clip -> E_ARG");
        rc = dvt_render(clip, 0, 8, 4, nullptr, &f.out, nullptr, err, sizeof err);
        expect(rc == DVT_E_ARG, "render null input -> E_ARG");
        dvt_render_opts ro{};
        ro.kernel = 1;
        rc = dvt_render(clip, 0, 8, 4, &f.in, &f.out, &ro, err, sizeof err);
        expect(rc == DVT_E_ARG, "render unsupported kernel -> E_ARG");
        ro = dvt_render_opts{};
        rc = dvt_render(clip, 0, 8, 4, &f.in, &f.out, &ro, err, sizeof err);
        expect(rc == DVT_OK, "render explicit scalar kernel ok");
        // odd dimensions are rejected by the offline frame validation
        YuvFrame odd = make_yuv(8, 4);
        rc = dvt_render(clip, 0, 7, 4, &odd.in, &odd.out, nullptr, err, sizeof err);
        expect(rc == DVT_E_RENDER, "render odd width -> E_RENDER");
        expect(std::string(err).rfind("frame 0: ", 0) == 0, "render error has frame prefix");
        dvt_destroy(clip);
    }

    // ---- default (AVX2) and scalar kernel render are bit-identical -----------
    {
        dvt_clip *clip = nullptr;
        char err[512];
        int rc = dvt_create_ex(rpu_l2.c_str(), 1, nullptr, nullptr, nullptr, &clip, err,
                               sizeof err);
        expect(rc == DVT_OK, "create for default/scalar kernel equality");
        if (clip != nullptr) {
            for (const std::uint32_t w : {8u, 16u, 34u}) {
                const std::uint32_t h = 8;
                YuvFrame a = make_yuv(w, h);
                YuvFrame b = make_yuv(w, h);
                rc = dvt_render(clip, 0, w, h, &a.in, &a.out, nullptr, err, sizeof err);
                expect(rc == DVT_OK, "default kernel render ok");
                dvt_render_opts ro{};
                rc = dvt_render(clip, 0, w, h, &b.in, &b.out, &ro, err, sizeof err);
                expect(rc == DVT_OK, "scalar kernel render ok");
                expect(a.y == b.y && a.u == b.u && a.v == b.v,
                       "default (AVX2) vs scalar C ABI output 0 LSB");
                expect(low6_zero(a), "default kernel output low 6 bits zero");
            }
            dvt_destroy(clip);
        }
    }

    // ---- concurrent renders on one clip --------------------------------------
    {
        dvt_clip *clip = nullptr;
        char err[512];
        int rc = dvt_create_ex(rpu_shot2.c_str(), 2, nullptr, nullptr, nullptr, &clip, err,
                               sizeof err);
        expect(rc == DVT_OK, "create for concurrency test");
        if (clip != nullptr) {
            YuvFrame ref = make_yuv(16, 8);
            rc = dvt_render(clip, 0, 16, 8, &ref.in, &ref.out, nullptr, err, sizeof err);
            expect(rc == DVT_OK, "concurrency reference render");
            const std::vector<std::uint16_t> ref_y = ref.y;
            const std::vector<std::uint16_t> ref_u = ref.u;
            const std::vector<std::uint16_t> ref_v = ref.v;
            std::atomic<int> mismatches{0};
            std::vector<std::thread> threads;
            for (int t = 0; t < 4; ++t) {
                threads.emplace_back([&]() {
                    for (int i = 0; i < 25; ++i) {
                        YuvFrame f = make_yuv(16, 8);
                        char local_err[256];
                        const int r = dvt_render(clip, 0, 16, 8, &f.in, &f.out, nullptr,
                                                 local_err, sizeof local_err);
                        if (r != DVT_OK || f.y != ref_y || f.u != ref_u || f.v != ref_v) {
                            mismatches.fetch_add(1);
                        }
                    }
                });
            }
            for (auto &th : threads) th.join();
            expect(mismatches.load() == 0, "concurrent renders match the reference");
        }
        dvt_destroy(clip);
    }

    if (g_failures == 0) {
        std::cout << "test_offline_api: PASS\n";
        return 0;
    }
    std::cout << "test_offline_api: " << g_failures << " failure(s)\n";
    return 1;
}
