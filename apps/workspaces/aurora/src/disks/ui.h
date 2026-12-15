// What Disk Manag3r draws. Included once by part3d.cpp, inside its anonymous namespace.
#pragma once

std::string T(const char* s) { return i18n::tr(s); }

bool hot(const Rect& r, int id, int arg = 0) {
    g.hits.push_back({r, id, arg});
    return g.hoverId == id && g.hoverArg == arg;
}

void discButton(cairo_t* cr, const Rect& r, int id, const char* ic, bool danger = false) {
    const bool hov = hot(r, id);
    Color bg = color("surface_container_high");
    const Color fg = danger && hov ? color("on_error_container") : color("on_surface");
    if (danger && hov) bg = color("error_container");
    src(cr, hov ? mix(fg, bg, 0.12) : bg);
    cairo_arc(cr, r.x + r.w / 2, r.y + r.h / 2, r.w / 2, 0, 2 * M_PI);
    cairo_fill(cr);
    icon(cr, ic, r.x + (r.w - 22) / 2, r.y + (r.h - 22) / 2, 22, fg);
}

// A pill with a label (the "GPT" mark, the copy of the path). Returns its width.
double chipWidth(const std::string& label, double px = 13) { return textWidth(label, px, true) + 28; }
void chip(cairo_t* cr, const Rect& r, const std::string& label, int id = None, int arg = 0, double px = 13) {
    const bool hov = id != None && hot(r, id, arg);
    const Color bg = color("surface_container_high"), fg = color("on_surface_variant");
    src(cr, hov ? mix(color("on_surface"), bg, 0.1) : bg);
    rrect(cr, r.x, r.y, r.w, r.h, r.h / 2);
    cairo_fill(cr);
    text(cr, label, r.x, r.y + (r.h - textHeight(label, px, true)) / 2, px, true, fg, 1, r.w, 1);
}

// The scroll marks: out of sight at rest, they show while the content is scrolled and fade.
void scrollMarks(cairo_t* cr, const Rect& view, double offset, double maxOffset) {
    if (maxOffset <= 0) return;
    const double since = std::chrono::duration<double>(Clock::now() - g.scrollAt).count();
    if (since > 1.4) return;
    const double alpha = since < 0.9 ? 1.0 : 1.0 - (since - 0.9) / 0.5;
    const double trackH = view.h - 8, barH = std::max(28.0, trackH * view.h / (view.h + maxOffset));
    const double barY = view.y + 4 + (trackH - barH) * (offset / maxOffset);
    src(cr, color("on_surface_variant"), 0.5 * alpha);
    rrect(cr, view.x + view.w - 7, barY, 4, barH, 2);
    cairo_fill(cr);
}

// ---- the disks -------------------------------------------------------------------------------------------------------------------------------------
const dm::Disk* current() {  // (the caller holds g.mutex)
    for (const dm::Disk& d : g.disks) if (d.path == g.selected) return &d;
    return nullptr;
}

const char* diskIcon(const dm::Disk& d) {
    if (d.optical) return "diskette";
    if (d.usb()) return "flash-drive";
    if (d.name.rfind("mmcblk", 0) == 0) return "sd-card";
    return d.rotational ? "server" : "ssd-round";
}
std::string diskTitle(const dm::Disk& d) {
    std::string t = d.model.empty() ? d.path : d.model;
    if (!d.vendor.empty() && d.vendor != "ATA" && t.find(d.vendor) == std::string::npos) t = d.vendor + " " + t;  // ("ATA" is how every SATA disk introduces itself)
    return t;
}
std::string tableName(const std::string& pttype) {
    if (pttype == "gpt") return "GPT";
    if (pttype == "dos") return "MBR";
    return pttype.empty() ? "" : pttype;
}
std::string transportName(const dm::Disk& d) {
    if (d.optical) return T("Optical");
    if (d.usb()) return "USB";
    if (d.tran == "nvme") return "NVMe";
    if (d.tran == "sata") return d.rotational ? "HDD" : "SSD";
    return d.tran.empty() ? (d.removable ? T("Removable") : T("Disk")) : d.tran;
}

