// What the Downloader tab of Play3r draws. Included once by ui.h, inside the anonymous namespace of player.cpp.
#pragma once

// A filter chip of Material 3: 32 high, a rounded rectangle; the chosen one is tonal and has a check.
double chip(cairo_t* cr, double x, double y, const std::string& label, bool selected, int id, int arg) {
    constexpr double h = 32, r = 8;
    const double tw = textWidth(label, 14, true), w = selected ? 8 + 18 + 8 + tw + 16 : 16 + tw + 16;
    const Rect rect{x, y, w, h};
    const bool hov = hot(rect, id, arg);
    const Color fg = color(selected ? "on_secondary_container" : "on_surface_variant");
    if (selected) {
        src(cr, hov ? mix(fg, color("secondary_container"), 0.08) : color("secondary_container"));
        rrect(cr, x, y, w, h, r);
        cairo_fill(cr);
        icon(cr, "check-circle", x + 8, y + (h - 18) / 2, 18, fg);
    } else {
        if (hov) { src(cr, color("on_surface_variant"), 0.08); rrect(cr, x, y, w, h, r); cairo_fill(cr); }
        src(cr, color("outline"));
        cairo_set_line_width(cr, 1);
        rrect(cr, x + 0.5, y + 0.5, w - 1, h - 1, r);
        cairo_stroke(cr);
    }
    text(cr, label, x + (selected ? 34 : 16), y + (h - textHeight(label, 14, true)) / 2, 14, true, fg, 1, tw + 2);
    return w;
}

// A tonal pill button (the 'Change' of the folder, the 'Copy' of the command): 32 high.
double tonalPill(cairo_t* cr, double right, double y, const std::string& label, const char* ic, int id) {
    constexpr double h = 32;
    const double tw = textWidth(label, 14, true), w = 12 + 18 + 8 + tw + 16;
    const Rect r{right - w, y, w, h};
    const bool hov = hot(r, id);
    const Color bg = color("secondary_container"), fg = color("on_secondary_container");
    src(cr, hov ? mix(fg, bg, 0.08) : bg);
    rrect(cr, r.x, r.y, r.w, r.h, h / 2);
    cairo_fill(cr);
    icon(cr, ic, r.x + 12, r.y + (h - 18) / 2, 18, fg);
    text(cr, label, r.x + 38, r.y + (h - textHeight(label, 14, true)) / 2, 14, true, fg, 1, tw + 2);
    return w;
}

std::string shortPath(const std::string& path) {
    const std::string home = homeDir();
    return path.rfind(home, 0) == 0 ? "~" + path.substr(home.size()) : path;
}

std::string jobStatus(const Job& j) {
    switch (j.state) {
        case Job::Starting: return i18n::tr("Starting…");
        case Job::Downloading: {
            if (j.fraction <= 0) return i18n::tr("Downloading…");
            char buf[16];
            std::snprintf(buf, sizeof buf, "%d %%", static_cast<int>(j.fraction * 100));
            const std::string speed = download::speedText(j.speed);
            return speed.empty() ? buf : std::string(buf) + " · " + speed;
        }
        case Job::Converting: return i18n::tr("Converting…");
        case Job::Done: return i18n::tr("Added to the queue");
        case Job::Cancelled: return i18n::tr("Stopped");
        case Job::Failed: break;
    }
    if (j.error == "missing") return i18n::tr("yt-dlp is not installed");
    return j.error.empty() ? i18n::tr("It could not be downloaded") : j.error;
}

// yt-dlp is not there: what to do about it.
void drawMissing(cairo_t* cr, const Rect& area) {
    constexpr double shape = 96, gap = 16, cmdH = 44;
    const std::string title = i18n::tr("yt-dlp is not installed"), desc = i18n::tr("Downloads need it. Install it once, then press Add again.");
    const std::string cmd = download::installCommand(packageManager());
    const double th = textHeight(title, 17, true), dh = textHeight(desc, 14, false), total = shape + gap + th + 6 + dh + gap + cmdH;
    double y = area.y + std::max(0.0, (area.h - total) / 2);
    const double cx = area.x + area.w / 2;
    shapePath(cr, "Cookie9Sided", cx - shape / 2, y, shape);
    src(cr, color("error_container"));
    cairo_fill(cr);
    icon(cr, "danger-triangle", cx - 24, y + shape / 2 - 24, 48, color("on_error_container"));
    y += shape + gap;
    text(cr, title, area.x + 16, y, 17, true, color("on_surface"), 1, area.w - 32, 1);
    y += th + 6;
    text(cr, desc, area.x + 16, y, 14, false, color("on_surface_variant"), 0.9, area.w - 32, 1);
    y += dh + gap;
    const std::string copy = i18n::tr("Copy");
    const double copyW = 12 + 18 + 8 + textWidth(copy, 14, true) + 16, boxW = std::min(area.w - 16, textWidth(cmd, 14, false) + 20 + copyW + 16 + 6);
    const Rect box{cx - boxW / 2, y, boxW, cmdH};
    src(cr, color("surface_container_highest"));
    rrect(cr, box.x, box.y, box.w, box.h, cmdH / 2);
    cairo_fill(cr);
    text(cr, cmd, box.x + 20, box.y + (cmdH - textHeight(cmd, 14, false)) / 2, 14, false, color("on_surface"), 1, box.w - 20 - copyW - 16);
    tonalPill(cr, box.x + box.w - 6, box.y + (cmdH - 32) / 2, copy, "copy", DlCopy);
}

