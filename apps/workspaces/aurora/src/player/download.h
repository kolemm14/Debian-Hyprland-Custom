// The Downloader tab of Play3r, the part that needs no window: what a link may be, the arguments given to yt-dlp, and how the lines it prints are read.
// (tests/player/test_download.cpp runs it alone.)
#pragma once
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

namespace download {

enum class Format { Mp3, M4a, Opus };
constexpr int kFormats = 3, kQualities = 3;

inline const char* formatName(int f) { return f == 1 ? "M4A" : f == 2 ? "Opus" : "MP3"; }
inline const char* formatCodec(int f) { return f == 1 ? "m4a" : f == 2 ? "opus" : "mp3"; }
inline int qualityKbps(int q) { return q == 0 ? 128 : q == 2 ? 320 : 192; }

// A link to download: http or https, a host, no spaces or control characters, not too long (it goes to a program as one argument).
inline std::string trimmed(const std::string& s) {
    size_t a = 0, b = s.size();
    while (a < b && (s[a] == ' ' || s[a] == '\t' || s[a] == '\n' || s[a] == '\r')) a++;
    while (b > a && (s[b - 1] == ' ' || s[b - 1] == '\t' || s[b - 1] == '\n' || s[b - 1] == '\r')) b--;
    return s.substr(a, b - a);
}
inline bool validUrl(const std::string& url) {
    if (url.size() < 12 || url.size() > 2048) return false;
    const size_t scheme = url.rfind("https://", 0) == 0 ? 8 : url.rfind("http://", 0) == 0 ? 7 : 0;
    if (scheme == 0 || scheme >= url.size()) return false;
    for (char c : url) if (static_cast<unsigned char>(c) <= 0x20 || c == 0x7f) return false;
    const size_t hostEnd = url.find_first_of("/?#", scheme);
    const std::string host = url.substr(scheme, hostEnd == std::string::npos ? std::string::npos : hostEnd - scheme);
    return host.size() >= 3 && host.find('.') != std::string::npos && host[0] != '.' && host[0] != '-';
}

// The program and its arguments. The link goes last, after "--", so that it can never be taken for an option. yt-dlp prints a line for what we need:
//   TITLE<tab>name        when it knows the name
//   PROG downloaded total estimate speed     while it downloads (NA when it does not know)
//   DONE<tab>/the/file    when the file is where it will stay
inline std::vector<std::string> arguments(const std::string& url, const std::string& dir, int format, int quality) {
    std::vector<std::string> a{"yt-dlp",
                               "--ignore-config", "--no-warnings", "--newline", "--progress", "--no-simulate", "--playlist-items", "1", "--no-playlist",
                               "--print", "before_dl:TITLE\t%(title)s",
                               "--progress-template", "download:PROG %(progress.downloaded_bytes)s %(progress.total_bytes)s %(progress.total_bytes_estimate)s %(progress.speed)s",
                               "--print", "after_move:DONE\t%(filepath)s",
                               "-x", "--audio-format", formatCodec(format), "--embed-metadata",
                               "-P", dir, "-o", "%(title).150B.%(ext)s"};
    if (format != 2) { a.push_back("--embed-thumbnail"); a.push_back("--convert-thumbnails"); a.push_back("jpg"); }  // (Opus keeps no picture without extra tools)
    a.push_back("--audio-quality");
    a.push_back(std::to_string(qualityKbps(quality)) + "K");
    a.push_back("--");
    a.push_back(url);
    return a;
}

// What a line of yt-dlp says.
struct Line {
    enum Kind { Other, Title, Progress, Done, Error } kind = Other;
    std::string text;       // the title, the file or the error
    double fraction = 0;    // Progress: 0..1 (0 when the size is not known)
    double speed = 0;       // Progress: bytes per second (0 when it is not known)
};
inline double number(const std::string& s) {
    if (s.empty() || s == "NA" || s == "None") return 0;
    const double v = std::atof(s.c_str());
    return v > 0 ? v : 0;
}
inline Line parseLine(const std::string& raw) {
    std::string line = raw;
    while (!line.empty() && (line.back() == '\n' || line.back() == '\r')) line.pop_back();
    Line out;
    if (line.rfind("TITLE\t", 0) == 0) { out.kind = Line::Title; out.text = line.substr(6); }
    else if (line.rfind("DONE\t", 0) == 0) { out.kind = Line::Done; out.text = line.substr(5); }
    else if (line.rfind("ERROR:", 0) == 0) { out.kind = Line::Error; out.text = trimmed(line.substr(6)); }
    else if (line.rfind("PROG ", 0) == 0) {
        std::vector<std::string> f;
        size_t p = 5;
        while (p <= line.size()) {
            const size_t q = line.find(' ', p);
            f.push_back(line.substr(p, q == std::string::npos ? std::string::npos : q - p));
            if (q == std::string::npos) break;
            p = q + 1;
        }
        f.resize(4);
        const double done = number(f[0]), total = number(f[1]) > 0 ? number(f[1]) : number(f[2]);
        out.kind = Line::Progress;
        out.fraction = total > 0 ? std::clamp(done / total, 0.0, 1.0) : 0;
        out.speed = number(f[3]);
    }
    return out;
}

// The speed as the list shows it: "1.4 MB/s".
inline std::string speedText(double bytesPerSecond) {
    if (bytesPerSecond <= 0) return "";
    char buf[32];
    if (bytesPerSecond >= 1024 * 1024) std::snprintf(buf, sizeof buf, "%.1f MB/s", bytesPerSecond / (1024 * 1024));
    else std::snprintf(buf, sizeof buf, "%.0f KB/s", bytesPerSecond / 1024);
    return buf;
}

// The command that installs yt-dlp, by the package manager that is there (the name of the manager is what is asked: "pacman", "dnf"...).
inline std::string installCommand(const std::string& manager) {
    if (manager == "pacman") return "sudo pacman -S yt-dlp";
    if (manager == "dnf") return "sudo dnf install yt-dlp";
    if (manager == "apt") return "sudo apt install yt-dlp";
    return "pipx install yt-dlp";
}

}  // namespace download
