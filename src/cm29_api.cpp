// DVTrim 1.2.0 native C ABI implementation.  See cm29_api.h.
//
// Engine dispatch:
//   * dvt_create()        -> cm_offline (CM 2.9 target 1), old dvt_warning
//                            callback (short RPU only, 1.1.0 message text).
//   * dvt_create_ex()     -> cm_offline or DEE (legacy 1.1.0 math), structured
//                            DVT_WARN_* events through dvt_warning_fn2.
//   * dvt_render()        -> per-clip engine dispatch.
//
// The offline clip is immutable after create: metadata, selected trims and
// both CM29Params (full and L5-bypass neutral) are precomputed, so concurrent
// dvt_render calls are safe.  Warnings are only produced inside create.

#include "cm29_api.h"

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <exception>
#include <filesystem>
#include <limits>
#include <memory>
#include <new>
#include <stdexcept>
#include <string>
#include <string_view>

#include "cm29_avx2.hpp"
#include "cm29_cache.hpp"
#include "cm29_frame.hpp"
#include "cm29_rpu.hpp"

#include "cm_offline_clip.hpp"
#include "cm_offline_frame.hpp"
#include "cm_offline_meta.hpp"
#include "cm_offline_warning.hpp"

namespace {

constexpr const char *kVersion = "1.2.0";

// Error formatting never allocates: these helpers are also called from catch
// blocks, including std::bad_alloc handlers, so they only write into the
// caller-provided buffer.
std::size_t append_text(char *buf, std::size_t cap, std::size_t pos,
                        std::string_view text) noexcept {
    if (buf == nullptr || cap == 0) return 0;
    const std::size_t limit = cap - 1;
    if (pos > limit) pos = limit;
    const std::size_t avail = limit - pos;
    const std::size_t n = (text.size() < avail) ? text.size() : avail;
    if (n > 0) std::memcpy(buf + pos, text.data(), n);
    pos += n;
    buf[pos] = '\0';
    return pos;
}

std::size_t append_u64(char *buf, std::size_t cap, std::size_t pos,
                       std::uint64_t value) noexcept {
    char digits[20];
    std::size_t count = 0;
    do {
        digits[count++] = static_cast<char>('0' + (value % 10));
        value /= 10;
    } while (value != 0);
    if (buf == nullptr || cap == 0) return 0;
    const std::size_t limit = cap - 1;
    if (pos > limit) pos = limit;
    for (std::size_t i = count; i > 0 && pos < limit; --i) {
        buf[pos++] = digits[i - 1];
    }
    buf[pos] = '\0';
    return pos;
}

void set_error(char *buf, std::size_t cap, std::string_view msg) noexcept {
    if (buf == nullptr || cap == 0) return;
    buf[0] = '\0';
    append_text(buf, cap, 0, msg);
}

void set_error_prefixed(char *buf, std::size_t cap, std::string_view prefix,
                        const char *detail) noexcept {
    if (buf == nullptr || cap == 0) return;
    buf[0] = '\0';
    const std::size_t pos = append_text(buf, cap, 0, prefix);
    if (detail != nullptr) append_text(buf, cap, pos, detail);
}

void set_error_frame_detail(char *buf, std::size_t cap, std::uint64_t frame_index,
                            const char *detail) noexcept {
    if (buf == nullptr || cap == 0) return;
    buf[0] = '\0';
    std::size_t pos = append_text(buf, cap, 0, "frame ");
    pos = append_u64(buf, cap, pos, frame_index);
    pos = append_text(buf, cap, pos, ": ");
    if (detail != nullptr) append_text(buf, cap, pos, detail);
}

void set_error_frame_range(char *buf, std::size_t cap, std::uint64_t frame_index,
                           std::uint64_t video_frames) noexcept {
    if (buf == nullptr || cap == 0) return;
    buf[0] = '\0';
    std::size_t pos = append_text(buf, cap, 0, "frame ");
    pos = append_u64(buf, cap, pos, frame_index);
    pos = append_text(buf, cap, pos, ": index out of range (video_frames=");
    pos = append_u64(buf, cap, pos, video_frames);
    append_text(buf, cap, pos, ")");
}

std::filesystem::path utf8_path(const char *rpu_path_utf8) {
    return std::filesystem::path(
        std::u8string(reinterpret_cast<const char8_t *>(rpu_path_utf8)));
}

}  // namespace

