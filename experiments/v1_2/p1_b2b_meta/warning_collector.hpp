// DVTrim 1.2.0 P1-B2b — warning ABI helpers: option validation, a C++ callback
// collector, and the proposed dvt_create_ex() call flow.
//
// Prototype only (not part of the DVTrim build).  See warning_abi.h for the C
// declarations and offline_meta.hpp for the selection/timeline layer.

#pragma once

#include "offline_meta.hpp"
#include "warning_abi.h"

#include <string>
#include <vector>

namespace dvtrim::offline {

// Validates dvt_create_opts.  opts == NULL is valid (cm_offline + aggregate).
// Rejects: struct_size < sizeof, unknown engine, non-zero reserved, unknown
// warning_mode bits, PER_FRAME + NONE together.  Returns false with an English
// message suitable for err_buf (the production wrapper prefixes "dvt_create_ex: ").
inline bool validate_create_opts(const dvt_create_opts *opts, std::string &error) {
    if (opts == nullptr) return true;
    if (opts->struct_size < sizeof(dvt_create_opts)) {
        error = "dvt_create_ex: opts->struct_size is smaller than sizeof(dvt_create_opts)";
        return false;
    }
    if (opts->engine != DVT_ENGINE_CM_OFFLINE && opts->engine != DVT_ENGINE_DEE) {
        error = "dvt_create_ex: unknown engine";
        return false;
    }
    for (std::uint32_t i = 0; i < 5; ++i) {
        if (opts->reserved[i] != 0) {
            error = "dvt_create_ex: opts->reserved must be zero";
            return false;
        }
    }
    if ((opts->warning_mode & ~DVT_WARN_MODE_MASK) != 0) {
        error = "dvt_create_ex: unknown warning_mode bits";
        return false;
    }
    if ((opts->warning_mode & DVT_WARN_MODE_PER_FRAME) != 0 &&
        (opts->warning_mode & DVT_WARN_MODE_NONE) != 0) {
        error = "dvt_create_ex: warning_mode PER_FRAME and NONE are mutually exclusive";
        return false;
    }
    return true;
}

// Maps dvt_create_opts.warning_mode to the internal timeline options.
// opts == NULL selects aggregate (non-verbose).  The per-frame event cap is
// an implementation constant (kDefaultPerFrameEventCap = 65536); it is not
// exposed in the ABI yet.
inline OfflineTimelineOptions timeline_options_from_opts(const dvt_create_opts *opts) {
    OfflineTimelineOptions out;
    if (opts == nullptr) return out;
    out.warning_mode.per_frame = (opts->warning_mode & DVT_WARN_MODE_PER_FRAME) != 0;
    out.warning_mode.verbose = (opts->warning_mode & DVT_WARN_MODE_VERBOSE) != 0;
    out.warning_mode.none = (opts->warning_mode & DVT_WARN_MODE_NONE) != 0;
    out.per_frame_event_cap = kDefaultPerFrameEventCap;
    return out;
}

// C++ callback that copies every dvt_warning_event into a vector.  The
// `message` pointer is only valid during the callback, so the string is copied
// here.  Used by tests and by the Python binding prototype (collect in create,
// then warnings.warn after create returns).
class WarningCollector {
public:
    struct Entry {
        dvt_warning_event event{};  // message points into `message`
        std::string message;
    };

    static void callback(void *user, const dvt_warning_event *event) {
        static_cast<WarningCollector *>(user)->on_event(event);
    }

    void on_event(const dvt_warning_event *event) {
        if (event == nullptr) return;
        Entry e;
        e.event = *event;
        e.message = event->message != nullptr ? event->message : "";
        e.event.message = nullptr;  // dangling after the callback; use `message`
        entries_.push_back(std::move(e));
    }

    const std::vector<Entry> &entries() const { return entries_; }
    std::size_t size() const { return entries_.size(); }
    void clear() { entries_.clear(); }

private:
    std::vector<Entry> entries_;
};

/* ---------------------------------------------------------------------------
 * Proposed dvt_create_ex() flow (production integration; pseudo-code)
 * ---------------------------------------------------------------------------
 *
 *   int dvt_create_ex(rpu_path_utf8, video_frames, opts, warn, warn_user,
 *                     out_clip, err_buf, err_cap) {
 *     // 1) argument validation (DVT_E_ARG, message into err_buf):
 *     //    rpu_path_utf8 != NULL, out_clip != NULL, video_frames in range,
 *     //    validate_create_opts(opts) (struct_size/reserved/engine/mode).
 *     //    opts == NULL -> cm_offline + aggregate.
 *     // 2) engine dispatch:
 *     //    - DVT_ENGINE_CM_OFFLINE (default): offline path below.
 *     //    - DVT_ENGINE_DEE: legacy 1.1.0 DEE path; only DVT_WARN_SHORT_RPU
 *     //      is delivered through `warn` (metadata warnings are offline-only).
 *     // 3) offline parse (offline_rpu.hpp):
 *     //    raw = parse_rpu_file_v2(path);                  // per-NAL errors
 *     //    tl  = build_offline_timeline(raw, video_frames, timeline_options);
 *     //    on std::runtime_error -> DVT_E_RPU + message (1.1.0 texts).
 *     // 4) build the immutable clip:
 *     //    clip->timeline = std::move(tl);                 // frames + warnings
 *     //    clip->params_cache = new OfflineParamsCache(...); // lazy, per clip
 *     // 5) dispatch warnings synchronously, after the clip is fully built and
 *     //    before returning (so a callback sees a consistent clip and no
 *     //    render can run yet):
 *     //    dispatch_offline_warnings(clip->timeline.warnings, warn, warn_user);
 *     //    exceptions from a C++ callback are swallowed per event.
 *     // 6) *out_clip = clip; return DVT_OK.
 *   }
 *
 * Legacy dvt_create() stays as-is for the old dvt_warning callback (short RPU
 * only, 1.1.0 text).  Metadata warnings are delivered only through
 * dvt_create_ex().  dvt_render() never emits warnings and never reads the
 * warning list; warning_mode/none cannot change rendering.
 * ------------------------------------------------------------------------- */
}  // namespace dvtrim::offline
