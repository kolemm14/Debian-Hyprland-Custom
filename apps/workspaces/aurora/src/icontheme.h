#pragma once

#include <algorithm>
#include <cctype>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <map>
#include <sstream>
#include <string>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>

namespace icon_theme {

inline std::vector<std::string> splitList(const std::string& value) {
    std::vector<std::string> out;
    std::istringstream in(value);
    for (std::string item; std::getline(in, item, ',');)
        if (!item.empty()) out.push_back(item);
    return out;
}

inline std::string lowercase(std::string value) {
    for (char& c : value) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return value;
}

struct ThemeDir {
    std::string path;
    int size = 0, minSize = 0, maxSize = 0, threshold = 2;
    bool scalable = false;
};
struct IconTheme {
    std::vector<std::string> roots;
    std::vector<ThemeDir> dirs;
    std::vector<std::string> inherits;
};

inline std::vector<std::string> iconBaseDirs(const std::string& home) {
    return {home + "/.local/share/icons", home + "/.icons", "/usr/share/icons", "/usr/local/share/icons",
            "/var/lib/flatpak/exports/share/icons", home + "/.local/share/flatpak/exports/share/icons"};
}

inline IconTheme loadTheme(const std::string& name, const std::string& home) {
    IconTheme t;
    std::string indexPath;
    // A theme can span multiple icon directories. Only one needs to provide its index.
    for (const auto& base : iconBaseDirs(home)) {
        const std::string root = base + "/" + name;
        struct stat st{};
        if (stat(root.c_str(), &st) != 0 || !S_ISDIR(st.st_mode)) continue;
        t.roots.push_back(root);
        if (indexPath.empty() && access((root + "/index.theme").c_str(), R_OK) == 0)
            indexPath = root + "/index.theme";
    }
    if (indexPath.empty()) return t;
    std::ifstream f(indexPath);
    std::string line, section;
    std::vector<std::string> listed;
    std::map<std::string, ThemeDir> dirs;
    while (std::getline(f, line)) {
        while (!line.empty() && (line.back() == '\r' || line.back() == ' ')) line.pop_back();
        if (line.empty() || line[0] == '#') continue;
        if (line[0] == '[') { section = line.substr(1, line.find(']') - 1); continue; }
        const size_t eq = line.find('=');
        if (eq == std::string::npos) continue;
        const std::string k = line.substr(0, eq), v = line.substr(eq + 1);
        if (section == "Icon Theme") {
            if (k == "Directories") listed = splitList(v);
            else if (k == "Inherits") t.inherits = splitList(v);
        } else {
            ThemeDir& d = dirs[section];
            d.path = section;
            if (k == "Size") { d.size = std::atoi(v.c_str()); if (!d.minSize) d.minSize = d.size; if (!d.maxSize) d.maxSize = d.size; }
            else if (k == "MinSize") d.minSize = std::atoi(v.c_str());
            else if (k == "MaxSize") d.maxSize = std::atoi(v.c_str());
            else if (k == "Threshold") d.threshold = std::atoi(v.c_str());
            else if (k == "Type") d.scalable = v == "Scalable";
        }
    }
    for (const auto& name2 : listed) {
        auto it = dirs.find(name2);
        if (it == dirs.end()) continue;
        const std::string path = lowercase(name2);
        if (path.find("symbolic") != std::string::npos) continue;
        t.dirs.push_back(it->second);
    }
    return t;
}

inline int dirDistance(const ThemeDir& d, int want) {
    if (d.scalable || d.minSize != d.maxSize) {
        if (want < d.minSize) return d.minSize - want;
        if (want > d.maxSize) return want - d.maxSize;
        return 0;
    }
    return std::abs(d.size - want);
}

inline std::string findInTheme(const IconTheme& t, const std::string& name, int want) {
    std::vector<const ThemeDir*> order;
    for (const auto& d : t.dirs) order.push_back(&d);
    std::stable_sort(order.begin(), order.end(),
                     [&](const ThemeDir* a, const ThemeDir* b) { return dirDistance(*a, want) < dirDistance(*b, want); });
    for (const ThemeDir* d : order)
        for (const auto& root : t.roots)
            for (const char* ext : {".svg", ".png"}) {
                const std::string path = root + "/" + d->path + "/" + name + ext;
                if (access(path.c_str(), R_OK) == 0) return path;
            }
    return "";
}

inline std::string currentIconTheme(const std::string& home) {
    static std::string kept;
    static struct timespec keptStamp = {};
    static std::chrono::steady_clock::time_point keptAt{};
    static bool have = false;
    struct stat st = {};
    const bool statOk = stat((home + "/.config/dconf/user").c_str(), &st) == 0;
    const auto now = std::chrono::steady_clock::now();
    if (have && (statOk ? (st.st_mtim.tv_sec == keptStamp.tv_sec && st.st_mtim.tv_nsec == keptStamp.tv_nsec) : now - keptAt < std::chrono::seconds(5))) return kept;
    FILE* f = popen("gsettings get org.gnome.desktop.interface icon-theme 2>/dev/null", "r");
    char buf[128] = {};
    const char* got = f ? std::fgets(buf, sizeof buf, f) : nullptr;
    if (f) pclose(f);
    std::string v = got ? buf : "";
    v.erase(std::remove_if(v.begin(), v.end(), [](char c) { return c == '\'' || c == '\n' || c == '"'; }), v.end());
    kept = v.empty() ? "hicolor" : v;
    keptStamp = st.st_mtim;
    keptAt = now;
    have = true;
    return kept;
}

inline std::string lookup(const std::string& name, int size, const std::string& home) {
    if (name.empty()) return "";
    if (name[0] == '/') return access(name.c_str(), R_OK) == 0 ? name : "";
    static std::map<std::string, IconTheme> cache;
    const auto theme = [&](const std::string& key) -> const IconTheme& {
        auto it = cache.find(key);
        if (it == cache.end()) it = cache.emplace(key, loadTheme(key, home)).first;
        return it->second;
    };
    std::vector<std::string> todo = {currentIconTheme(home)}, seen;
    for (size_t i = 0; i < todo.size(); i++) {
        const std::string th = todo[i];
        if (std::find(seen.begin(), seen.end(), th) != seen.end()) continue;
        seen.push_back(th);
        const IconTheme& entry = theme(th);
        const std::string hit = findInTheme(entry, name, size);
        if (!hit.empty()) return hit;
        for (const auto& parent : entry.inherits) todo.push_back(parent);
    }
    if (std::find(seen.begin(), seen.end(), "hicolor") == seen.end()) {
        const std::string hit = findInTheme(theme("hicolor"), name, size);
        if (!hit.empty()) return hit;
    }
    for (const char* ext : {".svg", ".png"}) {
        const std::string path = std::string("/usr/share/pixmaps/") + name + ext;
        if (access(path.c_str(), R_OK) == 0) return path;
    }
    // The installer ships Papirus, which covers applications missing from some themes.
    if (std::find(seen.begin(), seen.end(), "Papirus") == seen.end())
        return findInTheme(theme("Papirus"), name, size);
    return "";
}

}  // namespace icon_theme