// The colour of a file system in the bar and the list.
Color fsColor(const std::string& fs) {
    if (fs == "ext2" || fs == "ext3" || fs == "ext4") return color("primary");
    if (fs == "btrfs") return mix(color("primary"), color("tertiary"), 0.6);
    if (fs == "xfs") return mix(color("primary"), color("secondary"), 0.6);
    if (fs == "f2fs") return mix(color("primary"), color("tertiary"), 0.35);
    if (fs == "vfat" || fs == "exfat" || fs == "fat16" || fs == "fat32") return color("tertiary");
    if (fs == "ntfs") return color("secondary");
    if (fs == "swap") return color("error");
    if (fs == "iso9660" || fs == "udf") return mix(color("tertiary"), color("secondary"), 0.5);
    if (fs == "crypto_LUKS") return mix(color("error"), color("secondary"), 0.45);
    return color("outline");
}
constexpr double kLightLuma = 0.55;
Color inkOn(const Color& bg) {  // text that reads on a colour: dark on light, light on dark
    const double luma = 0.2126 * bg.r + 0.7152 * bg.g + 0.0722 * bg.b;
    return luma > kLightLuma ? Color{0.09, 0.09, 0.09} : Color{1, 1, 1};
}
std::string fsName(const std::string& fs) { return fs.empty() ? T("Unknown") : fs == "crypto_LUKS" ? "LUKS" : fs; }

// ---- the list of disks (left) --------------------------------------------------------------------------------------------------------------------
constexpr double kDiskH = 84, kDiskGap = 8;
void drawDiskCard(cairo_t* cr, const Rect& r, const dm::Disk& d, int index, bool selected) {
    const bool hov = hot(r, DiskCard, index);
    const Color bg = selected ? color("secondary_container") : color("surface_container");
    const Color fg = selected ? color("on_secondary_container") : color("on_surface"), sub = selected ? color("on_secondary_container") : color("on_surface_variant");
    src(cr, hov && !selected ? mix(color("on_surface"), bg, 0.08) : bg);
    rrect(cr, r.x, r.y, r.w, r.h, 20);
    cairo_fill(cr);
    const double s = 48, ix = r.x + 16, iy = r.y + (r.h - s) / 2;
    shapePath(cr, d.usb() ? "Cookie9Sided" : "Cookie12Sided", ix, iy, s);
    src(cr, selected ? color("secondary") : color("primary_container"));
    cairo_fill(cr);
    icon(cr, diskIcon(d), ix + (s - 24) / 2, iy + (s - 24) / 2, 24, selected ? color("on_secondary") : color("on_primary_container"));
    const double tx = ix + s + 14;
    const bool sys = dm::isSystem(d);
    const double tw = r.x + r.w - 16 - tx - (sys ? 28 : 0);
    const double h1 = textHeight("Ag", 15, true), h2 = textHeight("Ag", 13, false), y0 = r.y + (r.h - h1 - 4 - h2) / 2;
    text(cr, diskTitle(d), tx, y0, 15, true, fg, 1, tw);
    text(cr, dm::humanSize(d.size) + " · " + transportName(d), tx, y0 + h1 + 4, 13, false, sub, 0.85, tw);
    if (sys) icon(cr, "shield-check", r.x + r.w - 16 - 22, r.y + (r.h - 22) / 2, 22, selected ? color("on_secondary_container") : color("on_surface_variant"));
}

void drawList(cairo_t* cr, const Rect& r) {
    g.listRect = r;
    if (g.disks.empty()) { g.listMax = 0; return; }
    const double total = static_cast<double>(g.disks.size()) * (kDiskH + kDiskGap) - kDiskGap;
    g.listMax = std::max(0.0, total - r.h);
    g.listScroll = std::clamp(g.listScroll, 0.0, g.listMax);
    cairo_save(cr);
    cairo_rectangle(cr, r.x, r.y, r.w, r.h);
    cairo_clip(cr);
    double y = r.y - g.listScroll;
    for (size_t i = 0; i < g.disks.size(); i++, y += kDiskH + kDiskGap) {
        if (y + kDiskH < r.y || y > r.y + r.h) continue;
        drawDiskCard(cr, {r.x, y, r.w, kDiskH}, g.disks[i], static_cast<int>(i), g.disks[i].path == g.selected);
    }
    cairo_restore(cr);
    scrollMarks(cr, r, g.listScroll, g.listMax);
}