struct dvt_clip {
    dvt_engine engine = DVT_ENGINE_CM_OFFLINE;
    // Legacy DEE state (engine == DVT_ENGINE_DEE only).
    std::unique_ptr<dvtrim::cm29::ToneCache> dee_cache;
    dvtrim::cm29::RpuTimeline dee_timeline;
    // Offline state (engine == DVT_ENGINE_CM_OFFLINE only).
    std::unique_ptr<dvtrim::offline::OfflineClip> offline;
};

namespace {

// Builds an offline clip; throws std::runtime_error / std::bad_alloc.
std::unique_ptr<dvt_clip> make_offline_clip(const std::filesystem::path &path,
                                            std::uint64_t video_frames,
                                            const dvtrim::offline::OfflineTimelineOptions &options) {
    auto clip = std::make_unique<dvt_clip>();
    clip->engine = DVT_ENGINE_CM_OFFLINE;
    clip->offline = dvtrim::offline::create_offline_clip(path, video_frames, options);
    return clip;
}

// Builds a DEE clip (legacy 1.1.0 path); throws std::runtime_error.
std::unique_ptr<dvt_clip> make_dee_clip(const std::filesystem::path &path,
                                        std::uint64_t video_frames) {
    auto clip = std::make_unique<dvt_clip>();
    clip->engine = DVT_ENGINE_DEE;
    clip->dee_timeline = dvtrim::cm29::parse_rpu_file(path, static_cast<std::size_t>(video_frames));
    clip->dee_cache = std::make_unique<dvtrim::cm29::ToneCache>();
    return clip;
}

// Delivers the old dvt_warning short-RPU callback for the offline engine.
void dispatch_legacy_short_rpu(const dvtrim::offline::OfflineTimeline &tl,
                               dvt_warning_fn warn, void *warn_user) {
    if (warn == nullptr || !tl.has_short_rpu) return;
    std::string message;
    for (const dvtrim::offline::OfflineWarningEvent &ev : tl.warnings) {
        if (ev.code == DVT_WARN_SHORT_RPU) {
            message = ev.message;
            break;
        }
    }
    if (message.empty()) {
        message = "RPU shorter than video: video frames=" + std::to_string(tl.video_frames) +
                  ", RPU frames=" + std::to_string(tl.rpu_frames) +
                  ", padded frames=" + std::to_string(tl.short_rpu_padded_frames);
    }
    dvt_warning info{};
    info.video_frames = tl.video_frames;
    info.rpu_frames = tl.rpu_frames;
    info.padded_frames = tl.short_rpu_padded_frames;
    info.message = message.c_str();
    try {
        warn(warn_user, &info);
    } catch (...) {
        // Never let a caller exception cross the C ABI.
    }
}

// Delivers the DEE short-RPU event for dvt_create_ex(engine = DEE).  Metadata
// warnings are offline-only.  warning_mode NONE suppresses it.
void dispatch_dee_short_rpu(const dvtrim::cm29::RpuTimeline &tl, const dvt_create_opts *opts,
                            dvt_warning_fn2 warn, void *warn_user) {
    if (warn == nullptr || !tl.warning) return;
    if (opts != nullptr && (opts->warning_mode & DVT_WARN_MODE_NONE) != 0) return;
    const dvtrim::cm29::RpuWarning &w = *tl.warning;
    dvt_warning_event ev{};
    ev.code = DVT_WARN_SHORT_RPU;
    ev.frame_index = static_cast<std::uint64_t>(w.rpu_frames);
    ev.frame_end = static_cast<std::uint64_t>(w.video_frames - 1);
    ev.count = static_cast<std::uint64_t>(w.padded_frames);
    ev.value0 = static_cast<std::uint64_t>(w.video_frames);
    ev.value1 = static_cast<std::uint64_t>(w.rpu_frames);
    ev.value2 = static_cast<std::uint64_t>(w.padded_frames);
    ev.message = tl.message.c_str();
    try {
        warn(warn_user, &ev);
    } catch (...) {
        // Never let a caller exception cross the C ABI.
    }
}

}  // namespace

