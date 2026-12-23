/* DVTrim 1.2.0 P1-B2b — warning ABI draft (C-compatible header).
 *
 * Prototype for review only: NOT part of the DVTrim build and NOT copied into
 * DVTrim/src by this task.  It aligns with
 *   DVTrim/experiments/v1_2/p1_design/interface_draft.hpp
 * and with docs/v1_2/P1_design.md §2.7.2/§2.7.3.
 *
 * Integration note: in production the existing `dvt_status` enum, `DVT_API`,
 * `dvt_clip` and the legacy `dvt_warning`/`dvt_warning_fn` live in
 * `DVTrim/src/cm29_api.h`.  This header only adds the new symbols:
 *   dvt_engine, dvt_warning_code, dvt_warning_event, dvt_warning_fn2,
 *   DVT_WARN_MODE_*, dvt_create_opts, dvt_create_ex.
 * If `cm29_api.h` is included first, `DVT_API` is reused; if this header is
 * included standalone (prototype builds), the visibility macro is empty and
 * `dvt_clip` is forward-declared here.  The duplicate `dvt_clip` typedef is
 * harmless when both headers are included.
 *
 * Return codes of dvt_create_ex are the existing `dvt_status` values
 * (DVT_OK=0, DVT_E_ARG=1, DVT_E_RPU=2, ...).  The prototype in
 * offline_rpu.hpp returns the same numeric values (0/1/2) without pulling in
 * cm29_api.h.
 */

#ifndef DVT_WARNING_ABI_H
#define DVT_WARNING_ABI_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#ifndef DVT_API
#define DVT_WARNING_ABI_API
#else
#define DVT_WARNING_ABI_API DVT_API
#endif

/* Opaque clip handle (same type as cm29_api.h). */
typedef struct dvt_clip dvt_clip;

/* Engine selection.  dvt_create (legacy) always uses CM_OFFLINE in 1.2.0;
 * DEE stays available through the legacy entry point / dvt_create_ex. */
typedef enum dvt_engine {
    DVT_ENGINE_CM_OFFLINE = 0, /* default 1.2.0 path */
    DVT_ENGINE_DEE = 1         /* legacy 1.1.0 DEE path */
} dvt_engine;

/* Warning codes.  Values 1..16 are proposed; 0 is reserved.
 * Standard (default) codes: 1-8, 10-11, 16 (16 only in per-frame mode).
 * Verbose-only codes: 9, 12, 13, 14, 15. */
typedef enum dvt_warning_code {
    DVT_WARN_SHORT_RPU = 1,
    DVT_WARN_L2_TID_FALLBACK = 2,
    DVT_WARN_L8_TID_FALLBACK = 3,
    DVT_WARN_L2_DUPLICATE = 4,
    DVT_WARN_L8_DUPLICATE = 5,
    DVT_WARN_L8_FALLBACK = 6,
    DVT_WARN_NEUTRAL_NO_TRIM = 7,
    DVT_WARN_L8_MULTIPLE = 8,
    DVT_WARN_L8_EXTRAS_IGNORED = 9,        /* verbose */
    DVT_WARN_L2_UNKNOWN_TARGET = 10,
    DVT_WARN_L8_UNKNOWN_TID = 11,
    DVT_WARN_L8_IGNORED_BY_L2 = 12,        /* verbose */
    DVT_WARN_NO_DM_INHERIT = 13,           /* verbose */
    DVT_WARN_L2_NONSELECTED_DUPLICATE = 14, /* verbose */
    DVT_WARN_L8_NONSELECTED_DUPLICATE = 15, /* verbose */
    DVT_WARN_TRUNCATED = 16                /* per-frame mode event cap */
} dvt_warning_code;

/* One aggregated or per-frame warning event.
 *
 * message is valid only during the callback; NUL-terminated.
 * frame_index = first affected frame (zero-based), frame_end = last affected
 * frame (== frame_index for a single frame).  count = number of frames or
 * occurrences aggregated in this event (1 in per-frame mode, except
 * DVT_WARN_SHORT_RPU which is always one clip-level event with
 * count = padded_frames).
 * tid = 1/28/49 or 0.  For DVT_WARN_L2_UNKNOWN_TARGET tid carries the selected
 * known L2 TID when a known target exists in the same frame, and 0 when the
 * frame falls back to neutral; this keeps aggregation and the message
 * unambiguous (see REPORT_p1_b2b_meta.md §3.3).
 * block_count = number of blocks the event refers to (0 if not applicable).
 * value0/value1/value2 are code-specific (SHORT_RPU: video/rpu/padded;
 * L2_UNKNOWN_TARGET: first unknown target_max_pq; TRUNCATED: event cap). */
typedef struct dvt_warning_event {
    uint32_t code;        /* dvt_warning_code */
    uint32_t flags;       /* code-specific bits, e.g. L8 extras mask */
    uint64_t frame_index;
    uint64_t frame_end;
    uint32_t tid;
    uint32_t block_count;
    uint64_t count;
    uint64_t value0;
    uint64_t value1;
    uint64_t value2;
    const char *message;  /* NUL-terminated; valid only during the callback */
} dvt_warning_event;

typedef void (*dvt_warning_fn2)(void *user, const dvt_warning_event *event);

/* warning_mode bitmask */
#define DVT_WARN_MODE_AGGREGATE 0u /* default */
#define DVT_WARN_MODE_PER_FRAME 1u
#define DVT_WARN_MODE_VERBOSE 2u
#define DVT_WARN_MODE_NONE 4u /* mutually exclusive with PER_FRAME */
#define DVT_WARN_MODE_MASK 7u

/* Optional create options.  struct_size must be >= sizeof(dvt_create_opts);
 * reserved must be zero; unknown warning_mode bits are rejected with
 * DVT_E_ARG.  PER_FRAME and NONE together are rejected. */
typedef struct dvt_create_opts {
    uint32_t struct_size;  /* sizeof(dvt_create_opts) */
    uint32_t engine;       /* dvt_engine */
    uint32_t warning_mode; /* DVT_WARN_MODE_* bitmask */
    uint32_t reserved[5];  /* must be zero */
} dvt_create_opts;

/* Proposed addition.  opts == NULL selects cm_offline + aggregate warnings.
 * The existing dvt_create() remains and uses the cm_offline engine with the
 * old dvt_warning callback (short RPU only); metadata warnings are delivered
 * only through dvt_create_ex.  Callbacks are invoked synchronously inside
 * create; a C++ exception thrown by a callback must not cross the ABI and is
 * swallowed.  warn == NULL skips the callback. */
DVT_WARNING_ABI_API int dvt_create_ex(const char *rpu_path_utf8,
                                      uint64_t video_frames,
                                      const dvt_create_opts *opts,
                                      dvt_warning_fn2 warn, void *warn_user,
                                      dvt_clip **out_clip, char *err_buf,
                                      size_t err_cap);

#ifdef __cplusplus
} /* extern "C" */
#endif

#endif /* DVT_WARNING_ABI_H */
