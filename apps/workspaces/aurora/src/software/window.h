// What Softwar3 does and its Wayland window: asking the package tools (in threads), the jobs, the keys, the mouse, the loop.
// Included once by softwar3.cpp, inside its anonymous namespace (after ui.h).
#pragma once

void say(const std::string& msg) { g.toast = msg; g.toastAt = Clock::now(); g.dirty = true; }
void wake() { const char c = 1; if (g_wakeFd >= 0 && write(g_wakeFd, &c, 1) < 0) {} }
// What a thread has to tell is done by the loop (everything that is drawn belongs to it).
void post(std::function<void()> fn) {
    { std::lock_guard<std::mutex> lock(g.postMutex); g.posted.push_back(std::move(fn)); }
    wake();
}

bool haveTool(const std::string& name) {
    const char* path = std::getenv("PATH");
    std::istringstream in(path ? path : "/usr/bin");
    for (std::string dir; std::getline(in, dir, ':');) if (!dir.empty() && access((dir + "/" + name).c_str(), X_OK) == 0) return true;
    return false;
}

// Starts a program that goes on by itself (a terminal): twice forked, so it is nobody's child and leaves no zombie.
void spawn(const std::vector<std::string>& argv) {
    if (argv.empty()) return;
    const pid_t pid = fork();
    if (pid < 0) return;
    if (pid == 0) {
        if (fork() != 0) _exit(0);
        setsid();
        const int null = open("/dev/null", O_RDWR);
        if (null >= 0) { dup2(null, 0); dup2(null, 1); dup2(null, 2); }
        std::vector<char*> args;
        for (const std::string& a : argv) args.push_back(const_cast<char*>(a.c_str()));
        args.push_back(nullptr);
        execvp(args[0], args.data());
        _exit(127);
    }
    int status = 0;
    waitpid(pid, &status, 0);
}

// ---- the settings kept between runs ----------------------------------------------------------------------------------------------------
std::string settingsPath() { return dataDir() + "/softwar3.txt"; }
void loadSettings() {
    std::ifstream f(settingsPath());
    std::string line;
    while (std::getline(f, line)) {
        if (line.rfind("flatpak=", 0) == 0) g.useFlatpak = line != "flatpak=0";
        else if (line.rfind("pacman=", 0) == 0) g.usePacman = line != "pacman=0";
        else if (line.rfind("aur=", 0) == 0) g.useAur = line == "aur=1";
        else if (line.rfind("showFeatured=", 0) == 0) g.showFeatured = line != "showFeatured=0";
        else if (line == "aurHelper=yay") g.aurHelperPreference = "yay";
        else if (line == "aurHelper=paru") g.aurHelperPreference = "paru";
        else if (line == "aurHelper=auto") g.aurHelperPreference = "auto";
    }
}
void saveSettings() {
    std::error_code ec;
    fs::create_directories(dataDir(), ec);
    std::ofstream f(settingsPath(), std::ios::trunc);
    f << "flatpak=" << (g.useFlatpak ? 1 : 0) << "\npacman=" << (g.usePacman ? 1 : 0)
      << "\naur=" << (g.useAur ? 1 : 0) << "\naurHelper=" << g.aurHelperPreference
      << "\nshowFeatured=" << (g.showFeatured ? 1 : 0) << '\n';
}

void resolveAurHelper() {
    if (g.aurHelperPreference == "paru" && g.haveParu) g.aurHelper = "paru";
    else if (g.haveYay) g.aurHelper = "yay";
    else if (g.haveParu) g.aurHelper = "paru";
    else g.aurHelper.clear();
}

// ---- asking the tools ------------------------------------------------------------------------------------------------------------------
const char* kFlatpakColumns = "--columns=application,name,description,version,origin";

void loadFlatpak() {
    if (!g.haveFlatpak || !g.useFlatpak || g.loadingFlatpak) return;
    g.loadingFlatpak = true;
    std::thread([] {
        bool ok = false;
        std::map<std::string, std::string> inst;
        for (const std::string& l : sw::lines(runCapture({"flatpak", "remotes", "--columns=name,options"}, 15000, ok))) {
            const auto f = sw::splitTabs(l);
            if (f.size() >= 2 && sw::validRemote(sw::trim(f[0]))) inst[sw::trim(f[0])] = f[1].find("user") != std::string::npos ? "user" : "system";
        }
        std::vector<Pkg> catalog = sw::parseFlatpakTable(runCapture({"flatpak", "remote-ls", "--app", "--cached", kFlatpakColumns}, 60000, ok), false);
        if (catalog.empty()) catalog = sw::parseFlatpakTable(runCapture({"flatpak", "remote-ls", "--app", kFlatpakColumns}, 90000, ok), false);
        std::vector<Pkg> installed = sw::parseFlatpakTable(runCapture({"flatpak", "list", "--app", "--columns=application,name,description,version,origin,installation"}, 30000, ok), true);
        std::vector<Pkg> updates = sw::parseFlatpakTable(runCapture({"flatpak", "remote-ls", "--app", "--updates", kFlatpakColumns}, 90000, ok), true);
        std::map<std::string, std::string> have;
        for (const Pkg& p : installed) have[p.id] = p.version;
        for (Pkg& p : updates) { p.newVersion = p.version; p.version = have.count(p.id) ? have[p.id] : ""; p.update = true; }
        for (Pkg& p : catalog) if (p.inst.empty() && inst.count(p.origin)) p.inst = inst[p.origin];
        for (Pkg& p : installed) if (p.inst.empty() && inst.count(p.origin)) p.inst = inst[p.origin];
        for (Pkg& p : updates) if (p.inst.empty() && inst.count(p.origin)) p.inst = inst[p.origin];
        post([catalog = std::move(catalog), installed = std::move(installed), updates = std::move(updates), inst]() mutable {
            g.catalog = std::move(catalog);
            g.flatpakInstalled = std::move(installed);
            g.updFlatpak = std::move(updates);
            g.remoteInst = inst;
            g.loadingFlatpak = false;
            g.loadedFlatpak = true;
            rebuildIndex();
            g.dirty = true;
        });
    }).detach();
}

void loadPacman() {
    if (!g.havePacman || !g.usePacman || g.loadingPacman) return;
    g.loadingPacman = true;
    std::thread([] {
        bool ok = false;
        auto all = sw::parsePacmanInfo(runCapture({"env", "LC_ALL=C", "pacman", "-Qni"}, 30000, ok), true);
        std::map<std::string, Pkg*> unknownRepo;
        for (Pkg& p : all) if (p.origin.empty()) unknownRepo.emplace(p.id, &p);
        if (!unknownRepo.empty()) {
            const std::string catalog = runCapture({"pacman", "-Sl"}, 15000, ok);
            for (const std::string& line : sw::lines(catalog)) {
                std::istringstream fields(line);
                std::string repo, name;
                if (!(fields >> repo >> name)) continue;
                if (const auto it = unknownRepo.find(name); it != unknownRepo.end()) {
                    it->second->origin = repo;
                    unknownRepo.erase(it);
                    if (unknownRepo.empty()) break;
                }
            }
        }
        std::set<std::string> explicitNames;
        for (const std::string& l : sw::lines(runCapture({"pacman", "-Qenq"}, 15000, ok))) explicitNames.insert(sw::trim(l));
        std::map<std::string, const Pkg*> byName;
        std::vector<Pkg> installed;
        for (const Pkg& p : all) { byName[p.id] = &p; if (explicitNames.count(p.id)) installed.push_back(p); }
        std::vector<Pkg> updates = sw::parseUpdates(runCapture({"checkupdates"}, 120000, ok), Source::Pacman);
        for (Pkg& p : updates) {
            if (const auto it = byName.find(p.id); it != byName.end()) {
                p.summary = it->second->summary;
                p.origin = it->second->origin;
            }
        }
        post([installed = std::move(installed), updates = std::move(updates)]() mutable {
            g.pacmanInstalled = std::move(installed);
            g.updPacman = std::move(updates);
            g.loadingPacman = false;
            g.loadedPacman = true;
            rebuildIndex();
            g.dirty = true;
        });
    }).detach();
}

