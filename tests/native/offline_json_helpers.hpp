// Minimal JSON emission helpers for the P1-B2b prototype tools/tests.
#pragma once

#include <cstdint>
#include <cstdio>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

namespace dvtjson {

inline std::string esc(const std::string &s) {
    std::string out;
    out.reserve(s.size() + 8);
    for (unsigned char c : s) {
        switch (c) {
            case '"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\b': out += "\\b"; break;
            case '\f': out += "\\f"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (c < 0x20) {
                    char buf[8];
                    std::snprintf(buf, sizeof buf, "\\u%04x", static_cast<unsigned>(c));
                    out += buf;
                } else {
                    out += static_cast<char>(c);
                }
        }
    }
    return out;
}

inline std::string quote(const std::string &s) { return "\"" + esc(s) + "\""; }

template <typename T>
inline std::string num(T v) {
    return std::to_string(v);
}
inline std::string boolean(bool v) { return v ? "true" : "false"; }

inline std::string array(const std::vector<std::string> &items) {
    std::string out = "[";
    for (std::size_t i = 0; i < items.size(); ++i) {
        if (i != 0) out += ",";
        out += items[i];
    }
    out += "]";
    return out;
}

using Field = std::pair<std::string, std::string>;

inline std::string object(const std::vector<Field> &fields) {
    std::string out = "{";
    for (std::size_t i = 0; i < fields.size(); ++i) {
        if (i != 0) out += ",";
        out += quote(fields[i].first) + ":" + fields[i].second;
    }
    out += "}";
    return out;
}

}  // namespace dvtjson
