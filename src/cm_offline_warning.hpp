#pragma once

// DVTrim 1.2.0 offline warning ABI helpers: dvt_create_opts validation, the
// options -> OfflineTimelineOptions mapping, and a C++ callback collector.
//
// These are the production versions of the P1-B2b prototype helpers
// (work/v1_2/p1_b2b_meta/warning_collector.hpp).  The C ABI declarations live
// in cm29_api.h.

#include "cm_offline_meta.hpp"
#include "cm29_api.h"

#include <cstdint>
#include <string>
#include <vector>

namespace dvtrim::offline {

// Validates dvt_create_opts.  opts == NULL is valid (cm_offline + aggregate).
// Rejects: struct_size < sizeof, unknown engine, non-zero reserved, unknown
// warning_mode bits, PER_FRAME + NONE together.  Returns false with an English
// message suitable for err_buf (already prefixed with "dvt_create_ex: ").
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
// opts == NULL selects aggregate (non-verbose).  The per-frame event cap is an
// implementation constant (kDefaultPerFrameEventCap = 65536) and is not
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
// here.  Used by tests and by the Python binding (collect in create, then
// warnings.warn after create returns).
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

}  // namespace dvtrim::offline