// ---- the bar of the disk ------------------------------------------------------------------------------------------------------------------------
constexpr double kBarH = 64, kSegGap = 4, kSegMin = 30;
void hatch(cairo_t* cr, const Rect& r, double radius) {  // free space: a pale block with diagonal lines
    cairo_save(cr);
    rrect(cr, r.x, r.y, r.w, r.h, radius);
    src(cr, color("surface_container_highest"));
    cairo_fill_preserve(cr);
    cairo_clip(cr);
    src(cr, color("outline_variant"), 0.7);
    cairo_set_line_width(cr, 1.5);
    for (double x = r.x - r.h; x < r.x + r.w; x += 10) { cairo_move_to(cr, x, r.y + r.h); cairo_line_to(cr, x + r.h, r.y); }
    cairo_stroke(cr);
    cairo_restore(cr);
}

void drawBar(cairo_t* cr, const Rect& r, const dm::Disk& d) {
    const std::vector<dm::Segment> seg = dm::segments(d);
    if (seg.empty()) return;
    const double avail = r.w - kSegGap * static_cast<double>(seg.size() - 1);
    std::vector<double> w(seg.size());
    double sum = 0;
    for (size_t i = 0; i < seg.size(); i++) { w[i] = std::max(kSegMin, avail * static_cast<double>(seg[i].size) / static_cast<double>(std::max<uint64_t>(1, d.size))); sum += w[i]; }
    if (sum > avail) {  // the small ones took more than their share: the rest gives way
        double big = 0;
        for (double x : w) if (x > kSegMin) big += x;
        const double k = big > 0 ? std::max(0.0, (avail - (sum - big)) / big) : 1;
        for (double& x : w) if (x > kSegMin) x *= k;
    }
    double x = r.x;
    for (size_t i = 0; i < seg.size(); i++) {
        const Rect sr{x, r.y, w[i], r.h};
        x += w[i] + kSegGap;
        const double radius = 14;
        if (seg[i].part == -1) {
            hatch(cr, sr, radius);
            if (w[i] >= 90) text(cr, T("Free"), sr.x, sr.y + (sr.h - textHeight("Ag", 13, true) - 2 - textHeight("Ag", 12, false)) / 2, 13, true, color("on_surface_variant"), 1, sr.w, 1);
            if (w[i] >= 90) text(cr, dm::humanSize(seg[i].size), sr.x, sr.y + (sr.h - textHeight("Ag", 13, true) - 2 - textHeight("Ag", 12, false)) / 2 + textHeight("Ag", 13, true) + 2, 12, false, color("on_surface_variant"), 0.8, sr.w, 1);
            continue;
        }
        const bool whole = seg[i].part == -2;
        const dm::Part& p = whole ? d.whole : d.parts[static_cast<size_t>(seg[i].part)];
        const bool picked = !whole && g.selPart == seg[i].part;
        const bool hov = !whole && hot(sr, BarSeg, seg[i].part);
        const Color bg = fsColor(p.fstype), ink = inkOn(bg);
        src(cr, hov ? mix(ink, bg, 0.12) : bg);
        rrect(cr, sr.x, sr.y, sr.w, sr.h, radius);
        cairo_fill(cr);
        if (picked) {
            src(cr, color("on_surface"));
            cairo_set_line_width(cr, 2.5);
            rrect(cr, sr.x - 1, sr.y - 1, sr.w + 2, sr.h + 2, radius + 1);
            cairo_stroke(cr);
        }
        if (w[i] >= 44) {  // a narrow part shows its name only
            const std::string name = whole ? d.name : p.name;
            if (w[i] < 74) { text(cr, name, sr.x, sr.y + (sr.h - textHeight("Ag", 13, true)) / 2, 13, true, ink, 1, sr.w, 1); continue; }
            const double h1 = textHeight("Ag", 13, true), h2 = textHeight("Ag", 12, false), y0 = sr.y + (sr.h - h1 - 2 - h2) / 2;
            text(cr, name, sr.x, y0, 13, true, ink, 1, sr.w, 1);
            text(cr, dm::humanSize(p.size), sr.x, y0 + h1 + 2, 12, false, ink, 0.85, sr.w, 1);
        }
    }
}

void drawLegend(cairo_t* cr, const Rect& r, const dm::Disk& d) {
    std::vector<std::string> fs;
    auto add = [&](const std::string& f) { if (std::find(fs.begin(), fs.end(), f) == fs.end()) fs.push_back(f); };
    if (d.parts.empty() && !d.whole.fstype.empty()) add(d.whole.fstype);
    for (const dm::Part& p : d.parts) add(p.fstype);
    double x = r.x;
    const double dot = 10, h = textHeight("Ag", 13, false);
    for (const std::string& f : fs) {
        const std::string name = fsName(f);
        const double w = dot + 8 + textWidth(name, 13, false);
        if (x + w > r.x + r.w) break;
        src(cr, fsColor(f));
        cairo_arc(cr, x + dot / 2, r.y + r.h / 2, dot / 2, 0, 2 * M_PI);
        cairo_fill(cr);
        text(cr, name, x + dot + 8, r.y + (r.h - h) / 2, 13, false, color("on_surface_variant"));
        x += w + 18;
    }
}

