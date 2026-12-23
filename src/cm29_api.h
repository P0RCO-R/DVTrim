#ifndef DVTRIM_CM29_API_H
#define DVTRIM_CM29_API_H

/* DVTrim 1.2.0 native C ABI (C-compatible header).
 *
 * Lifecycle (managed by the caller / upper layer):
 *   dvt_clip *clip = NULL;
 *   dvt_create(rpu_path_utf8, video_frames, warn_cb, user, &clip, err, err_cap);
 *   dvt_render(clip, frame_index, width, height, &in, &out, NULL, err, err_cap);
 *   dvt_destroy(clip);
 *
 * - dvt_create() is the 1.2.0 legacy entry point: it uses the cm_offline
 *   engine (CM 2.9 target 1) and the old dvt_warning callback (short RPU
 *   only, 1.1.0 message text).  dvt_create_ex() selects the engine and the
 *   warning mode; it is the only entry point that delivers the structured
 *   metadata warnings (DVT_WARN_* events, see dvt_warning_event).
 * - create takes a UTF-8 RPU path and the video frame count, parses the RPU
 *   exactly once and owns an independent per-clip state.  The RPU is parsed
 *   and the per-frame metadata/parameters are precomputed during create; the
 *   clip is read-only afterwards, so dvt_render may be called concurrently
 *   from several threads.  Warning callbacks are invoked synchronously inside
 *   create and never during render.
 * - If the RPU is shorter than the video, a short-RPU warning is delivered
 *   exactly once during create (message is valid only for the duration of
 *   the callback).  Passing NULL skips the callback.  A C++ exception thrown
 *   by a callback never crosses the ABI and is swallowed.
 * - render uses a zero-based frame index.  Each input/output plane has its own
 *   byte stride.  No C++ exception ever crosses this ABI; on failure a
 *   NUL-terminated message (containing the frame number when applicable) is
 *   written into err_buf.
 * - opts == NULL selects the default kernel path: the AVX2 offline row
 *   kernels (cm_offline_avx2.cpp) for the cm_offline engine and the AVX2
 *   colour kernel for DEE.  opts->kernel == DVT_KERNEL_SCALAR (0) selects
 *   the scalar reference kernel.  Any other kernel value or non-zero
 *   reserved field is rejected with DVT_E_ARG.  The AVX2 and scalar paths
 *   are bit-exact (0 LSB for RGB16 and YUV output).
 * - Engine: 0 = cm_offline (default 1.2.0 path), 1 = DEE (legacy 1.1.0
 *   math).  The DEE engine keeps the 1.1.0 metadata policy and is selected
 *   only through dvt_create_ex(engine = DVT_ENGINE_DEE).
 */

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#if defined(_WIN32)
#  if defined(DVTRIM_BUILDING_LIBRARY)
#    define DVT_API __declspec(dllexport)
#  else
#    define DVT_API __declspec(dllimport)
#  endif
#elif defined(__GNUC__) || defined(__clang__)
#  define DVT_API __attribute__((visibility("default")))
#else
#  define DVT_API
#endif

typedef struct dvt_clip dvt_clip;

typedef enum dvt_status {
  DVT_OK = 0,
  DVT_E_ARG = 1,
  DVT_E_RPU = 2,
  DVT_E_FRAME_INDEX = 3,
  DVT_E_RENDER = 4,
  DVT_E_NOMEM = 5,
  DVT_E_INTERNAL = 6
} dvt_status;

/* Short-RPU warning payload (video_frames > rpu_frames). */
typedef struct dvt_warning {
  uint64_t video_frames;
  uint64_t rpu_frames;
  uint64_t padded_frames;
  const char *message; /* valid only during the callback */
} dvt_warning;

typedef void (*dvt_warning_fn)(void *user, const dvt_warning *warning);

/* YUV420P12 input frame; every plane has its own byte stride. */
typedef struct dvt_frame_input {
  const uint16_t *y;
  const uint16_t *u;
  const uint16_t *v;
  size_t y_stride;
  size_t u_stride;
  size_t v_stride;
} dvt_frame_input;

/* YUV420P16 output frame; every plane has its own byte stride. */
typedef struct dvt_frame_output {
  uint16_t *y;
  uint16_t *u;
  uint16_t *v;
  size_t y_stride;
  size_t u_stride;
  size_t v_stride;
} dvt_frame_output;

typedef enum dvt_kernel_mode {
  DVT_KERNEL_SCALAR = 0 /* explicit scalar reference kernel */
} dvt_kernel_mode;

/* Engine selection (dvt_create_ex; dvt_create always uses cm_offline). */
typedef enum dvt_engine {
  DVT_ENGINE_CM_OFFLINE = 0, /* default 1.2.0 path (CM 2.9 target 1) */
  DVT_ENGINE_DEE = 1         /* legacy 1.1.0 DEE path */
} dvt_engine;

/* Structured warning codes.  0 is reserved.  Codes 9, 12, 13, 14 and 15 are
 * verbose-only; code 16 only appears in per-frame mode. */
typedef enum dvt_warning_code {
  DVT_WARN_SHORT_RPU = 1,
  DVT_WARN_L2_TID_FALLBACK = 2,
  DVT_WARN_L8_TID_FALLBACK = 3,
  DVT_WARN_L2_DUPLICATE = 4,
  DVT_WARN_L8_DUPLICATE = 5,
  DVT_WARN_L8_FALLBACK = 6,
  DVT_WARN_NEUTRAL_NO_TRIM = 7,
  DVT_WARN_L8_MULTIPLE = 8,
  DVT_WARN_L8_EXTRAS_IGNORED = 9,         /* verbose */
  DVT_WARN_L2_UNKNOWN_TARGET = 10,
  DVT_WARN_L8_UNKNOWN_TID = 11,
  DVT_WARN_L8_IGNORED_BY_L2 = 12,         /* verbose */
  DVT_WARN_NO_DM_INHERIT = 13,            /* verbose */
  DVT_WARN_L2_NONSELECTED_DUPLICATE = 14, /* verbose */
  DVT_WARN_L8_NONSELECTED_DUPLICATE = 15, /* verbose */
  DVT_WARN_TRUNCATED = 16                 /* per-frame mode event cap */
} dvt_warning_code;

