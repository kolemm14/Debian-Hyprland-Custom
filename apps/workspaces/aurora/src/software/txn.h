// What a running "pacman -Syu" tells, read line by line: the packages of the transaction, the phase it is in (checking, downloading, installing, hooks), how much
// is downloaded and installed, so the dialog of Softwar3 can show steps, counters and one row per package. It only reads text (tested alone in
// tests/software); if the output is not pacman's (flatpak, an AUR helper) nothing is found and the dialog shows the log instead.
#pragma once

#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <string>
#include <vector>

namespace sw {

struct TxnPackage {
    std::string name, from, to;
    double sizeMiB = 0;
    bool downloaded = false, installed = false;
};

struct TxnState {
    enum Phase { Checking, Downloading, Installing, Hooks, Done };
    std::vector<TxnPackage> packages;
    int phase = Checking;
    int total = 0;                          // the number in "Packages (87)"
    int installedCount = 0;
    double totalDownloadMiB = 0, downloadedMiB = 0, speedMiB = 0;
    std::string current;                    // the package being installed
    std::string liveName;                   // the file being downloaded now
    double livePct = 0;                     // its progress, 0..100
    bool kernel = false;                    // a kernel is among the packages (a reboot is advised)
    bool failed = false;
    bool inSummary = false, verboseTable = false;

