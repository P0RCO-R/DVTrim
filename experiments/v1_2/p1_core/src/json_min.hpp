// Minimal JSON reader for the P1-B1 prototype test harness (assets/mats_f32.json,
// param case tables).  Supports object, array, string, number, bool, null.
#pragma once

#include <cctype>
#include <cstdlib>
#include <cstring>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>

namespace p1 {

struct Json {
    enum class Type { Null, Bool, Number, String, Array, Object };
    Type type = Type::Null;
    bool boolean = false;
    double number = 0.0;
    std::string string;
    std::vector<Json> array;
    std::map<std::string, Json> object;

    bool is_null() const { return type == Type::Null; }
    bool has(const std::string& k) const {
        return type == Type::Object && object.find(k) != object.end();
    }
    const Json& at(const std::string& k) const {
        if (type != Type::Object) throw std::runtime_error("json: not an object");
        auto it = object.find(k);
        if (it == object.end()) throw std::runtime_error("json: missing key " + k);
        return it->second;
    }
    const Json& operator[](std::size_t i) const { return array.at(i); }
    double num() const {
        if (type != Type::Number) throw std::runtime_error("json: not a number");
        return number;
    }
};

class JsonParser {
public:
    explicit JsonParser(const std::string& s) : s_(s) {}

    Json parse() {
        Json v = value();
        ws();
        if (pos_ != s_.size()) throw std::runtime_error("json: trailing data");
        return v;
    }

private:
    const std::string& s_;
    std::size_t pos_ = 0;

    void ws() {
        while (pos_ < s_.size() && std::isspace(static_cast<unsigned char>(s_[pos_]))) ++pos_;
    }
    char peek() {
        if (pos_ >= s_.size()) throw std::runtime_error("json: unexpected end");
        return s_[pos_];
    }
    void expect(char c) {
        if (pos_ >= s_.size() || s_[pos_] != c) throw std::runtime_error("json: expected char");
        ++pos_;
    }
    bool lit(const char* t) {
        std::size_t n = std::strlen(t);
        if (s_.compare(pos_, n, t) == 0) {
            pos_ += n;
            return true;
        }
        return false;
    }
    Json value() {
        ws();
        char c = peek();
        if (c == '{') return object();
        if (c == '[') return array();
        if (c == '"') {
            Json v;
            v.type = Json::Type::String;
            v.string = str();
            return v;
        }
        if (c == 't') {
            if (!lit("true")) throw std::runtime_error("json: bad literal");
            Json v;
            v.type = Json::Type::Bool;
            v.boolean = true;
            return v;
        }
        if (c == 'f') {
            if (!lit("false")) throw std::runtime_error("json: bad literal");
            Json v;
            v.type = Json::Type::Bool;
            v.boolean = false;
            return v;
        }
        if (c == 'n') {
            if (!lit("null")) throw std::runtime_error("json: bad literal");
            return Json{};
        }
        return number();
    }
    Json object() {
        Json v;
        v.type = Json::Type::Object;
        expect('{');
        ws();
        if (peek() == '}') {
            ++pos_;
            return v;
        }
        for (;;) {
            ws();
            std::string k = str();
            ws();
            expect(':');
            v.object[k] = value();
            ws();
            if (peek() == ',') {
                ++pos_;
                continue;
            }
            expect('}');
            break;
        }
        return v;
    }
    Json array() {
        Json v;
        v.type = Json::Type::Array;
        expect('[');
        ws();
        if (peek() == ']') {
            ++pos_;
            return v;
        }
        for (;;) {
            v.array.push_back(value());
            ws();
            if (peek() == ',') {
                ++pos_;
                continue;
            }
            expect(']');
            break;
        }
        return v;
    }
    std::string str() {
        expect('"');
        std::string out;
        while (pos_ < s_.size()) {
            char c = s_[pos_++];
            if (c == '"') return out;
            if (c != '\\') {
                out.push_back(c);
                continue;
            }
            if (pos_ >= s_.size()) throw std::runtime_error("json: bad escape");
            char e = s_[pos_++];
            switch (e) {
                case '"': out.push_back('"'); break;
                case '\\': out.push_back('\\'); break;
                case '/': out.push_back('/'); break;
                case 'b': out.push_back('\b'); break;
                case 'f': out.push_back('\f'); break;
                case 'n': out.push_back('\n'); break;
                case 'r': out.push_back('\r'); break;
                case 't': out.push_back('\t'); break;
                case 'u': {
                    if (pos_ + 4 > s_.size()) throw std::runtime_error("json: bad \\u");
                    unsigned code = std::strtoul(s_.substr(pos_, 4).c_str(), nullptr, 16);
                    pos_ += 4;
                    if (code < 0x80) {
                        out.push_back(static_cast<char>(code));
                    } else if (code < 0x800) {
                        out.push_back(static_cast<char>(0xC0 | (code >> 6)));
                        out.push_back(static_cast<char>(0x80 | (code & 0x3F)));
                    } else {
                        out.push_back(static_cast<char>(0xE0 | (code >> 12)));
                        out.push_back(static_cast<char>(0x80 | ((code >> 6) & 0x3F)));
                        out.push_back(static_cast<char>(0x80 | (code & 0x3F)));
                    }
                    break;
                }
                default: throw std::runtime_error("json: bad escape");
            }
        }
        throw std::runtime_error("json: unterminated string");
    }
    Json number() {
        const char* begin = s_.c_str() + pos_;
        char* end = nullptr;
        double d = std::strtod(begin, &end);
        if (end == begin) throw std::runtime_error("json: bad number");
        pos_ = static_cast<std::size_t>(end - s_.c_str());
        Json v;
        v.type = Json::Type::Number;
        v.number = d;
        return v;
    }
};

inline Json parse_json(const std::string& text) { return JsonParser(text).parse(); }

}  // namespace p1
