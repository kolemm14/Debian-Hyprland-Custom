// The dashboard Fil3s shows in place of the files when the folder is the root of a git repository: who and where it is, what is waiting to be
// committed, the last commits, the people, a calendar of activity, the branches, and buttons for pull, push, fetch, a new branch, a terminal and the
// web page of the remote. Included once by fil3s.cpp, inside its anonymous namespace (after ui.h).
#pragma once

constexpr double kDashGap = 12, kDashRadius = 24, kDashPad = 18, kDashBar = 14;  // kDashBar: room kept for the scroll bar
constexpr double kDashWide = 760;                                                 // from this width the page has two columns

std::string T(const char* s) { return i18n::tr(s); }  // (tr gives a const char*: this one can be added to)
struct Chip { const char* icon; std::string label; const char* bg; const char* fg; };

void dashCard(cairo_t* cr, const Rect& r, const char* role = "surface_container_high") {
    src(cr, color(role));
    rrect(cr, r.x, r.y, r.w, r.h, kDashRadius);
    cairo_fill(cr);
}
// The title of a card (an icon and a line); returns where its content starts.
double dashTitle(cairo_t* cr, const Rect& r, const char* ic, const std::string& title) {
    icon(cr, ic, r.x + kDashPad, r.y + kDashPad, 22, color("primary"));
    text(cr, title, r.x + kDashPad + 32, r.y + kDashPad + (22 - textHeight("Ag", 16, true)) / 2, 16, true, color("on_surface"), 1, r.w - 2 * kDashPad - 32);
    return r.y + kDashPad + 22 + 14;
}
void stateLayer(cairo_t* cr, const Rect& r, double radius, const char* role, double alpha) {
    src(cr, color(role), alpha);
    rrect(cr, r.x, r.y, r.w, r.h, radius);
    cairo_fill(cr);
}

// A tonal button of the action row (pill, 40 high, an icon and a label).
Rect dashPill(cairo_t* cr, const Rect& view, double x, double y, const char* ic, const std::string& label, GitAct act, bool enabled) {
    const double h = 40, w = 16 + 18 + 8 + textWidth(label, 14, true) + 20;
    const Rect r{x, y, w, h};
    const bool hov = enabled && hotIn(r, view, GitBtn, static_cast<int>(act));
    const double fade = enabled ? 1.0 : 0.38;
    src(cr, color("secondary_container"), enabled ? 1.0 : 0.5);
    rrect(cr, r.x, r.y, r.w, r.h, h / 2);
    cairo_fill(cr);
    if (hov) stateLayer(cr, r, h / 2, "on_secondary_container", 0.08);
    icon(cr, ic, r.x + 16, r.y + (h - 18) / 2, 18, color("on_secondary_container"), fade);
    text(cr, label, r.x + 16 + 18 + 8, r.y + (h - textHeight("Ag", 14, true)) / 2, 14, true, color("on_secondary_container"), fade);
    return r;
}

// A person: a Material shape with the first letter, in one of three colours picked by the name.
void dashAvatar(cairo_t* cr, const std::string& name, double x, double y, double size) {
    static const char* const bg[] = {"primary_container", "secondary_container", "tertiary_container"};
    static const char* const fg[] = {"on_primary_container", "on_secondary_container", "on_tertiary_container"};
    const size_t pick = std::hash<std::string>{}(name) % 3;
    shapePath(cr, "Cookie6Sided", x, y, size);
    src(cr, color(bg[pick]));
    cairo_fill(cr);
    size_t n = 1;  // the first letter, whole (a UTF-8 sequence)
    while (n < name.size() && (static_cast<unsigned char>(name[n]) & 0xC0) == 0x80) n++;
    std::string initial = name.empty() ? "?" : name.substr(0, n);
    for (char& c : initial) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    text(cr, initial, x, y + (size - textHeight("A", size * 0.42, true)) / 2, size * 0.42, true, color(fg[pick]), 1, size, 1);
}