extern "C" DVT_API const char *dvt_version(void) {
    return kVersion;
}

extern "C" DVT_API int dvt_create(const char *rpu_path_utf8, std::uint64_t video_frames,
                                  dvt_warning_fn warn, void *warn_user,
                                  dvt_clip **out_clip, char *err_buf, std::size_t err_cap) {
    if (err_buf != nullptr && err_cap != 0) err_buf[0] = '\0';
    try {
        if (out_clip == nullptr) {
            set_error(err_buf, err_cap, "dvt_create: out_clip is null");
            return DVT_E_ARG;
        }
        *out_clip = nullptr;
        if (rpu_path_utf8 == nullptr || rpu_path_utf8[0] == '\0') {
            set_error(err_buf, err_cap, "dvt_create: RPU path is null or empty");
            return DVT_E_ARG;
        }
        if (video_frames == 0) {
            set_error(err_buf, err_cap, "dvt_create: video_frames must be greater than zero");
            return DVT_E_ARG;
        }
        if (video_frames > std::numeric_limits<std::uint32_t>::max() ||
            video_frames > std::numeric_limits<std::size_t>::max()) {
            set_error(err_buf, err_cap, "dvt_create: video_frames exceeds supported range");
            return DVT_E_ARG;
        }

        // 1.2.0: dvt_create uses the cm_offline engine.  Metadata warnings are
        // only delivered through dvt_create_ex; the old callback keeps the
        // 1.1.0 short-RPU contract.
        const dvtrim::offline::OfflineTimelineOptions options{};
        auto clip = make_offline_clip(utf8_path(rpu_path_utf8), video_frames, options);
        dispatch_legacy_short_rpu(clip->offline->timeline, warn, warn_user);

        *out_clip = clip.release();
        return DVT_OK;
    } catch (const std::bad_alloc &) {
        set_error(err_buf, err_cap, "dvt_create: out of memory");
        return DVT_E_NOMEM;
    } catch (const std::runtime_error &e) {
        set_error_prefixed(err_buf, err_cap, "dvt_create: ", e.what());
        return DVT_E_RPU;
    } catch (const std::exception &e) {
        set_error_prefixed(err_buf, err_cap, "dvt_create: ", e.what());
        return DVT_E_INTERNAL;
    } catch (...) {
        set_error(err_buf, err_cap, "dvt_create: unknown error");
        return DVT_E_INTERNAL;
    }
}