void loadAur() {
    if (g.aurHelper.empty() || !g.useAur || g.loadingAur) return;
    g.loadingAur = true;
    const std::string helper = g.aurHelper;
    const uint64_t serial = ++g.aurLoadSerial;
    std::thread([helper, serial] {
        bool ok = false;
        std::vector<Pkg> installed = sw::parsePacmanInfo(runCapture({"env", "LC_ALL=C", "pacman", "-Qmi"}, 30000, ok), true);
        for (Pkg& p : installed) { p.src = Source::Aur; p.origin = "aur"; }
        std::map<std::string, std::string> summary;
        for (const Pkg& p : installed) summary[p.id] = p.summary;
        // Installed status is local and should be visible while the AUR update check runs.
        post([installed = std::move(installed), serial]() mutable {
            if (serial != g.aurLoadSerial || !sourceOn(Source::Aur)) return;
            g.aurInstalled = std::move(installed);
            rebuildIndex();
            g.dirty = true;
        });
        std::vector<Pkg> updates = sw::parseUpdates(runCapture({helper, "-Qua"}, 120000, ok), Source::Aur);
        for (Pkg& p : updates) p.summary = summary[p.id];
        post([updates = std::move(updates), serial]() mutable {
            if (serial != g.aurLoadSerial) return;
            if (sourceOn(Source::Aur)) g.updAur = std::move(updates);
            g.loadingAur = false;
            g.loadedAur = true;
            rebuildIndex();
            g.dirty = true;
        });
    }).detach();
}

void selectAurHelper(int option) {
    if (option == 0) g.aurHelperPreference = "auto";
    else if (option == 1 && g.haveYay) g.aurHelperPreference = "yay";
    else if (option == 2 && g.haveParu) g.aurHelperPreference = "paru";
    else return;
    const std::string previous = g.aurHelper;
    resolveAurHelper();
    saveSettings();
    if (previous != g.aurHelper) {
        ++g.aurLoadSerial;
        g.loadingAur = false;
        g.updAur.clear();
        rebuildIndex();
        loadAur();
    }
}

// ---- searching -------------------------------------------------------------------------------------------------------------------------
std::string regexEscape(const std::string& w) {
    std::string out;
    for (char c : w) { if (std::strchr(".^$*+?()[]{}|\\", c)) out += '\\'; out += c; }
    return out;
}
std::string urlEncode(const std::string& s) {
    static const char* hex = "0123456789ABCDEF";
    std::string out;
    for (unsigned char c : s) {
        if (std::isalnum(c) || c == '-' || c == '.' || c == '_' || c == '~') out += static_cast<char>(c);
        else { out += '%'; out += hex[c >> 4]; out += hex[c & 15]; }
    }
    return out;
}
void loadDiscoverCatalog(Source source) {
    if (!sourceOn(source)) return;
    const bool pacman = source == Source::Pacman;
    bool& loading = pacman ? g.loadingPacmanCatalog : g.loadingAurCatalog;
    if (loading) return;
    loading = true;
    std::thread([source, pacman] {
        std::set<std::string> ids;
        for (const Category& category : categories()) {
            const auto& names = categoryIds(category, source);
            ids.insert(names.begin(), names.end());
        }

        bool ok = false;
        std::vector<Pkg> packages;
        if (pacman) {
            // One query against the local sync databases. Keep only exact package names.
            std::string pattern = "^(";
            for (const std::string& id : ids) {
                if (pattern.size() > 2) pattern += '|';
                pattern += regexEscape(id);
            }
            pattern += ")$";
            packages = sw::parsePacmanSearch(runCapture({"env", "LC_ALL=C", "pacman", "-Ss", "--", pattern}, 20000, ok));
            std::erase_if(packages, [&](const Pkg& p) { return !ids.count(p.id); });
        } else {
            std::string url = "https://aur.archlinux.org/rpc/v5/info?";
            for (const std::string& id : ids) {
                if (url.back() != '?') url += '&';
                url += "arg%5B%5D=" + urlEncode(id);
            }
            const std::string out = runCapture({"curl", "-fsS", "--max-time", "10", "--proto", "=https", url}, 15000, ok);
            if (ok) packages = sw::parseAurJson(out);
        }

        post([source, pacman, ok, packages = std::move(packages)]() mutable {
            auto& catalog = pacman ? g.pacmanCatalog : g.aurCatalog;
            if (sourceOn(source) && (ok || !packages.empty())) catalog = std::move(packages);
            (pacman ? g.loadingPacmanCatalog : g.loadingAurCatalog) = false;
            g.dirty = true;
        });
    }).detach();
}

void loadAll() {
    loadFlatpak();
    loadPacman();
    loadAur();
    loadDiscoverCatalog(Source::Pacman);
    loadDiscoverCatalog(Source::Aur);
}

void startSearch() {
    g.queryPending = false;
    const std::string q = sw::trim(g.query);
    const uint64_t serial = ++g.searchSerial;
    g.searchPacman.clear();
    g.searchAur.clear();
    g.searchedQuery = q;
    if (q.size() < 2) { g.searchingPacman = g.searchingAur = false; g.dirty = true; return; }
    if (g.usePacman && g.havePacman) {
        g.searchingPacman = true;
        std::thread([q, serial] {
            std::vector<std::string> argv = {"env", "LC_ALL=C", "pacman", "-Ss", "--"};
            std::istringstream in(q);
            int words = 0;
            for (std::string w; in >> w && words < 6; words++) argv.push_back(regexEscape(w));
            bool ok = false;
            std::vector<Pkg> found = sw::parsePacmanSearch(runCapture(argv, 20000, ok));
            if (found.size() > 70) found.resize(70);
            post([found = std::move(found), serial]() mutable {
                if (serial != g.searchSerial) return;
                g.searchPacman = std::move(found);
                g.searchingPacman = false;
                g.dirty = true;
            });
        }).detach();
    } else g.searchingPacman = false;
    if (g.useAur && !g.aurHelper.empty()) {
        g.searchingAur = true;
        std::thread([q, serial] {
            bool ok = false;
            const std::string out = runCapture({"curl", "-fsS", "--max-time", "10", "--proto", "=https", "https://aur.archlinux.org/rpc/v5/search/" + urlEncode(q) + "?by=name-desc"}, 15000, ok);
            std::vector<Pkg> found = ok ? sw::parseAurJson(out) : std::vector<Pkg>();
            std::sort(found.begin(), found.end(), [](const Pkg& a, const Pkg& b) { return a.popularity > b.popularity; });
            if (found.size() > 40) found.resize(40);
            post([found = std::move(found), serial]() mutable {
                if (serial != g.searchSerial) return;
                g.searchAur = std::move(found);
                g.searchingAur = false;
                g.dirty = true;
            });
        }).detach();
    } else g.searchingAur = false;
    g.dirty = true;
}
void queryChanged() {
    g.slide.reset();
    g.queryPending = true;
    g.queryAt = Clock::now();
    g.band.reset();
    if (g.tab == Tab::Settings) g.tab = Tab::Discover;
    g.dirty = true;
}

// ---- one package -----------------------------------------------------------------------------------------------------------------------
void openPkgbuild(const Pkg& p);

