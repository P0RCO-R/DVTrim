#include "xml_min.hpp"

#include <cctype>
#include <cstdlib>
#include <fstream>
#include <stdexcept>
#include <vector>

namespace p1 {
namespace {

std::string slurp(const std::string& path) {
    std::ifstream f(path, std::ios::binary);
    if (!f) throw std::runtime_error("cannot open " + path);
    f.seekg(0, std::ios::end);
    std::streamoff n = f.tellg();
    f.seekg(0, std::ios::beg);
    std::string b(static_cast<std::size_t>(n), '\0');
    if (n > 0 && !f.read(&b[0], n)) throw std::runtime_error("cannot read " + path);
    return b;
}

std::string trim(const std::string& s) {
    std::size_t a = 0, b = s.size();
    while (a < b && std::isspace(static_cast<unsigned char>(s[a]))) ++a;
    while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;
    return s.substr(a, b - a);
}

// Text of the first <tag>...</tag> inside [from,to).  Empty if absent.
bool tag_text(const std::string& s, std::size_t from, std::size_t to, const std::string& tag,
              std::string* out) {
    const std::string open = "<" + tag + ">";
    const std::string close = "</" + tag + ">";
    std::size_t a = s.find(open, from);
    if (a == std::string::npos || a >= to) return false;
    a += open.size();
    std::size_t b = s.find(close, a);
    if (b == std::string::npos || b > to) return false;
    *out = trim(s.substr(a, b - a));
    return true;
}

// Find the next block <prefix ...> ... </close> starting at pos.
bool next_block(const std::string& s, std::size_t& pos, const std::string& prefix,
                const std::string& close, std::size_t* body_begin, std::size_t* body_end,
                std::string* attrs) {
    std::size_t a = s.find(prefix, pos);
    if (a == std::string::npos) return false;
    std::size_t gt = s.find('>', a + prefix.size());
    if (gt == std::string::npos) return false;
    *attrs = s.substr(a + prefix.size(), gt - (a + prefix.size()));
    std::size_t b = s.find(close, gt + 1);
    if (b == std::string::npos) return false;
    *body_begin = gt + 1;
    *body_end = b;
    pos = b + close.size();
    return true;
}

bool attr_is(const std::string& attrs, const std::string& name, const std::string& value) {
    const std::string key = name + "=\"";
    std::size_t p = attrs.find(key);
    if (p == std::string::npos) return false;
    p += key.size();
    std::size_t q = attrs.find('"', p);
    if (q == std::string::npos) return false;
    return attrs.compare(p, q - p, value) == 0;
}

std::vector<double> numbers(const std::string& text) {
    std::vector<double> out;
    const char* p = text.c_str();
    while (*p) {
        while (*p && (std::isspace(static_cast<unsigned char>(*p)) || *p == ',')) ++p;
        if (!*p) break;
        char* end = nullptr;
        double v = std::strtod(p, &end);
        if (end == p) throw std::runtime_error("xml: bad number list: " + text);
        out.push_back(v);
        p = end;
    }
    return out;
}

void require(bool ok, const std::string& msg) {
    if (!ok) throw std::runtime_error("xml: " + msg);
}

}  // namespace

XmlParams parse_cm29_xml(const std::string& path, int target_id) {
    const std::string s = slurp(path);
    XmlParams out;

    // --- L1 ImageCharacter: first DolbyEDR level="1" block with the child.
    bool have_l1 = false;
    {
        std::size_t pos = 0, b = 0, e = 0;
        std::string attrs, text;
        while (next_block(s, pos, "<DolbyEDR", "</DolbyEDR>", &b, &e, &attrs)) {
            if (!attr_is(attrs, "level", "1")) continue;
            if (tag_text(s, b, e, "ImageCharacter", &text)) {
                auto v = numbers(text);
                require(v.size() == 3, "L1 ImageCharacter must have 3 values");
                for (int i = 0; i < 3; ++i) out.l1[i] = v[i];
                have_l1 = true;
                break;
            }
        }
    }
    require(have_l1, "no Level 1 ImageCharacter");

    // --- L2 Trim for target_id: first DolbyEDR level="2" with matching TID.
    bool have_trim = false;
    {
        std::size_t pos = 0, b = 0, e = 0;
        std::string attrs, tid, trim;
        while (next_block(s, pos, "<DolbyEDR", "</DolbyEDR>", &b, &e, &attrs)) {
            if (!attr_is(attrs, "level", "2")) continue;
            if (!tag_text(s, b, e, "TID", &tid)) continue;
            if (std::atoi(tid.c_str()) != target_id) continue;
            if (!tag_text(s, b, e, "Trim", &trim)) continue;
            auto v = numbers(trim);
            require(v.size() == 9, "Trim must have 9 values");
            for (int i = 0; i < 9; ++i) out.trim[i] = v[i];
            have_trim = true;
            break;
        }
    }
    require(have_trim, "no Level 2 Trim for TID");

    // --- MasteringDisplay (first).
    {
        std::size_t pos = 0, b = 0, e = 0;
        std::string attrs, text;
        require(next_block(s, pos, "<MasteringDisplay", "</MasteringDisplay>", &b, &e, &attrs),
                "no MasteringDisplay");
        if (tag_text(s, b, e, "MinimumBrightness", &text)) out.source_min_nits = std::strtod(text.c_str(), nullptr);
        if (tag_text(s, b, e, "PeakBrightness", &text)) out.source_max_nits = std::strtod(text.c_str(), nullptr);
    }

    // --- TargetDisplay with matching ID.
    bool have_target = false;
    {
        std::size_t pos = 0, b = 0, e = 0;
        std::string attrs, id, text;
        while (next_block(s, pos, "<TargetDisplay", "</TargetDisplay>", &b, &e, &attrs)) {
            if (!tag_text(s, b, e, "ID", &id)) continue;
            if (std::atoi(id.c_str()) != target_id) continue;
            if (tag_text(s, b, e, "MinimumBrightness", &text)) out.target_min_nits = std::strtod(text.c_str(), nullptr);
            if (tag_text(s, b, e, "PeakBrightness", &text)) out.target_max_nits = std::strtod(text.c_str(), nullptr);
            have_target = true;
            break;
        }
    }
    require(have_target, "no TargetDisplay with requested ID");
    return out;
}

}  // namespace p1