extern "C" DVT_API int dvt_create_ex(const char *rpu_path_utf8, std::uint64_t video_frames,
                                     const dvt_create_opts *opts, dvt_warning_fn2 warn,
                                     void *warn_user, dvt_clip **out_clip, char *err_buf,
                                     std::size_t err_cap) {
    if (err_buf != nullptr && err_cap != 0) err_buf[0] = '\0';
    try {
        if (out_clip == nullptr) {
            set_error(err_buf, err_cap, "dvt_create_ex: out_clip is null");
            return DVT_E_ARG;
        }
        *out_clip = nullptr;
        if (rpu_path_utf8 == nullptr || rpu_path_utf8[0] == '\0') {
            set_error(err_buf, err_cap, "dvt_create_ex: RPU path is null or empty");
            return DVT_E_ARG;
        }
        if (video_frames == 0) {
            set_error(err_buf, err_cap,
                      "dvt_create_ex: video_frames must be greater than zero");
            return DVT_E_ARG;
        }
        if (video_frames > std::numeric_limits<std::uint32_t>::max() ||
            video_frames > std::numeric_limits<std::size_t>::max()) {
            set_error(err_buf, err_cap, "dvt_create_ex: video_frames exceeds supported range");
            return DVT_E_ARG;
        }
        std::string opt_error;
        if (!dvtrim::offline::validate_create_opts(opts, opt_error)) {
            set_error(err_buf, err_cap, opt_error.c_str());
            return DVT_E_ARG;
        }
        const dvt_engine engine =
            opts != nullptr ? static_cast<dvt_engine>(opts->engine) : DVT_ENGINE_CM_OFFLINE;
        const dvtrim::offline::OfflineTimelineOptions options =
            dvtrim::offline::timeline_options_from_opts(opts);

        std::unique_ptr<dvt_clip> clip;
        if (engine == DVT_ENGINE_DEE) {
            clip = make_dee_clip(utf8_path(rpu_path_utf8), video_frames);
            dispatch_dee_short_rpu(clip->dee_timeline, opts, warn, warn_user);
        } else {
            clip = make_offline_clip(utf8_path(rpu_path_utf8), video_frames, options);
            // Synchronous delivery after the clip is fully built and before
            // returning; exceptions thrown by a C++ callback are swallowed
            // per event.
            dvtrim::offline::dispatch_offline_warnings(clip->offline->timeline.warnings, warn,
                                                       warn_user);
        }

        *out_clip = clip.release();
        return DVT_OK;
    } catch (const std::bad_alloc &) {
        set_error(err_buf, err_cap, "dvt_create_ex: out of memory");
        return DVT_E_NOMEM;
    } catch (const std::invalid_argument &e) {
        set_error_prefixed(err_buf, err_cap, "dvt_create_ex: ", e.what());
        return DVT_E_ARG;
    } catch (const std::runtime_error &e) {
        set_error_prefixed(err_buf, err_cap, "dvt_create_ex: ", e.what());
        return DVT_E_RPU;
    } catch (const std::exception &e) {
        set_error_prefixed(err_buf, err_cap, "dvt_create_ex: ", e.what());
        return DVT_E_INTERNAL;
    } catch (...) {
        set_error(err_buf, err_cap, "dvt_create_ex: unknown error");
        return DVT_E_INTERNAL;
    }
}

extern "C" DVT_API void dvt_destroy(dvt_clip *clip) {
    try {
        delete clip;
    } catch (...) {
        // Destructors are noexcept; never let anything cross the C ABI.
    }
}

