// What Fil3s knows about a git repository, and how it reads what `git` prints. No drawing and no process here, so the tests (tests/files) can run it alone.
#pragma once
#include <algorithm>
#include <cstdlib>
#include <map>
#include <string>
#include <vector>

namespace gitm {

constexpr int kHeatWeeks = 20, kHeatDays = kHeatWeeks * 7;
constexpr int kRecentCommits = 8, kTopPeople = 5;

struct Commit { std::string hash, subject, author, when; std::vector<std::string> refs; };
struct Branch { std::string name; bool current = false, remote = false; };
struct Person { std::string name; int count = 0; };

struct Info {
    bool loaded = false;
    std::string name, branch, remoteUrl;
    bool hasUpstream = false;
    int ahead = 0, behind = 0;
    std::vector<Commit> commits;
    int total = 0;
    std::vector<Branch> branches;
    std::vector<Person> people;
    int authors = 0;
    std::map<int, int> heat;  // commits per day, by the days before today
    int modified = 0, untracked = 0, stashes = 0, tags = 0;
    long added = 0, deleted = 0;
    int activeDays = 0;
    int localBranches() const { return static_cast<int>(std::count_if(branches.begin(), branches.end(), [](const Branch& b) { return !b.remote; })); }
    int remoteBranches() const { return static_cast<int>(branches.size()) - localBranches(); }
};

inline std::vector<std::string> splitOn(const std::string& s, char sep) {
    std::vector<std::string> out;
    size_t from = 0;
    while (from <= s.size()) {
        const size_t to = s.find(sep, from);
        out.push_back(s.substr(from, to == std::string::npos ? std::string::npos : to - from));
        if (to == std::string::npos) break;
        from = to + 1;
    }
    return out;
}
inline std::vector<std::string> lines(const std::string& s) {
    std::vector<std::string> out = splitOn(s, '\n');
    out.erase(std::remove_if(out.begin(), out.end(), [](const std::string& l) { return l.empty(); }), out.end());
    return out;
}
inline std::string trimmed(const std::string& s) {
    const size_t a = s.find_first_not_of(" \t\r\n");
    if (a == std::string::npos) return "";
    return s.substr(a, s.find_last_not_of(" \t\r\n") - a + 1);
}

// `git status --porcelain`: a line per path; "??" is a file git does not know, "!!" one it ignores, anything else is a change.
inline void parseStatus(const std::string& out, Info& info) {
    info.modified = info.untracked = 0;
    for (const std::string& l : lines(out)) {
        if (l.size() < 3) continue;
        if (l.compare(0, 2, "??") == 0) info.untracked++;
        else if (l.compare(0, 2, "!!") != 0) info.modified++;
    }
}

// "42 files changed, 1151 insertions(+), 9 deletions(-)" (either part may be missing).
inline void parseShortstat(const std::string& out, Info& info) {
    info.added = info.deleted = 0;
    for (const std::string& part : splitOn(out, ',')) {
        const long n = std::strtol(trimmed(part).c_str(), nullptr, 10);
        if (part.find("insertion") != std::string::npos) info.added = n;
        else if (part.find("deletion") != std::string::npos) info.deleted = n;
    }
}

// `git rev-list --left-right --count @{u}...HEAD` prints "<only upstream>\t<only here>".
inline bool parseAheadBehind(const std::string& out, int& ahead, int& behind) {
    const auto parts = splitOn(trimmed(out), '\t');
    if (parts.size() != 2 || parts[0].empty() || parts[1].empty()) return false;
    behind = std::atoi(parts[0].c_str());
    ahead = std::atoi(parts[1].c_str());
    return true;
}

// `git log --format=%h<US>%s<US>%an<US>%cr<US>%D<RS>`
inline std::vector<Commit> parseCommits(const std::string& out) {
    std::vector<Commit> commits;
    for (const std::string& record : splitOn(out, '\x1e')) {
        const auto f = splitOn(trimmed(record), '\x1f');
        if (f.size() < 4 || f[0].empty()) continue;
        Commit c{f[0], f[1], f[2], f[3], {}};
        if (f.size() > 4)
            for (const std::string& ref : splitOn(f[4], ',')) {
                std::string r = trimmed(ref);
                if (r.rfind("HEAD -> ", 0) == 0) r = r.substr(8);
                else if (r == "HEAD" || r.empty()) continue;
                c.refs.push_back(r);
            }
        commits.push_back(std::move(c));
    }
    return commits;
}

// `git shortlog -sn`: "   313\tName".
inline std::vector<Person> parseShortlog(const std::string& out) {
    std::vector<Person> people;
    for (const std::string& l : lines(out)) {
        const size_t tab = l.find('\t');
        if (tab == std::string::npos) continue;
        people.push_back({trimmed(l.substr(tab + 1)), std::atoi(trimmed(l.substr(0, tab)).c_str())});
    }
    return people;
}

// `git for-each-ref --format=%(refname:short)<US>%(HEAD)`
inline std::vector<Branch> parseBranches(const std::string& out, bool remote) {
    std::vector<Branch> branches;
    for (const std::string& l : lines(out)) {
        const auto f = splitOn(l, '\x1f');
        if (f.empty() || f[0].empty()) continue;
        if (remote && (f[0] == "origin" || (f[0].size() >= 5 && f[0].compare(f[0].size() - 5, 5, "/HEAD") == 0))) continue;
        branches.push_back({f[0], f.size() > 1 && f[1] == "*", remote});
    }
    return branches;
}

// Days since 1970-01-01 of a civil date (Howard Hinnant's algorithm), so two dates can be subtracted.
inline long daysFromCivil(int y, unsigned m, unsigned d) {
    y -= m <= 2;
    const long era = (y >= 0 ? y : y - 399) / 400;
    const unsigned yoe = static_cast<unsigned>(y - era * 400);
    const unsigned doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
    const unsigned doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    return era * 146097 + static_cast<long>(doe) - 719468;
}
inline bool civilOf(const std::string& iso, long& days) {  // "2026-12-04"
    if (iso.size() < 10 || iso[4] != '-' || iso[7] != '-') return false;
    const int y = std::atoi(iso.substr(0, 4).c_str());
    const int m = std::atoi(iso.substr(5, 2).c_str()), d = std::atoi(iso.substr(8, 2).c_str());
    if (m < 1 || m > 12 || d < 1 || d > 31) return false;
    days = daysFromCivil(y, static_cast<unsigned>(m), static_cast<unsigned>(d));
    return true;
}
// One date per commit (`git log --format=%ad --date=short`) become commits per day, counted back from `today` (days since 1970).
inline std::map<int, int> parseHeat(const std::string& out, long today) {
    std::map<int, int> heat;
    for (const std::string& l : lines(out)) {
        long day = 0;
        if (!civilOf(trimmed(l), day)) continue;
        const long ago = today - day;
        if (ago >= 0 && ago < kHeatDays + 7) heat[static_cast<int>(ago)]++;
    }
    return heat;
}
// 0 Monday .. 6 Sunday for a day count since 1970-01-01 (that day was a Thursday).
inline int weekdayOf(long days) { return static_cast<int>(((days + 3) % 7 + 7) % 7); }

struct HeatCell { int col, row; };
// Where the day `ago` days before today goes in a grid of kHeatWeeks columns (the last one holds today) and 7 rows (Monday on top).
inline bool heatCell(int ago, int todayWeekday, HeatCell& cell) {
    const int s = todayWeekday - ago;  // the day's offset from the Monday of this week
    const int weeksBack = s >= 0 ? 0 : (-s + 6) / 7;
    cell.col = kHeatWeeks - 1 - weeksBack;
    cell.row = ((s % 7) + 7) % 7;
    return cell.col >= 0 && ago >= 0;
}
inline int heatLevel(int commits) { return commits <= 0 ? 0 : commits == 1 ? 1 : commits <= 3 ? 2 : commits <= 6 ? 3 : 4; }

// The web address of a remote (git@github.com:user/repo.git, ssh://git@host/user/repo, https://host/user/repo.git); "" when it is not one.
inline std::string webUrl(std::string remote) {
    remote = trimmed(remote);
    if (remote.size() > 4 && remote.compare(remote.size() - 4, 4, ".git") == 0) remote.resize(remote.size() - 4);
    while (!remote.empty() && remote.back() == '/') remote.pop_back();
    if (remote.rfind("https://", 0) == 0 || remote.rfind("http://", 0) == 0) {
        const size_t at = remote.find('@');  // https://user:token@host/...: the login must not end up in a link
        const size_t slash = remote.find('/', remote.find("//") + 2);
        if (at != std::string::npos && (slash == std::string::npos || at < slash)) remote = remote.substr(0, remote.find("//") + 2) + remote.substr(at + 1);
        return remote;
    }
    if (remote.rfind("ssh://", 0) == 0) {
        std::string rest = remote.substr(6);
        const size_t at = rest.find('@');
        if (at != std::string::npos) rest = rest.substr(at + 1);
        const size_t colon = rest.find(':'), slash = rest.find('/');
        if (colon != std::string::npos && (slash == std::string::npos || colon < slash)) rest = rest.substr(0, colon) + rest.substr(rest.find('/', colon) == std::string::npos ? rest.size() : rest.find('/', colon));
        return rest.find('/') == std::string::npos ? "" : "https://" + rest;
    }
    const size_t at = remote.find('@'), colon = remote.find(':');
    if (at != std::string::npos && colon != std::string::npos && at < colon && remote.find("://") == std::string::npos)
        return "https://" + remote.substr(at + 1, colon - at - 1) + "/" + remote.substr(colon + 1);
    return "";
}
// "github.com/user/repo" for the chip.
inline std::string shortUrl(const std::string& web) {
    const size_t s = web.find("://");
    return s == std::string::npos ? web : web.substr(s + 3);
}

}  // namespace gitm
