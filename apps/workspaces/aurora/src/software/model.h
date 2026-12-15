// Softwar3: the pieces that need no window (so they can be tested alone): what the package tools print turned into lists of packages, a small JSON
// reader for the AUR, how well a package matches what was typed, and the checks on names before they are given to a program.
#pragma once
#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <map>
#include <memory>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

namespace sw {

enum class Source { Flatpak = 0, Pacman = 1, Aur = 2 };

struct Pkg {
    Source src = Source::Flatpak;
    std::string id;       // flatpak: the application id; pacman and AUR: the package name
    std::string name, summary, version, newVersion;
    std::string origin;   // flatpak: the remote; pacman: the repository
    std::string inst;     // flatpak: the installation (system, user...)
    std::string maintainer, url, packageBase, downloadSize, installedSize, license;
    std::vector<std::string> depends, makeDepends;
    bool installed = false, update = false, outOfDate = false;
    int votes = 0;
    double popularity = 0;
};

inline std::string lower(std::string s) {
    for (char& c : s) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return s;
}
inline std::string trim(const std::string& s) {
    size_t a = 0, b = s.size();
    while (a < b && std::isspace(static_cast<unsigned char>(s[a]))) a++;
    while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) b--;
    return s.substr(a, b - a);
}
inline std::vector<std::string> lines(const std::string& text) {
    std::vector<std::string> out;
    std::istringstream in(text);
    for (std::string l; std::getline(in, l);) { if (!l.empty() && l.back() == '\r') l.pop_back(); out.push_back(l); }
    return out;
}
inline std::vector<std::string> splitTabs(const std::string& line) {
    std::vector<std::string> out;
    size_t from = 0;
    while (true) {
        const size_t t = line.find('\t', from);
        if (t == std::string::npos) { out.push_back(line.substr(from)); break; }
        out.push_back(line.substr(from, t - from));
        from = t + 1;
    }
    return out;
}

// ---- names given to programs -------------------------------------------------------------------------------------------------------------
// A pacman or AUR package name: letters, digits and @ . _ + -, never starting with a dash (so it cannot be taken for an option).
inline bool validPackageName(const std::string& n) {
    if (n.empty() || n.size() > 200 || n[0] == '-' || n[0] == '.') return false;
    for (unsigned char c : n) if (!(std::isalnum(c) || c == '@' || c == '.' || c == '_' || c == '+' || c == '-')) return false;
    return true;
}
// A flatpak application id: dotted words (letters, digits, _ and -), at least two parts.
inline bool validFlatpakId(const std::string& id) {
    if (id.empty() || id.size() > 255 || id[0] == '-' || id[0] == '.') return false;
    int dots = 0;
    for (unsigned char c : id) {
        if (c == '.') dots++;
        else if (!(std::isalnum(c) || c == '_' || c == '-')) return false;
    }
    return dots >= 1 && id.back() != '.';
}
// A remote name of flatpak.
inline bool validRemote(const std::string& r) {
    if (r.empty() || r.size() > 100 || r[0] == '-') return false;
    for (unsigned char c : r) if (!(std::isalnum(c) || c == '_' || c == '-' || c == '.')) return false;
    return true;
}

// ---- what the tools print ----------------------------------------------------------------------------------------------------------------
// `flatpak remote-ls` / `flatpak list` with --columns=application,name,description,version,origin (tab separated when it is not a terminal).
inline std::vector<Pkg> parseFlatpakTable(const std::string& out, bool installed) {
    std::vector<Pkg> v;
    std::map<std::string, bool> seen;
    for (const std::string& l : lines(out)) {
        const auto f = splitTabs(l);
        if (f.size() < 3 || !validFlatpakId(trim(f[0])) || seen[trim(f[0])]) continue;
        Pkg p;
        p.src = Source::Flatpak;
        p.id = trim(f[0]);
        p.name = trim(f[1]).empty() ? p.id : trim(f[1]);
        p.summary = trim(f[2]);
        if (f.size() > 3) p.version = trim(f[3]);
        if (f.size() > 4) p.origin = trim(f[4]);
        if (f.size() > 5 && validRemote(trim(f[5]))) p.inst = trim(f[5]);
        p.installed = installed;
        seen[p.id] = true;
        v.push_back(std::move(p));
    }
    return v;
}