void openDetail(const Pkg& p) {
    g.detail = p;
    g.detailInstalledVersion.clear();
    const uint64_t serial = ++g.detailSerial;
    g.detailOpen = true;
    g.detailInfo.clear();
    g.detailLoading = false;
    if (p.src == Source::Aur) {
        g.detailOpen = false;
        g.detailInstalledVersion = isInstalled(p) ? installedVersion(p) : "";
        openPkgbuild(p);
        return;
    }
    if (p.src == Source::Pacman) {
        if (!sw::validPackageName(p.id)) return;
        g.detailLoading = true;
        std::thread([p, serial] {
            bool ok = false;
            auto local = sw::parsePacmanInfo(runCapture({"env", "LC_ALL=C", "pacman", "-Qni", "--", p.id}, 12000, ok), true);
            const std::string target = sw::validRemote(p.origin) ? p.origin + "/" + p.id : p.id;
            auto remote = sw::parsePacmanInfo(runCapture({"env", "LC_ALL=C", "pacman", "-Si", "--", target}, 12000, ok), false);
            post([local = std::move(local), remote = std::move(remote), serial] {
                if (!g.detailOpen || serial != g.detailSerial) return;
                if (!remote.empty()) g.detail = remote.front();
                else if (!local.empty()) g.detail = local.front();
                g.detail.installed = !local.empty();
                if (!local.empty()) {
                    g.detailInstalledVersion = local.front().version;
                    g.detail.installedSize = local.front().installedSize;
                }
                g.detailLoading = false;
                g.dirty = true;
            });
        }).detach();
        g.dirty = true;
        return;
    }
    g.detailLoading = true;
    const bool installed = isInstalled(p);
    std::vector<std::string> argv;
    if (p.src == Source::Flatpak) argv = installed ? std::vector<std::string>{"flatpak", "info", p.id} : std::vector<std::string>{"flatpak", "remote-info", p.origin.empty() ? "flathub" : p.origin, p.id};
    else argv = {"pacman", installed ? "-Qi" : "-Si", "--", p.id};
    if ((p.src == Source::Flatpak && (!sw::validFlatpakId(p.id) || (!installed && !sw::validRemote(argv[2])))) || (p.src != Source::Flatpak && !sw::validPackageName(p.id))) { g.detailLoading = false; return; }
    const std::string key = pkgKey(p);
    std::thread([argv, key] {
        bool ok = false;
        static const std::set<std::string> wanted = {"Version", "Licenses", "License", "Download size", "Installed size", "Download Size", "Installed Size", "URL", "Depends On", "Date", "Branch", "Runtime", "Repository", "Build Date", "Origin", "Installation"};
        std::vector<std::pair<std::string, std::string>> facts;
        for (const std::string& l : sw::lines(runCapture(argv, 20000, ok))) {
            const size_t c = l.find(':');
            if (c == std::string::npos) continue;
            const std::string k = sw::trim(l.substr(0, c));
            std::string v = sw::trim(l.substr(c + 1));
            if (!wanted.count(k) || v.empty() || v == "None") continue;
            if (v.size() > 110) v = v.substr(0, 107) + "…";
            facts.push_back({k, v});
        }
        post([facts = std::move(facts), key]() mutable {
            if (g.detailOpen && pkgKey(g.detail) == key) { g.detailInfo = std::move(facts); g.detailLoading = false; g.dirty = true; }
        });
    }).detach();
    g.dirty = true;
}

void openPkgbuild(const Pkg& p) {
    if (!sw::validPackageName(p.id)) return;
    g.pkgbuildConfirmed = false;
    const uint64_t serial = ++g.pkgbuildSerial;
    g.pkgbuildOpen = true;
    g.pkgbuildLoading = true;
    g.pkgbuild.clear();
    g.pkgbuildCopy = PkgbuildCopy::Ready;
    g.pkgbuildScroll = 0;
    g.dirty = true;
    std::thread([name = p.id, base = p.packageBase, needsMetadata = p.makeDepends.empty(), serial]() mutable {
        bool ok = false;
        Pkg metadata;
        if (base.empty() || needsMetadata) {
            const std::string out = runCapture({"curl", "-fsS", "--max-time", "10", "--proto", "=https",
                "https://aur.archlinux.org/rpc/v5/info?arg%5B%5D=" + urlEncode(name)}, 15000, ok);
            if (ok) {
                for (const Pkg& result : sw::parseAurJson(out)) {
                    if (result.id == name) {
                        metadata = result;
                        if (!metadata.packageBase.empty()) base = metadata.packageBase;
                        break;
                    }
                }
            }
        }
        if (!sw::validPackageName(base)) base = name;
        std::string text = runCapture({"curl", "-fsS", "--max-time", "15", "--proto", "=https", "--max-filesize", "524288", "https://aur.archlinux.org/cgit/aur.git/plain/PKGBUILD?h=" + urlEncode(base)}, 20000, ok);
        if (!ok || std::count(text.begin(), text.end(), '\n') > 30000) text.clear();
        post([text = std::move(text), metadata = std::move(metadata), serial]() mutable {
            if (!g.pkgbuildOpen || g.pkgbuildSerial != serial) return;
            if (!metadata.id.empty()) g.detail = std::move(metadata);
            g.pkgbuild = std::move(text);
            g.pkgbuildLoading = false;
            g.dirty = true;
        });
    }).detach();
}

// ---- jobs: install, remove and update one at a time --------------------------------------------------------------------------------------
std::string instFlag(const Pkg& p) {
    std::string inst = p.inst;
    if (inst.empty() && g.remoteInst.count(p.origin)) inst = g.remoteInst[p.origin];
    if (inst.empty() || inst == "system") return "--system";
    if (inst == "user") return "--user";
    return sw::validRemote(inst) ? "--installation=" + inst : "--system";
}
// The command of a job, or nothing when the names are not what a program should be given.
std::vector<std::string> jobArgv(const Job& j) {
    const Pkg& p = j.pkg;
    if (p.src == Source::Flatpak) {
        if (!sw::validFlatpakId(p.id)) return {};
        if (j.kind == "install") return sw::validRemote(p.origin) ? std::vector<std::string>{"flatpak", "install", instFlag(p), p.origin, p.id} : std::vector<std::string>();
        if (j.kind == "remove") return {"flatpak", "uninstall", instFlag(p), p.id};
        if (j.kind == "update") return {"flatpak", "update", instFlag(p), p.id};
        return {};
    }
    if (!sw::validPackageName(p.id)) return {};
    if (j.kind == "install" && p.src == Source::Pacman) {
        const std::string target = sw::validRemote(p.origin) ? p.origin + "/" + p.id : p.id;
        return {"pkexec", "--disable-internal-agent", "/usr/bin/pacman", "-S", "--needed", "--color", "never", "--", target};
    }
    if (j.kind == "remove") return {"pkexec", "--disable-internal-agent", "/usr/bin/pacman", "-Rs", "--color", "never", "--", p.id};
    return {};
}