// The list of downloads, newest first: a cover, the name, a bar while it downloads, what is happening, and a button for what can be done.
void drawJobs(cairo_t* cr, const Rect& area, const std::vector<Job>& jobs) {
    constexpr double rowH = 72, gap = 4, titleH = 20, statusH = 16, barH = 4;
    const int rows = static_cast<int>(jobs.size());
    const double content = rows * (rowH + gap) - gap;
    g.dlMax = std::max(0.0, content - area.h);
    g.dlPos = std::clamp(g.dlPos, 0.0, g.dlMax);
    cairo_save(cr);
    cairo_rectangle(cr, area.x, area.y, area.w, area.h);
    cairo_clip(cr);
    const double w = area.w - (g.dlMax > 0 ? 10 : 0), off = g.dlPos + g.dlBand.over;
    for (int i = 0; i < rows; i++) {
        const Job& j = jobs[static_cast<size_t>(rows - 1 - i)];
        const double y = area.y + i * (rowH + gap) - off;
        if (y + rowH < area.y || y > area.y + area.h) continue;
        const Rect row{area.x, y, w, rowH}, act{row.x + row.w - 16 - 40, row.y + (rowH - 40) / 2, 40, 40};
        const bool failed = j.state == Job::Failed, done = j.state == Job::Done;
        src(cr, color("surface_container_high"));
        rrect(cr, row.x, row.y, row.w, row.h, 20);
        cairo_fill(cr);
        src(cr, color(failed ? "error_container" : done ? "primary_container" : "secondary_container"));
        shapePath(cr, "Cookie9Sided", row.x + 12, row.y + (rowH - 48) / 2, 48);
        cairo_fill(cr);
        icon(cr, failed ? "danger-triangle" : done ? "music-notes" : "cloud-download", row.x + 12 + 12, row.y + (rowH - 24) / 2, 24, color(failed ? "on_error_container" : done ? "on_primary_container" : "on_secondary_container"));
        const bool bar = j.state == Job::Downloading || j.state == Job::Converting || j.state == Job::Starting;
        const double block = titleH + 6 + (bar ? barH + 6 : 0) + statusH, tx = row.x + 72, tw = row.w - 72 - 16 - 40 - 12;
        double ty = row.y + (rowH - block) / 2;
        text(cr, j.title, tx, ty, 15, true, color("on_surface"), 1, tw);
        ty += titleH + 6;
        if (bar) {
            src(cr, color("surface_container_highest"));
            rrect(cr, tx, ty, tw, barH, barH / 2);
            cairo_fill(cr);
            src(cr, color("primary"));
            rrect(cr, tx, ty, std::max(barH, tw * (j.state == Job::Converting ? 1.0 : j.fraction)), barH, barH / 2);
            cairo_fill(cr);
            ty += barH + 6;
        }
        text(cr, jobStatus(j), tx, ty, 12, false, color(failed ? "error" : "on_surface_variant"), 0.95, tw);
        const int id = j.id;
        const bool retry = failed || j.state == Job::Cancelled;
        const bool hov = hotIn(act, area, done ? DlPlay : retry ? DlRetry : DlCancel, id);
        const Color bg = done ? color("primary") : color("surface_container_highest"), fg = done ? color("on_primary") : color("on_surface_variant");
        if (done || hov) {
            src(cr, hov ? mix(fg, bg, 0.12) : bg);
            cairo_arc(cr, act.x + 20, act.y + 20, 20, 0, 2 * M_PI);
            cairo_fill(cr);
        }
        icon(cr, done ? "play" : retry ? "restart" : "close-circle", act.x + 9, act.y + 9, 22, fg);
    }
    cairo_restore(cr);
    drawScrollMark(cr, 3, area, content, g.dlBand);
}