// Chips one after the other, to the next line when the width runs out. Returns the height used.
double dashChips(cairo_t* cr, const std::vector<Chip>& chips, double x, double y, double w, bool draw) {
    const double h = 32, gap = 8;
    double cx = x, cy = y;
    for (const Chip& c : chips) {
        const double cw = 12 + 16 + 6 + textWidth(c.label, 13, true) + 14;
        if (cx > x && cx + cw > x + w) { cx = x; cy += h + gap; }
        if (draw) {
            src(cr, color(c.bg));
            rrect(cr, cx, cy, std::min(cw, w), h, 10);
            cairo_fill(cr);
            icon(cr, c.icon, cx + 12, cy + (h - 16) / 2, 16, color(c.fg));
            text(cr, c.label, cx + 12 + 16 + 6, cy + (h - textHeight("Ag", 13, true)) / 2, 13, true, color(c.fg), 1, w - 12 - 16 - 6 - 14);
        }
        cx += std::min(cw, w) + gap;
    }
    return cy + h - y;
}

std::vector<Chip> headerChips(const gitm::Info& info) {
    std::vector<Chip> chips;
    chips.push_back({"branching-paths-up", info.branch.empty() ? T("No commits yet") : info.branch, "primary_container", "on_primary_container"});
    if (!info.remoteUrl.empty()) chips.push_back({"cloud", gitm::shortUrl(info.remoteUrl), "surface_container_highest", "on_surface_variant"});
    if (info.hasUpstream && info.ahead == 0 && info.behind == 0) chips.push_back({"check-circle", T("Up to date"), "tertiary_container", "on_tertiary_container"});
    else if (info.hasUpstream) {
        std::string s;
        if (info.ahead) s += std::to_string(info.ahead) + " " + T("ahead");
        if (info.ahead && info.behind) s += " · ";
        if (info.behind) s += std::to_string(info.behind) + " " + T("behind");
        chips.push_back({"refresh", s, "secondary_container", "on_secondary_container"});
    } else if (!info.remoteUrl.empty()) chips.push_back({"cloud-upload", T("Not published"), "secondary_container", "on_secondary_container"});
    if (!info.commits.empty()) chips.push_back({"history", T("Last commit") + " " + info.commits[0].when, "surface_container_highest", "on_surface_variant"});
    return chips;
}

double dashHeaderHeight(const gitm::Info& info, double w) {
    const double textW = w - 2 * kDashPad - (w >= 520 ? 72 + 16 : 0);
    return 2 * kDashPad + 18 + 38 + 8 + dashChips(nullptr, headerChips(info), 0, 0, textW, false);
}
void drawDashHeader(cairo_t* cr, const gitm::Info& info, const std::string& root, const Rect& r) {
    dashCard(cr, r);
    double tx = r.x + kDashPad;
    if (r.w >= 520) {
        shapePath(cr, "Cookie9Sided", tx, r.y + kDashPad, 72);
        src(cr, color("primary_container"));
        cairo_fill(cr);
        icon(cr, "branching-paths-up", tx + 20, r.y + kDashPad + 20, 32, color("on_primary_container"));
        tx += 72 + 16;
    }
    const double tw = r.x + r.w - kDashPad - tx;
    text(cr, T("Git repository") + " · " + root, tx, r.y + kDashPad, 12, false, color("on_surface_variant"), 1, tw);
    text(cr, info.name, tx, r.y + kDashPad + 18, 28, true, color("on_surface"), 1, tw);
    dashChips(cr, headerChips(info), tx, r.y + kDashPad + 18 + 38 + 8, tw, true);
}

void drawStatTile(cairo_t* cr, const Rect& r, const std::string& value, const std::string& label) {
    dashCard(cr, r);
    text(cr, value, r.x + kDashPad, r.y + 14, 30, true, color("on_surface"), 1, r.w - 2 * kDashPad);
    text(cr, label, r.x + kDashPad, r.y + r.h - 14 - textHeight("Ag", 13, false), 13, false, color("on_surface_variant"), 1, r.w - 2 * kDashPad);
}

constexpr double kCommitRowH = 56, kPersonRowH = 40, kBranchRowH = 48;

