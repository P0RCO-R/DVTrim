#pragma once

// Shared Annex B NAL splitting for the offline (cm_offline) and legacy DEE
// RPU readers.
//
// A 4-byte start code (00 00 00 01) is preferred over the overlapping 3-byte
// form (00 00 01 at offset +1).  Bytes before the first start code are not a
// NAL: they must be zero padding.  Any non-zero byte before the first start
// code is reported to the caller so the readers can fail at RPU frame 0
// instead of silently using the next record as frame 0.  A buffer with no
// start code at all is left to the existing single-bare-NAL path.
//
// Empty payloads between consecutive start codes are preserved as empty NALs
// so later frame indices never shift.  The metadata selection policies of the
// two engines stay separate.

#include <cstddef>
#include <cstdint>
#include <vector>

namespace dvtrim::annexb {

struct SplitResult {
    std::vector<std::vector<std::uint8_t>> nals;
    bool has_start_code = false;
    bool nonzero_prefix = false;
};

// Zero-copy NAL view into the caller's buffer.  The buffer must outlive the
// view; the production readers parse the active prefix before the buffer is
// released and never return a view to their callers.
struct AnnexBNal {
    const std::uint8_t *ptr = nullptr;
    std::size_t len = 0;

    const std::uint8_t *data() const { return ptr; }
    std::size_t size() const { return len; }
    bool empty() const { return len == 0; }
};

struct SplitView {
    std::vector<AnnexBNal> nals;
    bool has_start_code = false;
    bool nonzero_prefix = false;
};

inline const char *leading_data_error() {
    return "non-zero data before the first Annex B start code";
}

inline SplitView split_view(const std::uint8_t *data, std::size_t size) {
    SplitView result;
    if (data == nullptr || size == 0) return result;
    struct Start {
        std::size_t pos;
        std::size_t len;
    };
    std::vector<Start> starts;
    for (std::size_t i = 0; i + 2 < size;) {
        if (data[i] == 0 && data[i + 1] == 0 && data[i + 2] == 1) {
            if (i > 0 && data[i - 1] == 0) {
                starts.push_back(Start{i - 1, 4});
                i += 3;
            } else {
                starts.push_back(Start{i, 3});
                i += 3;
            }
        } else {
            ++i;
        }
    }
    if (starts.empty()) return result;
    result.has_start_code = true;
    for (std::size_t i = 0; i < starts.front().pos; ++i) {
        if (data[i] != 0) {
            result.nonzero_prefix = true;
            break;
        }
    }
    result.nals.reserve(starts.size());
    for (std::size_t k = 0; k < starts.size(); ++k) {
        const std::size_t begin = starts[k].pos + starts[k].len;
        const std::size_t end = (k + 1 < starts.size()) ? starts[k + 1].pos : size;
        result.nals.push_back(AnnexBNal{data + begin, end - begin});
    }
    return result;
}

// Materialising form used by the public test helpers and legacy callers.
inline SplitResult split(const std::uint8_t *data, std::size_t size) {
    const SplitView view = split_view(data, size);
    SplitResult result;
    result.has_start_code = view.has_start_code;
    result.nonzero_prefix = view.nonzero_prefix;
    result.nals.reserve(view.nals.size());
    for (const AnnexBNal &nal : view.nals) {
        result.nals.emplace_back(nal.ptr, nal.ptr + nal.len);
    }
    return result;
}

}  // namespace dvtrim::annexb