// ---- the list of partitions ---------------------------------------------------------------------------------------------------------------------
constexpr double kRowH = 52, kHeadRowH = 32;
void drawUsed(cairo_t* cr, const Rect& r, const dm::Part& p) {
    if (!p.hasUsed || p.size == 0) { text(cr, p.mounted() ? "" : "—", r.x, r.y + (r.h - textHeight("Ag", 14, false)) / 2, 14, false, color("on_surface_variant"), 0.6, r.w); return; }
    const double frac = std::clamp(static_cast<double>(p.used) / static_cast<double>(p.size), 0.0, 1.0), barH = 6;
    const std::string label = dm::humanSize(p.used) + " / " + dm::humanSize(p.size);
    const double th = textHeight("Ag", 13, false), y0 = r.y + (r.h - th - 6 - barH) / 2;
    text(cr, label, r.x, y0, 13, false, color("on_surface_variant"), 1, r.w);
    src(cr, color("surface_container_highest"));
    rrect(cr, r.x, y0 + th + 6, r.w, barH, barH / 2);
    cairo_fill(cr);
    src(cr, frac > 0.9 ? color("error") : color("primary"));
    rrect(cr, r.x, y0 + th + 6, std::max(barH, r.w * frac), barH, barH / 2);
    cairo_fill(cr);
}

void drawPartRow(cairo_t* cr, const Rect& r, const dm::Part& p, int index, bool selected, const double* col) {
    const bool hov = index >= 0 && hot(r, PartRow, index);
    if (selected || hov) {
        src(cr, selected ? color("secondary_container") : mix(color("on_surface"), color("surface_container_low"), 0.06));
        rrect(cr, r.x, r.y, r.w, r.h, 16);
        cairo_fill(cr);
    }
    const Color fg = selected ? color("on_secondary_container") : color("on_surface"), sub = selected ? color("on_secondary_container") : color("on_surface_variant");
    const double th = textHeight("Ag", 14, false), y = r.y + (r.h - th) / 2, pad = 16;
    double x = r.x + pad;
    src(cr, fsColor(p.fstype));
    cairo_arc(cr, x + 5, r.y + r.h / 2, 5, 0, 2 * M_PI);
    cairo_fill(cr);
    text(cr, p.name, x + 18, y, 14, true, fg, 1, col[0] - 18 - 8);
    x += col[0];
    text(cr, fsName(p.fstype), x, y, 14, false, fg, 1, col[1] - 8);
    x += col[1];
    const std::string label = !p.label.empty() ? p.label : p.partlabel;
    text(cr, label.empty() ? "—" : label, x, y, 14, false, label.empty() ? sub : fg, label.empty() ? 0.6 : 1, col[2] - 8);
    x += col[2];
    text(cr, dm::humanSize(p.size), x, y, 14, false, fg, 1, col[3] - 8);
    x += col[3];
    drawUsed(cr, {x, r.y, col[4] - 16, r.h}, p);
    x += col[4];
    std::string mounts;
    for (const std::string& m : p.mounts) mounts += (mounts.empty() ? "" : ", ") + m;
    text(cr, mounts.empty() ? "—" : mounts, x, y, 14, false, mounts.empty() ? sub : fg, mounts.empty() ? 0.6 : 1, r.x + r.w - pad - x);
}

void placeholder(cairo_t* cr, const Rect& r, const char* ic, const std::string& label) {
    const double s = 96, x = r.x + (r.w - s) / 2, h = textHeight(label, 16, false), y = r.y + (r.h - s - 16 - h) / 2;
    shapePath(cr, "Cookie12Sided", x, y, s);
    src(cr, color("secondary_container"));
    cairo_fill(cr);
    icon(cr, ic, x + (s - 40) / 2, y + (s - 40) / 2, 40, color("on_secondary_container"));
    text(cr, label, r.x, y + s + 16, 16, false, color("on_surface_variant"), 1, r.w, 1);
}

