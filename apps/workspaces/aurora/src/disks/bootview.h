// What Disk Manag3r draws for a bootable drive: the image, the warning, the confirmation, the progress. Included once by part3d.cpp (after ui.h and
// bootrun.h), inside its anonymous namespace.
#pragma once

constexpr double kBootRow = 76, kBootGap = 12, kButtonH = 40, kFieldW = 150, kFieldH = 44;

// A button of the window (M3: 40 high, a pill): filled or tonal, and greyed when it cannot be pressed.
double pillWidth(const std::string& label, bool withIcon) { return textWidth(label, 14, true) + (withIcon ? 16 + 18 + 8 + 24 : 48); }
void pill(cairo_t* cr, const Rect& r, const std::string& label, int id, bool filled, bool enabled, const char* ic = nullptr) {
    const bool hov = enabled && hot(r, id);
    Color bg = filled ? color("primary") : color("secondary_container"), fg = filled ? color("on_primary") : color("on_secondary_container");
    double alpha = 1;
    if (!enabled) { bg = mix(color("on_surface"), color("surface_container"), 0.12); fg = color("on_surface"); alpha = 0.38; }
    src(cr, hov ? mix(fg, bg, 0.08) : bg);
    rrect(cr, r.x, r.y, r.w, r.h, r.h / 2);
    cairo_fill(cr);
    const double th = textHeight(label, 14, true), tw = textWidth(label, 14, true), total = (ic ? 18 + 8 : 0) + tw, x = r.x + (r.w - total) / 2;
    if (ic) icon(cr, ic, x, r.y + (r.h - 18) / 2, 18, fg, alpha);
    text(cr, label, x + (ic ? 26 : 0), r.y + (r.h - th) / 2, 14, true, fg, alpha, tw + 2);
}

// A rounded panel with a round mark on its left, a title and a line under it. Returns where the text may end on the right.
void panel(cairo_t* cr, const Rect& r, const Color& bg, const Color& markBg, const Color& markFg, const char* ic, const std::string& title, const std::string& sub, const Color& fg,
           const Color& subFg, double rightReserve) {
    src(cr, bg);
    rrect(cr, r.x, r.y, r.w, r.h, 20);
    cairo_fill(cr);
    const double s = 48, ix = r.x + 16, iy = r.y + (r.h - s) / 2, tx = ix + s + 14, tw = r.x + r.w - 16 - rightReserve - tx;
    shapePath(cr, "Cookie9Sided", ix, iy, s);
    src(cr, markBg);
    cairo_fill(cr);
    icon(cr, ic, ix + (s - 24) / 2, iy + (s - 24) / 2, 24, markFg);
    const double h1 = textHeight("Ag", 15, true), h2 = textHeight("Ag", 13, false), y0 = r.y + (r.h - h1 - 4 - h2) / 2;
    text(cr, title, tx, y0, 15, true, fg, 1, tw);
    text(cr, sub, tx, y0 + h1 + 4, 13, false, subFg, 0.9, tw);
}

std::string baseName(const std::string& path) { const size_t s = path.rfind('/'); return s == std::string::npos ? path : path.substr(s + 1); }

void drawImageRow(cairo_t* cr, const Rect& r, const dm::Disk& d, bool canChange) {
    const std::string change = g.boot.hasInfo ? T("Change") : T("Choose ISO");
    const double bw = pillWidth(change, true);
    std::string title = T("No image chosen"), sub = T("Pick the ISO of the distribution to write to this drive.");
    bool bad = false;
    if (g.boot.hasInfo) {
        title = baseName(g.boot.iso);
        const dm::IsoInfo& i = g.boot.info;
        if (!i.valid) { sub = T("This file is not an ISO image."); bad = true; }
        else if (!i.hybrid) { sub = T("This image cannot be written as it is: it is not a hybrid image."); bad = true; }
        else if (d.size < i.size) { sub = T("The drive is too small for this image."); bad = true; }
        else sub = (i.volume.empty() ? "" : i.volume + " · ") + dm::humanSize(i.size) + " · " + T("Hybrid image: it boots from a USB drive");
    }
    panel(cr, r, color("surface_container"), bad ? color("error_container") : color("primary_container"), bad ? color("on_error_container") : color("on_primary_container"),
          bad ? "danger-triangle" : "file-check", title, sub, color("on_surface"), bad ? color("error") : color("on_surface_variant"), canChange ? bw + 16 : 0);
    if (canChange) pill(cr, {r.x + r.w - 16 - bw, r.y + (r.h - kButtonH) / 2, bw, kButtonH}, g.boot.choosing ? T("Choosing…") : change, ChooseIso, false, !g.boot.choosing, "folder-open");
}