// Keep the package tools' normal confirmation prompts while logging output in the app.
// Authentication stays with Polkit. Input is limited to package confirmations and numeric choices.
bool runTransactionCommand(const std::vector<std::string>& command) {
    std::vector<std::string> env = {"env", "-u", "PACMAN_AUTH", "TERM=dumb", "LC_ALL=C", "PAGER=/usr/bin/cat",
        "PARU_PAGER=/usr/bin/cat", "GIT_PAGER=/usr/bin/cat"};
    env.insert(env.end(), command.begin(), command.end());
    std::vector<char*> argv;
    for (std::string& arg : env) argv.push_back(arg.data());
    argv.push_back(nullptr);
    int fd = -1;
    winsize size{30, 100, 0, 0};
    const pid_t child = forkpty(&fd, nullptr, nullptr, &size);
    if (child < 0) return false;
    if (child == 0) {
        execvp(argv.front(), argv.data());
        _exit(127);
    }
    fcntl(fd, F_SETFD, FD_CLOEXEC);
    {
        std::lock_guard<std::mutex> lock(g.jobMutex);
        g.transactionFd = fd;
    }
    std::string line;
    bool carriage = false;
    enum class Escape { None, Start, Csi, Osc, OscEnd } escape = Escape::None;
    char buf[4096];
    while (true) {
        const ssize_t len = read(fd, buf, sizeof buf);
        if (len < 0 && errno == EINTR) continue;
        if (len <= 0) break;
        std::vector<std::string> lines;
        for (ssize_t i = 0; i < len; ++i) {
            const unsigned char ch = buf[i];
            if (escape == Escape::Start) {
                escape = ch == '[' ? Escape::Csi : ch == ']' ? Escape::Osc : Escape::None;
                continue;
            }
            if (escape == Escape::Csi) { if (ch >= 0x40 && ch <= 0x7e) escape = Escape::None; continue; }
            if (escape == Escape::Osc) { if (ch == 7) escape = Escape::None; else if (ch == 27) escape = Escape::OscEnd; continue; }
            if (escape == Escape::OscEnd) { escape = ch == '\\' ? Escape::None : Escape::Osc; continue; }
            if (ch == 27) { escape = Escape::Start; continue; }
            if (ch == '\r') { carriage = true; continue; }
            if (ch == '\n') {
                if (!sw::trim(line).empty()) lines.push_back(std::move(line));
                line.clear();
                carriage = false;
                continue;
            }
            if (carriage) { line.clear(); carriage = false; }
            if (ch == '\t' || ch >= 32) {
                if (line.size() < 600) line += static_cast<char>(ch);
            }
        }
        post([lines = std::move(lines), partial = line]() mutable {
            for (auto& entry : lines) {
                g.jobText = entry;
                g.txn.feed(entry);
                g.transactionLog.push_back(std::move(entry));
                if (g.transactionLog.size() > 2000) g.transactionLog.pop_front();
            }
            if (g.transactionPartial != partial) g.transactionInput.clear();
            g.transactionPartial = std::move(partial);
            g.txn.live(g.transactionPartial);
            g.dirty = true;
        });
    }
    {
        std::lock_guard<std::mutex> lock(g.jobMutex);
        g.transactionFd = -1;
        close(fd);
    }
    int status = 0;
    pid_t waited;
    do { waited = waitpid(child, &status, 0); } while (waited < 0 && errno == EINTR);
    return waited == child && WIFEXITED(status) && WEXITSTATUS(status) == 0;
}

void startTransaction(std::string title, std::vector<std::vector<std::string>> commands, std::string key = {}) {
    if (g.jobRunning || commands.empty()) return;
    if (!key.empty()) g.busyKeys.insert(key);
    g.jobRunning = true;
    g.transactionOpen = true;
    g.transactionDetails = false;
    g.transactionScroll = 0;
    g.transactionLog.clear();
    g.transactionPartial.clear();
    g.transactionInput.clear();
    g.txn = {};
    g.txnStart = Clock::now();
    g.jobName = std::move(title);
    g.jobText.clear();
    g.dirty = true;
    std::thread([commands = std::move(commands), key = std::move(key)] {
        bool ok = true;
        for (const auto& command : commands) {
            if (!(ok = runTransactionCommand(command))) break;
        }
        post([ok, key] {
            if (!g.transactionPartial.empty()) g.transactionLog.push_back(g.transactionPartial);
            g.transactionPartial.clear();
            g.transactionInput.clear();
            g.busyKeys.erase(key);
            g.jobRunning = false;
            g.transactionOk = ok;
            g.txn.finish(ok);
            g.transactionDetails = g.transactionDetails || !ok;
            g.dirty = true;
            loadAll();
        });
    }).detach();
}

void sendTransactionReply(const std::string& reply) {
    const auto prompt = sw::packagePrompt(g.transactionPartial);
    if (!g.jobRunning || prompt == sw::Prompt::None) return;
    if (prompt == sw::Prompt::YesNo ? reply != "y" && reply != "n" && !reply.empty()
        : !sw::validPackageSelection(reply)) return;
    std::lock_guard<std::mutex> lock(g.jobMutex);
    if (g.transactionFd < 0) return;
    termios tty{};
    if (tcgetattr(g.transactionFd, &tty) != 0 || !(tty.c_lflag & ECHO)) return;
    const std::string input = reply + "\n";
    if (write(g.transactionFd, input.data(), input.size()) == static_cast<ssize_t>(input.size())) {
        g.transactionPartial.clear();
        g.transactionInput.clear();
    }
}

void enqueue(const std::string& kind, const Pkg& p) {
    auto command = jobArgv({kind, p});
    if (command.empty()) { say(i18n::tr("That package name is not valid")); return; }
    const char* verb = kind == "install" ? i18n::tr("Installing") : kind == "remove" ? i18n::tr("Removing") : i18n::tr("Updating");
    startTransaction(std::string(verb) + " " + p.name, {std::move(command)}, pkgKey(p));
}

std::vector<std::string> aurHelperCommand(const char* operation) {
    std::vector<std::string> argv = {g.aurHelper, operation, "--sudo=/usr/bin/pkexec",
        "--sudoflags=--disable-internal-agent", "--color", "never"};
    if (g.aurHelper == "paru") argv.push_back("--nosudoloop");
    return argv;
}

std::vector<std::string> aurCommand(const Pkg& p, AurAction action) {
    if (!aurActionAvailable(p, action) || !sw::validPackageName(p.id)) return {};
    auto argv = aurHelperCommand("-S");
    argv.push_back("--aur");
    if (action == AurAction::Update) argv.push_back("--needed");
    if (action == AurAction::Rebuild) argv.push_back("--rebuild");
    argv.insert(argv.end(), {"--", p.id});
    return argv;
}

void updateAll(bool withAur = false) {
    std::vector<std::vector<std::string>> commands;
    if (withAur && sourceOn(Source::Aur)) {
        auto command = aurHelperCommand("-Syu");
        if (!sourceOn(Source::Pacman)) command.push_back("--aur");
        commands.push_back(std::move(command));
    } else if (sourceOn(Source::Pacman)) {
        commands.push_back({"pkexec", "--disable-internal-agent", "/usr/bin/pacman", "-Syu", "--color", "never"});
    }
    if (sourceOn(Source::Flatpak)) commands.push_back({"flatpak", "update"});
    startTransaction(i18n::tr("Update the system"), std::move(commands));
}

// ---- the keys --------------------------------------------------------------------------------------------------------------------------
bool modActive(const char* name) { return g.xkbState && xkb_state_mod_name_is_active(g.xkbState, name, XKB_STATE_MODS_EFFECTIVE) > 0; }

std::string keyText(uint32_t key, xkb_keysym_t sym, bool& consumed) {
    consumed = false;
    if (g.composeState && !modActive(XKB_MOD_NAME_CTRL) && !modActive(XKB_MOD_NAME_ALT)) {
        xkb_compose_state_feed(g.composeState, sym);
        switch (xkb_compose_state_get_status(g.composeState)) {
            case XKB_COMPOSE_COMPOSING: consumed = true; return "";
            case XKB_COMPOSE_CANCELLED: xkb_compose_state_reset(g.composeState); consumed = true; return "";
            case XKB_COMPOSE_COMPOSED: {
                char buf[64];
                const int n = xkb_compose_state_get_utf8(g.composeState, buf, sizeof buf);
                xkb_compose_state_reset(g.composeState);
                return n > 0 ? std::string(buf, static_cast<size_t>(n)) : "";
            }
            default: break;
        }
    }
    char buf[16];
    const int n = xkb_state_key_get_utf8(g.xkbState, key + 8, buf, sizeof buf);
    if (n <= 0 || static_cast<unsigned char>(buf[0]) < 0x20 || buf[0] == 0x7f) return "";
    return std::string(buf, static_cast<size_t>(n));
}
size_t prevChar(const std::string& s, size_t i) { if (i == 0) return 0; i--; while (i > 0 && (static_cast<unsigned char>(s[i]) & 0xC0) == 0x80) i--; return i; }
size_t nextChar(const std::string& s, size_t i) { if (i >= s.size()) return s.size(); i++; while (i < s.size() && (static_cast<unsigned char>(s[i]) & 0xC0) == 0x80) i++; return i; }