// `pacman -Ss word`:   core/name 1.2-3 (group) [installed]   then the description indented.
inline std::vector<Pkg> parsePacmanSearch(const std::string& out) {
    std::vector<Pkg> v;
    for (const std::string& l : lines(out)) {
        if (l.empty()) continue;
        if (l[0] == ' ' || l[0] == '\t') { if (!v.empty() && v.back().summary.empty()) v.back().summary = trim(l); continue; }
        const size_t slash = l.find('/'), sp = l.find(' ');
        if (slash == std::string::npos || sp == std::string::npos || slash > sp) continue;
        Pkg p;
        p.src = Source::Pacman;
        p.origin = l.substr(0, slash);
        p.id = p.name = l.substr(slash + 1, sp - slash - 1);
        if (!validPackageName(p.id)) continue;
        const size_t sp2 = l.find(' ', sp + 1);
        p.version = l.substr(sp + 1, sp2 == std::string::npos ? std::string::npos : sp2 - sp - 1);
        p.installed = l.find("[installed") != std::string::npos;
        v.push_back(std::move(p));
    }
    return v;
}

// `pacman -Qi` / `-Si` blocks ("Name            : x", "Version         : 1", "Description     : ..." ... a blank line between packages).
inline std::vector<Pkg> parsePacmanInfo(const std::string& out, bool installed) {
    std::vector<Pkg> v;
    Pkg cur;
    bool have = false;
    auto flush = [&] { if (have && validPackageName(cur.id)) v.push_back(cur); cur = Pkg(); cur.src = Source::Pacman; cur.installed = installed; have = false; };
    cur.src = Source::Pacman;
    cur.installed = installed;
    for (const std::string& l : lines(out)) {
        if (l.empty()) { flush(); continue; }
        const size_t c = l.find(" : ");
        if (c == std::string::npos) continue;
        const std::string key = trim(l.substr(0, c)), val = trim(l.substr(c + 3));
        if (key == "Name") { cur.id = cur.name = val; have = true; }
        else if (key == "Version") cur.version = val;
        else if (key == "Description") cur.summary = val;
        else if (key == "Repository") cur.origin = val;
        else if (key == "Installed From" && cur.origin.empty() && val != "None") cur.origin = val;
        else if (key == "URL") cur.url = val;
        else if (key == "Download Size") cur.downloadSize = val;
        else if (key == "Installed Size") cur.installedSize = val;
        else if (key == "Licenses" && val != "None") cur.license = val;
        else if (key == "Depends On" && val != "None") {
            std::istringstream deps(val);
            for (std::string dep; deps >> dep;) cur.depends.push_back(std::move(dep));
        }
    }
    flush();
    return v;
}

// `checkupdates` and `yay -Qua`:   name 1.0-1 -> 1.1-1   (yay may add a note after it)
inline std::vector<Pkg> parseUpdates(const std::string& out, Source src) {
    std::vector<Pkg> v;
    for (const std::string& l : lines(out)) {
        std::istringstream in(l);
        std::string name, oldV, arrow, newV;
        if (!(in >> name >> oldV >> arrow >> newV) || arrow != "->" || !validPackageName(name)) continue;
        Pkg p;
        p.src = src;
        p.id = p.name = name;
        p.version = oldV;
        p.newVersion = newV;
        p.installed = p.update = true;
        v.push_back(std::move(p));
    }
    return v;
}

enum class Prompt { None, YesNo, Selection };

inline Prompt packagePrompt(const std::string& text) {
    const std::string line = lower(trim(text));
    const std::string question = line.ends_with(':') ? trim(line.substr(0, line.size() - 1)) : line;
    if (question.ends_with("[y/n]") || question.ends_with("(y/n)")) return Prompt::YesNo;
    if (line == "==>") return Prompt::Selection;  // yay displays its choices on preceding lines.
    if (line.ends_with(':') && (line.find("enter a selection") != std::string::npos
        || line.find("enter a number") != std::string::npos
        || line.find("which do you want") != std::string::npos
        || line.find("which installation") != std::string::npos)) return Prompt::Selection;
    return Prompt::None;
}

