#pragma once

#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <map>
#include <sstream>
#include <string>

namespace monitor_wallpapers {

using Paths = std::map<std::string, std::string>;

inline Paths load(const std::string& file) {
    Paths paths;
    std::ifstream input(file);
    for (std::string line; std::getline(input, line);) {
        std::istringstream row(line);
        std::string output, path;
        if (row >> std::quoted(output) >> std::quoted(path) && !output.empty() && !path.empty())
            paths[output] = path;
    }
    return paths;
}

inline bool save(const std::string& file, const Paths& paths) {
    const std::string temporary = file + ".tmp";
    std::error_code error;
    std::filesystem::create_directories(std::filesystem::path(file).parent_path(), error);
    if (error) return false;

    std::ofstream output(temporary, std::ios::trunc);
    for (const auto& [connector, path] : paths)
        output << std::quoted(connector) << ' ' << std::quoted(path) << '\n';
    output.close();
    if (output && std::rename(temporary.c_str(), file.c_str()) == 0) return true;
    std::remove(temporary.c_str());
    return false;
}

inline const std::string& resolve(const Paths& paths, const std::string& connector, const std::string& shared) {
    const auto it = paths.find(connector);
    if (it != paths.end()) {
        std::error_code error;
        if (std::filesystem::is_regular_file(it->second, error)) return it->second;
    }
    return shared;
}

}  // namespace monitor_wallpapers