    static double toMiB(double v, const std::string& unit) {
        if (unit == "B") return v / 1048576.0;
        if (unit == "KiB") return v / 1024.0;
        if (unit == "GiB") return v * 1024.0;
        return v;
    }
    static bool isUnit(const std::string& s) { return s == "B" || s == "KiB" || s == "MiB" || s == "GiB"; }
    static std::vector<std::string> words(const std::string& s) {
        std::vector<std::string> out;
        size_t i = 0;
        while (i < s.size()) {
            while (i < s.size() && std::isspace(static_cast<unsigned char>(s[i]))) i++;
            const size_t from = i;
            while (i < s.size() && !std::isspace(static_cast<unsigned char>(s[i]))) i++;
            if (i > from) out.push_back(s.substr(from, i - from));
        }
        return out;
    }
    // "mesa-25.1.0-1" is the package "mesa" (the version and the release come after the last two dashes).
    static std::string nameOf(const std::string& token) {
        size_t cut = token.rfind('-');
        if (cut == std::string::npos || cut == 0) return token;
        cut = token.rfind('-', cut - 1);
        return cut == std::string::npos || cut == 0 ? token : token.substr(0, cut);
    }
    static bool isKernel(const std::string& n) {
        if (n == "linux" || n == "linux-lts" || n == "linux-zen" || n == "linux-hardened" || n == "linux-rt" || n == "linux-rt-lts") return true;
        return n.rfind("linux-cachyos", 0) == 0 && n.find("headers") == std::string::npos && n.find("nvidia") == std::string::npos;
    }
    TxnPackage* find(const std::string& name) {
        for (TxnPackage& p : packages) if (p.name == name) return &p;
        return nullptr;
    }
    void add(TxnPackage p) {
        if (p.name.empty() || find(p.name)) return;
        kernel = kernel || isKernel(p.name);
        packages.push_back(std::move(p));
    }
    void addSummaryWords(const std::vector<std::string>& w) {
        if (verboseTable) {  // name, old version, new version, net change, download size: "mesa 1-1 2-1 1.0 MiB 12.0 MiB"
            if (w.size() >= 3 && w[0] != "Package" && w[0] != "Packages") {
                TxnPackage p;
                p.name = w[0].substr(w[0].find('/') == std::string::npos ? 0 : w[0].find('/') + 1);
                p.from = w[1];
                p.to = w[2];  // ("extra/mesa": the name has no repository)
                if (w.size() >= 5 && isUnit(w[w.size() - 1])) p.sizeMiB = toMiB(std::atof(w[w.size() - 2].c_str()), w.back());
                add(std::move(p));
            }
            return;
        }
        for (size_t i = 0; i < w.size(); i++) {
            if (w[i] == "->") continue;
            TxnPackage p;
            p.name = nameOf(w[i]);
            p.to = w[i].size() > p.name.size() ? w[i].substr(p.name.size() + 1) : "";
            add(std::move(p));
        }
    }
    // A download line: "name-1.0-1-x86_64  12.3 MiB  5.00 MiB/s 00:02 [####] 100%". Returns false when it is not one of a package.
    bool downloadLine(const std::string& line, std::string& name, double& pct, double& sizeMiB, double& speed) const {
        const auto w = words(line);
        if (w.size() < 5 || w.back().size() < 2 || w.back().back() != '%') return false;
        pct = std::atof(w.back().c_str());
        sizeMiB = 0;
        speed = 0;
        for (size_t i = 1; i + 1 < w.size(); i++) {
            if (isUnit(w[i]) && i >= 1 && sizeMiB == 0) sizeMiB = toMiB(std::atof(w[i - 1].c_str()), w[i]);
            else if (w[i].size() > 2 && w[i].substr(w[i].size() - 2) == "/s" && isUnit(w[i].substr(0, w[i].size() - 2)) && i >= 1) speed = toMiB(std::atof(w[i - 1].c_str()), w[i].substr(0, w[i].size() - 2));
        }
        for (const TxnPackage& p : packages) {
            if (w[0].size() > p.name.size() + 1 && w[0].compare(0, p.name.size(), p.name) == 0 && w[0][p.name.size()] == '-' && std::isdigit(static_cast<unsigned char>(w[0][p.name.size() + 1]))) { name = p.name; return true; }
        }
        return false;
    }
    void finishCurrent() {
        if (current.empty()) return;
        if (TxnPackage* p = find(current)) if (!p->installed) { p->installed = true; installedCount++; }
        current.clear();
    }
    void allDownloaded() { for (TxnPackage& p : packages) p.downloaded = true; liveName.clear(); }
    // One finished line of the output.
    void feed(const std::string& raw) {
        size_t a = raw.find_first_not_of(" \t");
        if (a == std::string::npos) return;
        const std::string line = raw.substr(a, raw.find_last_not_of(" \t") - a + 1);
        if (line.rfind("Packages (", 0) == 0 || line.rfind("Package (", 0) == 0) {
            inSummary = true;
            verboseTable = line.find("Old Version") != std::string::npos;
            const size_t open = line.find('('), close = line.find(')');
            if (close != std::string::npos) total = std::atoi(line.c_str() + open + 1);
            if (close != std::string::npos && close + 1 < line.size() && !verboseTable) addSummaryWords(words(line.substr(close + 1)));
            return;
        }
        if (line.rfind("Total Download Size:", 0) == 0) {
            const auto w = words(line.substr(20));
            if (w.size() >= 2) totalDownloadMiB = toMiB(std::atof(w[0].c_str()), w[1]);
            inSummary = false;
            return;
        }
        if (inSummary) {
            if (line.rfind("Total ", 0) == 0 || line.rfind("Net ", 0) == 0 || line.rfind("::", 0) == 0) inSummary = false;
            else { addSummaryWords(words(line)); return; }
        }
        if (line.rfind(":: Retrieving packages", 0) == 0) { phase = std::max<int>(phase, Downloading); return; }
        if (line.rfind(":: Processing package changes", 0) == 0) { allDownloaded(); phase = std::max<int>(phase, Installing); return; }
        if (line.rfind(":: Running post-transaction hooks", 0) == 0) { finishCurrent(); phase = std::max<int>(phase, Hooks); return; }
        if (line[0] == '(') {  // "(12/87) upgrading mesa" or "(3/87) checking keys in keyring"
            const size_t close = line.find(") ");
            if (close != std::string::npos) {
                const std::string rest = line.substr(close + 2);
                for (const char* verb : {"installing ", "upgrading ", "reinstalling ", "downgrading ", "removing "}) {
                    const std::string v = verb;
                    if (rest.rfind(v, 0) != 0) continue;
                    allDownloaded();
                    phase = std::max<int>(phase, Installing);
                    finishCurrent();
                    const auto w = words(rest.substr(v.size()));
                    if (!w.empty()) { current = w[0]; if (!find(current)) { TxnPackage extra; extra.name = current; add(std::move(extra)); } }
                    return;
                }
                if (phase < Installing && (rest.rfind("checking ", 0) == 0 || rest.rfind("loading ", 0) == 0)) { allDownloaded(); phase = std::max<int>(phase, Downloading); }
            }
            return;
        }
        std::string name;
        double pct = 0, size = 0, speed = 0;
        if (downloadLine(line, name, pct, size, speed)) {
            phase = std::max<int>(phase, Downloading);
            if (speed > 0) speedMiB = speed;
            if (pct >= 99.5) {
                if (TxnPackage* p = find(name)) if (!p->downloaded) { p->downloaded = true; if (size > 0) p->sizeMiB = size; downloadedMiB += p->sizeMiB; }
                liveName.clear();
                livePct = 0;
            }
        }
    }
    // The line that is being written now (a download redraws itself with a carriage return): it says which file and how far.
    void live(const std::string& partial) {
        std::string name;
        double pct = 0, size = 0, speed = 0;
        if (downloadLine(partial, name, pct, size, speed) && pct < 99.5) { liveName = name; livePct = pct; if (speed > 0) speedMiB = speed; phase = std::max<int>(phase, Downloading); }
    }
    void finish(bool ok) {
        failed = !ok;
        if (ok) { finishCurrent(); for (TxnPackage& p : packages) { p.downloaded = true; if (!p.installed) { p.installed = true; installedCount++; } } phase = Done; }
        liveName.clear();
    }
    int downloadedCount() const { int n = 0; for (const TxnPackage& p : packages) n += p.downloaded; return n; }
    // How far the whole update is, 0..1: the phases weigh what they usually take.
    double progress() const {
        const double count = std::max<double>(1, static_cast<double>(packages.size()));
        double live = 0;
        if (TxnPackage* p = const_cast<TxnState*>(this)->find(liveName)) live = p->sizeMiB * livePct / 100.0;
        switch (phase) {
            case Checking: return 0.02;
            case Downloading: return 0.05 + 0.40 * std::clamp(totalDownloadMiB > 0 ? (downloadedMiB + live) / totalDownloadMiB : downloadedCount() / count, 0.0, 1.0);
            case Installing: return 0.45 + 0.50 * std::clamp(installedCount / count, 0.0, 1.0);
            case Hooks: return 0.96;
            default: return 1.0;
        }
    }
};

}  // namespace sw