void closeTopDialog() {
    if (g.transactionOpen) { if (!g.jobRunning) g.transactionOpen = false; }
    else if (g.helpOpen) g.helpOpen = false;
    else if (g.pkgbuildOpen) {
        g.pkgbuildOpen = false;
        g.pkgbuildLoading = false;
        g.pkgbuildConfirmed = false;
    }
    else if (g.detailOpen) g.detailOpen = false;
    g.dirty = true;
}
bool dialogsOpen() { return g.transactionOpen || g.helpOpen || g.pkgbuildOpen || g.detailOpen; }

void scrollContentBy(double pixels) {
    g.slide.reset();
    g.band.max = g.contentMax;
    g.band.by(pixels);
}

bool handleKey(uint32_t key) {
    if (!g.xkbState) return false;
    const xkb_keysym_t sym = xkb_state_key_get_one_sym(g.xkbState, key + 8);
    const bool ctrl = modActive(XKB_MOD_NAME_CTRL);
    g.dirty = true;
    if (sym == XKB_KEY_Escape) {
        if (dialogsOpen()) closeTopDialog();
        else if (!g.query.empty()) { g.query.clear(); g.cursor = 0; queryChanged(); }
        return false;
    }
    if (g.transactionOpen) {
        const auto prompt = sw::packagePrompt(g.transactionPartial);
        if (sym == XKB_KEY_Return || sym == XKB_KEY_KP_Enter) sendTransactionReply(g.transactionInput);
        else if (prompt == sw::Prompt::YesNo && (sym == XKB_KEY_y || sym == XKB_KEY_n)) {
            sendTransactionReply(sym == XKB_KEY_y ? "y" : "n");
        } else if (prompt == sw::Prompt::Selection) {
            if (sym == XKB_KEY_BackSpace && !g.transactionInput.empty()) g.transactionInput.pop_back();
            const uint32_t ch = xkb_keysym_to_utf32(sym);
            if (ch && ch < 128 && sw::selectionCharacters.find(static_cast<char>(ch)) != std::string_view::npos
                && g.transactionInput.size() < 80) g.transactionInput += static_cast<char>(ch);
        }
        return false;
    }
    if (dialogsOpen()) {
        if (g.pkgbuildOpen && (sym == XKB_KEY_Down || sym == XKB_KEY_Up || sym == XKB_KEY_Page_Down || sym == XKB_KEY_Page_Up)) {
            const double page = std::max(36.0, g.pkgbuildViewport - 36);
            const double d = sym == XKB_KEY_Down ? 36 : sym == XKB_KEY_Up ? -36 : sym == XKB_KEY_Page_Down ? page : -page;
            g.pkgbuildScroll = std::clamp(g.pkgbuildScroll + d, 0.0, g.pkgbuildScrollMax);
            return true;
        }
        return false;
    }
    if (ctrl) {
        if (sym == XKB_KEY_v || sym == XKB_KEY_V) {
            bool ok = false;
            std::string p = runCapture({"wl-paste", "--no-newline"}, 800, ok);
            p.erase(std::remove(p.begin(), p.end(), '\n'), p.end());
            if (ok && !p.empty() && p.size() < 200) { g.query.insert(g.cursor, p); g.cursor += p.size(); queryChanged(); }
        } else if (sym == XKB_KEY_q || sym == XKB_KEY_Q || sym == XKB_KEY_w || sym == XKB_KEY_W) g.running = false;
        else if (sym == XKB_KEY_r || sym == XKB_KEY_R) { loadAll(); }
        return false;
    }
    g.cursor = std::min(g.cursor, g.query.size());
    switch (sym) {
        case XKB_KEY_BackSpace: if (g.cursor > 0) { const size_t p = prevChar(g.query, g.cursor); g.query.erase(p, g.cursor - p); g.cursor = p; queryChanged(); } return true;
        case XKB_KEY_Delete: if (g.cursor < g.query.size()) { g.query.erase(g.cursor, nextChar(g.query, g.cursor) - g.cursor); queryChanged(); } return true;
        case XKB_KEY_Left: g.cursor = prevChar(g.query, g.cursor); return true;
        case XKB_KEY_Right: g.cursor = nextChar(g.query, g.cursor); return true;
        case XKB_KEY_Home: g.cursor = 0; return false;
        case XKB_KEY_End: g.cursor = g.query.size(); return false;
        case XKB_KEY_Down: scrollContentBy(60); return true;
        case XKB_KEY_Up: scrollContentBy(-60); return true;
        case XKB_KEY_Page_Down: scrollContentBy(g.height - 200); return true;
        case XKB_KEY_Page_Up: scrollContentBy(-(g.height - 200)); return true;
        case XKB_KEY_Return: case XKB_KEY_KP_Enter: case XKB_KEY_Tab: return false;
        case XKB_KEY_F5: loadAll(); return false;
        default: break;
    }
    bool consumed;
    const std::string t = keyText(key, sym, consumed);
    if (t.empty() || g.query.size() > 120) return consumed;
    g.query.insert(g.cursor, t);
    g.cursor += t.size();
    queryChanged();
    return true;
}

// ---- the mouse -------------------------------------------------------------------------------------------------------------------------
void setHoverImpl() {
    int id = None, arg = 0;
    if (g.inside) for (auto it = g.hits.rbegin(); it != g.hits.rend(); ++it) if (it->r.contains(g.px, g.py)) { id = it->id; arg = it->arg; break; }
    if (id != g.hoverId || arg != g.hoverArg) { g.hoverId = id; g.hoverArg = arg; g.dirty = true; }
}
void updateCursor() {
    if (!g.cursorMgr || !g.pointer || !g.inside) return;
    if (!g.cursorDev) g.cursorDev = wp_cursor_shape_manager_v1_get_pointer(g.cursorMgr, g.pointer);
    int shape = WP_CURSOR_SHAPE_DEVICE_V1_SHAPE_DEFAULT;
    if (g.hoverId == SearchBox) shape = WP_CURSOR_SHAPE_DEVICE_V1_SHAPE_TEXT;
    else if (g.hoverId != None && g.hoverId != Scrim && g.hoverId != Content) shape = WP_CURSOR_SHAPE_DEVICE_V1_SHAPE_POINTER;
    if (shape == g.cursorShape) return;
    g.cursorShape = shape;
    wp_cursor_shape_device_v1_set_shape(g.cursorDev, g.enterSerial, shape);
}
void setHover() { setHoverImpl(); updateCursor(); }