inline constexpr std::string_view selectionCharacters = "0123456789,- ^abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ";
inline bool validPackageSelection(const std::string& reply) {
    const std::string value = lower(trim(reply));
    return value.find_first_not_of("0123456789,- ^") == std::string::npos
        || value == "a" || value == "all" || value == "n" || value == "none"
        || value == "ab" || value == "abort" || value == "i" || value == "installed"
        || value == "no" || value == "notinstalled";
}

// ---- a small JSON reader (the answer of the AUR) --------------------------------------------------------------------------------------------
struct Json {
    enum Kind { Null, Bool, Num, Str, Arr, Obj } kind = Null;
    bool b = false;
    double n = 0;
    std::string s;
    std::vector<Json> a;
    std::vector<std::pair<std::string, Json>> o;
    const Json* get(const std::string& k) const { for (const auto& kv : o) if (kv.first == k) return &kv.second; return nullptr; }
};
struct JsonReader {
    const std::string& t;
    size_t i = 0;
    int depth = 0;
    explicit JsonReader(const std::string& text) : t(text) {}
    void ws() { while (i < t.size() && std::isspace(static_cast<unsigned char>(t[i]))) i++; }
    static void utf8(std::string& out, unsigned cp) {
        if (cp < 0x80) out += static_cast<char>(cp);
        else if (cp < 0x800) { out += static_cast<char>(0xC0 | (cp >> 6)); out += static_cast<char>(0x80 | (cp & 0x3F)); }
        else if (cp < 0x10000) { out += static_cast<char>(0xE0 | (cp >> 12)); out += static_cast<char>(0x80 | ((cp >> 6) & 0x3F)); out += static_cast<char>(0x80 | (cp & 0x3F)); }
        else { out += static_cast<char>(0xF0 | (cp >> 18)); out += static_cast<char>(0x80 | ((cp >> 12) & 0x3F)); out += static_cast<char>(0x80 | ((cp >> 6) & 0x3F)); out += static_cast<char>(0x80 | (cp & 0x3F)); }
    }
    bool str(std::string& out) {
        if (i >= t.size() || t[i] != '"') return false;
        i++;
        while (i < t.size() && t[i] != '"') {
            char c = t[i++];
            if (c != '\\') { out += c; continue; }
            if (i >= t.size()) return false;
            const char e = t[i++];
            switch (e) {
                case 'n': out += '\n'; break; case 't': out += '\t'; break; case 'r': out += '\r'; break; case 'b': out += '\b'; break; case 'f': out += '\f'; break;
                case 'u': {
                    if (i + 4 > t.size()) return false;
                    unsigned cp = static_cast<unsigned>(std::strtoul(t.substr(i, 4).c_str(), nullptr, 16));
                    i += 4;
                    if (cp >= 0xD800 && cp < 0xDC00 && i + 6 <= t.size() && t[i] == '\\' && t[i + 1] == 'u') {
                        const unsigned lo = static_cast<unsigned>(std::strtoul(t.substr(i + 2, 4).c_str(), nullptr, 16));
                        if (lo >= 0xDC00 && lo < 0xE000) { cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00); i += 6; }
                    }
                    utf8(out, cp);
                    break;
                }
                default: out += e; break;
            }
        }
        if (i >= t.size()) return false;
        i++;
        return true;
    }
    bool value(Json& j) {
        ws();
        if (i >= t.size() || ++depth > 40) return false;
        struct Pop { int& d; ~Pop() { d--; } } pop{depth};
        const char c = t[i];
        if (c == '"') { j.kind = Json::Str; return str(j.s); }
        if (c == '{') {
            j.kind = Json::Obj;
            i++; ws();
            if (i < t.size() && t[i] == '}') { i++; return true; }
            while (true) {
                ws();
                std::string k;
                if (!str(k)) return false;
                ws();
                if (i >= t.size() || t[i++] != ':') return false;
                Json v;
                if (!value(v)) return false;
                j.o.emplace_back(std::move(k), std::move(v));
                ws();
                if (i < t.size() && t[i] == ',') { i++; continue; }
                if (i < t.size() && t[i] == '}') { i++; return true; }
                return false;
            }
        }
        if (c == '[') {
            j.kind = Json::Arr;
            i++; ws();
            if (i < t.size() && t[i] == ']') { i++; return true; }
            while (true) {
                Json v;
                if (!value(v)) return false;
                j.a.push_back(std::move(v));
                if (j.a.size() > 5000) return false;
                ws();
                if (i < t.size() && t[i] == ',') { i++; continue; }
                if (i < t.size() && t[i] == ']') { i++; return true; }
                return false;
            }
        }
        if (t.compare(i, 4, "true") == 0) { i += 4; j.kind = Json::Bool; j.b = true; return true; }
        if (t.compare(i, 5, "false") == 0) { i += 5; j.kind = Json::Bool; return true; }
        if (t.compare(i, 4, "null") == 0) { i += 4; j.kind = Json::Null; return true; }
        char* end = nullptr;
        j.n = std::strtod(t.c_str() + i, &end);
        if (end == t.c_str() + i) return false;
        i = static_cast<size_t>(end - t.c_str());
        j.kind = Json::Num;
        return true;
    }
};
inline bool parseJson(const std::string& text, Json& out) { JsonReader r(text); return r.value(out); }