extern "C" DVT_API int dvt_render(dvt_clip *clip, std::uint64_t frame_index,
                                  std::uint32_t width, std::uint32_t height,
                                  const dvt_frame_input *in, const dvt_frame_output *out,
                                  const dvt_render_opts *opts, char *err_buf,
                                  std::size_t err_cap) {
    if (err_buf != nullptr && err_cap != 0) err_buf[0] = '\0';
    try {
        if (clip == nullptr) {
            set_error(err_buf, err_cap, "dvt_render: clip is null");
            return DVT_E_ARG;
        }
        if (in == nullptr || out == nullptr) {
            set_error_frame_detail(err_buf, err_cap, frame_index,
                                   "input/output plane struct is null");
            return DVT_E_ARG;
        }
        bool scalar_requested = false;
        if (opts != nullptr) {
            if (opts->kernel != DVT_KERNEL_SCALAR || opts->reserved[0] != 0 ||
                opts->reserved[1] != 0 || opts->reserved[2] != 0) {
                set_error_frame_detail(
                    err_buf, err_cap, frame_index,
                    "unsupported render options (kernel must be 0 (scalar) or opts NULL "
                    "for the default kernel)");
                return DVT_E_ARG;
            }
            scalar_requested = true;
        }

        if (clip->engine == DVT_ENGINE_DEE) {
            // ---- legacy 1.1.0 DEE path (unchanged) --------------------------
            dvtrim::cm29::ColorRowFn color_row = &dvtrim::cm29::color_row_avx2;
            dvtrim::cm29::ColorRowFn color_row_bypass = &dvtrim::cm29::color_row_avx2_bypass;
            if (scalar_requested) {
                color_row = &dvtrim::cm29::color_row_scalar;
                color_row_bypass = &dvtrim::cm29::color_row_scalar_bypass;
            }
            const auto &frames = clip->dee_timeline.frames;
            if (frame_index >= static_cast<std::uint64_t>(frames.size())) {
                set_error_frame_range(err_buf, err_cap, frame_index,
                                      static_cast<std::uint64_t>(frames.size()));
                return DVT_E_FRAME_INDEX;
            }
            const dvtrim::cm29::FrameMetadata &frame =
                frames[static_cast<std::size_t>(frame_index)];

            dvtrim::cm29::FrameInput fin{};
            fin.y = in->y;
            fin.u = in->u;
            fin.v = in->v;
            fin.y_stride = in->y_stride;
            fin.u_stride = in->u_stride;
            fin.v_stride = in->v_stride;
            dvtrim::cm29::FrameOutput fout{};
            fout.y = out->y;
            fout.u = out->u;
            fout.v = out->v;
            fout.y_stride = out->y_stride;
            fout.u_stride = out->u_stride;
            fout.v_stride = out->v_stride;

            try {
                const std::shared_ptr<const dvtrim::cm29::ToneTables> tables =
                    clip->dee_cache->get(frame);
                dvtrim::cm29::render_frame_12to16(width, height, fin, fout, frame, *tables,
                                                  color_row, color_row_bypass);
            } catch (const std::bad_alloc &) {
                set_error_frame_detail(err_buf, err_cap, frame_index, "out of memory");
                return DVT_E_NOMEM;
            } catch (const std::exception &e) {
                set_error_frame_detail(err_buf, err_cap, frame_index, e.what());
                return DVT_E_RENDER;
            }
            return DVT_OK;
        }

        // ---- cm_offline path ------------------------------------------------
        if (!clip->offline) {
            set_error(err_buf, err_cap, "dvt_render: offline clip state is missing");
            return DVT_E_INTERNAL;
        }
        const auto &frames = clip->offline->timeline.frames;
        if (frame_index >= static_cast<std::uint64_t>(frames.size())) {
            set_error_frame_range(err_buf, err_cap, frame_index,
                                  static_cast<std::uint64_t>(frames.size()));
            return DVT_E_FRAME_INDEX;
        }
        dvtrim::offline::FrameInput fin{};
        fin.y = in->y;
        fin.u = in->u;
        fin.v = in->v;
        fin.y_stride = in->y_stride;
        fin.u_stride = in->u_stride;
        fin.v_stride = in->v_stride;
        dvtrim::offline::FrameOutput fout{};
        fout.y = out->y;
        fout.u = out->u;
        fout.v = out->v;
        fout.y_stride = out->y_stride;
        fout.u_stride = out->u_stride;
        fout.v_stride = out->v_stride;
        // B3a: the offline AVX2 kernel is not implemented; both modes run the
        // scalar reference kernels.  opts == NULL still selects the default
        // (future AVX2) path.
        const dvtrim::offline::KernelMode mode =
            scalar_requested ? dvtrim::offline::KernelMode::Scalar
                             : dvtrim::offline::KernelMode::Default;
        try {
            dvtrim::offline::render_frame_12to16(*clip->offline, frame_index, width, height,
                                                 fin, fout, mode);
        } catch (const std::bad_alloc &) {
            set_error_frame_detail(err_buf, err_cap, frame_index, "out of memory");
            return DVT_E_NOMEM;
        } catch (const std::exception &e) {
            set_error_frame_detail(err_buf, err_cap, frame_index, e.what());
            return DVT_E_RENDER;
        }
        return DVT_OK;
    } catch (const std::bad_alloc &) {
        set_error(err_buf, err_cap, "dvt_render: out of memory");
        return DVT_E_NOMEM;
    } catch (const std::exception &e) {
        set_error_prefixed(err_buf, err_cap, "dvt_render: ", e.what());
        return DVT_E_INTERNAL;
    } catch (...) {
        set_error(err_buf, err_cap, "dvt_render: unknown error");
        return DVT_E_INTERNAL;
    }
}