void drawTable(cairo_t* cr, const Rect& r, const dm::Disk& d) {
    g.tableRect = r;
    double col[5];
    const double share[5] = {0.15, 0.14, 0.21, 0.11, 0.20};  // the columns are shares of the width; "Mounted on" gets what is left
    const double inner = r.w - 32;
    for (int i = 0; i < 5; i++) col[i] = inner * share[i];
    const char* heads[] = {"Partition", "File system", "Label", "Size", "Used", "Mounted on"};
    const double hy = r.y + (kHeadRowH - textHeight("Ag", 12, true)) / 2;
    double x = r.x + 16;
    for (int i = 0; i < 6; i++) {
        text(cr, T(heads[i]), x + (i == 0 ? 18 : 0), hy, 12, true, color("on_surface_variant"), 0.85, (i < 5 ? col[i] : r.x + r.w - 16 - x) - 8);
        if (i < 5) x += col[i];
    }
    const Rect body{r.x, r.y + kHeadRowH, r.w, r.h - kHeadRowH};
    const size_t rows = d.parts.empty() ? (d.whole.fstype.empty() ? 0 : 1) : d.parts.size();
    if (rows == 0) { placeholder(cr, body, "database", T("No partitions on this disk")); g.tableMax = 0; return; }
    g.tableMax = std::max(0.0, static_cast<double>(rows) * kRowH - body.h);
    g.tableScroll = std::clamp(g.tableScroll, 0.0, g.tableMax);
    cairo_save(cr);
    cairo_rectangle(cr, body.x, body.y, body.w, body.h);
    cairo_clip(cr);
    double y = body.y - g.tableScroll;
    for (size_t i = 0; i < rows; i++, y += kRowH) {
        if (y + kRowH < body.y || y > body.y + body.h) continue;
        if (d.parts.empty()) drawPartRow(cr, {body.x, y, body.w, kRowH}, d.whole, -1, false, col);
        else drawPartRow(cr, {body.x, y, body.w, kRowH}, d.parts[i], static_cast<int>(i), g.selPart == static_cast<int>(i), col);
    }
    cairo_restore(cr);
    scrollMarks(cr, body, g.tableScroll, g.tableMax);
}

// ---- the disk shown (right) ---------------------------------------------------------------------------------------------------------------------
constexpr double kCardPad = 20;
void drawBanner(cairo_t* cr, const Rect& r, const dm::Disk& d) {
    const dm::Block b = dm::writeBlock(d);
    std::string msg;
    const char* ic = "info-circle";
    Color bg = color("surface_container_high"), fg = color("on_surface_variant");
    if (b == dm::Block::System) { msg = T("Holds the running system: it is protected from any write."); ic = "shield-check"; bg = color("error_container"); fg = color("on_error_container"); }
    else if (b == dm::Block::Optical) msg = T("Optical drive.");
    else if (b == dm::Block::ReadOnly) msg = T("Read-only device.");
    else if (b == dm::Block::Internal) msg = T("Internal disk: it is not offered for bootable drives.");
    else if (b == dm::Block::None) { msg = T("Removable drive: it can be used for a bootable USB."); ic = "flash-drive"; bg = color("secondary_container"); fg = color("on_secondary_container"); }
    if (msg.empty()) return;
    src(cr, bg);
    rrect(cr, r.x, r.y, r.w, r.h, r.h / 2);
    cairo_fill(cr);
    icon(cr, ic, r.x + 16, r.y + (r.h - 20) / 2, 20, fg);
    text(cr, msg, r.x + 16 + 20 + 10, r.y + (r.h - textHeight(msg, 14, false)) / 2, 14, false, fg, 1, r.w - 16 - 20 - 10 - 16);
}

double pillWidth(const std::string& label, bool withIcon);
void pill(cairo_t* cr, const Rect& r, const std::string& label, int id, bool filled, bool enabled, const char* ic);
void drawBoot(cairo_t* cr, const Rect& r, const dm::Disk& d);  // (bootview.h)