/* One aggregated or per-frame warning event.
 *
 * message is valid only during the callback; NUL-terminated.
 * frame_index = first affected frame (zero-based), frame_end = last affected
 * frame (== frame_index for a single frame).  count = number of frames or
 * occurrences aggregated in this event (1 in per-frame mode, except
 * DVT_WARN_SHORT_RPU which is always one clip-level event with
 * count = padded_frames).  tid = 1/28/49 or 0; for L2_UNKNOWN_TARGET it is
 * the selected known L2 TID when a known target exists in the same frame and
 * 0 when the frame falls back to neutral.  block_count = number of blocks the
 * event refers to (0 if not applicable).  value0/value1/value2 are
 * code-specific (SHORT_RPU: video/rpu/padded frames; L2_UNKNOWN_TARGET: first
 * unknown target_max_pq; TRUNCATED: event cap). */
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

/* warning_mode bitmask for dvt_create_opts.  The default is aggregate (0).
 * DVT_WARN_MODE_PER_FRAME and DVT_WARN_MODE_NONE are mutually exclusive. */
#define DVT_WARN_MODE_AGGREGATE 0u
#define DVT_WARN_MODE_PER_FRAME 1u
#define DVT_WARN_MODE_VERBOSE 2u
#define DVT_WARN_MODE_NONE 4u
#define DVT_WARN_MODE_MASK 7u

/* Optional create options for dvt_create_ex.  struct_size must be >=
 * sizeof(dvt_create_opts); reserved must be zero; unknown warning_mode bits,
 * an unknown engine, or PER_FRAME together with NONE are rejected with
 * DVT_E_ARG.  opts == NULL selects cm_offline + aggregate warnings. */
typedef struct dvt_create_opts {
  uint32_t struct_size;  /* sizeof(dvt_create_opts) */
  uint32_t engine;       /* dvt_engine */
  uint32_t warning_mode; /* DVT_WARN_MODE_* bitmask */
  uint32_t reserved[5];  /* must be zero */
} dvt_create_opts;

/* Optional render options; NULL selects the default AVX2 kernel (the offline
 * AVX2 row kernels for cm_offline, the AVX2 colour kernel for DEE; L5 margins
 * use the same kernel with bypass parameters).  kernel = DVT_KERNEL_SCALAR (0)
 * selects the scalar reference kernel; other values and non-zero reserved
 * fields are invalid.  Both kernels produce identical output. */
typedef struct dvt_render_opts {
  uint32_t kernel; /* dvt_kernel_mode */
  uint32_t reserved[3]; /* must be zero */
} dvt_render_opts;

/* Returns the library version string ("1.2.0"). */
DVT_API const char *dvt_version(void);

/* Create a clip: parse the RPU at rpu_path_utf8 once for video_frames frames.
 * Returns DVT_OK and stores the new clip in *out_clip, or an error status with
 * a message in err_buf. */
DVT_API int dvt_create(const char *rpu_path_utf8, uint64_t video_frames,
                       dvt_warning_fn warn, void *warn_user,
                       dvt_clip **out_clip, char *err_buf, size_t err_cap);

/* Create a clip with an explicit engine and structured warning mode.
 *
 * opts == NULL selects engine = DVT_ENGINE_CM_OFFLINE and warning_mode = 0
 * (aggregate).  The cm_offline engine parses the RPU through the bridge v2
 * reader, builds the metadata timeline and precomputes per-frame parameters;
 * DVT_ENGINE_DEE runs the legacy 1.1.0 path.  For DEE, only
 * DVT_WARN_SHORT_RPU events are delivered through warn.
 *
 * Warning events are delivered synchronously inside create, after the clip is
 * fully built and before the function returns; warn == NULL skips them.  The
 * event message pointer is valid only for the duration of the callback.  A
 * C++ exception thrown by the callback is swallowed.
 *
 * Returns DVT_OK and stores the new clip in *out_clip, or an error status
 * (DVT_E_ARG / DVT_E_RPU / DVT_E_NOMEM / DVT_E_INTERNAL) with a message in
 * err_buf.  The message prefix is "dvt_create_ex: " (matching dvt_create's
 * "dvt_create: " style). */
DVT_API int dvt_create_ex(const char *rpu_path_utf8, uint64_t video_frames,
                          const dvt_create_opts *opts, dvt_warning_fn2 warn,
                          void *warn_user, dvt_clip **out_clip, char *err_buf,
                          size_t err_cap);

/* Destroy a clip (NULL is accepted). */
DVT_API void dvt_destroy(dvt_clip *clip);

/* Render zero-based frame_index from YUV420P12 (width x height, even, >= 2x2)
 * to YUV420P16.  Returns DVT_OK or an error status with a message in err_buf. */
DVT_API int dvt_render(dvt_clip *clip, uint64_t frame_index, uint32_t width,
                       uint32_t height, const dvt_frame_input *in,
                       const dvt_frame_output *out, const dvt_render_opts *opts,
                       char *err_buf, size_t err_cap);

#ifdef __cplusplus
}
#endif

#endif /* DVTRIM_CM29_API_H */