// The warning fills the bottom row up to the Write button, and is as high as it.
void drawWarning(cairo_t* cr, const Rect& r) {
    const Color bg = color("error_container"), fg = color("on_error_container");
    src(cr, bg);
    rrect(cr, r.x, r.y, r.w, r.h, r.h / 2);
    cairo_fill(cr);
    icon(cr, "danger-triangle", r.x + 16, r.y + (r.h - 20) / 2, 20, fg);
    const std::string msg = T("Everything will be erased");
    text(cr, msg, r.x + 46, r.y + (r.h - textHeight(msg, 14, true)) / 2, 14, true, fg, 1, r.w - 46 - 16);
}

// A panel like the one of the image: what to do at its left, the field to type the name of the drive at its right; the Write button at the bottom right
// corner of the area.
void drawConfirm(cairo_t* cr, const Rect& r, const dm::Disk& d, bool ready) {
    const std::string write = T("Write");
    const bool match = g.boot.typed == d.name;
    const Rect row{r.x, r.y, r.w, kBootRow};
    panel(cr, row, color("surface_container"), match ? color("primary_container") : color("secondary_container"), match ? color("on_primary_container") : color("on_secondary_container"),
          match ? "check-circle" : "keyboard", T("Confirm the drive"), T("Type its name to be sure it is the right one."), color("on_surface"), color("on_surface_variant"), kFieldW + 16);
    const double fx = row.x + row.w - 16 - kFieldW, fy = row.y + (row.h - kFieldH) / 2;
    src(cr, color("surface_container_highest"));
    rrect(cr, fx, fy, kFieldW, kFieldH, 12);
    cairo_fill(cr);
    src(cr, match ? color("primary") : color("outline"));
    cairo_set_line_width(cr, match ? 2 : 1);
    rrect(cr, fx + 0.5, fy + 0.5, kFieldW - 1, kFieldH - 1, 12);
    cairo_stroke(cr);
    const double th = textHeight("Ag", 16, true), ty = fy + (kFieldH - th) / 2;
    if (g.boot.typed.empty()) text(cr, d.name, fx + 16, ty, 16, true, color("on_surface_variant"), 0.4, kFieldW - 32);
    else text(cr, g.boot.typed, fx + 16, ty, 16, true, color("on_surface"), 1, kFieldW - 32);
    const double cx = fx + 16 + (g.boot.typed.empty() ? 0 : textWidth(g.boot.typed, 16, true)) + 1;
    src(cr, color("primary"));
    cairo_rectangle(cr, std::min(cx, fx + kFieldW - 14), ty, 2, th);
    cairo_fill(cr);
    const double bw = pillWidth(write, true);
    pill(cr, {r.x + r.w - bw, r.y + r.h - kButtonH, bw, kButtonH}, write, StartWrite, true, ready, "upload");
    drawWarning(cr, {r.x, r.y + r.h - kButtonH, r.w - bw - kBootGap, kButtonH});
}

// 0..1 over the whole job: the writing is the first half, the check the second.
double overall() {
    const double part = g.boot.total ? std::clamp(static_cast<double>(g.boot.done) / static_cast<double>(g.boot.total), 0.0, 1.0) : 0;
    if (g.boot.stage == "write") return part * 0.5;
    if (g.boot.stage == "verify") return 0.5 + part * 0.5;
    return 0;
}
std::string clock(double seconds) {
    const int s = static_cast<int>(seconds + 0.5);
    char buf[16];
    std::snprintf(buf, sizeof buf, "%d:%02d", s / 60, s % 60);
    return buf;
}

