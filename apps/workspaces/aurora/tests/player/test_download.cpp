// The Downloader tab of Play3r: which links are accepted, the arguments given to yt-dlp and the reading of what it prints.
#include "../../src/player/download.h"

#include <cstdio>
#include <string>
#include <vector>

static int failures = 0;
#define CHECK(cond, ...) do { if (!(cond)) { failures++; std::printf("  FAIL: "); std::printf(__VA_ARGS__); std::printf("\n"); } } while (0)

static bool has(const std::vector<std::string>& v, const std::string& s) { return std::find(v.begin(), v.end(), s) != v.end(); }

int main() {
    std::printf("links\n");
    CHECK(download::validUrl("https://www.youtube.com/watch?v=abc"), "a normal https link");
    CHECK(download::validUrl("http://example.org/a.mp3"), "a plain http link");
    CHECK(!download::validUrl("ftp://example.org/a.mp3"), "another scheme is refused");
    CHECK(!download::validUrl("https://"), "no host");
    CHECK(!download::validUrl("https://localhost"), "a host without a dot is refused");
    CHECK(!download::validUrl("https://exa mple.org/a"), "a space inside");
    CHECK(!download::validUrl("https://example.org/a\nb"), "a new line inside");
    CHECK(!download::validUrl("--exec=rm https://x.org"), "an option is not a link");
    CHECK(!download::validUrl(std::string("https://example.org/") + std::string(3000, 'a')), "too long");
    CHECK(download::trimmed("  https://example.org/a \n") == "https://example.org/a", "the spaces around a pasted link go");

    std::printf("arguments\n");
    const std::vector<std::string> a = download::arguments("https://example.org/a", "/home/u/Music", 0, 2);
    CHECK(a.front() == "yt-dlp" && a[a.size() - 2] == "--" && a.back() == "https://example.org/a", "the link is last, after --");
    CHECK(has(a, "mp3") && has(a, "320K") && has(a, "/home/u/Music"), "format, quality and folder");
    CHECK(has(a, "--embed-thumbnail"), "mp3 keeps the picture");
    const std::vector<std::string> o = download::arguments("https://example.org/a", "/m", 2, 0);
    CHECK(has(o, "opus") && has(o, "128K") && !has(o, "--embed-thumbnail"), "opus without picture, 128K");

    std::printf("lines\n");
    using L = download::Line;
    CHECK(download::parseLine("TITLE\tA song\n").kind == L::Title && download::parseLine("TITLE\tA song\n").text == "A song", "the title");
    CHECK(download::parseLine("DONE\t/home/u/Music/A song.mp3").text == "/home/u/Music/A song.mp3", "the file");
    CHECK(download::parseLine("ERROR: Unsupported URL: https://x.org").text == "Unsupported URL: https://x.org", "the error");
    const L p = download::parseLine("PROG 500 1000 NA 2097152");
    CHECK(p.kind == L::Progress && p.fraction == 0.5 && p.speed == 2097152, "progress with a total");
    const L e = download::parseLine("PROG 250 NA 1000 NA");
    CHECK(e.fraction == 0.25 && e.speed == 0, "progress with an estimate and no speed");
    CHECK(download::parseLine("PROG NA NA NA NA").fraction == 0, "nothing known");
    CHECK(download::parseLine("PROG 2000 1000 NA 1").fraction == 1, "never above 1");
    CHECK(download::parseLine("[info] something else").kind == L::Other, "other lines are ignored");

    std::printf("texts\n");
    CHECK(download::speedText(1572864) == "1.5 MB/s" && download::speedText(512000) == "500 KB/s" && download::speedText(0).empty(), "speed");
    CHECK(download::installCommand("pacman") == "sudo pacman -S yt-dlp" && download::installCommand("?") == "pipx install yt-dlp", "install command");

    if (failures) { std::printf("%d failures\n", failures); return 1; }
    std::printf("ok\n");
    return 0;
}
