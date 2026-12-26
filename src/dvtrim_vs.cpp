// DVTrim native VapourSynth 4 filter adapter.
//
// Builds against the vendored VapourSynth 4 plugin headers with the default
// API 4.0 target (VS_USE_LATEST_API is deliberately not defined) and exports
// the VapourSynthPluginInit2 entry point.  The filter converts a YUV420P12
// clip to SDR YUV420P16 through the existing DVTrim C ABI and mirrors the
// frame-property policy of the Python wrapper.
//
// Ownership and lifetime:
//   * mapGetNode() returns a new VSNode reference.  That reference is stored
//     in the filter instance data and is also passed to createVideoFilter()
//     as the rpStrictSpatial dependency.  createVideoFilter() does not consume
//     the dependency reference, so the filter owns it and releases it exactly
//     once in the free callback (or on an early create error).  The node is
//     therefore alive for as long as getFrame() can be called.
//   * createVideoFilter() takes ownership of the instance data on success.
//   * The instance data is immutable after creation.  dvt_clip is read-only
//     after dvt_create_ex() and dvt_render() is safe to call concurrently, so
//     getFrame() runs on any number of VapourSynth worker threads without a
//     lock and without calling Python.
//   * dvt_create_ex() delivers warnings synchronously during create; they are
//     forwarded to the VapourSynth log with logMessage(mtWarning, ...).  The
//     short-RPU wording keeps the suffix used by the Python wrapper.

#include "VapourSynth4.h"
#include "VSConstants4.h"
#include "VSHelper4.h"

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <exception>
#include <new>
#include <string>

#include "cm29_api.h"

namespace {

constexpr int kErrorBufferSize = 1024;

struct DVTrimWarningSink {
    const VSAPI *vsapi;
    VSCore *core;
};

// dvt_warning_fn2: messages are only valid for the duration of the callback,
// so they are copied into the log message before returning.
void dvtrimWarningCallback(void *user, const dvt_warning_event *event) noexcept {
    if (user == nullptr || event == nullptr) return;
    const auto *sink = static_cast<const DVTrimWarningSink *>(user);
    if (sink->vsapi == nullptr || sink->core == nullptr) return;
    try {
        std::string text = "DVTrim: ";
        if (event->message != nullptr && event->message[0] != '\0') {
            text += event->message;
        } else {
            text += "warning code ";
            text += std::to_string(event->code);
        }
        if (event->code == DVT_WARN_SHORT_RPU) {
            // Keep the 1.1.0 Python short-RPU wording.
            text += "; frames after the last RPU frame repeat its metadata";
        }
        sink->vsapi->logMessage(mtWarning, text.c_str(), sink->core);
    } catch (...) {
        // A warning must never make clip creation fail.
    }
}

struct DVTrimData {
    const VSAPI *vsapi;
    VSNode *input;  // owned reference, released by dvtrimFree()
    dvt_clip *clip; // owned, destroyed by dvtrimFree()
    VSVideoFormat outFormat;
    int64_t rangeLimited; // _Range value for the running API version
};

// Owns the VSNode reference until it is handed to the filter instance.
struct NodeGuard {
    const VSAPI *vsapi;
    VSNode *node;

    ~NodeGuard() {
        if (node != nullptr) vsapi->freeNode(node);
    }

    VSNode *release() {
        VSNode *result = node;
        node = nullptr;
        return result;
    }
};

// Owns the dvt_clip until it is handed to the filter instance.
struct ClipGuard {
    dvt_clip *clip;

    ~ClipGuard() {
        if (clip != nullptr) dvt_destroy(clip);
    }