void drawProgress(cairo_t* cr, const Rect& r) {
    src(cr, color("surface_container"));
    rrect(cr, r.x, r.y, r.w, r.h, 20);
    cairo_fill(cr);
    const double x = r.x + 20, w = r.w - 40;
    const std::string stop = T("Stop"), stage = g.boot.stage == "verify" ? T("Checking what was written…") : g.boot.stage == "write" ? T("Writing the image…") : T("Preparing the drive…");
    const double frac = overall(), bh = 8, sw = pillWidth(stop, true);
    const double h1 = textHeight("Ag", 16, true), h2 = textHeight("Ag", 13, false);
    const double total = h1 + 14 + bh + 12 + std::max(h2, double(kButtonH));
    double y = r.y + (r.h - total) / 2;
    char pct[16];
    std::snprintf(pct, sizeof pct, "%d %%", static_cast<int>(frac * 100));
    text(cr, stage, x, y, 16, true, color("on_surface"), 1, w - 80);
    text(cr, pct, x + w - 70, y, 16, true, color("primary"), 1, 70, 2);
    y += h1 + 14;
    src(cr, color("surface_container_highest"));
    rrect(cr, x, y, w, bh, bh / 2);
    cairo_fill(cr);
    src(cr, color("primary"));
    rrect(cr, x, y, std::max(bh, w * frac), bh, bh / 2);
    cairo_fill(cr);
    y += bh + 12;
    const double since = std::chrono::duration<double>(Clock::now() - g.boot.stageStarted).count();
    std::string detail = dm::humanSize(g.boot.done) + " / " + dm::humanSize(g.boot.total);
    if (g.boot.done > 0 && since > 1) detail += " · " + dm::humanSize(static_cast<uint64_t>(static_cast<double>(g.boot.done) / since)) + "/s";
    const double spent = std::chrono::duration<double>(Clock::now() - g.boot.started).count();
    if (frac > 0.02 && spent > 2) detail += " · " + clock(spent * (1 - frac) / frac) + " " + T("left");
    text(cr, detail, x, y + (kButtonH - h2) / 2, 13, false, color("on_surface_variant"), 1, w - sw - 16);
    pill(cr, {x + w - sw, y, sw, kButtonH}, stop, StopWrite, false, g.boot.stage != "unmount", "stop");
}

void drawOutcome(cairo_t* cr, const Rect& r, bool ok) {
    const std::string action = ok ? T("Done") : T("Try again");
    const double bw = pillWidth(action, false);
    if (ok) panel(cr, r, color("secondary_container"), color("secondary"), color("on_secondary"), "check-circle", T("The bootable drive is ready"), T("You can remove it and start a computer from it."),
                  color("on_secondary_container"), color("on_secondary_container"), bw + 16);
    else panel(cr, r, color("error_container"), color("error"), color("on_error"), "danger-triangle", T("It could not be done"), g.boot.error, color("on_error_container"),
               color("on_error_container"), bw + 16);
    pill(cr, {r.x + r.w - 16 - bw, r.y + (r.h - kButtonH) / 2, bw, kButtonH}, action, ok ? BtnBack : Retry, !ok, true);
}

void drawBoot(cairo_t* cr, const Rect& r, const dm::Disk& d) {
    const bool setup = g.boot.step == Boot::Setup;
    double y = r.y;
    drawImageRow(cr, {r.x, y, r.w, kBootRow}, d, setup);
    y += kBootRow + kBootGap;
    if (setup) {
        drawConfirm(cr, {r.x, y, r.w, std::max(64.0, r.y + r.h - y)}, d, readiness(d) == Ready::Yes);
    } else if (g.boot.step == Boot::Running) drawProgress(cr, {r.x, y, r.w, 132});
    else drawOutcome(cr, {r.x, y, r.w, kBootRow}, g.boot.step == Boot::Done);
}
