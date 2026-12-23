// DVTrim 1.2.0 P1-A design draft — NOT compiled, NOT part of the build.
// This file only records the proposed C ABI additions and C++ internal types.
// It is written for review in /mnt/data/DV/work/v1_2/p1_design/ and must not be
// copied into DVTrim/src without the lead's approval and the implementation work.
//
// Design report: REPORT_p1_design.md

#pragma once

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ------------------------------------------------------------------------- */
/* C ABI additions (proposed)                                                 */
/* ------------------------------------------------------------------------- */

typedef enum dvt_engine {
    DVT_ENGINE_CM_OFFLINE = 0, /* default 1.2.0 path */
    DVT_ENGINE_DEE = 1         /* legacy 1.1.0 DEE path */
} dvt_engine;

/* Warning codes. Values 1..16 are proposed; 0 is reserved. */
typedef enum dvt_warning_code {
    DVT_WARN_SHORT_RPU = 1,
    DVT_WARN_L2_TID_FALLBACK = 2,
    DVT_WARN_L8_TID_FALLBACK = 3,
    DVT_WARN_L2_DUPLICATE = 4,
    DVT_WARN_L8_DUPLICATE = 5,
    DVT_WARN_L8_FALLBACK = 6,
    DVT_WARN_NEUTRAL_NO_TRIM = 7,
    DVT_WARN_L8_MULTIPLE = 8,
    DVT_WARN_L8_EXTRAS_IGNORED = 9,   /* verbose */
    DVT_WARN_L2_UNKNOWN_TARGET = 10,
    DVT_WARN_L8_UNKNOWN_TID = 11,
    DVT_WARN_L8_IGNORED_BY_L2 = 12,   /* verbose */
    DVT_WARN_NO_DM_INHERIT = 13,      /* verbose */
    DVT_WARN_L2_NONSELECTED_DUPLICATE = 14, /* verbose */
    DVT_WARN_L8_NONSELECTED_DUPLICATE = 15, /* verbose */
    DVT_WARN_TRUNCATED = 16           /* per-frame mode event cap */
} dvt_warning_code;

/* One aggregated or per-frame warning event.  message is valid only during
 * the callback.  frame_index is the first affected frame (UINT64_MAX for a
 * clip-wide event); frame_end is the last affected frame (== frame_index for a
 * single frame).  count is the number of frames/occurrences in this event. */
typedef struct dvt_warning_event {
    uint32_t code;        /* dvt_warning_code */
    uint32_t flags;       /* code-specific bits, e.g. L8 extras mask */
    uint64_t frame_index;
    uint64_t frame_end;
    uint32_t tid;         /* 1/28/49 or 0 */
    uint32_t block_count; /* 0 if not applicable */
    uint64_t count;
    uint64_t value0;      /* SHORT_RPU: video_frames; UNKNOWN_TARGET: target_max_pq */
    uint64_t value1;      /* SHORT_RPU: rpu_frames */
    uint64_t value2;      /* SHORT_RPU: padded_frames */
    const char *message;  /* NUL-terminated; valid only during callback */
} dvt_warning_event;

typedef void (*dvt_warning_fn2)(void *user, const dvt_warning_event *event);

/* warning_mode bitmask */
#define DVT_WARN_MODE_AGGREGATE 0u /* default */
#define DVT_WARN_MODE_PER_FRAME 1u
#define DVT_WARN_MODE_VERBOSE 2u
#define DVT_WARN_MODE_NONE 4u /* mutually exclusive with PER_FRAME */

typedef struct dvt_create_opts {
    uint32_t struct_size;  /* sizeof(dvt_create_opts) */
    uint32_t engine;       /* dvt_engine */
    uint32_t warning_mode; /* DVT_WARN_MODE_* bitmask */
    uint32_t reserved[5];  /* must be zero */
} dvt_create_opts;

/* Proposed addition.  opts == NULL selects cm_offline + aggregate warnings.
 * The existing dvt_create() remains and uses the cm_offline engine with the
 * old dvt_warning callback (short RPU only). */
DVT_API int dvt_create_ex(const char *rpu_path_utf8, uint64_t video_frames,
                          const dvt_create_opts *opts,
                          dvt_warning_fn2 warn, void *warn_user,
                          dvt_clip **out_clip, char *err_buf, size_t err_cap);

#ifdef __cplusplus
} /* extern "C" */

/* ------------------------------------------------------------------------- */
/* C++ internal types (proposed)                                             */
/* ------------------------------------------------------------------------- */

#include <array>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

/* DVT_API, dvt_clip and the existing dvt_warning types come from
 * DVTrim/src/cm29_api.h in the real implementation; this draft does not
 * include the production header because it is not part of the build. */

