// Very small XML reader for the CM 2.9 v2.0.5 test XMLs: L1 ImageCharacter,
// L2 TID 1 Trim, MasteringDisplay and TargetDisplay min/max brightness.
// It is not a general XML parser; it matches the structure used by
// cm_offline_ref.parse_xml (P0-2/P0-3 test files).
#pragma once

#include <string>

namespace p1 {

struct XmlParams {
    double l1[3] = {0.0, 0.0, 0.0};
    double trim[9] = {0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0};
    double source_min_nits = 0.0001;
    double source_max_nits = 1000.0;
    double target_min_nits = 0.005;
    double target_max_nits = 100.0;
};

// Throws std::runtime_error with context on missing required elements.
XmlParams parse_cm29_xml(const std::string& path, int target_id = 1);

}  // namespace p1
