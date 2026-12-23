#pragma once

// Shared RPU file reader for the offline (cm_offline) and legacy DEE readers.
//
// The whole file is read into one buffer; the readers split it into zero-copy
// NAL views and parse only the active prefix, so no per-NAL copy is made.

#include <cstdint>
#include <filesystem>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace dvtrim {

inline std::vector<std::uint8_t> read_rpu_file(const std::filesystem::path &rpu_path) {
    std::error_code status_error;
    const bool regular_file = std::filesystem::is_regular_file(rpu_path, status_error);
    if (status_error || !regular_file) {
        throw std::runtime_error("cannot open RPU file: " + rpu_path.string());
    }
    std::ifstream in(rpu_path, std::ios::binary);
    if (!in) {
        throw std::runtime_error("cannot open RPU file: " + rpu_path.string());
    }
    in.seekg(0, std::ios::end);
    const std::streamoff end = in.tellg();
    if (end < 0) {
        throw std::runtime_error("cannot determine RPU file size: " + rpu_path.string());
    }
    in.seekg(0, std::ios::beg);
    std::vector<std::uint8_t> data(static_cast<std::size_t>(end));
    if (end > 0 && !in.read(reinterpret_cast<char *>(data.data()), end)) {
        throw std::runtime_error("cannot read RPU file: " + rpu_path.string());
    }
    if (data.empty()) throw std::runtime_error("RPU file is empty");
    return data;
}

}  // namespace dvtrim
