// Tests of the model of Softwar3 (src/software/model.h): what the package tools print, the JSON of the AUR, searching and the checks on names.
#include <cstdio>

#include "../../src/software/model.h"
#include "../../src/software/txn.h"

static int failures = 0;
#define CHECK(c) do { if (!(c)) { std::fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #c); failures++; } } while (0)

int main() {
    using namespace sw;
    // names
    CHECK(validPackageName("firefox") && validPackageName("lib32-glibc") && validPackageName("g++") && validPackageName("python-3.12"));
    CHECK(!validPackageName("") && !validPackageName("-Rns") && !validPackageName("a b") && !validPackageName("a;rm") && !validPackageName("$(x)") && !validPackageName(".hidden"));
    CHECK(validFlatpakId("org.mozilla.firefox") && validFlatpakId("io.github.some_app-x.App"));
    CHECK(!validFlatpakId("firefox") && !validFlatpakId("-x.y") && !validFlatpakId("a.b c") && !validFlatpakId("a..") && !validFlatpakId("a/b.c"));
    CHECK(validRemote("flathub") && !validRemote("--user") && !validRemote("a b"));

    // the transaction of a system update
    {
        TxnState t;
        for (const char* l : {":: Synchronizing package databases...", " core                 130.4 KiB  1.01 MiB/s 00:00 [######] 100%", ":: Starting full system upgrade...", "resolving dependencies...",
                              "looking for conflicting packages...", "Packages (3) linux-6.18.13.arch1-1  mesa-25.1.0-1  lib32-glibc-2.40-2", "Total Download Size:   75.00 MiB",
                              "Total Installed Size:  300.00 MiB", ":: Proceed with installation? [Y/n]", ":: Retrieving packages...",
                              " mesa-25.1.0-1-x86_64     25.0 MiB  5.00 MiB/s 00:05 [######] 100%", " linux-6.18.13.arch1-1-x86_64   50.0 MiB  8.00 MiB/s 00:06 [######] 100%",
                              "(3/3) checking keys in keyring", "(3/3) checking package integrity", ":: Processing package changes...", "(1/3) upgrading linux", "(2/3) upgrading mesa"})
            t.feed(l);
        CHECK(t.packages.size() == 3 && t.packages[0].name == "linux" && t.packages[1].name == "mesa" && t.packages[2].name == "lib32-glibc");
        CHECK(t.kernel && t.total == 3 && t.totalDownloadMiB == 75.0);
        CHECK(t.packages[0].downloaded && t.packages[1].downloaded && t.packages[2].downloaded);
        CHECK(t.phase == TxnState::Installing && t.installedCount == 1 && t.current == "mesa");
        CHECK(t.progress() > 0.45 && t.progress() < 0.96);
        t.feed(":: Running post-transaction hooks...");
        CHECK(t.phase == TxnState::Hooks && t.installedCount == 2);
        t.finish(true);
        CHECK(t.phase == TxnState::Done && t.installedCount == 3 && t.progress() == 1.0);
        TxnState u;
        u.feed("Packages (1) foo-1.0-1");
        u.live(" foo-1.0-1-x86_64   1.0 MiB  1.0 MiB/s 00:01 [###---] 40%");
        CHECK(u.liveName == "foo" && u.livePct == 40 && u.phase == TxnState::Downloading);
        TxnState v;  // VerbosePkgLists
        v.feed("Package (2)  Old Version  New Version  Net Change  Download Size");
        v.feed("extra/mesa   25.0-1  25.1-1  1.00 MiB  20.00 MiB");
        v.feed("core/zlib    1.3-1   1.3.1-1  0.00 MiB  0.10 MiB");
        CHECK(v.packages.size() == 2 && v.packages[0].name == "mesa" && v.packages[0].from == "25.0-1" && v.packages[0].sizeMiB == 20.0);
        TxnState f;  // flatpak: nothing known
        f.feed("Looking for updates…");
        CHECK(f.packages.empty());
        CHECK(TxnState::nameOf("lib32-glibc-2.40-2") == "lib32-glibc" && TxnState::nameOf("a") == "a");
    }

    // flatpak table
    {
        const auto v = parseFlatpakTable("org.mozilla.firefox\tFirefox\tFast browser\t130.0\tflathub\nbroken line\norg.mozilla.firefox\tDup\tx\t1\tflathub\ncom.valvesoftware.Steam\tSteam\t\t1.0\tflathub\n", false);
        CHECK(v.size() == 2 && v[0].id == "org.mozilla.firefox" && v[0].name == "Firefox" && v[0].summary == "Fast browser" && v[0].origin == "flathub" && !v[0].installed);
        CHECK(v[1].summary.empty());
    }
    // pacman -Ss
    {
        const auto v = parsePacmanSearch("extra/vlc 3.0.21-1 [installed]\n    Multi-platform MPEG, VCD/DVD, and DivX player\ncore/linux 6.1-1 (base)\n    The Linux kernel\nweird line without slash\n");
        CHECK(v.size() == 2 && v[0].id == "vlc" && v[0].origin == "extra" && v[0].version == "3.0.21-1" && v[0].installed && v[0].summary.find("Multi-platform") == 0);
        CHECK(v[1].id == "linux" && !v[1].installed);
    }
    // pacman -Qi
    {
        const auto v = parsePacmanInfo("Installed From  : cachyos-extra-v3\nName            : vlc\nVersion         : 3.0.21-1\nDescription     : A player\nURL             : https://x.org\n\nName            : zsh\nVersion         : 5.9\nDescription     : A shell\n", true);
        CHECK(v.size() == 2 && v[1].id == "zsh" && v[1].installed && v[0].url == "https://x.org" && v[0].origin == "cachyos-extra-v3");
    }
    // Interactive package manager prompts.
    CHECK(packagePrompt(":: Proceed with installation? [Y/n] ") == Prompt::YesNo);
    CHECK(packagePrompt("Proceed with these changes? [y/N]: ") == Prompt::YesNo);
    CHECK(packagePrompt("Enter a selection (default=all): ") == Prompt::Selection);
    CHECK(packagePrompt("Which do you want to use (0 to abort)? [0-2]: ") == Prompt::Selection);
    CHECK(packagePrompt("Password:") == Prompt::None);
    CHECK(packagePrompt("==> ") == Prompt::Selection);
    CHECK(validPackageSelection("Ab") && validPackageSelection("1 2-4"));
    CHECK(!validPackageSelection("a;whoami") && !validPackageSelection("invalid"));
    // updates
    {
        const auto v = parseUpdates("ada 4.0.0-1 -> 4.1.1-1\nbad line\ndarkly-bin 0.5.46-1 -> 0.5.49-1 [19h44m]\n-evil 1 -> 2\n", Source::Pacman);
        CHECK(v.size() == 2 && v[0].id == "ada" && v[0].newVersion == "4.1.1-1" && v[0].update && v[1].newVersion == "0.5.49-1");
    }
    // JSON and the AUR
    {
        const std::string text = R"({"resultcount":2,"results":[{"Description":"A fzf TUI é \"quoted\"","Maintainer":null,"Name":"lsparu","PackageBase":"lsparu-git","MakeDepends":["git","rust"],"NumVotes":8,"OutOfDate":null,"Popularity":0.000023,"URL":"https://github.com/x","Version":"1.0-1"},{"Name":"bad name","Version":"1"},{"Name":"paru","NumVotes":900,"OutOfDate":1700000000,"Maintainer":"morganamilo","Version":"2.0-1","Description":"Feature packed AUR helper"}]})";
        const auto v = parseAurJson(text);
        CHECK(v.size() == 2 && v[0].id == "lsparu" && v[0].packageBase == "lsparu-git" && v[0].votes == 8 && v[0].summary == "A fzf TUI \xC3\xA9 \"quoted\"" && !v[0].outOfDate && v[0].maintainer.empty());
        CHECK(v[0].makeDepends == (std::vector<std::string>{"git", "rust"}));
        CHECK(v[1].id == "paru" && v[1].outOfDate && v[1].maintainer == "morganamilo" && v[1].src == Source::Aur);
        CHECK(parseAurJson("not json").empty() && parseAurJson("{\"results\": 5}").empty() && parseAurJson("").empty());
        Json deep;
        CHECK(!parseJson(std::string(100, '['), deep));  // (too deep: refused, not a crash)
    }
    // searching
    {
        Pkg a; a.id = a.name = "vlc"; a.summary = "media player";
        Pkg b; b.id = "org.videolan.VLC"; b.name = "VLC media player"; b.summary = "plays everything";
        Pkg c; c.id = c.name = "mpv"; c.summary = "a media player based on vlc";
        CHECK(matchScore(a, "vlc") == 100);
        CHECK(matchScore(a, "vlc") > matchScore(c, "vlc"));
        CHECK(matchScore(a, "VLC player") > 0 && matchScore(a, "vlc zzz") == 0 && matchScore(a, "") == 0);
        CHECK(matchScore(b, "vlc") > 0);
    }
    if (failures == 0) std::puts("software model: all ok");
    return failures ? 1 : 0;
}