// The answer of  https://aur.archlinux.org/rpc/v5/search/<word>  or  .../info/<name>
inline std::vector<Pkg> parseAurJson(const std::string& text) {
    std::vector<Pkg> v;
    Json root;
    if (!parseJson(text, root) || root.kind != Json::Obj) return v;
    const Json* res = root.get("results");
    if (!res || res->kind != Json::Arr) return v;
    auto str = [](const Json& o, const char* k) { const Json* j = o.get(k); return j && j->kind == Json::Str ? j->s : std::string(); };
    auto num = [](const Json& o, const char* k) { const Json* j = o.get(k); return j && j->kind == Json::Num ? j->n : 0.0; };
    for (const Json& o : res->a) {
        if (o.kind != Json::Obj) continue;
        Pkg p;
        p.src = Source::Aur;
        p.id = p.name = str(o, "Name");
        if (!validPackageName(p.id)) continue;
        p.summary = str(o, "Description");
        p.version = str(o, "Version");
        p.maintainer = str(o, "Maintainer");
        p.packageBase = str(o, "PackageBase");
        auto list = [&](const char* key) {
            std::vector<std::string> values;
            if (const Json* array = o.get(key); array && array->kind == Json::Arr) {
                for (const Json& item : array->a) if (item.kind == Json::Str && !item.s.empty()) values.push_back(item.s);
            }
            return values;
        };
        p.depends = list("Depends");
        p.makeDepends = list("MakeDepends");
        for (const std::string& license : list("License")) {
            if (!p.license.empty()) p.license += ", ";
            p.license += license;
        }
        p.url = str(o, "URL");
        p.votes = static_cast<int>(num(o, "NumVotes"));
        p.popularity = num(o, "Popularity");
        const Json* od = o.get("OutOfDate");
        p.outOfDate = od && od->kind == Json::Num && od->n > 0;
        p.origin = "aur";
        v.push_back(std::move(p));
    }
    return v;
}

// ---- searching ---------------------------------------------------------------------------------------------------------------------------
// How well a package matches the words typed: 0 when it does not (every word must be found), more for the name than for the summary.
inline int matchScore(const Pkg& p, const std::string& query) {
    std::istringstream in(lower(query));
    const std::string name = lower(p.name), id = lower(p.id), summary = lower(p.summary);
    int score = 0, words = 0;
    for (std::string w; in >> w;) {
        words++;
        int s = 0;
        if (name == w || id == w) s = 100;
        else if (name.rfind(w, 0) == 0) s = 70;
        else if (name.find(w) != std::string::npos) s = 50;
        else if (id.find(w) != std::string::npos) s = 35;
        else if (summary.find(w) != std::string::npos) s = 15;
        if (s == 0) return 0;
        score += s;
    }
    return words ? score : 0;
}

}  // namespace sw