void drawDownloads(cairo_t* cr, const Rect& whole) {
    constexpr double folderH = 44;
    const std::vector<Job> jobs = g_downloads.snapshot();
    const bool canAdd = !download::trimmed(g.dlUrl.s).empty();
    const std::string addLabel = i18n::tr("Add");
    const double addW = textWidth(addLabel, 15, true) + 70;
    drawField(cr, {whole.x + 4, whole.y, whole.w - 8 - addW - 8, 44}, DlUrl, g.dlUrl, 3, i18n::tr("Paste a link to a song or video"), true, "link", DlUrlClear);
    {
        const Rect b{whole.x + whole.w - 4 - addW, whole.y, addW, 44};
        const bool hov = canAdd && hot(b, DlAdd);
        const Color bg = color("primary"), fg = color("on_primary");
        src(cr, hov ? mix(fg, bg, 0.12) : bg, canAdd ? 1.0 : 0.35);
        rrect(cr, b.x, b.y, b.w, b.h, 22);
        cairo_fill(cr);
        icon(cr, "cloud-download", b.x + 18, b.y + 11, 22, fg, canAdd ? 1.0 : 0.6);
        text(cr, addLabel, b.x + 48, b.y + 13, 15, true, fg, canAdd ? 1.0 : 0.6);
    }
    // The format and the quality: a row of chips each.
    const std::string formatLabel = i18n::tr("Format"), qualityLabel = i18n::tr("Quality");
    const double labelW = std::max(textWidth(formatLabel, 13, false), textWidth(qualityLabel, 13, false)) + 16, x0 = whole.x + 8;
    double y = whole.y + 56;
    for (int row = 0; row < 2; row++, y += 40) {
        const std::string& name = row == 0 ? formatLabel : qualityLabel;
        text(cr, name, x0, y + (32 - textHeight(name, 13, false)) / 2, 13, false, color("on_surface_variant"), 0.9, labelW);
        double x = x0 + labelW;
        for (int k = 0; k < 3; k++) {
            const std::string label = row == 0 ? download::formatName(k) : std::to_string(download::qualityKbps(k)) + " kbps";
            x += chip(cr, x, y, label, k == (row == 0 ? g.saved.downloadFormat : g.saved.downloadQuality), row == 0 ? DlFormat : DlQuality, k) + 8;
        }
    }
    // A strip above the list: what is wrong with the link, and the way to clear the ones that ended.
    bool anyEnded = false;
    for (const Job& j : jobs) anyEnded = anyEnded || !j.running();
    constexpr double stripH = 32;
    const bool strip = !g.dlNote.empty() || !jobs.empty();  // (there from the first download on, so the list does not jump when one ends)
    if (strip) {
        if (!g.dlNote.empty()) text(cr, g.dlNote, x0, y + (stripH - textHeight(g.dlNote, 13, true)) / 2, 13, true, color("error"), 1, whole.w - 16);
        if (anyEnded) {
            const std::string clear = i18n::tr("Clear finished");
            const double cw = textWidth(clear, 13, true) + 24;
            const Rect b{whole.x + whole.w - 4 - cw, y, cw, stripH};
            if (hot(b, DlClear)) { src(cr, color("primary"), 0.1); rrect(cr, b.x, b.y, b.w, b.h, stripH / 2); cairo_fill(cr); }
            text(cr, clear, b.x + 12, b.y + (stripH - textHeight(clear, 13, true)) / 2, 13, true, color("primary"), 1, cw);
        }
        y += stripH + 4;
    }
    const Rect area{whole.x, y, whole.w, std::max(0.0, whole.y + whole.h - folderH - 12 - y)};
    // Where it is saved: at the bottom of the tab.
    const Rect folder{whole.x + 4, whole.y + whole.h - folderH, whole.w - 8, folderH};
    src(cr, color("surface_container_high"));
    rrect(cr, folder.x, folder.y, folder.w, folder.h, folderH / 2);
    cairo_fill(cr);
    icon(cr, "folder", folder.x + 16, folder.y + (folderH - 20) / 2, 20, color("on_surface_variant"));
    const std::string saveTo = i18n::tr("Save to"), change = i18n::tr("Change");
    const double changeW = 12 + 18 + 8 + textWidth(change, 14, true) + 16, saveW = textWidth(saveTo, 13, false);
    text(cr, saveTo, folder.x + 46, folder.y + (folderH - textHeight(saveTo, 13, false)) / 2, 13, false, color("on_surface_variant"), 0.9, saveW + 2);
    const std::string where = shortPath(downloadDir());
    text(cr, where, folder.x + 46 + saveW + 10, folder.y + (folderH - textHeight(where, 14, true)) / 2, 14, true, color("on_surface"), 1, folder.w - 46 - saveW - 10 - changeW - 20);
    tonalPill(cr, folder.x + folder.w - 6, folder.y + (folderH - 32) / 2, change, "folder-open", DlFolder);
    g.dlMax = 0;
    if (g.dlMissing) drawMissing(cr, area);
    else if (jobs.empty()) placeholder(cr, area, "cloud-download", i18n::tr("Paste a link above to download audio"));
    else drawJobs(cr, area, jobs);
}
