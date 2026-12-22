// DVTrim 1.1.0 native C ABI implementation.  See cm29_api.h.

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
#include <string_view>

#include "cm29_avx2.hpp"
#include "cm29_cache.hpp"
#include "cm29_frame.hpp"
#include "cm29_rpu.hpp"

namespace {

constexpr const char *kVersion = "1.1.0";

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

}  // namespace

struct dvt_clip {
    std::unique_ptr<dvtrim::cm29::ToneCache> cache;
    dvtrim::cm29::RpuTimeline timeline;
};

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

        // UTF-8 RPU path (u8string keeps the exact UTF-8 code units on every
        // platform; std::filesystem converts to UTF-16 on Windows).
        const std::filesystem::path path(
            std::u8string(reinterpret_cast<const char8_t *>(rpu_path_utf8)));

        auto clip = std::make_unique<dvt_clip>();
        // Parse the RPU exactly once; the timeline is kept for the clip life.
        clip->timeline = dvtrim::cm29::parse_rpu_file(path, static_cast<std::size_t>(video_frames));
        // Independent per-clip tone-table cache.
        clip->cache = std::make_unique<dvtrim::cm29::ToneCache>();

        if (clip->timeline.warning && warn != nullptr) {
            const dvtrim::cm29::RpuWarning &w = *clip->timeline.warning;
            dvt_warning info{};
            info.video_frames = static_cast<std::uint64_t>(w.video_frames);
            info.rpu_frames = static_cast<std::uint64_t>(w.rpu_frames);
            info.padded_frames = static_cast<std::uint64_t>(w.padded_frames);
            info.message = clip->timeline.message.c_str();
            try {
                warn(warn_user, &info);
            } catch (...) {
                // Never let a caller exception cross the C ABI.
            }
        }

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
        dvtrim::cm29::ColorRowFn color_row = &dvtrim::cm29::color_row_avx2;
        dvtrim::cm29::ColorRowFn color_row_bypass = &dvtrim::cm29::color_row_avx2_bypass;
        if (opts != nullptr) {
            if (opts->kernel != DVT_KERNEL_SCALAR || opts->reserved[0] != 0 ||
                opts->reserved[1] != 0 || opts->reserved[2] != 0) {
                set_error_frame_detail(
                    err_buf, err_cap, frame_index,
                    "unsupported render options (kernel must be 0 (scalar) or opts NULL "
                    "for the default AVX2 kernel)");
                return DVT_E_ARG;
            }
            color_row = &dvtrim::cm29::color_row_scalar;
            color_row_bypass = &dvtrim::cm29::color_row_scalar_bypass;
        }

        const auto &frames = clip->timeline.frames;
        if (frame_index >= static_cast<std::uint64_t>(frames.size())) {
            set_error_frame_range(err_buf, err_cap, frame_index,
                                  static_cast<std::uint64_t>(frames.size()));
            return DVT_E_FRAME_INDEX;
        }
        const dvtrim::cm29::FrameMetadata &frame = frames[static_cast<std::size_t>(frame_index)];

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
                clip->cache->get(frame);
            // opts == NULL uses the AVX2 kernel and AVX2 bypass (with scalar
            // runtime fallback); explicit kernel 0 uses the scalar reference.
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