void drawMain(cairo_t* cr, const Rect& r) {
    src(cr, color("surface_container_low"));
    rrect(cr, r.x, r.y, r.w, r.h, kCard);
    cairo_fill(cr);
    const dm::Disk* d = current();
    if (!d) {
        placeholder(cr, r, g.loaded ? "flash-drive" : "refresh", g.loaded ? T("No disks found") : T("Reading the disks…"));
        return;
    }
    const double x = r.x + kCardPad, w = r.w - 2 * kCardPad;
    double y = r.y + kCardPad;
    // the name, and what it is
    const double s = 56;
    shapePath(cr, "Cookie9Sided", x, y, s);
    src(cr, color("primary_container"));
    cairo_fill(cr);
    icon(cr, diskIcon(*d), x + (s - 28) / 2, y + (s - 28) / 2, 28, color("on_primary_container"));
    std::string sub = dm::humanSize(d->size) + " · " + d->path;
    const std::string table = tableName(d->pttype);
    if (!table.empty()) sub += " · " + table;
    if (!d->serial.empty()) sub += " · " + d->serial;
    const std::string copy = T("Copy path");
    const double cw = chipWidth(copy), ch = 32, tx = x + s + 14;
    const double h1 = textHeight("Ag", 20, true), h2 = textHeight("Ag", 14, false), y0 = y + (s - h1 - 4 - h2) / 2;
    text(cr, diskTitle(*d), tx, y0, 20, true, color("on_surface"), 1, w - s - 14 - cw - 14);
    text(cr, sub, tx, y0 + h1 + 4, 14, false, color("on_surface_variant"), 1, w - s - 14 - cw - 14);
    chip(cr, {x + w - cw, y + (s - ch) / 2, cw, ch}, copy, CopyPath);
    y += s + 16;
    const bool offer = dm::writeBlock(*d) == dm::Block::None;  // a drive that may become a bootable one
    const bool boot = g.boot.open && offer;
    const std::string action = boot ? T("Back") : T("Bootable USB");
    const double aw = offer && g.boot.step != Boot::Running ? pillWidth(action, true) : 0;
    drawBanner(cr, {x, y, w - (aw ? aw + 12 : 0), 40}, *d);
    if (aw) pill(cr, {x + w - aw, y, aw, 40}, action, boot ? BtnBack : BtnBoot, !boot, true, boot ? "arrow-left" : "usb");
    y += 40 + 16;
    if (boot) { drawBoot(cr, {x, y, w, r.y + r.h - kCardPad - y}, *d); return; }
    drawBar(cr, {x, y, w, kBarH}, *d);
    y += kBarH + 12;
    drawLegend(cr, {x, y, w, 20}, *d);
    y += 20 + 12;
    drawTable(cr, {r.x + kCardPad - 16, y, r.w - 2 * (kCardPad - 16), r.y + r.h - kCardPad - y}, *d);
}

// ---- the window ------------------------------------------------------------------------------------------------------------------------------------
void drawHeader(cairo_t* cr, int W) {
    const double y = kPad, h = kHead;
    double x = kPad;
    shapePath(cr, "Cookie12Sided", x, y, h);
    src(cr, color("primary_container"));
    cairo_fill(cr);
    icon(cr, "database", x + (h - 24) / 2, y + (h - 24) / 2, 24, color("on_primary_container"));
    x += h + 10;
    const std::string title = "Disk Manag3r";
    text(cr, title, x, y + (h - textHeight(title, 20, true)) / 2, 20, true, color("on_surface"));
    double rx = W - kPad - h;
    discButton(cr, {rx, y, h, h}, BtnClose, "close-circle", true);
    rx -= h + 6;
    discButton(cr, {rx, y, h, h}, BtnRefresh, "refresh");
}

void drawToast(cairo_t* cr, int W, int H) {
    if (g.toast.empty()) return;
    if (std::chrono::duration<double>(Clock::now() - g.toastAt).count() > 3) { g.toast.clear(); return; }
    const double w = std::min(W - 48.0, textWidth(g.toast, 15, false) + 48), x = (W - w) / 2, y = H - kPad - 62;
    src(cr, color("inverse_surface"));
    rrect(cr, x, y, w, 48, 14);
    cairo_fill(cr);
    text(cr, g.toast, x + 24, y + 14, 15, false, color("inverse_on_surface"), 1, w - 48);
}

void drawWindow(cairo_t* cr, int W, int H) {
    g.hits.clear();
    cairo_rectangle(cr, 0, 0, W, H);
    src(cr, color("background"));
    cairo_fill(cr);
    drawHeader(cr, W);
    const double top = kPad + kHead + kGap, bodyH = H - kPad - top, bodyW = W - 2 * kPad;
    std::lock_guard<std::mutex> lock(g.mutex);
    drawList(cr, {kPad, top, kListW, bodyH});
    drawMain(cr, {kPad + kListW + kGap, top, bodyW - kListW - kGap, bodyH});
    drawToast(cr, W, H);
}