void onClick(uint32_t button) {
    if (button != 0x110) return;
    setHoverImpl();  // (what is under the pointer now, not what was there at the last motion: a click can come right after the window gets the pointer)
    const int id = g.hoverId, arg = g.hoverArg;
    if (g.transactionOpen) {
        if (id == TransactionDetails) g.transactionDetails = !g.transactionDetails;
        else if (id == TransactionClose && !g.jobRunning) g.transactionOpen = false;
        else if (id == TransactionYes) sendTransactionReply("y");
        else if (id == TransactionNo) sendTransactionReply("n");
        else if (id == TransactionSend) sendTransactionReply(g.transactionInput);
        g.dirty = true;
        return;
    }
    // the dialogs
    if (id == DialogClose) { closeTopDialog(); return; }
    if (id == Scrim) { if (arg == 0) closeTopDialog(); return; }
    if (g.pkgbuildOpen) {
        if (g.helpOpen) return;
        const Pkg& p = g.detail;
        const bool loaded = !g.pkgbuildLoading && !g.pkgbuild.empty();
        if (id == DialogSecond && isInstalled(p)) {
            enqueue("remove", p);
            closeTopDialog();
        } else if (id == PackageWebsite && hasPackageWebsite(p)) {
            spawn({"xdg-open", p.url});
        } else if (id == AurPageLink && sw::validPackageName(p.id)) {
            spawn({"xdg-open", "https://aur.archlinux.org/packages/" + urlEncode(p.id)});
        } else if (id == AurRetry && !g.pkgbuildLoading && g.pkgbuild.empty()) {
            openPkgbuild(p);
        } else if (id == AurCopy && loaded && g.pkgbuildCopy != PkgbuildCopy::Pending) {
            g.pkgbuildCopy = PkgbuildCopy::Pending;
            std::thread([script = g.pkgbuild, serial = g.pkgbuildSerial] {
                const bool copied = runWrite({"wl-copy", "--type", "text/plain;charset=utf-8"}, script);
                post([copied, serial] {
                    if (!g.pkgbuildOpen || g.pkgbuildSerial != serial) return;
                    g.pkgbuildCopy = copied ? PkgbuildCopy::Copied : PkgbuildCopy::Failed;
                    g.dirty = true;
                });
            }).detach();
        } else if (id == AurConfirm && loaded) {
            g.pkgbuildConfirmed = !g.pkgbuildConfirmed;
        } else if (id == DialogMain && loaded && g.pkgbuildConfirmed) {
            const auto action = selectedAurAction(p);
            auto argv = aurCommand(p, action);
            if (!argv.empty()) {
                const std::string name = p.name;
                const std::string key = pkgKey(p);
                const char* verb = action == AurAction::Install ? i18n::tr("Installing")
                    : action == AurAction::Update ? i18n::tr("Updating") : i18n::tr("Rebuilding");
                closeTopDialog();
                startTransaction(std::string(verb) + " " + name, {std::move(argv)}, key);
            }
        } else if (id == BtnClose) g.running = false;
        else if (id == BtnHelp) g.helpOpen = true;
        g.dirty = true;
        return;
    }
    if (g.detailOpen) {
        const Pkg p = g.detail;
        if (g.helpOpen) return;
        if (id == BtnClose) g.running = false;
        else if (id == BtnHelp) g.helpOpen = true;
        else if (id == PackageWebsite && hasPackageWebsite(p)) {
            spawn({"xdg-open", p.url});
        } else if (id == DialogMain) {
            if (!isInstalled(p) || !updateOf(p).empty()) {
                const bool update = p.src == Source::Flatpak && !updateOf(p).empty();
                enqueue(update ? "update" : "install", p);
                g.detailOpen = false;
            }
        } else if (id == DialogSecond) { enqueue("remove", p); g.detailOpen = false; }
        else if (id == DialogThird) { if (sw::validFlatpakId(p.id)) spawn({"flatpak", "run", p.id}); g.detailOpen = false; }
        g.dirty = true;
        return;
    }
    if (g.helpOpen) return;
    switch (id) {
        case BtnClose: g.running = false; break;
        case BtnHelp: g.helpOpen = true; break;
        case BtnSettings: goToTab(g.tab == Tab::Settings ? Tab::Discover : Tab::Settings); break;
        case SearchClear: g.query.clear(); g.cursor = 0; queryChanged(); break;
        case SearchBox: break;
        case TabBtn: goToTab(static_cast<Tab>(arg)); break;
        case FilterBtn: g.slide.reset(); g.filter = arg; g.band.reset(); break;
        case CatBtn: g.category = arg; g.band.reset(); break;
        case Card: if (arg >= 0 && arg < static_cast<int>(g.shown.size())) openDetail(g.shown[static_cast<size_t>(arg)]); break;
        case HeroCard: if (const Pkg* f = featured()) openDetail(*f); break;
        case UpdateAll: updateAll(); break;
        case UpdateWithAur: updateAll(true); break;
        case Refresh: loadAll(); say(i18n::tr("Looking for updates…")); break;
        case AurHelperBtn: selectAurHelper(arg); break;
        case ToggleBtn:
            if (arg == 3) {
                g.showFeatured = !g.showFeatured;
                saveSettings();
                break;
            }
            if (arg == 0 && g.haveFlatpak) { g.useFlatpak = !g.useFlatpak; if (g.useFlatpak) loadFlatpak(); else { g.catalog.clear(); g.flatpakInstalled.clear(); g.updFlatpak.clear(); } }
            else if (arg == 1 && g.havePacman) { g.usePacman = !g.usePacman; if (g.usePacman) { loadPacman(); loadDiscoverCatalog(Source::Pacman); } else { g.pacmanInstalled.clear(); g.updPacman.clear(); } }
            else if (arg == 2 && !g.aurHelper.empty()) { g.useAur = !g.useAur; if (g.useAur) { loadAur(); loadDiscoverCatalog(Source::Aur); } else { g.aurInstalled.clear(); g.updAur.clear(); } }
            rebuildIndex();
            saveSettings();
            if (!g.query.empty()) startSearch();
            break;
        default: break;
    }
    g.dirty = true;
}
void onWheel(double v) {
    if (g.transactionOpen) {
        if (g.transactionDetails) {
            const int bound = std::max(0, static_cast<int>(g.transactionLog.size()) - g.txnLogRows);
            g.transactionScroll = std::clamp(g.transactionScroll + (v > 0 ? -3 : 3), 0, bound);
            g.dirty = true;
        }
        return;
    }
    if (g.pkgbuildOpen) { g.pkgbuildScroll = std::clamp(g.pkgbuildScroll + v * 3, 0.0, g.pkgbuildScrollMax); g.dirty = true; return; }
    if (dialogsOpen()) return;
    scrollContentBy(v * 3);
    g.dirty = true;
}

// ---- Wayland ---------------------------------------------------------------------------------------------------------------------------
void onFrameDone(void*, wl_callback* cb, uint32_t) { wl_callback_destroy(cb); g.frameCallback = nullptr; }
const wl_callback_listener kFrameListener = {onFrameDone};
void onBufferRelease(void* data, wl_buffer*) { static_cast<Buffer*>(data)->busy = false; }
const wl_buffer_listener kBufferListener = {onBufferRelease};

Buffer* acquireBuffer(int width, int height, double scale) {
    Buffer* spare = nullptr;
    for (auto& slot : g.buffers) {
        if (slot.busy) continue;
        if (slot.buffer && slot.frame.lw == width && slot.frame.lh == height && slot.frame.scale == scale) return &slot;
        if (!spare) spare = &slot;
    }
    if (!spare) return nullptr;
    spare->clear();
    auto& frame = spare->frame;
    if (!hidpi::begin(frame, width, height, scale, "end4pC-softwar3")) return nullptr;
    wl_shm_pool* pool = wl_shm_create_pool(g.shm, frame.fd, static_cast<int32_t>(frame.size));
    if (pool) {
        spare->buffer = wl_shm_pool_create_buffer(pool, 0, frame.pw, frame.ph, frame.stride, WL_SHM_FORMAT_ARGB8888);
        wl_shm_pool_destroy(pool);
    }
    close(frame.fd);
    frame.fd = -1;
    if (!spare->buffer) { spare->clear(); return nullptr; }
    wl_buffer_add_listener(spare->buffer, &kBufferListener, spare);
    return spare;
}

void render() {
    if (!g.configured || !g.surface || g.frameCallback) return;
    Buffer* slot = acquireBuffer(g.width, g.height, g.scale.factor());
    if (!slot) return;
    g_scale = g.scale.factor();
    hidpi::Frame& f = slot->frame;
    cairo_t* cr = mkcr(f.surface);
    cairo_set_operator(cr, CAIRO_OPERATOR_SOURCE);
    cairo_set_source_rgba(cr, 0, 0, 0, 0);
    cairo_paint(cr);
    cairo_set_operator(cr, CAIRO_OPERATOR_OVER);
    drawWindow(cr, g.width, g.height);
    cairo_destroy(cr);
    cairo_surface_flush(f.surface);
    g.frameCallback = wl_surface_frame(g.surface);
    if (g.frameCallback) wl_callback_add_listener(g.frameCallback, &kFrameListener, nullptr);
    slot->busy = true;
    hidpi::present(g.surface, slot->buffer, f, g.scale);
    g.dirty = false;
    setHover();
}

