// The dialog of a running transaction (an update of the system, an install, a removal): steps, a bar, counters, one row per package, the question of the
// package manager when it asks one, and the log on request. Included by ui.h, inside the anonymous namespace of softwar3.cpp.
#pragma once

namespace txn_view {
constexpr double kPadX = 28, kRowH = 46;

std::string clock(double seconds) {
    const int s = std::max(0, static_cast<int>(seconds + 0.5));
    char b[16];
    std::snprintf(b, sizeof b, "%d:%02d", s / 60, s % 60);
    return b;
}
std::string mib(double v) {
    char b[32];
    std::snprintf(b, sizeof b, v >= 100 ? "%.0f MiB" : "%.1f MiB", v);
    return b;
}

// The five steps, each a circle with a number (a check once done, a cross where it failed) and its name, joined by a line.
void drawSteps(cairo_t* cr, double x, double y, double w) {
    const char* names[5] = {i18n::tr("Checking"), i18n::tr("Downloading"), i18n::tr("Installing"), i18n::tr("Hooks"), i18n::tr("Done")};
    const double col = w / 5, r = 14;
    const bool ok = !g.jobRunning && g.transactionOk;
    for (int i = 0; i < 5; i++) {
        const double cx = x + col * i + col / 2, cy = y + r;
        const bool done = ok || i < g.txn.phase, cur = g.jobRunning && i == g.txn.phase, bad = !g.jobRunning && !g.transactionOk && i == g.txn.phase;
        if (i + 1 < 5) {  // the line to the next step
            src(cr, color(done ? "primary" : "outline_variant"), done ? 1.0 : 0.7);
            cairo_rectangle(cr, cx + r + 6, cy - 1, col - 2 * r - 12, 2);
            cairo_fill(cr);
        }
        src(cr, color(bad ? "error_container" : done || cur ? "primary" : "surface_container_highest"));
        cairo_new_sub_path(cr);
        cairo_arc(cr, cx, cy, r, 0, 2 * M_PI);
        cairo_fill(cr);
        const Color fg = color(bad ? "on_error_container" : done || cur ? "on_primary" : "on_surface_variant");
        if (done) icon(cr, "check-circle", cx - 10, cy - 10, 20, fg);
        else if (bad) icon(cr, "close-circle", cx - 10, cy - 10, 20, fg);
        else {
            const std::string n = std::to_string(i + 1);
            text(cr, n, cx - 10, cy - 10, 14, true, fg, 1, 20, 1);
        }
        text(cr, names[i], cx - col / 2 + 2, cy + r + 8, 13, cur || bad, color(cur || done ? "on_surface" : "on_surface_variant"), cur || done ? 1.0 : 0.8, col - 4, 1);
    }
}

void drawStat(cairo_t* cr, const Rect& r, const std::string& label, const std::string& value) {
    src(cr, color("surface_container"));
    rrect(cr, r.x, r.y, r.w, r.h, 16);
    cairo_fill(cr);
    text(cr, label, r.x + 14, r.y + 10, 12, false, color("on_surface_variant"), 1, r.w - 28);
    text(cr, value, r.x + 14, r.y + 30, 17, true, color("on_surface"), 1, r.w - 28);
}

// One row per package: a mark (a check, a spinner, a dot), the name with its versions, a bar for its download and its size.
void drawPackages(cairo_t* cr, const Rect& box) {
    const auto& list = g.txn.packages;
    const int rows = std::max(1, static_cast<int>(box.h / kRowH));
    int focus = 0;  // the row that is being worked on, kept in view
    for (size_t i = 0; i < list.size(); i++) {
        if (list[i].name == g.txn.current || list[i].name == g.txn.liveName) { focus = static_cast<int>(i); break; }
        if (!list[i].installed) { focus = static_cast<int>(i); break; }
        focus = static_cast<int>(i);
    }
    const int first = std::clamp(focus - rows / 2, 0, std::max(0, static_cast<int>(list.size()) - rows));
    cairo_save(cr);
    cairo_rectangle(cr, box.x, box.y, box.w, box.h);
    cairo_clip(cr);
    double y = box.y;
    for (int i = first; i < static_cast<int>(list.size()) && y < box.y + box.h; i++, y += kRowH) {
        const sw::TxnPackage& p = list[static_cast<size_t>(i)];
        const bool now = p.name == g.txn.current || (p.name == g.txn.liveName && !p.downloaded);
        if (now) { src(cr, color("surface_container")); rrect(cr, box.x, y + 2, box.w, kRowH - 4, 14); cairo_fill(cr); }
        const double mx = box.x + 22, my = y + kRowH / 2;
        if (p.installed) icon(cr, "check-circle", mx - 10, my - 10, 20, color("primary"));
        else if (now) spinner(cr, mx, my, 8, color("primary"));
        else { src(cr, color(p.downloaded ? "secondary" : "outline_variant")); cairo_new_sub_path(cr); cairo_arc(cr, mx, my, 4, 0, 2 * M_PI); cairo_fill(cr); }
        const bool versions = !p.from.empty() || !p.to.empty();
        const double nameY = versions ? y + 7 : y + (kRowH - 20) / 2;
        text(cr, p.name, box.x + 48, nameY, 14, now, color(p.installed || now ? "on_surface" : "on_surface_variant"), 1, box.w - 48 - 270);
        if (versions) text(cr, p.from.empty() ? p.to : p.from + " → " + p.to, box.x + 48, y + 26, 12, false, color("on_surface_variant"), 0.9, box.w - 48 - 270);
        const double bw = 150, bx = box.x + box.w - 16 - 80 - 12 - bw, by = my - 2.5;
        src(cr, color("surface_container_highest"));
        rrect(cr, bx, by, bw, 5, 2.5);
        cairo_fill(cr);
        const double f = p.installed || p.downloaded ? 1.0 : p.name == g.txn.liveName ? g.txn.livePct / 100.0 : 0.0;
        if (f > 0) { src(cr, color(p.installed ? "primary" : "secondary")); rrect(cr, bx, by, std::max(5.0, bw * f), 5, 2.5); cairo_fill(cr); }
        if (p.sizeMiB > 0) text(cr, mib(p.sizeMiB), box.x + box.w - 16 - 80, my - 9, 12, false, color("on_surface_variant"), 1, 80, 2);
    }
    cairo_restore(cr);
}

void drawLog(cairo_t* cr, const Rect& box) {
    src(cr, color("surface_container_lowest"));
    rrect(cr, box.x, box.y, box.w, box.h, 12);
    cairo_fill(cr);
    const int count = static_cast<int>(g.transactionLog.size());
    const int rows = std::max(1, static_cast<int>((box.h - 14) / 19));
    g.txnLogRows = rows;
    const int skip = std::clamp(g.transactionScroll, 0, std::max(0, count - rows));
    const int end = count - skip;
    double y = box.y + 8;
    for (int i = std::max(0, end - rows); i < end; ++i, y += 19) {
        const std::string& l = g.transactionLog[static_cast<size_t>(i)];
        text(cr, l, box.x + 12, y, 12, false, color(l.find("error") != std::string::npos ? "error" : "on_surface_variant"), 1, box.w - 24);
    }
}
}  // namespace txn_view