double commitsHeight(const gitm::Info& info) { return kDashPad + 36 + std::max<size_t>(1, info.commits.size()) * kCommitRowH + 8; }
void drawCommits(cairo_t* cr, const Rect& view, const gitm::Info& info, const Rect& r) {
    dashCard(cr, r);
    double y = dashTitle(cr, r, "history", T("Recent commits")) - 6;
    if (info.commits.empty()) text(cr, T("No commits yet"), r.x + kDashPad, y + 16, 14, false, color("on_surface_variant"));
    for (size_t i = 0; i < info.commits.size(); i++) {
        const gitm::Commit& c = info.commits[i];
        const Rect row{r.x + 8, y, r.w - 16, kCommitRowH};
        y += kCommitRowH;
        if (hotIn(row, view, GitCommit, static_cast<int>(i))) stateLayer(cr, row, 16, "on_surface", 0.08);
        dashAvatar(cr, c.author, row.x + 10, row.y + 10, 36);
        const double hashW = textWidth(c.hash, 12, false) + 8, tx = row.x + 10 + 36 + 12, tw = row.w - (tx - row.x) - hashW - 12;
        text(cr, c.subject, tx, row.y + 9, 15, false, color("on_surface"), 1, tw);
        std::string meta = c.author + " · " + c.when;
        for (const std::string& ref : c.refs) meta += " · " + ref;
        text(cr, meta, tx, row.y + 9 + 21, 12, false, color("on_surface_variant"), 1, tw);
        text(cr, c.hash, row.x + row.w - hashW - 4, row.y + (kCommitRowH - textHeight("Ag", 12, false)) / 2, 12, false, color("on_surface_variant"), 0.8, hashW, 2);
    }
}

double peopleHeight(const gitm::Info& info) { return kDashPad + 36 + std::max<size_t>(1, info.people.size()) * kPersonRowH + 10; }
void drawPeople(cairo_t* cr, const gitm::Info& info, const Rect& r) {
    dashCard(cr, r);
    double y = dashTitle(cr, r, "users-group-rounded", T("Contributors")) - 4;
    const int most = info.people.empty() ? 1 : std::max(1, info.people[0].count);
    const double countW = info.people.empty() ? 0 : textWidth(std::to_string(info.people[0].count), 13, false);  // one column for every count
    for (const gitm::Person& p : info.people) {
        dashAvatar(cr, p.name, r.x + kDashPad, y + 4, 32);
        const double tx = r.x + kDashPad + 32 + 12, right = r.x + r.w - kDashPad;
        text(cr, p.name, tx, y + 3, 14, false, color("on_surface"), 1, right - tx - countW - 10);
        const double barW = right - tx - countW - 10;
        src(cr, color("surface_container_highest"));
        rrect(cr, tx, y + 27, barW, 6, 3);
        cairo_fill(cr);
        src(cr, color("primary"));
        rrect(cr, tx, y + 27, std::max(6.0, barW * p.count / most), 6, 3);
        cairo_fill(cr);
        text(cr, std::to_string(p.count), right - countW, y + 3, 13, false, color("on_surface_variant"), 1, countW, 2);
        y += kPersonRowH;
    }
}

double heatHeight(double w) {
    const double cell = std::min(18.0, (w - 2 * kDashPad - (gitm::kHeatWeeks - 1) * 3) / gitm::kHeatWeeks);
    return kDashPad + 36 + 7 * cell + 6 * 3 + 12 + 18 + kDashPad - 4;
}
void drawHeat(cairo_t* cr, const gitm::Info& info, const Rect& r) {
    dashCard(cr, r);
    const double y = dashTitle(cr, r, "calendar", T("Activity, last 20 weeks")) - 4;
    const double gap = 3, cell = std::min(18.0, (r.w - 2 * kDashPad - (gitm::kHeatWeeks - 1) * gap) / gitm::kHeatWeeks);
    const double gx = r.x + (r.w - (gitm::kHeatWeeks * cell + (gitm::kHeatWeeks - 1) * gap)) / 2;
    const int todayWeekday = gitm::weekdayOf(todayInDays());
    int counts[gitm::kHeatWeeks][7] = {};
    for (const auto& [ago, n] : info.heat) {
        gitm::HeatCell c{};
        if (gitm::heatCell(ago, todayWeekday, c)) counts[c.col][c.row] += n;
    }
    for (int col = 0; col < gitm::kHeatWeeks; col++)
        for (int row = 0; row < 7; row++) {
            const bool future = col == gitm::kHeatWeeks - 1 && row > todayWeekday;
            if (future) continue;
            const int level = gitm::heatLevel(counts[col][row]);
            src(cr, level == 0 ? color("surface_container_highest") : mix(color("primary"), color("surface_container_highest"), 0.25 * level));
            rrect(cr, gx + col * (cell + gap), y + row * (cell + gap), cell, cell, std::min(5.0, cell / 3));
            cairo_fill(cr);
        }
    text(cr, std::to_string(info.activeDays) + " " + T("active days"), r.x + kDashPad, y + 7 * cell + 6 * gap + 12, 12, false, color("on_surface_variant"), 1, r.w - 2 * kDashPad);
}