    dvt_clip *release() {
        dvt_clip *result = clip;
        clip = nullptr;
        return result;
    }
};

// Mirrors DVTrim.py::_is_cleared_prop(): strip at most one leading underscore,
// then clear the HDR/DV/HDR10+ prefixes and the exact MaxCLL/MaxFALL keys.
// _ColorRange is cleared only in its exact legacy spelling.  The match stays
// anchored, so unrelated keys that merely contain "HDR" or start with another
// underscore are preserved.
bool isClearedProp(const char *key) {
    if (key == nullptr) return false;
    if (std::strcmp(key, "_ColorRange") == 0) return true;
    const char *base = (key[0] == '_') ? key + 1 : key;
    if (std::strcmp(base, "MaxCLL") == 0 || std::strcmp(base, "MaxFALL") == 0) return true;
    static const char *const kPrefixes[] = {
        "DolbyVision",
        "HDR10",
        "MasteringDisplay",
        "ContentLightLevel",
    };
    for (const char *prefix : kPrefixes) {
        if (std::strncmp(base, prefix, std::strlen(prefix)) == 0) return true;
    }
    return false;
}

const VSFrame *VS_CC dvtrimGetFrame(int n, int activationReason, void *instanceData,
                                    void **frameData, VSFrameContext *frameCtx, VSCore *core,
                                    const VSAPI *vsapi) {
    (void)frameData;
    auto *data = static_cast<DVTrimData *>(instanceData);
    if (data == nullptr) return nullptr;

    if (activationReason == arInitial) {
        // The filter only ever needs input frame n.
        vsapi->requestFrameFilter(n, data->input, frameCtx);
        return nullptr;
    }

    if (activationReason != arAllFramesReady) return nullptr;

    const VSFrame *src = vsapi->getFrameFilter(n, data->input, frameCtx);
    if (src == nullptr) {
        // The input node already recorded the error; propagate it unchanged.
        return nullptr;
    }

    const int width = vsapi->getFrameWidth(src, 0);
    const int height = vsapi->getFrameHeight(src, 0);
    if (width < 2 || height < 2 || (width & 1) != 0 || (height & 1) != 0) {
        vsapi->freeFrame(src);
        vsapi->setFilterError("DVTrim: input frame has invalid dimensions", frameCtx);
        return nullptr;
    }

    // propSrc copies all source frame properties; the HDR/DV ones are removed
    // and the SDR tags are set below, so no unrelated property is lost.
    VSFrame *dst = vsapi->newVideoFrame(&data->outFormat, width, height, src, core);
    if (dst == nullptr) {
        vsapi->freeFrame(src);
        vsapi->setFilterError("DVTrim: failed to allocate the output frame", frameCtx);
        return nullptr;
    }

    dvt_frame_input input{};
    input.y = reinterpret_cast<const uint16_t *>(vsapi->getReadPtr(src, 0));
    input.u = reinterpret_cast<const uint16_t *>(vsapi->getReadPtr(src, 1));
    input.v = reinterpret_cast<const uint16_t *>(vsapi->getReadPtr(src, 2));
    input.y_stride = static_cast<size_t>(vsapi->getStride(src, 0));
    input.u_stride = static_cast<size_t>(vsapi->getStride(src, 1));
    input.v_stride = static_cast<size_t>(vsapi->getStride(src, 2));

    dvt_frame_output output{};
    output.y = reinterpret_cast<uint16_t *>(vsapi->getWritePtr(dst, 0));
    output.u = reinterpret_cast<uint16_t *>(vsapi->getWritePtr(dst, 1));
    output.v = reinterpret_cast<uint16_t *>(vsapi->getWritePtr(dst, 2));
    output.y_stride = static_cast<size_t>(vsapi->getStride(dst, 0));
    output.u_stride = static_cast<size_t>(vsapi->getStride(dst, 1));
    output.v_stride = static_cast<size_t>(vsapi->getStride(dst, 2));

    char error[kErrorBufferSize] = {};
    const int rc = dvt_render(data->clip, static_cast<uint64_t>(n),
                              static_cast<uint32_t>(width), static_cast<uint32_t>(height),
                              &input, &output, nullptr, error, sizeof(error));
    if (rc != DVT_OK) {
        vsapi->freeFrame(dst);
        vsapi->freeFrame(src);
        if (error[0] != '\0') {
            vsapi->setFilterError(error, frameCtx);
        } else {
            char message[128];
            std::snprintf(message, sizeof(message),
                          "DVTrim: dvt_render failed with status %d", rc);
            vsapi->setFilterError(message, frameCtx);
        }
        return nullptr;
    }

    // Drop the HDR/Dolby Vision/HDR10+ properties and tag SDR BT.709.
    // Iterate backwards so deleting a key does not disturb unvisited indices.
    VSMap *props = vsapi->getFramePropertiesRW(dst);
    const int numKeys = vsapi->mapNumKeys(props);
    for (int i = numKeys - 1; i >= 0; --i) {
        const char *key = vsapi->mapGetKey(props, i);
        if (isClearedProp(key)) vsapi->mapDeleteKey(props, key);
    }
    vsapi->mapSetInt(props, "_Matrix", VSC_MATRIX_BT709, 0);
    vsapi->mapSetInt(props, "_Transfer", VSC_TRANSFER_BT709, 0);
    vsapi->mapSetInt(props, "_Primaries", VSC_PRIMARIES_BT709, 0);
    vsapi->mapSetInt(props, "_Range", data->rangeLimited, 0);
    vsapi->mapSetInt(props, "_ChromaLocation", VSC_CHROMA_LEFT, 0);

    vsapi->freeFrame(src);
    return dst;
}

void VS_CC dvtrimFree(void *instanceData, VSCore *core, const VSAPI *vsapi) {
    (void)core;
    auto *data = static_cast<DVTrimData *>(instanceData);
    if (data == nullptr) return;
    if (data->clip != nullptr) dvt_destroy(data->clip);
    if (data->input != nullptr) vsapi->freeNode(data->input);
    delete data;
}

void VS_CC dvtrimCreate(const VSMap *in, VSMap *out, void *userData, VSCore *core,
                        const VSAPI *vsapi) {
    (void)userData;
    try {
        int mapError = 0;
        VSNode *input = vsapi->mapGetNode(in, "clip", 0, &mapError);
        if (input == nullptr || mapError != 0) {
            if (input != nullptr) vsapi->freeNode(input);
            vsapi->mapSetError(out, "DVTrim: clip must be a video node");
            return;
        }
        NodeGuard nodeGuard{vsapi, input};

        if (vsapi->getNodeType(input) != mtVideo) {
            vsapi->mapSetError(out, "DVTrim: clip must be a video node");
            return;
        }
        const VSVideoInfo *srcVi = vsapi->getVideoInfo(input);
        if (srcVi == nullptr) {
            vsapi->mapSetError(out, "DVTrim: clip has no video info");
            return;
        }

        const VSVideoFormat &format = srcVi->format;
        if (format.colorFamily != cfYUV || format.sampleType != stInteger ||
            format.bitsPerSample != 12 || format.subSamplingW != 1 ||
            format.subSamplingH != 1) {
            char name[32] = {};
            if (vsapi->getVideoFormatName(&format, name) == 0) {
                std::snprintf(name, sizeof(name), "unknown");
            }
            char message[128];
            std::snprintf(message, sizeof(message),
                          "DVTrim: clip must be YUV420P12 (got %s)", name);
            vsapi->mapSetError(out, message);
            return;
        }
        if (!vsh::isConstantVideoFormat(srcVi)) {
            vsapi->mapSetError(out, "DVTrim: clip must have a fixed resolution");
            return;
        }
        const int width = srcVi->width;
        const int height = srcVi->height;
        if (width < 2 || height < 2 || (width & 1) != 0 || (height & 1) != 0) {
            char message[128];
            std::snprintf(message, sizeof(message),
                          "DVTrim: clip dimensions must be even and at least 2x2 (got %dx%d)",
                          width, height);
            vsapi->mapSetError(out, message);
            return;
        }
        const int numFrames = srcVi->numFrames;
        if (numFrames <= 0) {
            vsapi->mapSetError(out, "DVTrim: clip has no frames");
            return;
        }

        int rpuError = 0;
        const char *rpuData = vsapi->mapGetData(in, "rpu", 0, &rpuError);
        int rpuSize = 0;
        if (rpuData != nullptr) {
            rpuSize = vsapi->mapGetDataSize(in, "rpu", 0, &rpuError);
        }
        if (rpuData == nullptr || rpuError != 0 || rpuSize <= 0) {
            vsapi->mapSetError(out, "DVTrim: rpu must be a non-empty UTF-8 path");
            return;
        }
        if (std::memchr(rpuData, '\0', static_cast<size_t>(rpuSize)) != nullptr) {
            vsapi->mapSetError(out, "DVTrim: RPU path must not contain NUL bytes");
            return;
        }
        const std::string rpuPath(rpuData, static_cast<size_t>(rpuSize));

        dvt_engine engine = DVT_ENGINE_CM_OFFLINE;
        int engineError = 0;
        const char *engineData = vsapi->mapGetData(in, "engine", 0, &engineError);
        if (engineData != nullptr) {
            int engineSize = vsapi->mapGetDataSize(in, "engine", 0, &engineError);
            if (engineError != 0 || engineSize < 0) {
                vsapi->mapSetError(out,
                                   "DVTrim: engine must be 'cm_offline' or 'dee'");
                return;
            }
            const std::string engineName(engineData, static_cast<size_t>(engineSize));
            if (engineName == "cm_offline") {
                engine = DVT_ENGINE_CM_OFFLINE;
            } else if (engineName == "dee") {
                engine = DVT_ENGINE_DEE;
            } else {
                const std::string message =
                    "DVTrim: engine must be 'cm_offline' or 'dee' (got '" + engineName + "')";
                vsapi->mapSetError(out, message.c_str());
                return;
            }
        } else if (engineError != peUnset) {
            vsapi->mapSetError(out, "DVTrim: engine must be 'cm_offline' or 'dee'");
            return;
        }

        dvt_create_opts opts{};
        opts.struct_size = sizeof(opts);
        opts.engine = static_cast<uint32_t>(engine);
        opts.warning_mode = DVT_WARN_MODE_AGGREGATE;

        DVTrimWarningSink sink{vsapi, core};
        dvt_clip *clip = nullptr;
        char error[kErrorBufferSize] = {};
        const int rc = dvt_create_ex(rpuPath.c_str(), static_cast<uint64_t>(numFrames),
                                     &opts, &dvtrimWarningCallback, &sink, &clip,
                                     error, sizeof(error));
        if (rc != DVT_OK || clip == nullptr) {
            if (clip != nullptr) dvt_destroy(clip);
            if (error[0] != '\0') {
                // Keep the native "dvt_create_ex: ..." prefix and detail.
                vsapi->mapSetError(out, error);
            } else if (rc == DVT_OK) {
                vsapi->mapSetError(out, "DVTrim: dvt_create_ex returned no clip");
            } else {
                vsapi->mapSetError(out, "dvt_create_ex: unknown error");
            }
            return;
        }
        ClipGuard clipGuard{clip};

        VSVideoFormat outFormat{};
        if (vsapi->queryVideoFormat(&outFormat, cfYUV, stInteger, 16, 1, 1, core) == 0) {
            vsapi->mapSetError(out, "DVTrim: failed to query the YUV420P16 output format");
            return;
        }
        VSVideoInfo outVi = *srcVi;
        outVi.format = outFormat;

        auto *data = new (std::nothrow) DVTrimData{};
        if (data == nullptr) {
            vsapi->mapSetError(out, "DVTrim: out of memory");
            return;
        }
        data->vsapi = vsapi;
        data->input = nodeGuard.release();
        data->clip = clipGuard.release();
        data->outFormat = outFormat;
        // _Range changed meaning in API 4.2 (limited is 0 from 4.2 on, 1
        // before).  VSConstants4.h is compiled for API 4.0, so the value must
        // be chosen from the running core's API version, not a compile-time
        // constant.
        const int apiVersion = vsapi->getAPIVersion();
        const int apiMajor = apiVersion >> 16;
        const int apiMinor = apiVersion & 0xFFFF;
        data->rangeLimited = (apiMajor > 4 || (apiMajor == 4 && apiMinor >= 2)) ? 0 : 1;

        VSFilterDependency dependency{data->input, rpStrictSpatial};
        vsapi->createVideoFilter(out, "DVTrim", &outVi, dvtrimGetFrame, dvtrimFree,
                                 fmParallel, &dependency, 1, data, core);
    } catch (const std::exception &e) {
        char message[512];
        std::snprintf(message, sizeof(message), "DVTrim: %s", e.what());
        vsapi->mapSetError(out, message);
    } catch (...) {
        vsapi->mapSetError(out, "DVTrim: unknown error");
    }
}

} // namespace

VS_EXTERNAL_API(void) VapourSynthPluginInit2(VSPlugin *plugin, const VSPLUGINAPI *vspapi) {
    vspapi->configPlugin("com.dvtrim", "dvtrim", "DVTrim: Dolby Vision CM 2.9 to SDR BT.709",
                         VS_MAKE_VERSION(1, 2), VAPOURSYNTH_API_VERSION, 0, plugin);
    // VapourSynth 4 names the video-node argument type "vnode"; the
    // VapourSynth 3 spelling "clip" is rejected by the R82 argument parser.
    vspapi->registerFunction("DVTrim", "clip:vnode;rpu:data;engine:data:opt;", "clip:vnode;",
                             dvtrimCreate, nullptr, plugin);
}