void drawTransaction(cairo_t* cr, int W, int H) {
    using namespace txn_view;
    const auto prompt = g.jobRunning ? sw::packagePrompt(g.transactionPartial) : sw::Prompt::None;
    const bool known = !g.txn.packages.empty() || g.txn.phase > 0;
    const bool asking = prompt != sw::Prompt::None;
    const bool log = g.transactionDetails || asking || !known || (!g.jobRunning && !g.transactionOk);
    const Rect r = dialogBox(cr, W, H, known ? 860 : 760, known ? 640 : 520);
    const double x = r.x + kPadX, width = r.w - 2 * kPadX;
    double y = r.y + 26;

    // The title, how far it is and how long it will take.
    const double p = !g.jobRunning ? (g.transactionOk ? 1.0 : g.txn.progress()) : g.txn.progress();
    const double elapsed = std::chrono::duration<double>(Clock::now() - g.txnStart).count();
    text(cr, g.jobName, x, y, 24, true, color("on_surface"), 1, width - 90);
    if (known) text(cr, std::to_string(static_cast<int>(p * 100 + 0.5)) + "%", x + width - 80, y, 24, true, color(g.jobRunning || g.transactionOk ? "primary" : "error"), 1, 80, 2);
    const char* phases[5] = {i18n::tr("Checking"), i18n::tr("Downloading"), i18n::tr("Installing"), i18n::tr("Hooks"), i18n::tr("Done")};
    const std::string sub = g.jobRunning ? (known ? std::string(phases[std::min(g.txn.phase, 4)]) + (p > 0.06 ? " · " + std::string(i18n::tr("Time left")) + " " + clock(elapsed * (1 - p) / p) : std::string()) : std::string(i18n::tr("Waiting for the package manager…")))
                                          : g.transactionOk ? i18n::tr("Package manager finished") : i18n::tr("Operation did not complete");
    text(cr, sub, x, y + 34, 14, false, color("on_surface_variant"), 1, width);
    y += 74;

    if (known) { drawSteps(cr, x, y, width); y += 74; }

    // The bar: how far when it is known, a segment going back and forth when it is not.
    src(cr, color("surface_container_highest"));
    rrect(cr, x, y, width, 8, 4);
    cairo_fill(cr);
    if (known || !g.jobRunning) {
        src(cr, color(!g.jobRunning && !g.transactionOk ? "error" : "primary"));
        rrect(cr, x, y, std::max(8.0, width * (g.jobRunning ? p : 1.0)), 8, 4);
        cairo_fill(cr);
    } else {
        const double t = std::chrono::duration<double>(Clock::now() - g.start).count(), segment = width * 0.23;
        src(cr, color("primary"));
        rrect(cr, x + (width - segment) * (0.5 - 0.5 * std::cos(t * 2.5)), y, segment, 8, 4);
        cairo_fill(cr);
    }
    y += 26;

    if (known) {  // the counters
        const double gap = 12, cw = (width - 3 * gap) / 4, ch = 62;
        const int n = std::max<int>(g.txn.total, static_cast<int>(g.txn.packages.size()));
        drawStat(cr, {x, y, cw, ch}, i18n::tr("Packages"), std::to_string(g.txn.installedCount) + " / " + std::to_string(n));
        drawStat(cr, {x + (cw + gap), y, cw, ch}, i18n::tr("Speed"), g.jobRunning && g.txn.phase == sw::TxnState::Downloading && g.txn.speedMiB > 0 ? mib(g.txn.speedMiB) + "/s" : "—");
        drawStat(cr, {x + 2 * (cw + gap), y, cw, ch}, i18n::tr("Downloaded"), mib(g.txn.downloadedMiB) + (g.txn.totalDownloadMiB > 0 ? " / " + mib(g.txn.totalDownloadMiB) : ""));
        drawStat(cr, {x + 3 * (cw + gap), y, cw, ch}, i18n::tr("Time left"), g.jobRunning && p > 0.06 ? clock(elapsed * (1 - p) / p) : "—");
        y += ch + 16;
    }

    const double buttonY = r.y + r.h - 28 - 36;
    const double statusY = buttonY - 30;
    // What the package manager asks.
    if (asking) {
        const double ch = 70;
        src(cr, color("tertiary_container"));
        rrect(cr, x, y, width, ch, 18);
        cairo_fill(cr);
        icon(cr, "question-circle", x + 16, y + (ch - 24) / 2, 24, color("on_tertiary_container"));
        text(cr, g.transactionPartial, x + 52, y + (ch - 20) / 2, 14, true, color("on_tertiary_container"), 1, width - 52 - 16);
        y += ch + 12;
    }
    const Rect main{x, y, width, std::max(60.0, statusY - 10 - y)};
    if (log) drawLog(cr, main); else drawPackages(cr, main);

    // The last thing it said, and the advice to restart when a kernel was updated.
    const std::string status = g.jobRunning ? (!g.transactionPartial.empty() && !asking ? g.transactionPartial : g.jobText) : "";
    if (!g.jobRunning && g.transactionOk && g.txn.kernel) {
        icon(cr, "danger-triangle", x, statusY - 2, 22, color("tertiary"));
        text(cr, i18n::tr("Reboot recommended: a kernel was updated"), x + 30, statusY, 14, true, color("tertiary"), 1, width - 30);
    } else if (!asking) text(cr, status, x, statusY, 13, false, color("on_surface_variant"), 0.9, width);

    double right = x + width;
    auto button = [&](const std::string& label, int id, int style) {
        const double w = pillWidth(label);
        right -= w;
        pillButton(cr, {right, buttonY, w, 36}, id, 0, label, style);
        right -= 8;
    };
    if (!g.jobRunning) button(i18n::tr("Close"), TransactionClose, 0);
    if (prompt == sw::Prompt::YesNo) {
        button(i18n::tr("Yes"), TransactionYes, 0);
        button(i18n::tr("No"), TransactionNo, 1);
    } else if (prompt == sw::Prompt::Selection) {
        button(i18n::tr("Send"), TransactionSend, 0);
        const std::string reply = g.transactionInput.empty() ? i18n::tr("Type a selection, or press Enter for the default") : g.transactionInput;
        text(cr, reply, x, buttonY + 10, 14, false, color("on_surface"), 1, right - x);
    }
    if (!asking) button(g.transactionDetails ? i18n::tr("Hide details") : i18n::tr("Show details"), TransactionDetails, 1);
}