constexpr double kTreeH = 168;
void drawWorkingTree(cairo_t* cr, const Rect& view, const gitm::Info& info, const Rect& r) {
    dashCard(cr, r);
    const double y = dashTitle(cr, r, "document-add", T("Working tree"));
    const double w = r.w - 2 * kDashPad, total = std::max(1, info.modified + info.untracked);
    src(cr, color("surface_container_highest"));
    rrect(cr, r.x + kDashPad, y, w, 10, 5);
    cairo_fill(cr);
    if (info.modified + info.untracked > 0) {
        const double a = w * info.modified / total;
        cairo_save(cr);
        rrect(cr, r.x + kDashPad, y, w, 10, 5);
        cairo_clip(cr);
        src(cr, color("tertiary"));
        cairo_rectangle(cr, r.x + kDashPad, y, a, 10);
        cairo_fill(cr);
        src(cr, color("secondary"));
        cairo_rectangle(cr, r.x + kDashPad + a, y, w - a, 10);
        cairo_fill(cr);
        cairo_restore(cr);
    }
    const std::string line = info.modified + info.untracked == 0 ? T("Nothing to commit") : std::to_string(info.modified) + " " + T("modified") + " · " + std::to_string(info.untracked) + " " + T("untracked");
    text(cr, line, r.x + kDashPad, y + 20, 14, true, color("on_surface"), 1, w);
    if (info.added || info.deleted)
        text(cr, "+" + std::to_string(info.added) + " / −" + std::to_string(info.deleted) + " " + T("lines against HEAD"), r.x + kDashPad, y + 20 + 24, 12, false, color("on_surface_variant"), 1, w);
    const std::string label = T("Open files");
    const double bw = textWidth(label, 14, true) + 40, by = r.y + r.h - 12 - 40;
    const Rect b{r.x + kDashPad - 20, by, bw, 40};  // (its label starts where the text above it does)
    if (hotIn(b, view, GitBtn, static_cast<int>(GitAct::Files))) stateLayer(cr, b, 20, "primary", 0.08);
    text(cr, label, b.x, b.y + (40 - textHeight("Ag", 14, true)) / 2, 14, true, color("primary"), 1, bw, 1);
}

double branchesHeight(const gitm::Info& info) { return kDashPad + 36 + std::max<size_t>(1, std::min<size_t>(info.branches.size(), 5)) * kBranchRowH + 8; }
void drawBranches(cairo_t* cr, const gitm::Info& info, const Rect& r) {
    dashCard(cr, r);
    double y = dashTitle(cr, r, "branching-paths-up", T("Branches")) - 6;
    size_t shown = 0;
    std::vector<const gitm::Branch*> order;  // the current one first, then the others of this machine, then the remote ones
    for (const gitm::Branch& b : info.branches) if (b.current) order.push_back(&b);
    for (const gitm::Branch& b : info.branches) if (!b.current && !b.remote) order.push_back(&b);
    for (const gitm::Branch& b : info.branches) if (b.remote) order.push_back(&b);
    for (const gitm::Branch* b : order) {
        if (shown++ >= 5) break;
        icon(cr, b->remote ? "cloud" : "branching-paths-up", r.x + kDashPad, y + (kBranchRowH - 20) / 2, 20, color(b->current ? "primary" : "on_surface_variant"));
        const double tx = r.x + kDashPad + 32, tw = r.w - kDashPad - tx;
        const std::string note = b->current ? T("current") : b->remote ? T("remote only") : "";
        text(cr, b->name, tx, y + (note.empty() ? 14 : 6), 14, b->current, color("on_surface"), 1, tw);
        if (!note.empty()) text(cr, note, tx, y + 6 + 19, 12, false, color("on_surface_variant"), 1, tw);
        y += kBranchRowH;
    }
}