namespace dvtrim::offline {

/* Effective 12-bit trim codes (L2 or L8 or neutral). */
struct OfflineTrim {
    std::uint16_t slope = 2048;
    std::uint16_t offset = 2048;
    std::uint16_t power = 2048;
    std::uint16_t chroma_weight = 2048;
    std::uint16_t saturation_gain = 2048;
    std::int32_t ms_weight = 2048;
};

/* Raw L2 block as read from cmv29_metadata. */
struct OfflineL2Block {
    std::uint16_t target_max_pq = 0;
    std::uint16_t trim_slope = 2048;
    std::uint16_t trim_offset = 2048;
    std::uint16_t trim_power = 2048;
    std::uint16_t trim_chroma_weight = 2048;
    std::uint16_t trim_saturation_gain = 2048;
    std::int32_t ms_weight = 2048; /* 13-bit signed in libdovi */
};

/* Raw L8 block as read from cmv40_metadata. */
struct OfflineL8Block {
    std::uint8_t target_display_index = 0; /* TID */
    std::uint8_t length = 0;               /* 10/12/13/19/25 */
    std::uint16_t trim_slope = 2048;
    std::uint16_t trim_offset = 2048;
    std::uint16_t trim_power = 2048;
    std::uint16_t trim_chroma_weight = 2048;
    std::uint16_t trim_saturation_gain = 2048;
    std::uint16_t ms_weight = 2048; /* 12-bit unsigned */
    /* Absent fields are filled by libdovi Default with neutral 2048/128, not 0. */
    std::uint16_t target_mid_contrast = 2048;
    std::uint16_t clip_trim = 2048;
    std::array<std::uint8_t, 6> saturation_vector_field{128, 128, 128, 128, 128, 128};
    std::array<std::uint8_t, 6> hue_vector_field{128, 128, 128, 128, 128, 128};
};

struct OfflineRawFrame {
    std::uint32_t frame_index = 0;
    bool has_dm = false;
    bool dm_compressed = false;
    bool has_v29 = false;
    bool has_v40 = false;
    bool has_l1 = false;
    std::uint16_t l1_min_pq = 0;
    std::uint16_t l1_avg_pq = 0;
    std::uint16_t l1_max_pq = 0;
    bool has_l5 = false;
    std::uint16_t l5_top = 0;
    std::uint16_t l5_bottom = 0;
    std::uint16_t l5_left = 0;
    std::uint16_t l5_right = 0;
    std::uint16_t source_min_pq = 7;
    std::uint16_t source_max_pq = 3079;
    std::uint16_t source_diagonal = 42;
    std::array<std::int16_t, 9> ycc_to_rgb_coef{};
    std::array<std::uint32_t, 3> ycc_to_rgb_offset{};
    std::array<std::int16_t, 9> rgb_to_lms_coef{};
    std::vector<OfflineL2Block> l2; /* RPU order (cmv29) */
    std::vector<OfflineL8Block> l8; /* RPU order (cmv40) */
    std::uint32_t affected_dm_metadata_id = 0;
    std::uint32_t current_dm_metadata_id = 0;
    std::uint32_t scene_refresh_flag = 0;
};

enum class OfflineTrimSource : std::uint8_t { Neutral = 0, L2 = 1, L8 = 2 };

/* Per-frame resolved metadata kept for the clip lifetime. */
struct OfflineFrameMeta {
    std::uint32_t frame_index = 0;
    bool has_l1 = false;
    std::uint16_t l1_min_pq = 0;
    std::uint16_t l1_avg_pq = 0;
    std::uint16_t l1_max_pq = 0;
    bool has_l5 = false;
    std::uint16_t l5_top = 0;
    std::uint16_t l5_bottom = 0;
    std::uint16_t l5_left = 0;
    std::uint16_t l5_right = 0;
    std::uint16_t source_min_pq = 7;
    std::uint16_t source_max_pq = 3079;
    std::uint16_t source_diagonal = 42;
    std::array<std::int16_t, 9> ycc_to_rgb_coef{};
    std::array<std::uint32_t, 3> ycc_to_rgb_offset{};
    std::array<std::int16_t, 9> rgb_to_lms_coef{};
    OfflineTrimSource trim_source = OfflineTrimSource::Neutral;
    OfflineTrim trim{};
    std::uint8_t selected_tid = 0;                 /* 1/28/49 or 0 */
    std::uint32_t selected_block_index = 0xFFFFFFFFu;
    std::uint32_t l2_block_count = 0;
    std::uint32_t l8_block_count = 0;
    std::uint32_t selected_block_count = 0;
    std::uint32_t warning_mask = 0;
};

/* 32 float32, cm_offline CM29Params layout (see P0-2). */
struct OfflineCm29Params {
    float target_min = 0.0f, target_mid = 0.0f, target_max = 0.0f;
    float target_min_pq = 0.0f, target_max_pq = 0.0f;
    float source_min = 0.0f, source_mid = 0.0f, source_max = 0.0f;
    float source_min2 = 0.0f, source_mid2 = 0.0f, source_max2 = 0.0f;
    float slope_min = 0.0f, slope_mid = 0.0f, slope_max = 0.0f;
    float sor = 0.0f, c1 = 0.0f, c2 = 0.0f, c3 = 0.0f;
    float slope = 1.0f, offset = 0.0f, power = 1.0f;
    float chroma_weight = 0.0f, edge_weight = 1.0f;
    float field_5c = 4.0f;
    float ms_weight = 0.0f;
    float field_64 = 0.5f;
    float reserved[6] = {};
};

static_assert(sizeof(OfflineCm29Params) == 128, "CM29Params layout");

/* Selection (pure, no bridge/file I/O). */
struct OfflineWarningEvent {
    std::uint32_t code = 0;
    std::uint32_t flags = 0;
    std::uint64_t frame_index = 0;
    std::uint64_t frame_end = 0;
    std::uint32_t tid = 0;
    std::uint32_t block_count = 0;
    std::uint64_t count = 0;
    std::uint64_t value0 = 0, value1 = 0, value2 = 0;
    std::string message;
};

/* Output of select_frame(). */
struct OfflineSelection {
    OfflineFrameMeta frame;
    std::vector<OfflineWarningEvent> events; /* unaggregated, for this frame */
};

OfflineSelection select_offline_frame(const OfflineRawFrame &raw);

/* Timeline built by cm_offline_rpu. */
struct OfflineTimeline {
    std::vector<OfflineFrameMeta> frames;
    std::vector<OfflineWarningEvent> warnings; /* aggregated, standard+verbose */
    bool has_short_rpu = false;
    std::uint64_t rpu_frames = 0;
};

/* CM29Params builder.  Throws std::invalid_argument with context. */
OfflineCm29Params build_cm29_params(const OfflineFrameMeta &frame);

/* Kernel A/B/LUT interfaces (scalar; AVX2 parallel). */
struct OfflineIpt {
    float I = 0.0f, P = 0.0f, T = 0.0f;
};
struct OfflineLutCoord {
    float I = 0.0f, P = 0.0f, T = 0.0f;
};

OfflineIpt offline_rgb16_to_ipt(const std::uint16_t rgb[3]);
OfflineLutCoord offline_tone(const OfflineIpt &in, const OfflineCm29Params &p,
                             float lut_i_min, float lut_i_max, float lut_pt_max);

/* 65^3 LUT: global immutable instance; 3*65^3 float32 (~3.15 MiB). */
class OfflineLut {
public:
    static const OfflineLut &instance();
    static constexpr int kSize = 65;
    float i_min = 0.0f;
    float i_max = 0.0f;
    float pt_max = 0.0f;
    float scale = 0.0f;
    float idiff = 0.0f;
    void sample(float I, float P, float T, std::uint16_t rgb16[3]) const;

private:
    OfflineLut();
    std::array<float, 3 * 65 * 65 * 65> data_{};
};

/* Row/frame interfaces.  The output stage (RGB16 -> YUV) is owned by P0-5. */
enum class OfflineRowMode : std::uint8_t { Full = 0, Bypass = 1 };

struct OfflineRowContext {
    const OfflineCm29Params *params = nullptr;
    const OfflineLut *lut = nullptr;
    float ycc_to_rgb[3][3] = {};
    float y_off = 0.0f, u_off = 0.0f, v_off = 0.0f;
};

struct OfflineOutputContext {
    /* RGB->YUV constants as defined by P0-5 / 1.1.0 output stage. */
    float rgb_to_yuv[3][3] = {};
    float out_scale = 0.0f;
    float out_off = 0.0f;
    float y_off_out = 0.0f, u_off_out = 0.0f, v_off_out = 0.0f;
    float out_min = 0.0f, out_max = 0.0f;
};

using OfflineColorRowFn = void (*)(const OfflineRowContext &ctx,
                                   const std::uint16_t *y, const std::uint16_t *u,
                                   const std::uint16_t *v, std::uint16_t *rgb16,
                                   std::size_t width, OfflineRowMode mode);

using OfflineRgbToYuvRowFn = void (*)(const OfflineOutputContext &ctx,
                                      const std::uint16_t *rgb16,
                                      std::uint16_t *yo, std::uint16_t *uo,
                                      std::uint16_t *vo, std::size_t width);

/* Implemented after P0-5 defines L5 bypass and the output stage. */
void offline_render_frame_12to16(std::size_t width, std::size_t height,
                                 const void *in_planes, const void *out_planes,
                                 const OfflineFrameMeta &frame,
                                 const OfflineCm29Params &params,
                                 const OfflineLut &lut,
                                 OfflineColorRowFn row_full,
                                 OfflineColorRowFn row_bypass,
                                 OfflineRgbToYuvRowFn rgb_to_yuv);

} /* namespace dvtrim::offline */

#endif /* __cplusplus */
