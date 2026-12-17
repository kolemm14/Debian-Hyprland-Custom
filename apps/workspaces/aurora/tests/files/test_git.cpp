// The git reading of Fil3s: what `git` prints becomes the numbers and lists of the repository dashboard.
#include <cstdio>

#include "../../src/files/gitmodel.h"

static int failures = 0;
#define CHECK(cond) do { if (!(cond)) { std::printf("FAIL line %d: %s\n", __LINE__, #cond); failures++; } } while (0)

int main() {
    {  // status: changes, untracked, ignored
        gitm::Info i;
        gitm::parseStatus(" M a.cpp\nM  b.cpp\nA  c\n?? d\n?? e\n!! build/\n", i);
        CHECK(i.modified == 3 && i.untracked == 2);
        gitm::parseStatus("", i);
        CHECK(i.modified == 0 && i.untracked == 0);
    }
    {  // shortstat, with and without each part
        gitm::Info i;
        gitm::parseShortstat(" 42 files changed, 1151 insertions(+), 9 deletions(-)\n", i);
        CHECK(i.added == 1151 && i.deleted == 9);
        gitm::parseShortstat(" 1 file changed, 3 insertions(+)\n", i);
        CHECK(i.added == 3 && i.deleted == 0);
        gitm::parseShortstat(" 1 file changed, 2 deletions(-)\n", i);
        CHECK(i.added == 0 && i.deleted == 2);
        gitm::parseShortstat("", i);
        CHECK(i.added == 0 && i.deleted == 0);
    }
    {  // ahead and behind
        int ahead = -1, behind = -1;
        CHECK(gitm::parseAheadBehind("2\t5\n", ahead, behind) && behind == 2 && ahead == 5);
        CHECK(!gitm::parseAheadBehind("", ahead, behind));
        CHECK(!gitm::parseAheadBehind("fatal", ahead, behind));
    }
    {  // commits with refs
        const std::string out = "69375f0\x1f" "fix: padding\x1fpctrade\x1f" "2 hours ago\x1fHEAD -> dev, origin/dev, origin/main\x1e"
                                "3163d35\x1f" "feat: dock\x1fpctrade\x1f" "3 hours ago\x1f\x1e";
        const auto c = gitm::parseCommits(out);
        CHECK(c.size() == 2);
        CHECK(c[0].hash == "69375f0" && c[0].subject == "fix: padding" && c[0].author == "pctrade" && c[0].when == "2 hours ago");
        CHECK(c[0].refs.size() == 3 && c[0].refs[0] == "dev" && c[0].refs[2] == "origin/main");
        CHECK(c[1].refs.empty());
        CHECK(gitm::parseCommits("garbage").empty());
    }
    {  // people
        const auto p = gitm::parseShortlog("   313\tpctrade\n    12\tAda Lovelace\n");
        CHECK(p.size() == 2 && p[0].name == "pctrade" && p[0].count == 313 && p[1].name == "Ada Lovelace" && p[1].count == 12);
    }
    {  // branches: the current one, the remote HEAD alias left out
        const auto local = gitm::parseBranches("dev\x1f*\nmain\x1f \n", false);
        CHECK(local.size() == 2 && local[0].current && !local[1].current && !local[0].remote);
        const auto remote = gitm::parseBranches("origin\x1f\norigin/HEAD\x1f\norigin/dev\x1f\norigin/stable\x1f\n", true);
        CHECK(remote.size() == 2 && remote[0].name == "origin/dev" && remote[0].remote);
    }
    {  // dates and the heat grid
        long a = 0, b = 0;
        CHECK(gitm::civilOf("1970-01-01", a) && a == 0);
        CHECK(gitm::civilOf("2026-12-04", a) && gitm::civilOf("2026-12-03", b) && a - b == 1);
        CHECK(!gitm::civilOf("nope", a));
        CHECK(gitm::weekdayOf(0) == 3);  // 1970-01-01 was a Thursday
        gitm::civilOf("2026-12-04", a);  // a Friday
        CHECK(gitm::weekdayOf(a) == 4);
        const auto heat = gitm::parseHeat("2026-12-04\n2026-12-04\n2026-12-03\n2020-01-01\nbad\n", a);
        CHECK(heat.size() == 2 && heat.at(0) == 2 && heat.at(1) == 1);
        gitm::HeatCell c{};
        CHECK(gitm::heatCell(0, 4, c) && c.col == gitm::kHeatWeeks - 1 && c.row == 4);  // today: last column, Friday's row
        CHECK(gitm::heatCell(4, 4, c) && c.col == gitm::kHeatWeeks - 1 && c.row == 0);  // the Monday of this week
        CHECK(gitm::heatCell(5, 4, c) && c.col == gitm::kHeatWeeks - 2 && c.row == 6);  // the Sunday before
        CHECK(gitm::heatCell(11, 4, c) && c.col == gitm::kHeatWeeks - 2 && c.row == 0);
        CHECK(!gitm::heatCell(gitm::kHeatDays + 6, 0, c));  // too old for the grid
        CHECK(gitm::heatLevel(0) == 0 && gitm::heatLevel(1) == 1 && gitm::heatLevel(3) == 2 && gitm::heatLevel(6) == 3 && gitm::heatLevel(9) == 4);
    }
    {  // the web address of a remote
        CHECK(gitm::webUrl("git@github.com:pctrade/end4pC.git\n") == "https://github.com/pctrade/end4pC");
        CHECK(gitm::webUrl("https://github.com/pctrade/end4pC.git") == "https://github.com/pctrade/end4pC");
        CHECK(gitm::webUrl("https://user:secret@github.com/a/b.git") == "https://github.com/a/b");
        CHECK(gitm::webUrl("ssh://git@host.org/a/b.git") == "https://host.org/a/b");
        CHECK(gitm::webUrl("ssh://git@host.org:2222/a/b") == "https://host.org/a/b");
        CHECK(gitm::webUrl("/srv/repos/thing.git").empty());
        CHECK(gitm::webUrl("").empty());
        CHECK(gitm::shortUrl("https://github.com/a/b") == "github.com/a/b");
    }
    if (failures == 0) std::printf("files git: all passed\n");
    return failures == 0 ? 0 : 1;
}