void onWmPing(void*, xdg_wm_base* wm, uint32_t serial) { xdg_wm_base_pong(wm, serial); }
const xdg_wm_base_listener kWmListener = {onWmPing};
void onXdgConfigure(void*, xdg_surface* s, uint32_t serial) { xdg_surface_ack_configure(s, serial); g.configured = true; g.dirty = true; }
const xdg_surface_listener kXdgSurfaceListener = {onXdgConfigure};
void onTopConfigure(void*, xdg_toplevel*, int32_t w, int32_t h, wl_array*) {
    if (w > 0 && h > 0) {
        const int width = std::max(kMinW, w), height = std::max(kMinH, h);
        if (width != g.width || height != g.height) g.slide.reset();
        g.width = width;
        g.height = height;
    }
    g.dirty = true;
}
void onTopClose(void*, xdg_toplevel*) { if (!g.jobRunning) g.running = false; }
const xdg_toplevel_listener kToplevelListener = {onTopConfigure, onTopClose, nullptr, nullptr};

void onPEnter(void*, wl_pointer*, uint32_t serial, wl_surface*, wl_fixed_t x, wl_fixed_t y) { g.enterSerial = serial; g.cursorShape = -1; g.inside = true; g.px = wl_fixed_to_double(x); g.py = wl_fixed_to_double(y); setHover(); }
void onPLeave(void*, wl_pointer*, uint32_t, wl_surface*) { g.inside = false; setHover(); }
void onPMotion(void*, wl_pointer*, uint32_t, wl_fixed_t x, wl_fixed_t y) { g.px = wl_fixed_to_double(x); g.py = wl_fixed_to_double(y); setHover(); }
void onPButton(void*, wl_pointer*, uint32_t, uint32_t, uint32_t button, uint32_t state) { if (state == WL_POINTER_BUTTON_STATE_PRESSED) onClick(button); }
void onPAxis(void*, wl_pointer*, uint32_t, uint32_t axis, wl_fixed_t value) { if (axis == WL_POINTER_AXIS_VERTICAL_SCROLL) onWheel(wl_fixed_to_double(value)); }
const wl_pointer_listener kPointerListener = {onPEnter, onPLeave, onPMotion, onPButton, onPAxis, [](void*, wl_pointer*) {}, [](void*, wl_pointer*, uint32_t) {},
                                              [](void*, wl_pointer*, uint32_t, uint32_t) {}, [](void*, wl_pointer*, uint32_t, int32_t) {}, nullptr, nullptr, nullptr};

Clock::time_point g_lastReload = Clock::now();
bool g_focusReload = false;
void onKKeymap(void*, wl_keyboard*, uint32_t format, int32_t fd, uint32_t size) {
    if (format == WL_KEYBOARD_KEYMAP_FORMAT_XKB_V1) {
        void* map = mmap(nullptr, size, PROT_READ, MAP_PRIVATE, fd, 0);
        if (map != MAP_FAILED) {
            if (!g.xkbCtx) g.xkbCtx = xkb_context_new(XKB_CONTEXT_NO_FLAGS);
            xkb_keymap* km = xkb_keymap_new_from_string(g.xkbCtx, static_cast<const char*>(map), XKB_KEYMAP_FORMAT_TEXT_V1, XKB_KEYMAP_COMPILE_NO_FLAGS);
            munmap(map, size);
            if (km) {
                if (g.xkbState) xkb_state_unref(g.xkbState);
                if (g.xkbMap) xkb_keymap_unref(g.xkbMap);
                g.xkbMap = km;
                g.xkbState = xkb_state_new(km);
            }
        }
    }
    close(fd);
}
void onKKey(void*, wl_keyboard*, uint32_t, uint32_t, uint32_t key, uint32_t state) {
    if (state == WL_KEYBOARD_KEY_STATE_RELEASED) { if (key == g.repeatKey) g.repeatKey = 0; return; }
    if (handleKey(key) && g.kbRate > 0) { g.repeatKey = key; g.repeatAt = Clock::now() + std::chrono::milliseconds(g.kbDelay); }
    else g.repeatKey = 0;
}
void onKMods(void*, wl_keyboard*, uint32_t, uint32_t dep, uint32_t lat, uint32_t lock, uint32_t group) { if (g.xkbState) xkb_state_update_mask(g.xkbState, dep, lat, lock, 0, 0, group); }
void onKRepeat(void*, wl_keyboard*, int32_t rate, int32_t delay) { g.kbRate = rate; g.kbDelay = delay; }
// (coming back to the window, e.g. when the terminal of an install is closed: the lists are read again)
const wl_keyboard_listener kKeyboardListener = {onKKeymap, [](void*, wl_keyboard*, uint32_t, wl_surface*, wl_array*) { g_focusReload = true; }, [](void*, wl_keyboard*, uint32_t, wl_surface*) { g.repeatKey = 0; },
                                                onKKey, onKMods, onKRepeat};

void onSeatCaps(void*, wl_seat* seat, uint32_t caps) {
    if ((caps & WL_SEAT_CAPABILITY_POINTER) && !g.pointer) { g.pointer = wl_seat_get_pointer(seat); wl_pointer_add_listener(g.pointer, &kPointerListener, nullptr); }
    if ((caps & WL_SEAT_CAPABILITY_KEYBOARD) && !g.keyboard) { g.keyboard = wl_seat_get_keyboard(seat); wl_keyboard_add_listener(g.keyboard, &kKeyboardListener, nullptr); }
}
const wl_seat_listener kSeatListener = {onSeatCaps, [](void*, wl_seat*, const char*) {}};

void onGlobal(void*, wl_registry* reg, uint32_t name, const char* iface, uint32_t version) {
    if (!std::strcmp(iface, wl_compositor_interface.name)) g.compositor = static_cast<wl_compositor*>(wl_registry_bind(reg, name, &wl_compositor_interface, std::min(version, 4u)));
    else if (!std::strcmp(iface, wl_shm_interface.name)) g.shm = static_cast<wl_shm*>(wl_registry_bind(reg, name, &wl_shm_interface, 1));
    else if (!std::strcmp(iface, wp_viewporter_interface.name) && !hidpi::disabled()) g.viewporter = static_cast<wp_viewporter*>(wl_registry_bind(reg, name, &wp_viewporter_interface, 1));
    else if (!std::strcmp(iface, wp_fractional_scale_manager_v1_interface.name) && !hidpi::disabled())
        g.fscaleMgr = static_cast<wp_fractional_scale_manager_v1*>(wl_registry_bind(reg, name, &wp_fractional_scale_manager_v1_interface, 1));
    else if (!std::strcmp(iface, wp_cursor_shape_manager_v1_interface.name)) g.cursorMgr = static_cast<wp_cursor_shape_manager_v1*>(wl_registry_bind(reg, name, &wp_cursor_shape_manager_v1_interface, 1));
    else if (!std::strcmp(iface, wl_seat_interface.name)) {
        g.seat = static_cast<wl_seat*>(wl_registry_bind(reg, name, &wl_seat_interface, std::min(version, 5u)));
        wl_seat_add_listener(g.seat, &kSeatListener, nullptr);
    } else if (!std::strcmp(iface, xdg_wm_base_interface.name)) {
        g.wm = static_cast<xdg_wm_base*>(wl_registry_bind(reg, name, &xdg_wm_base_interface, 1));
        xdg_wm_base_add_listener(g.wm, &kWmListener, nullptr);
    }
}
const wl_registry_listener kRegistryListener = {onGlobal, [](void*, wl_registry*, uint32_t) {}};

