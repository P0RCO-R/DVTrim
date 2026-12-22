#ifndef DVTRIM_CM29_API_H
#define DVTRIM_CM29_API_H

/* DVTrim 1.1.0 native C ABI (C-compatible header).
 *
 * Lifecycle (managed by the caller / upper layer):
 *   dvt_clip *clip = NULL;
 *   dvt_create(rpu_path_utf8, video_frames, warn_cb, user, &clip, err, err_cap);
 *   dvt_render(clip, frame_index, width, height, &in, &out, NULL, err, err_cap);
 *   dvt_destroy(clip);
 *
 * - create takes a UTF-8 RPU path and the video frame count, parses the RPU
 *   exactly once and owns an independent per-clip ToneCache.
 * - If the RPU is shorter than the video, the warning callback is invoked
 *   exactly once during dvt_create (message is valid only for the duration of
 *   the callback).  Passing NULL skips the callback.
 * - render uses a zero-based frame index.  Each input/output plane has its own
 *   byte stride.  No C++ exception ever crosses this ABI; on failure a
 *   NUL-terminated message (containing the frame number when applicable) is
 *   written into err_buf.
 * - opts == NULL selects the default AVX2 row kernel (and AVX2 L5 bypass
 *   kernel); opts->kernel == DVT_KERNEL_SCALAR (0) selects the scalar
 *   reference kernel.  Any other kernel value or non-zero reserved field is
 *   rejected with DVT_E_ARG.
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

/* Optional render options; NULL selects the default AVX2 kernel (with AVX2
 * bypass for L5 margins).  kernel = DVT_KERNEL_SCALAR (0) selects the scalar
 * reference kernel; other values and non-zero reserved fields are invalid. */
typedef struct dvt_render_opts {
  uint32_t kernel; /* dvt_kernel_mode */
  uint32_t reserved[3]; /* must be zero */
} dvt_render_opts;

/* Returns the library version string ("1.1.0"). */
DVT_API const char *dvt_version(void);

/* Create a clip: parse the RPU at rpu_path_utf8 once for video_frames frames.
 * Returns DVT_OK and stores the new clip in *out_clip, or an error status with
 * a message in err_buf. */
DVT_API int dvt_create(const char *rpu_path_utf8, uint64_t video_frames,
                       dvt_warning_fn warn, void *warn_user,
                       dvt_clip **out_clip, char *err_buf, size_t err_cap);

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