// The whole page. It scrolls like the file grid (the pane's scroll and scrollMax), and keeps to one column when narrow.
void drawRepoDashboard(cairo_t* cr, const Rect& area) {
    Pane& p = pane();
    const std::string root = p.cwd;
    gitRefresh(root);
    gitm::Info info;
    std::string running;
    {
        std::lock_guard<std::mutex> lock(g_git.mutex);
        const auto it = g_git.repos.find(root);
        if (it != g_git.repos.end()) info = it->second;
        running = g_git.running;
    }
    if (!info.loaded) {
        p.scroll = p.scrollMax = 0;
        text(cr, T("Reading the repository…"), area.x, area.y + area.h / 2 - 10, 16, false, color("on_surface_variant"), 0.8, area.w, 1);
        return;
    }
    cairo_save(cr);
    cairo_rectangle(cr, area.x, area.y, area.w, area.h);
    cairo_clip(cr);
    const double x = area.x, w = area.w - kDashBar;
    double y = area.y - p.scroll;
    const double top = y;

    const double headerH = dashHeaderHeight(info, w);
    drawDashHeader(cr, info, root, {x, y, w, headerH});
    y += headerH + kDashGap;

    // the buttons, in a row that goes on the next line when it is too narrow
    struct Action { const char* icon; std::string label; GitAct act; bool enabled; };
    const bool idle = running.empty(), remote = !info.remoteUrl.empty();
    const std::vector<Action> actions = {
        {"download-minimalistic", T("Pull"), GitAct::Pull, idle && info.hasUpstream},
        {"cloud-upload", T("Push"), GitAct::Push, idle && remote},
        {"refresh", T("Fetch"), GitAct::Fetch, idle && remote},
        {"add-circle", T("New branch"), GitAct::NewBranch, idle},
        {"programming", T("Open terminal"), GitAct::Terminal, true},
        {"global", T("Open on the web"), GitAct::Web, remote},
    };
    double ax = x;
    for (const Action& a : actions) {
        const double pw = 16 + 18 + 8 + textWidth(a.label, 14, true) + 20;
        if (ax > x && ax + pw > x + w) { ax = x; y += 40 + 8; }
        ax += dashPill(cr, area, ax, y, a.icon, a.label, a.act, a.enabled).w + 8;
    }
    y += 40 + kDashGap;

    // four numbers
    const int tiles = w >= 520 ? 4 : 2;
    const double tileW = (w - (tiles - 1) * kDashGap) / tiles, tileH = 84;
    const std::string numbers[4][2] = {
        {std::to_string(info.total), T("Commits")},
        {std::to_string(info.localBranches()) + " / " + std::to_string(info.remoteBranches()), T("Branches, local / remote")},
        {std::to_string(info.authors), T("Contributors")},
        {std::to_string(info.stashes) + " / " + std::to_string(info.tags), T("Stashes / tags")},
    };
    for (int i = 0; i < 4; i++)
        drawStatTile(cr, {x + (i % tiles) * (tileW + kDashGap), y + (i / tiles) * (tileH + kDashGap), tileW, tileH}, numbers[i][0], numbers[i][1]);
    y += ((4 + tiles - 1) / tiles) * (tileH + kDashGap);

    const bool two = w >= kDashWide;
    const double leftW = two ? std::floor((w - kDashGap) * 0.58) : w, rightW = two ? w - kDashGap - leftW : w, rightX = two ? x + leftW + kDashGap : x;
    double ly = y, ry = two ? y : 0;
    drawCommits(cr, area, info, {x, ly, leftW, commitsHeight(info)});
    ly += commitsHeight(info) + kDashGap;
    drawPeople(cr, info, {x, ly, leftW, peopleHeight(info)});
    ly += peopleHeight(info) + kDashGap;
    if (!two) ry = ly;
    drawHeat(cr, info, {rightX, ry, rightW, heatHeight(rightW)});
    ry += heatHeight(rightW) + kDashGap;
    drawWorkingTree(cr, area, info, {rightX, ry, rightW, kTreeH});
    ry += kTreeH + kDashGap;
    drawBranches(cr, info, {rightX, ry, rightW, branchesHeight(info)});
    ry += branchesHeight(info) + kDashGap;
    const double bottom = std::max(ly, ry);
    cairo_restore(cr);
    p.scrollMax = std::max(0.0, bottom - top - area.h);
    p.scroll = std::clamp(p.scroll, 0.0, p.scrollMax);
}