bool connectWayland() {
    g.display = wl_display_connect(nullptr);
    if (!g.display) { std::fprintf(stderr, "end4pC-softwar3: no Wayland display\n"); return false; }
    g.registry = wl_display_get_registry(g.display);
    wl_registry_add_listener(g.registry, &kRegistryListener, nullptr);
    if (wl_display_roundtrip(g.display) < 0 || !g.compositor || !g.shm || !g.wm) { std::fprintf(stderr, "end4pC-softwar3: missing Wayland globals\n"); return false; }
    wl_display_roundtrip(g.display);
    g.surface = wl_compositor_create_surface(g.compositor);
    hidpi::attach(g.scale, g.surface, g.viewporter, g.fscaleMgr, [] { g.slide.reset(); g.dirty = true; });
    g.xsurface = xdg_wm_base_get_xdg_surface(g.wm, g.surface);
    xdg_surface_add_listener(g.xsurface, &kXdgSurfaceListener, nullptr);
    g.toplevel = xdg_surface_get_toplevel(g.xsurface);
    xdg_toplevel_add_listener(g.toplevel, &kToplevelListener, nullptr);
    xdg_toplevel_set_title(g.toplevel, "Softwar3");
    xdg_toplevel_set_app_id(g.toplevel, "end4pC-softwar3");
    xdg_toplevel_set_min_size(g.toplevel, kMinW, kMinH);
    wl_surface_commit(g.surface);
    return true;
}

void tick() {
    const auto now = Clock::now();
    {  // what the threads have to tell
        std::vector<std::function<void()>> todo;
        { std::lock_guard<std::mutex> lock(g.postMutex); todo.swap(g.posted); }
        for (auto& fn : todo) fn();
    }
    if (g.queryPending && now - g.queryAt > std::chrono::milliseconds(280)) startSearch();
    if (g_focusReload && now - g_lastReload > std::chrono::seconds(25)) { g_focusReload = false; g_lastReload = now; if (!g.jobRunning) loadAll(); }
    g_focusReload = false;
    if (g.repeatKey && now >= g.repeatAt) {
        if (!handleKey(g.repeatKey)) g.repeatKey = 0;
        g.repeatAt = now + std::chrono::milliseconds(std::max(1, 1000 / std::max(1, g.kbRate)));
    }
    if (mtimeOf(colorsPath()) != g_colorsStamp) { loadColors(); g.dirty = true; }
    if (g.band.step()) g.dirty = true;
    if (!g.toast.empty() || g.jobRunning || g.loadingFlatpak || g.loadingPacman || g.searchingPacman || g.searchingAur || g.queryPending || g.detailLoading || g.pkgbuildLoading) g.dirty = true;
    {  // the caret blinks
        static bool lastOn = true;
        const bool on = std::chrono::duration_cast<std::chrono::milliseconds>(now - g.start).count() / 530 % 2 == 0;
        if (on != lastOn) { lastOn = on; g.dirty = true; }
    }
}

int pollTimeout() {
    if (g.slide.active) g.dirty = true;  // the change of page moves every frame
    int t = g.jobRunning || g.loadingFlatpak || g.loadingPacman || g.searchingPacman || g.searchingAur || g.detailLoading || g.pkgbuildLoading ? 40 : g.band.busy() || g.slide.active ? 16 : 260;
    if (g.repeatKey) {
        const auto left = std::chrono::duration_cast<std::chrono::milliseconds>(g.repeatAt - Clock::now()).count();
        t = std::min<int>(t, static_cast<int>(std::max<long long>(1, left)));
    }
    return t;
}

void teardown() {
    g.slide.reset();
    for (auto& kv : g.icons) if (kv.second) cairo_surface_destroy(kv.second);
    if (g.cursorDev) wp_cursor_shape_device_v1_destroy(g.cursorDev);
    if (g.frameCallback) wl_callback_destroy(g.frameCallback);
    if (g.toplevel) xdg_toplevel_destroy(g.toplevel);
    if (g.xsurface) xdg_surface_destroy(g.xsurface);
    hidpi::detach(g.scale);
    if (g.surface) wl_surface_destroy(g.surface);
    for (auto& b : g.buffers) b.clear();
    if (g.display) { wl_display_flush(g.display); wl_display_disconnect(g.display); }
    if (g.composeState) xkb_compose_state_unref(g.composeState);
    if (g.composeTable) xkb_compose_table_unref(g.composeTable);
    if (g.xkbState) xkb_state_unref(g.xkbState);
    if (g.xkbMap) xkb_keymap_unref(g.xkbMap);
    if (g.xkbCtx) xkb_context_unref(g.xkbCtx);
}

volatile sig_atomic_t g_term = 0;
void onTermSignal(int) { g_term = 1; }

int run() {
    std::string lang;
    const std::string cfg = readFile(configPath());
    jsonValue(cfg, "language", lang);
    std::string mat, style, scale;
    matsym::assetsDir() = assetsDir();
    matsym::enabled() = jsonValue(cfg, "materialIcons", mat) && mat == "1";
    if (jsonValue(cfg, "iconScale", scale) && !scale.empty()) g_iconScale = std::clamp(std::atoi(scale.c_str()), 60, 150);
    if (jsonValue(cfg, "iconStyle", style) && !style.empty()) g_iconStyle = style;
    i18n::load(lang, assetsDir(), dataDir() + "/i18n");
    applyShellFont(fontFamilyFromConfig(dataDir() + "/config.json"), fontWeightFromConfig(dataDir() + "/config.json", "fontWeightText", 450), fontWeightFromConfig(dataDir() + "/config.json", "fontWeightTitle", 550));
    loadColors();
    loadSettings();
    g.haveFlatpak = haveTool("flatpak");
    g.havePacman = haveTool("pacman");
    g.haveYay = haveTool("yay");
    g.haveParu = haveTool("paru");
    resolveAurHelper();
    if (!connectWayland()) return 1;
    g.xkbCtx = g.xkbCtx ? g.xkbCtx : xkb_context_new(XKB_CONTEXT_NO_FLAGS);
    {
        const char* loc = std::getenv("LC_ALL");
        if (!loc || !*loc) loc = std::getenv("LC_CTYPE");
        if (!loc || !*loc) loc = std::getenv("LANG");
        g.composeTable = xkb_compose_table_new_from_locale(g.xkbCtx, loc && *loc ? loc : "C", XKB_COMPOSE_COMPILE_NO_FLAGS);
        if (g.composeTable) g.composeState = xkb_compose_state_new(g.composeTable, XKB_COMPOSE_STATE_NO_FLAGS);
    }
    cairo_surface_t* dummy = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, 1, 1);
    cairo_t* dcr = mkcr(dummy);
    g_measure = pango_cairo_create_layout(dcr);

    int wakePipe[2];
    if (pipe2(wakePipe, O_CLOEXEC | O_NONBLOCK) < 0) return 1;
    g_wakeFd = wakePipe[1];
    loadAll();

    std::signal(SIGTERM, onTermSignal);
    std::signal(SIGINT, onTermSignal);
    std::signal(SIGHUP, onTermSignal);
    std::signal(SIGPIPE, SIG_IGN);
    while (g.running && !g_term) {
        while (wl_display_prepare_read(g.display) != 0) wl_display_dispatch_pending(g.display);
        wl_display_flush(g.display);
        pollfd fds[] = {{wl_display_get_fd(g.display), POLLIN, 0}, {wakePipe[0], POLLIN, 0}};
        if (poll(fds, 2, pollTimeout()) < 0 && errno != EINTR) { wl_display_cancel_read(g.display); break; }
        if (fds[0].revents & POLLIN) wl_display_read_events(g.display);
        else wl_display_cancel_read(g.display);
        wl_display_dispatch_pending(g.display);
        if (fds[0].revents & (POLLERR | POLLHUP)) break;
        if (fds[1].revents & POLLIN) {
            char junk[64];
            while (read(wakePipe[0], junk, sizeof junk) > 0) {}
            g.dirty = true;
        }
        tick();
        if (g.dirty) render();
    }
    teardown();
    g_object_unref(g_measure);
    cairo_destroy(dcr);
    cairo_surface_destroy(dummy);
    return 0;
}
