// DVTrim 1.2.0 P1-B1 scalar core prototype CLI.
//
// Commands (test-only; not wired into the DVTrim build):
//   params        --xml FILE [--target N] [--out FILE]
//   params-json   --cases FILE [--out FILE]
//   kernel-a      --in FILE --out FILE        (lines: r g b -> I P T hex bits)
//   kernel-b      --xml FILE --in FILE --out FILE  (I P T bits -> Il Ps Ts bits)
//   lut           --in FILE --out FILE        (I P T bits -> r g b uint16)
//   pipeline      --xml FILE --in FILE --out FILE  (r g b -> r g b, full chain)
//   render        --xml FILE --input TIF --output TIF
//   info          print LUT domain / asset checks
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include "assets.hpp"
#include "cm29_params.hpp"
#include "json_min.hpp"
#include "kernels.hpp"
#include "p1_common.hpp"
#include "tiff_io.hpp"
#include "xml_min.hpp"

namespace {

const char* kDefaultAssets = "/mnt/data/DV/cm_offline_reverse/assets";
const char* kDefaultBinary = "/mnt/data/DV/extracted/cm_offline";

struct Args {
    std::string cmd;
    std::string xml, input, output, in_file, out_file, cases, params_json,
                assets = kDefaultAssets, binary = kDefaultBinary;
    bool raw = false;
    int target = 1;
};

Args parse_args(int argc, char** argv) {
    Args a;
    if (argc < 2) throw std::runtime_error("missing command");
    a.cmd = argv[1];
    for (int i = 2; i < argc; ++i) {
        std::string k = argv[i];
        auto next = [&]() -> std::string {
            if (i + 1 >= argc) throw std::runtime_error("missing value for " + k);
            return argv[++i];
        };
        if (k == "--xml") a.xml = next();
        else if (k == "--input") a.input = next();
        else if (k == "--output") a.output = next();
        else if (k == "--in") a.in_file = next();
        else if (k == "--out") a.out_file = next();
        else if (k == "--cases") a.cases = next();
        else if (k == "--params-json") a.params_json = next();
        else if (k == "--assets") a.assets = next();
        else if (k == "--binary") a.binary = next();
        else if (k == "--target") a.target = std::atoi(next().c_str());
        else if (k == "--raw") a.raw = true;
        else throw std::runtime_error("unknown option " + k);
    }
    return a;
}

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

void write_text(const std::string& path, const std::string& text) {
    if (path.empty()) {
        std::cout << text;
        return;
    }
    std::ofstream f(path, std::ios::binary);
    if (!f) throw std::runtime_error("cannot write " + path);
    f.write(text.data(), static_cast<std::streamsize>(text.size()));
    if (!f) throw std::runtime_error("cannot write " + path);
}

struct NamedField {
    const char* name;
    float value;
};
std::vector<NamedField> fields(const p1::Cm29Params& p) {
    return {
        {"target_min", p.target_min}, {"target_mid", p.target_mid},
        {"target_max", p.target_max}, {"target_min_pq", p.target_min_pq},
        {"target_max_pq", p.target_max_pq}, {"source_min", p.source_min},
        {"source_mid", p.source_mid}, {"source_max", p.source_max},
        {"source_min2", p.source_min2}, {"source_mid2", p.source_mid2},
        {"source_max2", p.source_max2}, {"slope_min", p.slope_min},
        {"slope_mid", p.slope_mid}, {"slope_max", p.slope_max},
        {"sor", p.sor}, {"c1", p.c1}, {"c2", p.c2}, {"c3", p.c3},
        {"slope", p.slope}, {"offset", p.offset}, {"power", p.power},
        {"chroma_weight", p.chroma_weight}, {"edge_weight", p.edge_weight},
        {"field_5c", p.field_5c}, {"ms_weight", p.ms_weight}, {"field_64", p.field_64},
    };
}

std::string params_json(const std::string& name, const p1::Cm29Params& p) {
    std::ostringstream o;
    o << "{\"name\":\"" << name << "\",\"bits\":{";
    bool first = true;
    for (const auto& f : fields(p)) {
        if (!first) o << ",";
        first = false;
        char buf[16];
        std::snprintf(buf, sizeof(buf), "%08x", p1::fbits(f.value));
        o << "\"" << f.name << "\":\"" << buf << "\"";
    }
    o << "},\"values\":{";
    first = true;
    o << std::setprecision(9);
    for (const auto& f : fields(p)) {
        if (!first) o << ",";
        first = false;
        o << "\"" << f.name << "\":" << static_cast<double>(f.value);
    }
    o << "}}";
    return o.str();
}

p1::ParamsInput params_input_from_xml(const std::string& path, int target) {
    p1::XmlParams x = p1::parse_cm29_xml(path, target);
    p1::ParamsInput in;
    for (int i = 0; i < 3; ++i) in.l1[i] = x.l1[i];
    for (int i = 0; i < 9; ++i) in.trim[i] = x.trim[i];
    in.source_min_nits = x.source_min_nits;
    in.source_max_nits = x.source_max_nits;
    in.target_min_nits = x.target_min_nits;
    in.target_max_nits = x.target_max_nits;
    return in;
}

p1::ParamsInput params_input_from_json_file(const std::string& path) {
    const p1::Json root = p1::parse_json(slurp(path));
    const p1::Json* c = &root;
    if (root.has("cases")) c = &root.at("cases").array.at(0);
    p1::ParamsInput in;
    const p1::Json& l1 = c->at("l1");
    for (int k = 0; k < 3; ++k) in.l1[k] = l1.array.at(k).num();
    if (c->has("l1_is_codes")) in.l1_is_codes = c->at("l1_is_codes").boolean;
    if (c->has("source_min_nits")) in.source_min_nits = c->at("source_min_nits").num();
    if (c->has("source_max_nits")) in.source_max_nits = c->at("source_max_nits").num();
    if (c->has("target_min_nits")) in.target_min_nits = c->at("target_min_nits").num();
    if (c->has("target_max_nits")) in.target_max_nits = c->at("target_max_nits").num();
    if (c->has("source_min_pq") && c->has("source_max_pq") &&
        !c->at("source_min_pq").is_null() && !c->at("source_max_pq").is_null()) {
        in.use_source_pq = true;
        in.source_min_pq = static_cast<int>(c->at("source_min_pq").num());
        in.source_max_pq = static_cast<int>(c->at("source_max_pq").num());
    }
    if (c->has("trim")) {
        const p1::Json& tr = c->at("trim");
        for (int k = 0; k < 9; ++k) in.trim[k] = tr.array.at(k).num();
    }
    return in;
}

std::vector<std::string> split_ws(const std::string& line) {
    std::vector<std::string> out;
    std::istringstream is(line);
    std::string tok;
    while (is >> tok) out.push_back(tok);
    return out;
}

std::uint32_t parse_hex(const std::string& s) {
    return static_cast<std::uint32_t>(std::strtoul(s.c_str(), nullptr, 16));
}

std::string hex32(float v) {
    char buf[16];
    std::snprintf(buf, sizeof(buf), "%08x", p1::fbits(v));
    return buf;
}

struct Core {
    p1::KernelAConsts ka;
    p1::Lut lut;
    void load(const Args& a) {
        ka.load(a.assets);
        lut.load(a.binary);
    }
    void pixel(const p1::Cm29Params& p, std::uint16_t r, std::uint16_t g, std::uint16_t b,
               std::uint16_t out[3]) const {
        const p1::Ipt ipt = p1::rgb16_to_ipt(ka, r, g, b);
        const p1::LutCoord c = p1::tone_ipt(p, ipt, lut.i_min, lut.i_max, lut.pt_max);
        lut.sample(c.I, c.P, c.T, out);
    }
};

void cmd_params(const Args& a) {
    p1::ParamsInput in = params_input_from_xml(a.xml, a.target);
    p1::Cm29Params p = p1::build_cm29_params(in);
    write_text(a.out_file, params_json(a.xml, p) + "\n");
}

void cmd_params_json(const Args& a) {
    const p1::Json root = p1::parse_json(slurp(a.cases));
    const p1::Json& cases = root.at("cases");
    std::ostringstream o;
    o << "{\"cases\":[";
    for (std::size_t i = 0; i < cases.array.size(); ++i) {
        const p1::Json& c = cases.array[i];
        p1::ParamsInput in;
        const p1::Json& l1 = c.at("l1");
        for (int k = 0; k < 3; ++k) in.l1[k] = l1.array.at(k).num();
        if (c.has("l1_is_codes")) in.l1_is_codes = c.at("l1_is_codes").boolean;
        if (c.has("source_min_nits")) in.source_min_nits = c.at("source_min_nits").num();
        if (c.has("source_max_nits")) in.source_max_nits = c.at("source_max_nits").num();
        if (c.has("target_min_nits")) in.target_min_nits = c.at("target_min_nits").num();
        if (c.has("target_max_nits")) in.target_max_nits = c.at("target_max_nits").num();
        if (c.has("source_min_pq") && c.has("source_max_pq") &&
            !c.at("source_min_pq").is_null() && !c.at("source_max_pq").is_null()) {
            in.use_source_pq = true;
            in.source_min_pq = static_cast<int>(c.at("source_min_pq").num());
            in.source_max_pq = static_cast<int>(c.at("source_max_pq").num());
        }
        if (c.has("trim")) {
            const p1::Json& tr = c.at("trim");
            for (int k = 0; k < 9; ++k) in.trim[k] = tr.array.at(k).num();
        }
        const std::string name = c.has("name") ? c.at("name").string : ("case" + std::to_string(i));
        p1::Cm29Params p = p1::build_cm29_params(in);
        if (i) o << ",";
        o << params_json(name, p);
    }
    o << "]}\n";
    write_text(a.out_file, o.str());
}

void cmd_kernel_a(const Args& a) {
    Core core;
    core.ka.load(a.assets);
    const std::string in = slurp(a.in_file);
    std::istringstream is(in);
    std::string line;
    std::ostringstream o;
    while (std::getline(is, line)) {
        auto tok = split_ws(line);
        if (tok.empty()) continue;
        if (tok.size() != 3) throw std::runtime_error("kernel-a: expected 3 values");
        const auto r = static_cast<std::uint16_t>(std::strtoul(tok[0].c_str(), nullptr, 10));
        const auto g = static_cast<std::uint16_t>(std::strtoul(tok[1].c_str(), nullptr, 10));
        const auto b = static_cast<std::uint16_t>(std::strtoul(tok[2].c_str(), nullptr, 10));
        const p1::Ipt ipt = p1::rgb16_to_ipt(core.ka, r, g, b);
        o << hex32(ipt.I) << " " << hex32(ipt.P) << " " << hex32(ipt.T) << "\n";
    }
    write_text(a.out_file, o.str());
}

void cmd_kernel_b(const Args& a) {
    Core core;
    core.ka.load(a.assets);
    core.lut.load(a.binary);
    const p1::Cm29Params p = p1::build_cm29_params(
        a.params_json.empty() ? params_input_from_xml(a.xml, a.target)
                              : params_input_from_json_file(a.params_json));
    const std::string in = slurp(a.in_file);
    std::istringstream is(in);
    std::string line;
    std::ostringstream o;
    while (std::getline(is, line)) {
        auto tok = split_ws(line);
        if (tok.empty()) continue;
        if (tok.size() != 3) throw std::runtime_error("kernel-b: expected 3 hex values");
        p1::Ipt ipt;
        ipt.I = p1::ffrom(parse_hex(tok[0]));
        ipt.P = p1::ffrom(parse_hex(tok[1]));
        ipt.T = p1::ffrom(parse_hex(tok[2]));
        const p1::LutCoord c = p1::tone_ipt(p, ipt, core.lut.i_min, core.lut.i_max, core.lut.pt_max);
        if (a.raw) o << hex32(c.If) << " " << hex32(c.I_adj) << "\n";
        else o << hex32(c.I) << " " << hex32(c.P) << " " << hex32(c.T) << "\n";
    }
    write_text(a.out_file, o.str());
}

void cmd_lut(const Args& a) {
    Core core;
    core.lut.load(a.binary);
    const std::string in = slurp(a.in_file);
    std::istringstream is(in);
    std::string line;
    std::ostringstream o;
    while (std::getline(is, line)) {
        auto tok = split_ws(line);
        if (tok.empty()) continue;
        if (tok.size() != 3) throw std::runtime_error("lut: expected 3 hex values");
        const float I = p1::ffrom(parse_hex(tok[0]));
        const float P = p1::ffrom(parse_hex(tok[1]));
        const float T = p1::ffrom(parse_hex(tok[2]));
        std::uint16_t rgb[3];
        core.lut.sample(I, P, T, rgb);
        o << rgb[0] << " " << rgb[1] << " " << rgb[2] << "\n";
    }
    write_text(a.out_file, o.str());
}

void cmd_pipeline(const Args& a) {
    Core core;
    core.load(a);
    const p1::Cm29Params p = p1::build_cm29_params(
        a.params_json.empty() ? params_input_from_xml(a.xml, a.target)
                              : params_input_from_json_file(a.params_json));
    const std::string in = slurp(a.in_file);
    std::istringstream is(in);
    std::string line;
    std::ostringstream o;
    while (std::getline(is, line)) {
        auto tok = split_ws(line);
        if (tok.empty()) continue;
        if (tok.size() != 3) throw std::runtime_error("pipeline: expected 3 values");
        const auto r = static_cast<std::uint16_t>(std::strtoul(tok[0].c_str(), nullptr, 10));
        const auto g = static_cast<std::uint16_t>(std::strtoul(tok[1].c_str(), nullptr, 10));
        const auto b = static_cast<std::uint16_t>(std::strtoul(tok[2].c_str(), nullptr, 10));
        std::uint16_t out[3];
        core.pixel(p, r, g, b, out);
        o << out[0] << " " << out[1] << " " << out[2] << "\n";
    }
    write_text(a.out_file, o.str());
}

void cmd_render(const Args& a) {
    Core core;
    core.load(a);
    const p1::Cm29Params p = p1::build_cm29_params(
        a.params_json.empty() ? params_input_from_xml(a.xml, a.target)
                              : params_input_from_json_file(a.params_json));
    p1::Image img = p1::read_rgb16_tiff(a.input);
    p1::Image out;
    out.width = img.width;
    out.height = img.height;
    out.data.resize(img.data.size());
    const std::size_t n = static_cast<std::size_t>(img.width) * img.height;
    for (std::size_t i = 0; i < n; ++i) {
        std::uint16_t rgb[3];
        core.pixel(p, img.data[i * 3], img.data[i * 3 + 1], img.data[i * 3 + 2], rgb);
        out.data[i * 3] = rgb[0];
        out.data[i * 3 + 1] = rgb[1];
        out.data[i * 3 + 2] = rgb[2];
    }
    p1::write_rgb16_tiff(a.output, out);
}

void cmd_info(const Args& a) {
    Core core;
    core.load(a);
    std::ostringstream o;
    o << std::setprecision(10);
    o << "lut_i_min=" << core.lut.i_min << " (" << hex32(core.lut.i_min) << ")\n";
    o << "lut_i_max=" << core.lut.i_max << " (" << hex32(core.lut.i_max) << ")\n";
    o << "lut_pt_max=" << core.lut.pt_max << " (" << hex32(core.lut.pt_max) << ")\n";
    o << "lut0[0]=" << core.ka.lut0[0] << " lut1[0]=" << core.ka.lut1[0]
      << " lut2[0]=" << core.ka.lut2[0] << "\n";
    o << "lut entries=" << core.lut.data.size() << "\n";
    write_text(a.out_file, o.str());
}

}  // namespace

int main(int argc, char** argv) {
    try {
        const Args a = parse_args(argc, argv);
        if (a.cmd == "params") cmd_params(a);
        else if (a.cmd == "params-json") cmd_params_json(a);
        else if (a.cmd == "kernel-a") cmd_kernel_a(a);
        else if (a.cmd == "kernel-b") cmd_kernel_b(a);
        else if (a.cmd == "lut") cmd_lut(a);
        else if (a.cmd == "pipeline") cmd_pipeline(a);
        else if (a.cmd == "render") cmd_render(a);
        else if (a.cmd == "info") cmd_info(a);
        else throw std::runtime_error("unknown command " + a.cmd);
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "p1_core: " << e.what() << "\n";
        return 1;
    }
}
