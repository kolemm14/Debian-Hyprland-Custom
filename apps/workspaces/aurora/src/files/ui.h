// What Fil3s draws. Included once by fil3s.cpp, inside its anonymous namespace.
#pragma once

bool hot(const Rect& r, int id, int arg = 0) {
    g.hits.push_back({r, id, arg, g.hitPane});
    return g.hoverId == id && g.hoverArg == arg && g.hoverPane == g.hitPane;
}
// A hit area that only counts where it is visible (a row scrolled under the header must not catch the clicks aimed at the header).
bool hotIn(const Rect& r, const Rect& visible, int id, int arg = 0) {
    const double x0 = std::max(r.x, visible.x), y0 = std::max(r.y, visible.y);
    const double x1 = std::min(r.x + r.w, visible.x + visible.w), y1 = std::min(r.y + r.h, visible.y + visible.h);
    if (x1 <= x0 || y1 <= y0) return false;
    return hot({x0, y0, x1 - x0, y1 - y0}, id, arg);
}

const Entry& entryAt(int viewIndex) { return pane().entries[static_cast<size_t>(pane().view[static_cast<size_t>(viewIndex)])]; }
bool pickAccepts(const std::string& name) {
    if (g.pick.globs.empty()) return true;
    for (const std::string& pattern : g.pick.globs)
        if (fnmatch(pattern.c_str(), name.c_str(), FNM_CASEFOLD) == 0) return true;
    return false;
}
// What the Open button would choose now: the selected files (or folders), or the folder that is open when a folder is wanted and none is selected.
std::vector<std::string> pickTargets() {
    const auto& p = pane();
    std::vector<std::string> out;
    for (const int index : p.view) {
        const Entry& e = p.entries[static_cast<size_t>(index)];
        if (p.selected.count(e.path) && (g.pick.dir ? e.dir : e.regular)) out.push_back(e.path);
    }
    if (!g.pick.multiple && out.size() > 1) out.clear();
    if (out.empty() && g.pick.dir && p.selected.empty() && !p.cwd.empty()) out.push_back(p.cwd);
    return out;
}

constexpr double kBarW = 14;  // the room the scroll bar takes at the right of the files
bool isSelected(const Entry& e) { return pane().selected.count(e.path) > 0; }
bool inTrash() { return pane().cwd == trashFiles(); }

void discButton(cairo_t* cr, const Rect& r, int id, const char* ic, bool active = false, bool danger = false, int arg = 0, bool enabled = true) {
    const bool hov = enabled && hot(r, id, arg);
    Color bg = active ? color("secondary_container") : color("surface_container_high");
    const Color fg = danger && hov ? color("on_error_container") : active ? color("on_secondary_container") : color("on_surface");
    if (danger && hov) bg = color("error_container");
    src(cr, hov ? mix(fg, bg, 0.12) : bg, enabled ? 1.0 : 0.5);
    cairo_arc(cr, r.x + r.w / 2, r.y + r.h / 2, r.w / 2, 0, 2 * M_PI);
    cairo_fill(cr);
    icon(cr, ic, r.x + (r.w - 22) / 2, r.y + (r.h - 22) / 2, 22, fg, enabled ? 1.0 : 0.38);
}

void drawField(cairo_t* cr, const Rect& r, int id, Field& f, int which, const std::string& placeholder, bool clearButton, bool searchIcon = true) {
    const bool focused = g.focus == which, hov = hot(r, id);
    const Color bg = color(focused ? "surface_container_highest" : "surface_container_high");
    src(cr, hov && !focused ? mix(color("on_surface"), bg, 0.06) : bg);
    rrect(cr, r.x, r.y, r.w, r.h, r.h / 2);
    cairo_fill(cr);
    if (focused) {
        src(cr, color("primary"));
        cairo_set_line_width(cr, 2);
        rrect(cr, r.x + 1, r.y + 1, r.w - 2, r.h - 2, r.h / 2 - 1);
        cairo_stroke(cr);
    }
    if (searchIcon) icon(cr, "magnifer", r.x + 14, r.y + (r.h - 22) / 2, 22, color("on_surface_variant"));
    const double lead = searchIcon ? 44 : 18, tx = r.x + lead, tw = r.w - lead - (clearButton && !f.s.empty() ? 44 : 16);
    f.textX = tx;
    if (focused && f.anchor <= f.s.size() && f.anchor != f.cur) {  // the selection's highlight
        const size_t lo = std::min(f.anchor, f.cur), hi = std::max(f.anchor, f.cur);
        const double x0 = std::min(textWidth(f.s.substr(0, lo), 15, false), tw), x1 = std::min(textWidth(f.s.substr(0, hi), 15, false), tw);
        src(cr, color("primary"), 0.35);
        rrect(cr, tx + x0 - 1, r.y + (r.h - 22) / 2, x1 - x0 + 2, 22, 5);
        cairo_fill(cr);
    }
    if (f.s.empty()) text(cr, placeholder, tx, r.y + (r.h - 18) / 2, 15, false, color("on_surface_variant"), 0.7, tw);
    else text(cr, f.s, tx, r.y + (r.h - 18) / 2, 15, false, color("on_surface"), 1, tw);
    if (focused && g.caretOn && !(f.anchor <= f.s.size() && f.anchor != f.cur)) {
        const double cw = textWidth(f.s.substr(0, std::min(f.cur, f.s.size())), 15, false);
        src(cr, color("on_surface"));
        cairo_rectangle(cr, tx + std::min(cw, tw), r.y + (r.h - 22) / 2, 2, 22);
        cairo_fill(cr);
    }
    if (clearButton && !f.s.empty()) {
        const Rect x{r.x + r.w - 36, r.y + (r.h - 28) / 2, 28, 28};
        const bool xh = hot(x, SearchClear);
        if (xh) { src(cr, color("on_surface"), 0.1); cairo_arc(cr, x.x + 14, x.y + 14, 14, 0, 2 * M_PI); cairo_fill(cr); }
        icon(cr, "close-circle", x.x + 4, x.y + 4, 20, color("on_surface_variant"));
    }
}

// ---- the header ------------------------------------------------------------------------------------------------------------------------
PangoLayout* addressLayout(PangoLayout* basis, const std::string& address) {
    PangoLayout* layout = pango_layout_new(pango_layout_get_context(basis));
    setFont(layout, 15, false);
    pango_layout_set_auto_dir(layout, false);
    pango_layout_set_single_paragraph_mode(layout, true);
    pango_layout_set_text(layout, address.c_str(), -1);
    return layout;
}

void drawAddress(cairo_t* cr, const Rect& r) {
    Pane& p = pane();
    src(cr, color("surface_container_highest"));
    rrect(cr, r.x, r.y, r.w, r.h, r.h / 2);
    cairo_fill_preserve(cr);
    src(cr, color("primary"));
    cairo_set_line_width(cr, 1.5);
    cairo_stroke(cr);

    const Rect go{r.x + r.w - r.h, r.y, r.h, r.h};
    const Rect field{r.x, r.y, r.w - go.w, r.h};
    hot(field, AddressField);
    const bool hovered = hot(go, BtnGo);
    icon(cr, "alt-arrow-right", go.x + (go.w - 20) / 2, go.y + (go.h - 20) / 2, 20,
         color(hovered ? "primary" : "on_surface_variant"));
    p.addressTextX = field.x + 12;
    const double width = std::max(1.0, field.w - 16);
    PangoLayout* layout = addressLayout(g_measure, p.address.s);
    textsel::Field selection(p.address.s, p.address.cur, p.addressAnchor);
    const double caret = textsel::xAtIndex(layout, selection.caret);
    if (caret < p.addressScroll) p.addressScroll = caret;
    if (caret > p.addressScroll + width - 2) p.addressScroll = caret - width + 2;
    int textW = 0, textH = 0;
    pango_layout_get_pixel_size(layout, &textW, &textH);
    p.addressScroll = std::clamp(p.addressScroll, 0.0, std::max(0.0, textW - width + 2));
    const double x = p.addressTextX - p.addressScroll, y = r.y + (r.h - textH) / 2;
    cairo_save(cr);
    cairo_rectangle(cr, p.addressTextX, r.y + 2, width, r.h - 4);
    cairo_clip(cr);
    if (selection.hasSel()) {
        int* ranges = nullptr;
        int count = 0;
        pango_layout_line_get_x_ranges(pango_layout_get_line_readonly(layout, 0), selection.lo(), selection.hi(), &ranges, &count);
        src(cr, color("primary"), 0.35);
        for (int i = 0; i < count; ++i)
            cairo_rectangle(cr, x + ranges[2 * i] / double(PANGO_SCALE), y,
                            (ranges[2 * i + 1] - ranges[2 * i]) / double(PANGO_SCALE), textH);
        cairo_fill(cr);
        g_free(ranges);
    }
    src(cr, color("on_surface"));
    cairo_move_to(cr, x, y);
    pango_cairo_show_layout(cr, layout);
    if (g.caretOn && !selection.hasSel()) {
        cairo_rectangle(cr, x + caret, y, 1.5, textH);
        cairo_fill(cr);
    }
    cairo_restore(cr);
    g_object_unref(layout);
}

void drawCrumbs(cairo_t* cr, const Rect& r) {
    if (g.focus == 3 && (!g.split || g.hitPane == g.activePane)) { drawAddress(cr, r); return; }
    src(cr, color("surface_container_high"));
    rrect(cr, r.x, r.y, r.w, r.h, r.h / 2);
    cairo_fill(cr);
    hot(r, AddressBar);
    const Rect copy{r.x + r.w - r.h, r.y, r.h, r.h};
    const bool copyHovered = hot(copy, BtnCopyPath);
    if (copyHovered) {
        src(cr, color("on_surface"), 0.10);
        rrect(cr, copy.x + 4, copy.y + 4, copy.w - 8, copy.h - 8, (copy.h - 8) / 2);
        cairo_fill(cr);
    }
    icon(cr, "copy", copy.x + (copy.w - 20) / 2, copy.y + (copy.h - 20) / 2, 20, color("on_surface_variant"));
    struct Seg { std::string label, path; };
    std::vector<Seg> segs;
    const std::string home = homeDir();
    if (inTrash()) segs.push_back({i18n::tr("Trash"), pane().cwd});
    else {
        std::string rest = pane().cwd, acc;
        if (pane().cwd == home || pane().cwd.rfind(home + "/", 0) == 0) { segs.push_back({i18n::tr("Home"), home}); rest = pane().cwd.substr(home.size()); acc = home; }
        else segs.push_back({"/", "/"});
        std::stringstream ss(rest);
        std::string part;
        while (std::getline(ss, part, '/')) if (!part.empty()) { acc += "/" + part; segs.push_back({part, acc}); }
    }
    // From the right: as many as fit, the ones before them hidden behind "…".
    const double sep = 22, padX = 14;
    std::vector<double> widths;
    for (const Seg& s : segs) widths.push_back(textWidth(s.label, 15, true) + 20);
    double room = r.w - copy.w - padX, used = 0;
    size_t first = segs.size();
    while (first > 0 && used + widths[first - 1] + (first < segs.size() ? sep : 0) <= room - (first > 1 ? 36 : 0)) { first--; used += widths[first] + (first + 1 < segs.size() ? sep : 0); }
    if (first == segs.size()) first = segs.size() - 1;  // at least the last one (cut with an ellipsis)
    double x = r.x + padX;
    auto& paths = pane().crumbPaths;
    paths.clear();
    if (first > 0) { text(cr, "…", x + 6, r.y + (r.h - 20) / 2, 16, true, color("on_surface_variant")); x += 36; }
    for (size_t i = first; i < segs.size(); i++) {
        const bool last = i + 1 == segs.size();
        const double w = std::min(widths[i], copy.x - x);
        const Rect pillRect{x, r.y + 6, w, r.h - 12};
        paths.push_back(segs[i].path);
        const bool hov = hot(pillRect, Crumb, static_cast<int>(paths.size()) - 1);
        if (hov) { src(cr, color("on_surface"), 0.1); rrect(cr, pillRect.x, pillRect.y, pillRect.w, pillRect.h, pillRect.h / 2); cairo_fill(cr); }
        text(cr, segs[i].label, x + 10, r.y + (r.h - textHeight(segs[i].label, 15, true)) / 2, 15, true, color(last ? "on_surface" : "on_surface_variant"), 1, w - 20);
        x += w;
        if (!last) { icon(cr, "alt-arrow-right", x + 1, r.y + (r.h - 18) / 2, 18, color("on_surface_variant"), 0.6); x += sep; }
    }
}

void drawHeader(cairo_t* cr, int W) {
    const double y = kPad, h = 44;
    double x = kPad;
    discButton(cr, {x, y, h, h}, BtnBack, "alt-arrow-left", false, false, 0, !pane().back.empty());
    x += h + 6;
    discButton(cr, {x, y, h, h}, BtnForward, "alt-arrow-right", false, false, 0, !pane().forward.empty());
    x += h + 6;
    discButton(cr, {x, y, h, h}, BtnUp, "alt-arrow-up", false, false, 0, pane().cwd != "/" && !inTrash());
    x += h + 12;
    const double right = W - kPad;
    const double closeX = right - h, hiddenX = closeX - 6 - h, styleX = hiddenX - 6 - h, sortX = styleX - 6 - h, viewX = sortX - 6 - h;
    const double splitX = viewX - 6 - h;
    const bool repo = !g.pick.on && isRepoRoot(pane().cwd);
    const double gitX = splitX - 6 - h, leftEdge = repo ? gitX : splitX;  // a repository has one more button: the dashboard
    const double searchW = g.split ? leftEdge - 12 - x : std::clamp(W * 0.2, 150.0, 260.0);
    const double searchX = leftEdge - 12 - searchW;
    if (!g.split) drawCrumbs(cr, {x, y, searchX - 12 - x, h});
    if (repo) discButton(cr, {gitX, y, h, h}, BtnGit, "branching-paths-up", dashboardOpen());
    if (!g.pick.on) discButton(cr, {splitX, y, h, h}, BtnSplit, "sidebar-minimalistic", g.split);
    drawField(cr, {searchX, y, searchW, h}, SearchField, pane().search, 1, i18n::tr("Search"), true);
    discButton(cr, {viewX, y, h, h}, BtnView, pane().mode == ViewMode::Icons ? "widget" : pane().mode == ViewMode::Compact ? "widget-2" : "list");
    discButton(cr, {sortX, y, h, h}, BtnSort, pane().descending ? "sort-from-top-to-bottom" : "sort-from-bottom-to-top");
    discButton(cr, {styleX, y, h, h}, BtnStyle, "palette");
    discButton(cr, {hiddenX, y, h, h}, BtnHidden, pane().showHidden ? "eye" : "eye-closed", pane().showHidden);
    discButton(cr, {closeX, y, h, h}, BtnClose, "close-circle", false, true);
}

// While files are dragged over the window: the folder (or place, or pane) they would go into is outlined.
void dndRing(cairo_t* cr, const Rect& r, double radius) {
    src(cr, color("primary"), 0.16);
    rrect(cr, r.x, r.y, r.w, r.h, radius);
    cairo_fill(cr);
    src(cr, color("primary"));
    cairo_set_line_width(cr, 2);
    rrect(cr, r.x + 1, r.y + 1, r.w - 2, r.h - 2, radius - 1);
    cairo_stroke(cr);
}
void dropRing(cairo_t* cr, const Rect& r, double radius, int viewIndex) {
    if (g.dndActive && g.dndOk && g.dndItem == viewIndex && g.dndPane == (g.hitPane >= 0 ? g.hitPane : g.activePane)) dndRing(cr, r, radius);
}

// ---- the sidebar -----------------------------------------------------------------------------------------------------------------------
struct FolderColorChoice { const char* icon; const char* label; unsigned rgb; };
constexpr FolderColorChoice folderColorsMenu[] = {
    {"", "Default", 0}, {"folder-blue", "Blue", 0x4183d7}, {"folder-cyan", "Cyan", 0x21bbd7},
    {"folder-green", "Green", 0x3bad7e}, {"folder-yellow", "Yellow", 0xf2cb40},
    {"folder-orange", "Orange", 0xf89406}, {"folder-red", "Red", 0xeb0a42},
    {"folder-magenta", "Magenta", 0xb5006a}, {"folder-violet", "Violet", 0x8e44ad},
    {"folder-brown", "Brown", 0x8b6039}, {"folder-grey", "Gray", 0xa7afb4},
    {"folder-black", "Black", 0x333333},
};
std::optional<Color> folderTint(const std::string& name) {
    if (!name.starts_with("folder-")) return std::nullopt;
    for (const auto& choice : folderColorsMenu) {
        if (name != choice.icon) continue;
        const unsigned rgb = choice.rgb;
        return Color{((rgb >> 16) & 255) / 255.0, ((rgb >> 8) & 255) / 255.0, (rgb & 255) / 255.0};
    }
    return std::nullopt;
}

bool drawFolderIcon(cairo_t* cr, const std::string& name, double x, double y, double size, double opacity = 1);

void drawPlaceIcon(cairo_t* cr, const Place& place, const Rect& row, int size, const Color& ink) {
    const double x = row.x + (g.compactPlaces ? 10 : 16), y = row.y + (row.h - size) / 2;
    if (!drawFolderIcon(cr, place.folderIcon, x, y, size))
        icon(cr, place.icon.c_str(), x, y, size, folderTint(place.folderIcon).value_or(ink));
}

void placeRow(cairo_t* cr, const Rect& r, const Place& p, int index, bool current) {
    const bool hov = hot(r, PlaceRow, index);
    const int size = g.compactPlaces ? 18 : 22, font = g.compactPlaces ? 13 : 15;
    const double lead = g.compactPlaces ? 38 : 50;
    const Color bg = current ? color("secondary_container") : color("surface_container"), fg = current ? color("on_secondary_container") : color("on_surface");
    if (current || hov) { src(cr, current ? bg : mix(color("on_surface"), bg, 0.08)); rrect(cr, r.x, r.y, r.w, r.h, r.h / 2); cairo_fill(cr); }
    if (g.dndActive && g.dndOk && g.dndPlace == index) dndRing(cr, r, r.h / 2);
    drawPlaceIcon(cr, p, r, size, fg);
    text(cr, p.label, r.x + lead, r.y + (r.h - textHeight(p.label, font, current)) / 2, font, current, fg, 1, r.w - lead - 12);
}

std::vector<Place> g_sideRows;  // what the rows of the sidebar stand for (the index of a PlaceRow hit)
void drawSidebar(cairo_t* cr, const Rect& card) {
    src(cr, color("surface_container"));
    rrect(cr, card.x, card.y, card.w, card.h, kRadius);
    cairo_fill(cr);
    g_sideRows.clear();
    hotIn(card, card, SideEmpty);  // (the blank part of the sidebar: it has a menu of its own; the rows are added after it, so they win)
    double y = card.y + 14;
    const double x = card.x + 10, w = card.w - 20, rowH = g.compactPlaces ? 32 : 44, bottomEdge = card.y + card.h - 10;
    auto sectionTitle = [&](const std::string& title) { text(cr, title, x + 14, y + 4, 13, true, color("on_surface_variant"), 0.85); y += 28; };
    auto fixedRow = [&](const Place& p) {
        if (y + rowH > bottomEdge) return;
        g_sideRows.push_back(p);
        placeRow(cr, {x, y, w, rowH}, p, static_cast<int>(g_sideRows.size()) - 1, pane().cwd == p.path);
        y += rowH + 2;
    };

    // Places: the ones the user keeps (add with the menu of a folder, remove with the menu of a row, reorder with a long press), then the Trash.
    text(cr, i18n::tr("Places"), x + 14, y + 4, 13, true, color("on_surface_variant"), 0.85);
    y += 28;
    const int n = static_cast<int>(g.places.size());
    for (const Place& p : g.places) { Place q = p; g_sideRows.push_back(q); }  // (in order: the index of a row is the position of the place)
    g.placeRowsY0 = y;
    g.placeStep = rowH + 2;
    const int dragged = g.placeDrag && g.pressedPlace >= 0 && g.pressedPlace < n ? g.pressedPlace : -1;
    std::vector<int> order;
    for (int i = 0; i < n; i++) if (i != dragged) order.push_back(i);
    if (dragged >= 0) order.insert(order.begin() + std::clamp(g.dropIndex, 0, static_cast<int>(order.size())), dragged);  // the gap where it would land
    for (int slot = 0; slot < n; slot++) {
        const double ry = y + slot * (rowH + 2);
        if (ry + rowH > bottomEdge) break;
        if (order[static_cast<size_t>(slot)] == dragged) continue;
        placeRow(cr, {x, ry, w, rowH}, g.places[static_cast<size_t>(order[static_cast<size_t>(slot)])], order[static_cast<size_t>(slot)], pane().cwd == g.places[static_cast<size_t>(order[static_cast<size_t>(slot)])].path);
    }
    y += n * (rowH + 2);
    if (n == 0) { text(cr, i18n::tr("Right-click a folder to add it here"), x + 14, y, 13, false, color("on_surface_variant"), 0.7, w - 28, 0, true); y += 44; }
    fixedRow({i18n::tr("Trash"), trashFiles(), "trash-bin-minimalistic"});
    y += 8;
    if (!g.drives.empty()) { sectionTitle(i18n::tr("Drives")); for (const Place& p : g.drives) fixedRow(p); y += 8; }
    sectionTitle(i18n::tr("System"));
    fixedRow({i18n::tr("Computer"), "/", "server-minimalistic"});

    // The mark of the program at the bottom, so the sidebar is never an empty column (it gives way when the rows need the room).
    {
        const double size = 48, ly = card.y + card.h - 14 - size;
        if (y + 12 < ly) {
            shapePath(cr, "Cookie12Sided", x + 8, ly, size);
            src(cr, color("primary_container"));
            cairo_fill(cr);
            icon(cr, "folder-open", x + 8 + 12, ly + 12, 24, color("on_primary_container"));
            text(cr, "Fil3s", x + 8 + size + 14, ly + (size - textHeight("Fil3s", 24, true)) / 2, 24, true, color("on_surface"));
        }
    }

    if (dragged >= 0) {  // the one in the hand: it follows the pointer
        const Place& p = g.places[static_cast<size_t>(dragged)];
        const double top = g.placeRowsY0, last = g.placeRowsY0 + std::max(0, n - 1) * (rowH + 2);
        const Rect fr{x, std::clamp(g.py - rowH / 2, top, last), w, rowH};
        for (int i = 4; i >= 1; i--) { src(cr, color("on_surface"), 0.035); rrect(cr, fr.x - i, fr.y - i + 3, fr.w + 2 * i, fr.h + 2 * i, rowH / 2 + i); cairo_fill(cr); }
        src(cr, color("surface_container_highest"));
        rrect(cr, fr.x, fr.y, fr.w, fr.h, fr.h / 2);
        cairo_fill(cr);
        src(cr, color("primary"), 0.8);
        cairo_set_line_width(cr, 1.5);
        rrect(cr, fr.x + 0.75, fr.y + 0.75, fr.w - 1.5, fr.h - 1.5, fr.h / 2 - 0.75);
        cairo_stroke(cr);
        const int size = g.compactPlaces ? 18 : 22, font = g.compactPlaces ? 13 : 15;
        const double lead = g.compactPlaces ? 38 : 50;
        drawPlaceIcon(cr, p, fr, size, color("on_surface"));
        text(cr, p.label, fr.x + lead, fr.y + (fr.h - textHeight(p.label, font, false)) / 2, font, false, color("on_surface"), 1, fr.w - lead - 12);
    }
}

// ---- the files -------------------------------------------------------------------------------------------------------------------------
// Little drawings instead of an icon in a tile: a chunky folder, and a sheet with a scooped corner that carries the extension and a cookie badge
// (its lobes and its glyph tell the kind). Everything is drawn in a 96 x 96 box and scaled, in the colours of the shell.
void cookiePath(cairo_t* cr, double cx, double cy, double R, int lobes, double amp) {
    for (int i = 0; i <= 72; i++) {
        const double t = i / 72.0 * 2 * M_PI, r = R * (1 + amp * std::cos(lobes * t));
        if (i == 0) cairo_move_to(cr, cx + r * std::cos(t), cy + r * std::sin(t));
        else cairo_line_to(cr, cx + r * std::cos(t), cy + r * std::sin(t));
    }
    cairo_close_path(cr);
}
// The glyph of a kind in a 24 x 24 box at (cx, cy) with side `s`.
void kindGlyph(cairo_t* cr, Kind k, bool exe, double cx, double cy, double s, const Color& c) {
    cairo_save(cr);
    cairo_translate(cr, cx - s / 2, cy - s / 2);
    cairo_scale(cr, s / 24, s / 24);
    src(cr, c);
    cairo_set_line_width(cr, 2.4);
    cairo_set_line_cap(cr, CAIRO_LINE_CAP_ROUND);
    cairo_set_line_join(cr, CAIRO_LINE_JOIN_ROUND);
    if (exe) { cairo_move_to(cr, 4, 6); cairo_line_to(cr, 12, 12); cairo_line_to(cr, 4, 18); cairo_move_to(cr, 14, 19); cairo_line_to(cr, 21, 19); cairo_stroke(cr); }
    else switch (k) {
        case Kind::Code: cairo_move_to(cr, 8, 6); cairo_line_to(cr, 2, 12); cairo_line_to(cr, 8, 18); cairo_move_to(cr, 16, 6); cairo_line_to(cr, 22, 12); cairo_line_to(cr, 16, 18); cairo_stroke(cr); break;
        case Kind::Text: for (int i = 0; i < 3; i++) { cairo_move_to(cr, 3, 5 + 5 * i); cairo_line_to(cr, 21, 5 + 5 * i); } cairo_move_to(cr, 3, 20); cairo_line_to(cr, 14, 20); cairo_stroke(cr); break;
        case Kind::Pdf: cairo_move_to(cr, 3, 19); cairo_curve_to(cr, 9, 3, 12, 3, 12, 11); cairo_curve_to(cr, 12, 19, 15, 21, 21, 14); cairo_stroke(cr); break;
        case Kind::Image:
            rrect(cr, 2, 4, 20, 16, 3); cairo_stroke(cr);
            cairo_arc(cr, 8, 9.5, 2, 0, 2 * M_PI); cairo_fill(cr);
            cairo_move_to(cr, 3, 19); cairo_line_to(cr, 9, 13); cairo_line_to(cr, 13, 17); cairo_line_to(cr, 16, 14); cairo_line_to(cr, 21, 19); cairo_close_path(cr); cairo_fill(cr);
            break;
        case Kind::Video: rrect(cr, 2, 4, 20, 16, 4); cairo_stroke(cr); cairo_move_to(cr, 10, 8.5); cairo_line_to(cr, 16, 12); cairo_line_to(cr, 10, 15.5); cairo_close_path(cr); cairo_fill(cr); break;
        case Kind::Audio:
            cairo_arc(cr, 7, 18, 3.5, 0, 2 * M_PI); cairo_fill(cr);
            cairo_arc(cr, 17, 16, 3.5, 0, 2 * M_PI); cairo_fill(cr);
            cairo_move_to(cr, 10.5, 18); cairo_line_to(cr, 10.5, 5); cairo_line_to(cr, 20.5, 3); cairo_line_to(cr, 20.5, 16); cairo_stroke(cr);
            break;
        case Kind::Archive:
            rrect(cr, 4, 2, 16, 20, 3); cairo_stroke(cr);
            for (double y : {2.0, 10.0}) { cairo_rectangle(cr, 10, y, 4, 4); cairo_fill(cr); }
            cairo_rectangle(cr, 12, 6, 2, 4); cairo_fill(cr);
            cairo_rectangle(cr, 10, 14, 2, 3); cairo_fill(cr);
            break;
        default:  // a question mark
            cairo_arc(cr, 12, 9.5, 4, M_PI * 0.95, M_PI * 2.35); cairo_curve_to(cr, 14.5, 13, 12, 13.5, 12, 15.5); cairo_stroke(cr);
            cairo_arc(cr, 12, 19.5, 1.4, 0, 2 * M_PI); cairo_fill(cr);
            break;
    }
    cairo_restore(cr);
}
struct FolderColors { Color front, back, paper, ink; };
FolderColors folderColors(const Entry& entry, const char* face, const char* base, const char* paper, const char* ink) {
    if (const auto tint = folderTint(entry.folderIcon)) {
        const Color white{1, 1, 1}, black{0, 0, 0};
        const double luminance = tint->r * 0.213 + tint->g * 0.715 + tint->b * 0.072;
        return {*tint, mix(*tint, black, 0.68), mix(*tint, white, 0.17), luminance > 0.55 ? black : white};
    }
    return {color(face), mix(color(base), color(face), 0.45), color(paper), color(ink)};
}

void drawIllustrationE(cairo_t* cr, const Entry& e, double x, double y, double size, bool favorite, double opacity) {
    const double s = size / 96.0;
    cairo_push_group(cr);
    cairo_save(cr);
    cairo_translate(cr, x, y);
    cairo_scale(cr, s, s);
    if (e.dir) {
        if (favorite) { cookiePath(cr, 48, 50, 47, 12, 0.05); src(cr, color("primary"), 0.22); cairo_fill(cr); }
        // the back and the front have to stand out from the highlight of a selected cell, so the back is a lighter brown than the tile colours
        const auto palette = folderColors(e, "primary", "primary_container", "on_primary_container", "on_primary");
        src(cr, palette.back);
        rrect(cr, 4, 16, 88, 70, 24); cairo_fill(cr);
        rrect(cr, 4, 8, 44, 30, 15); cairo_fill(cr);
        src(cr, palette.paper, 0.9);
        rrect(cr, 16, 24, 64, 12, 6); cairo_fill(cr);
        src(cr, palette.front);
        rrect(cr, 4, 34, 88, 52, 24); cairo_fill(cr);
        src(cr, palette.ink, 0.35);
        rrect(cr, 36, 52, 24, 7, 3.5); cairo_fill(cr);
        cairo_restore(cr);
        cairo_pop_group_to_source(cr);
        cairo_paint_with_alpha(cr, opacity);
        return;
    }
    const bool exe = e.executable && e.regular && e.kind == Kind::Other;
    // the sheet, with a scooped corner
    src(cr, mix(color("on_surface"), color("surface_container_highest"), 0.22));
    cairo_move_to(cr, 32, 6); cairo_line_to(cr, 52, 6);
    cairo_arc_negative(cr, 80, 6, 28, M_PI, M_PI / 2);
    cairo_line_to(cr, 80, 72); cairo_curve_to(cr, 80, 84, 74, 90, 62, 90);
    cairo_line_to(cr, 32, 90); cairo_curve_to(cr, 20, 90, 14, 84, 14, 72);
    cairo_line_to(cr, 14, 24); cairo_curve_to(cr, 14, 12, 20, 6, 32, 6);
    cairo_close_path(cr);
    cairo_fill(cr);
    // the badge: a cookie whose number of lobes tells the kind
    Color hi = color("outline"), hiOn = color("surface");
    int lobes = 4;
    switch (e.kind) {
        case Kind::Pdf: hi = color("error"); hiOn = color("on_error"); lobes = 8; break;
        case Kind::Text: hi = color("on_surface_variant"); hiOn = color("surface_container_high"); lobes = 6; break;
        case Kind::Code: hi = color("primary"); hiOn = color("on_primary"); lobes = 7; break;
        case Kind::Image: hi = color("tertiary"); hiOn = color("on_tertiary"); lobes = 9; break;
        case Kind::Video: hi = color("tertiary"); hiOn = color("on_tertiary"); lobes = 10; break;
        case Kind::Audio: hi = color("secondary"); hiOn = color("on_secondary"); lobes = 12; break;
        case Kind::Archive: hi = color("secondary"); hiOn = color("on_secondary"); lobes = 5; break;
        default: break;
    }
    if (exe) { hi = color("primary_fixed"); hiOn = color("on_primary_fixed"); lobes = 11; }
    cookiePath(cr, 62, 68, 25, lobes, 0.07);
    src(cr, hi);
    cairo_fill(cr);
    kindGlyph(cr, e.kind, exe, 62, 68, 22, hiOn);
    cairo_restore(cr);
    // the extension on the sheet (only when there is room to read it)
    if (size >= 56 && !e.extension.empty()) {
        std::string ext = e.extension.size() > 4 ? e.extension.substr(0, 4) : e.extension;
        for (char& c : ext) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
        const double px = (ext.size() > 3 ? 11 : 13) * s;
        text(cr, ext, x + 24 * s, y + 20 * s, px, true, color("on_surface_variant"), 1, 40 * s, 0);
    }
    cairo_pop_group_to_source(cr);
    cairo_paint_with_alpha(cr, opacity);
}

// The palette of a kind (container, what is written on it, the bright accent and what is written on that).
struct KindPal { Color c, on, hi, hiOn; };
KindPal kindPal(const Entry& e) {
    const bool exe = e.executable && e.regular && e.kind == Kind::Other;
    if (exe) return {color("primary_fixed_dim"), color("on_primary"), color("primary_fixed"), color("on_primary_fixed")};
    switch (e.kind) {
        case Kind::Pdf: return {color("error_container"), color("on_error_container"), color("error"), color("on_error")};
        case Kind::Text: return {color("surface_container_highest"), color("on_surface_variant"), color("on_surface_variant"), color("surface_container_high")};
        case Kind::Code: return {color("primary_container"), color("on_primary_container"), color("primary"), color("on_primary")};
        case Kind::Image: case Kind::Video: return {color("tertiary_container"), color("on_tertiary_container"), color("tertiary"), color("on_tertiary")};
        case Kind::Audio: case Kind::Archive: return {color("secondary_container"), color("on_secondary_container"), color("secondary"), color("on_secondary")};
        default: return {color("surface_variant"), color("on_surface_variant"), color("outline"), color("surface")};
    }
}
std::string extLabel(const Entry& e) {
    std::string ext = e.extension.size() > 4 ? e.extension.substr(0, 4) : e.extension;
    for (char& c : ext) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    return ext;
}
// The folders of the styles take their back lighter than the tile colours, so they stand out from the highlight of a selected cell.
void favoriteCookie(cairo_t* cr) { cookiePath(cr, 48, 50, 47, 12, 0.05); src(cr, color("primary"), 0.22); cairo_fill(cr); }

// A: the classic manila folder, and a coloured sheet with a folded corner, the extension and a glyph.
void drawManila(cairo_t* cr, const Entry& e, double x, double y, double size, bool favorite, double opacity) {
    const double s = size / 96.0;
    cairo_push_group(cr);
    cairo_save(cr);
    cairo_translate(cr, x, y);
    cairo_scale(cr, s, s);
    if (e.dir) {
        const auto palette = folderColors(e, "primary", "primary_container", "on_primary_container", "on_primary");
        if (favorite) favoriteCookie(cr);
        src(cr, palette.back);
        rrect(cr, 6, 14, 84, 72, 12); cairo_fill(cr);
        cairo_move_to(cr, 8, 24); cairo_line_to(cr, 8, 20); cairo_curve_to(cr, 8, 12, 14, 8, 20, 8); cairo_line_to(cr, 34, 8); cairo_curve_to(cr, 38, 8, 40, 10, 42, 14); cairo_line_to(cr, 46, 22); cairo_close_path(cr); cairo_fill(cr);
        src(cr, palette.paper, 0.9);
        rrect(cr, 14, 22, 68, 18, 3); cairo_fill(cr);
        src(cr, palette.front);
        rrect(cr, 6, 32, 84, 54, 12); cairo_fill(cr);
        src(cr, palette.ink, 0.25);
        rrect(cr, 38, 52, 20, 6, 3); cairo_fill(cr);
        cairo_restore(cr);
    } else {
        const KindPal p = kindPal(e);
        cairo_move_to(cr, 32, 8); cairo_line_to(cr, 58, 8); cairo_line_to(cr, 80, 30); cairo_line_to(cr, 80, 72); cairo_curve_to(cr, 80, 84, 74, 88, 64, 88);
        cairo_line_to(cr, 32, 88); cairo_curve_to(cr, 20, 88, 16, 82, 16, 72); cairo_line_to(cr, 16, 24); cairo_curve_to(cr, 16, 12, 20, 8, 32, 8); cairo_close_path(cr);
        src(cr, p.c); cairo_fill(cr);
        cairo_move_to(cr, 58, 8); cairo_line_to(cr, 80, 30); cairo_line_to(cr, 66, 30); cairo_curve_to(cr, 60, 30, 58, 28, 58, 22); cairo_close_path(cr);
        src(cr, p.on, 0.28); cairo_fill(cr);
        kindGlyph(cr, e.kind, e.executable && e.regular && e.kind == Kind::Other, 48, 40, 18, p.on);
        cairo_restore(cr);
        const std::string ext = extLabel(e);
        if (size >= 56 && !ext.empty()) text(cr, ext, x + 16 * s, y + 62 * s, (ext.size() <= 2 ? 22 : ext.size() == 3 ? 17 : 13) * s, true, p.on, 1, 64 * s, 1);
    }
    cairo_pop_group_to_source(cr);
    cairo_paint_with_alpha(cr, opacity);
}

// B: flat and tonal: a rounded folder, and a plain sheet with the glyph of its kind.
void drawTonal(cairo_t* cr, const Entry& e, double x, double y, double size, bool favorite, double opacity) {
    const double s = size / 96.0;
    cairo_push_group(cr);
    cairo_save(cr);
    cairo_translate(cr, x, y);
    cairo_scale(cr, s, s);
    if (e.dir) {
        const auto palette = folderColors(e, "tertiary", "tertiary_container", "on_tertiary_container", "on_tertiary");
        if (favorite) favoriteCookie(cr);
        src(cr, palette.back);
        rrect(cr, 6, 16, 84, 70, 16); cairo_fill(cr);
        rrect(cr, 6, 8, 38, 22, 10); cairo_fill(cr);
        src(cr, palette.front);
        rrect(cr, 6, 34, 84, 52, 16); cairo_fill(cr);
        cairo_restore(cr);
    } else {
        const KindPal p = kindPal(e);
        src(cr, mix(color("on_surface"), color("surface_container_highest"), 0.22));
        rrect(cr, 16, 8, 64, 80, 16); cairo_fill(cr);
        kindGlyph(cr, e.kind, e.executable && e.regular && e.kind == Kind::Other, 48, 44, 30, p.hi);
        cairo_restore(cr);
        const std::string ext = extLabel(e);
        if (size >= 56 && !ext.empty()) text(cr, ext, x + 16 * s, y + 66 * s, (ext.size() > 3 ? 11 : 13) * s, true, color("on_surface_variant"), 1, 64 * s, 1);
    }
    cairo_pop_group_to_source(cr);
    cairo_paint_with_alpha(cr, opacity);
}

// C: a paper stack: a tilted sheet behind, a warm sheet in front with the extension, a fold of the colour of its kind; the folder holds a tilted paper.
void drawStack(cairo_t* cr, const Entry& e, double x, double y, double size, bool favorite, double opacity) {
    const double s = size / 96.0;
    cairo_push_group(cr);
    cairo_save(cr);
    cairo_translate(cr, x, y);
    cairo_scale(cr, s, s);
    if (e.dir) {
        const auto palette = folderColors(e, "tertiary", "tertiary_container", "on_tertiary_container", "on_tertiary");
        if (favorite) favoriteCookie(cr);
        src(cr, palette.back);
        rrect(cr, 6, 18, 84, 68, 10); cairo_fill(cr);
        cairo_move_to(cr, 6, 28); cairo_line_to(cr, 6, 14); cairo_curve_to(cr, 6, 9, 9, 8, 14, 8); cairo_line_to(cr, 32, 8); cairo_line_to(cr, 44, 20); cairo_line_to(cr, 44, 28); cairo_close_path(cr); cairo_fill(cr);
        cairo_save(cr);
        cairo_translate(cr, 48, 40); cairo_rotate(cr, -4 * M_PI / 180); cairo_translate(cr, -48, -40);
        src(cr, palette.paper, 0.92);
        rrect(cr, 16, 22, 64, 30, 4); cairo_fill(cr);
        cairo_restore(cr);
        src(cr, palette.front);
        rrect(cr, 6, 38, 84, 48, 10); cairo_fill(cr);
        cairo_restore(cr);
    } else {
        const KindPal p = kindPal(e);
        cairo_save(cr);
        cairo_translate(cr, 48, 48); cairo_rotate(cr, 6 * M_PI / 180); cairo_translate(cr, -48, -48);
        src(cr, mix(color("on_surface"), color("surface_container_highest"), 0.14));
        rrect(cr, 18, 10, 60, 76, 4); cairo_fill(cr);
        cairo_restore(cr);
        cairo_save(cr);
        cairo_translate(cr, 48, 48); cairo_rotate(cr, -3 * M_PI / 180); cairo_translate(cr, -48, -48);
        src(cr, color("primary_fixed"));
        rrect(cr, 16, 12, 60, 76, 4); cairo_fill(cr);
        src(cr, p.hi);
        cairo_move_to(cr, 60, 12); cairo_line_to(cr, 76, 28); cairo_line_to(cr, 64, 28); cairo_curve_to(cr, 60, 28, 60, 26, 60, 22); cairo_close_path(cr); cairo_fill(cr);
        cairo_restore(cr);
        cairo_restore(cr);
        const std::string ext = extLabel(e);
        if (size >= 40 && !ext.empty()) text(cr, ext, x + 16 * s, y + 42 * s, (ext.size() <= 2 ? 24 : ext.size() == 3 ? 19 : 14) * s, true, color("on_primary_fixed"), 1, 60 * s, 1);
    }
    cairo_pop_group_to_source(cr);
    cairo_paint_with_alpha(cr, opacity);
}

// D: rounded sheets with a cut corner and the extension as a big monogram; a rounded two-tone folder.
void drawSquircle(cairo_t* cr, const Entry& e, double x, double y, double size, bool favorite, double opacity) {
    const double s = size / 96.0;
    cairo_push_group(cr);
    cairo_save(cr);
    cairo_translate(cr, x, y);
    cairo_scale(cr, s, s);
    if (e.dir) {
        const auto palette = folderColors(e, "secondary", "secondary_container", "on_secondary_container", "on_secondary");
        if (favorite) favoriteCookie(cr);
        src(cr, palette.back);
        rrect(cr, 6, 14, 40, 30, 14); cairo_fill(cr);
        rrect(cr, 6, 22, 84, 64, 22); cairo_fill(cr);
        src(cr, palette.front);
        rrect(cr, 6, 40, 84, 46, 22); cairo_fill(cr);
        cairo_restore(cr);
    } else {
        const KindPal p = kindPal(e);
        cairo_move_to(cr, 34, 8); cairo_line_to(cr, 60, 8); cairo_line_to(cr, 84, 32); cairo_line_to(cr, 84, 68); cairo_curve_to(cr, 84, 82, 78, 88, 64, 88);
        cairo_line_to(cr, 32, 88); cairo_curve_to(cr, 18, 88, 12, 82, 12, 68); cairo_line_to(cr, 12, 28); cairo_curve_to(cr, 12, 14, 18, 8, 34, 8); cairo_close_path(cr);
        src(cr, p.c); cairo_fill(cr);
        src(cr, p.on, 0.22);
        cairo_move_to(cr, 60, 8); cairo_line_to(cr, 84, 32); cairo_line_to(cr, 70, 32); cairo_curve_to(cr, 62, 32, 60, 30, 60, 22); cairo_close_path(cr); cairo_fill(cr);
        cairo_restore(cr);
        const std::string ext = extLabel(e);
        if (!ext.empty()) text(cr, ext, x + 12 * s, y + 36 * s, (ext.size() <= 2 ? 30 : ext.size() == 3 ? 23 : 18) * s, true, p.on, 1, 72 * s, 1);
        else {
            cairo_save(cr);
            cairo_translate(cr, x, y); cairo_scale(cr, s, s);
            kindGlyph(cr, e.kind, e.executable && e.regular && e.kind == Kind::Other, 48, 50, 28, p.on);
            cairo_restore(cr);
        }
    }
    cairo_pop_group_to_source(cr);
    cairo_paint_with_alpha(cr, opacity);
}

// The tile of the old look: an icon in a rounded square.
void drawClassicTile(cairo_t* cr, const Entry& e, double x, double y, double size, double radius, bool favorite, double opacity) {
    const auto [bgName, fgName] = tileColors(e.kind);
    const auto tint = folderTint(e.folderIcon);
    const Color fg = tint.value_or(color(fgName));
    const Color bg = tint ? mix(*tint, color(bgName), 0.13) : color(bgName);
    src(cr, bg, opacity);
    rrect(cr, x, y, size, size, radius);
    cairo_fill(cr);
    if (favorite) {
        cairo_save(cr);
        rrect(cr, x, y, size, size, radius);
        cairo_clip(cr);
        shapePath(cr, "Cookie12Sided", x + size * 0.44 - size / 2, y + size * 0.56 - size / 2, size);
        src(cr, fg, 0.21 * opacity);
        cairo_fill(cr);
        cairo_restore(cr);
    }
    const int is = static_cast<int>(size * 0.5);
    icon(cr, iconFor(e.kind), x + (size - is) / 2.0, y + (size - is) / 2.0, is, fg, opacity);
}

std::shared_ptr<cairo_surface_t> fileIconSurface(const std::string& path, int pixels) {
    std::shared_ptr<cairo_surface_t> imageSurface;
    if (path.ends_with(".svg")) {
        if (RsvgHandle* svg = rsvg_handle_new_from_file(path.c_str(), nullptr)) {
            auto* surface = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, pixels, pixels);
            auto* cr = cairo_create(surface);
            const RsvgRectangle box{0, 0, double(pixels), double(pixels)};
            if (rsvg_handle_render_document(svg, cr, &box, nullptr))
                imageSurface = {cairo_surface_reference(surface), cairo_surface_destroy};
            cairo_destroy(cr);
            cairo_surface_destroy(surface);
            g_object_unref(svg);
        }
    } else if (!path.empty()) {
        GdkPixbuf* image = gdk_pixbuf_new_from_file_at_scale(path.c_str(), pixels, pixels, TRUE, nullptr);
        if (image) {
            imageSurface = {surfaceFromPixbuf(image), cairo_surface_destroy};
            g_object_unref(image);
        }
    }
    return imageSurface;
}

bool drawFolderIcon(cairo_t* cr, const std::string& name, double x, double y, double size, double opacity) {
    if (name.empty() || name.front() != '/') return false;
    const int pixels = hidpi::bufferExtent(size, g_scale);
    const auto key = std::pair{name, pixels};
    static std::map<std::pair<std::string, int>, std::shared_ptr<cairo_surface_t>> cache;
    auto it = cache.find(key);
    if (it == cache.end()) {
        if (cache.size() >= 128) cache.clear();
        it = cache.emplace(key, fileIconSurface(name, pixels)).first;
    }
    auto* surface = it->second.get();
    if (!surface) return false;
    const double w = cairo_image_surface_get_width(surface), h = cairo_image_surface_get_height(surface);
    const double scale = size / std::max(w, h);
    cairo_save(cr);
    cairo_translate(cr, x + (size - w * scale) / 2, y + (size - h * scale) / 2);
    cairo_scale(cr, scale, scale);
    cairo_set_source_surface(cr, surface, 0, 0);
    cairo_paint_with_alpha(cr, opacity);
    cairo_restore(cr);
    return true;
}

void drawIllustration(cairo_t* cr, const Entry& e, double x, double y, double size, double radius, bool favorite, double opacity) {
    switch (g.iconStyle) {
        case IconStyle::Classic: drawClassicTile(cr, e, x, y, size, radius, favorite, opacity); break;
        case IconStyle::Manila: drawManila(cr, e, x, y, size, favorite, opacity); break;
        case IconStyle::Tonal: drawTonal(cr, e, x, y, size, favorite, opacity); break;
        case IconStyle::Stack: drawStack(cr, e, x, y, size, favorite, opacity); break;
        case IconStyle::Squircle: drawSquircle(cr, e, x, y, size, favorite, opacity); break;
        default: drawIllustrationE(cr, e, x, y, size, favorite, opacity); break;
    }
}

// The picture of a file in a square: its image or video thumbnail, or a coloured tile with the icon of its kind.
constexpr double kHiddenInk = 0.48;
void drawTile(cairo_t* cr, const Entry& e, double x, double y, double size, double radius, bool selectedNow) {
    (void)selectedNow;  // (the drawings stand out from the highlight of a selected cell by themselves)
    const double opacity = e.hidden ? kHiddenInk : 1.0;
    const bool thumbnail = canThumbnail(e);
    const bool isPicture = thumbnail && e.kind == Kind::Image;
    cairo_surface_t* th = thumbnail ? g.thumbs.get(e.path) : nullptr;
    double alpha = 1;
    if (th) {  // the picture is there: if the tile was drawn without it a moment ago, it fades in
        auto fade = pane().fadingThumbs.find(e.path);
        if (fade == pane().fadingThumbs.end() && pane().waitingThumbs.erase(e.path)) fade = pane().fadingThumbs.emplace(e.path, Clock::now()).first;
        if (fade != pane().fadingThumbs.end()) {
            alpha = std::chrono::duration<double>(Clock::now() - fade->second).count() / 0.22;
            if (alpha >= 1) { alpha = 1; pane().fadingThumbs.erase(fade); }
            else g.animating = true;
        }
    } else if (thumbnail) {
        if (pane().waitingThumbs.size() > 2000) pane().waitingThumbs.clear();
        pane().waitingThumbs.insert(e.path);
    }
    // The tile of the kind: for a picture still being made it is a quiet neutral square (not the loud colour of the kinds), so the picture arriving is gentle.
    if (!th || alpha < 1) {
        if (isPicture) {  // a picture on its way: a quiet square
            src(cr, color("surface_container_highest"), opacity);
            rrect(cr, x, y, size, size, radius);
            cairo_fill(cr);
            const int is = static_cast<int>(size * 0.5);
            icon(cr, iconFor(e.kind), x + (size - is) / 2.0, y + (size - is) / 2.0, is, color("on_surface_variant"), 0.35 * opacity);
        } else if (!drawFolderIcon(cr, e.folderIcon, x, y, size, opacity))
            drawIllustration(cr, e, x, y, size, radius, e.dir && e.favorite, opacity);  // a folder or a file: its little drawing
    }
    if (th) {
        cairo_save(cr);
        rrect(cr, x, y, size, size, radius);
        cairo_clip(cr);
        src(cr, color("surface_container_highest"));
        cairo_paint_with_alpha(cr, alpha * opacity);
        const double w = cairo_image_surface_get_width(th), h = cairo_image_surface_get_height(th), sc = std::max(size / w, size / h);
        cairo_translate(cr, x + size / 2, y + size / 2);
        cairo_scale(cr, sc, sc);
        cairo_set_source_surface(cr, th, -w / 2, -h / 2);
        cairo_pattern_set_filter(cairo_get_source(cr), CAIRO_FILTER_GOOD);
        cairo_paint_with_alpha(cr, alpha * opacity);
        cairo_restore(cr);
    }
    if (th && e.kind == Kind::Video) {
        const double badge = std::clamp(size * 0.35, 10.0, 23.0);
        const double bx = x + 2, by = y + size - badge - 2;
        src(cr, color("surface"), 0.9 * alpha * opacity);
        cairo_arc(cr, bx + badge / 2, by + badge / 2, badge / 2, 0, 2 * M_PI);
        cairo_fill(cr);
        const int glyph = static_cast<int>(badge * 0.64);
        icon(cr, "play", bx + (badge - glyph) / 2, by + (badge - glyph) / 2, glyph,
             color("on_surface"), alpha * opacity);
    }
    // A corner emblem makes links recognizable even when they use the same
    // folder tile as their destination.
    if (e.link) {
        const int emblem = std::clamp(static_cast<int>(size * 0.44), 13, 23);
        const int glyph = emblem - 4;
        const double bx = x + size - emblem, by = y + size - emblem;
        const Color fg = color("on_secondary_container");
        src(cr, color("secondary_container"));
        cairo_arc(cr, bx + emblem / 2.0, by + emblem / 2.0, emblem / 2.0, 0, 2 * M_PI);
        cairo_fill(cr);
        icon(cr, "arrow-right-up", bx + 2, by + 2, glyph, fg);
    }
}

// The pictures a little way above and below what is on screen are asked for first, so they are ready by the time the wheel brings them in
// (the thumbnailer does the last asked first: the far ones go in before the near ones, and the ones on screen are asked for as they are drawn).
void prefetchThumbs(double itemH, int perRow, double off, double viewH) {
    const int total = static_cast<int>(pane().view.size());
    const int firstVisible = std::max(0, static_cast<int>(off / itemH)) * perRow, lastVisible = std::min(total, (static_cast<int>((off + viewH) / itemH) + 1) * perRow);
    const int reach = std::max(1, static_cast<int>(viewH / itemH * 1.5)) * perRow;
    auto ask = [&](int i) { const Entry& e = entryAt(i); if (canThumbnail(e)) g.thumbs.get(e.path); };
    for (int d = reach; d > 0; d -= 1) {  // farthest first
        if (lastVisible - 1 + d < total) ask(lastVisible - 1 + d);
        if (firstVisible - d >= 0) ask(firstVisible - d);
    }
}

void drawList(cairo_t* cr, const Rect& area) {
    constexpr double rowH = 48, gap = 2, headH = 34;
    const bool wide = area.w > 620;
    const double sizeW = wide ? 90 : 0, dateW = wide ? 130 : 0, rightPad = 20 + kBarW;
    // The header: click a column to sort by it.
    const double hy = area.y;
    const double sizeX = area.x + area.w - rightPad - dateW - sizeW, dateX = area.x + area.w - rightPad - dateW;
    struct Col { const char* label; Sort by; double x, w; int align; };
    const Sort dateSort = pane().sort == Sort::Created || pane().sort == Sort::Accessed ? pane().sort : Sort::Date;
    const char* dateLabel = dateSort == Sort::Created ? "Created" : dateSort == Sort::Accessed ? "Accessed" : "Modified";
    const Col cols[] = {{"Name", Sort::Name, area.x + 72, sizeX - area.x - 84, 0}, {"Size", Sort::Size, sizeX, sizeW, 2}, {dateLabel, dateSort, dateX, dateW, 2}};
    for (int i = 0; i < 3; i++) {
        if (i > 0 && !wide) continue;
        const Col& c = cols[i];
        const bool hov = hot({c.x - 6, hy, c.w + 12, headH}, BtnSort, 10 + static_cast<int>(c.by));
        const bool on = pane().sort == c.by;
        const std::string label = i18n::tr(c.label);
        text(cr, label, c.x, hy + (headH - 18) / 2, 13, true, color(on ? "primary" : "on_surface_variant"), hov ? 1.0 : 0.9, c.w - (on ? 18 : 0), c.align);
        if (on) {
            const double tw = std::min(c.w - 18, textWidth(label, 13, true));
            const double ix = c.align == 2 ? c.x + c.w - tw - 18 : c.x + tw + 2;
            icon(cr, pane().descending ? "alt-arrow-down" : "alt-arrow-up", ix, hy + (headH - 16) / 2, 16, color("primary"));
        }
    }
    const Rect rows{area.x, area.y + headH, area.w, area.h - headH};
    const double content = pane().view.size() * (rowH + gap);
    pane().scrollMax = std::max(0.0, content - rows.h);
    pane().scroll = std::clamp(pane().scroll, 0.0, pane().scrollMax);
    pane().columns = 1;
    pane().cellH = rowH + gap;
    cairo_save(cr);
    cairo_rectangle(cr, rows.x, rows.y, rows.w, rows.h);
    cairo_clip(cr);
    const double off = pane().scroll + pane().band.over, w = rows.w - kBarW;
    prefetchThumbs(rowH + gap, 1, off, rows.h);
    const int firstRow = std::max(0, static_cast<int>(off / (rowH + gap)) - 1), lastRow = std::min(static_cast<int>(pane().view.size()), static_cast<int>((off + rows.h) / (rowH + gap)) + 2);
    for (int i = firstRow; i < lastRow; i++) {
        const Entry& e = entryAt(i);
        const Rect row{rows.x, rows.y + i * (rowH + gap) - off, w, rowH};
        const bool sel = isSelected(e), hov = hotIn(row, rows, Item, i), cur = pane().cursor == i && (!g.split || g.hitPane == g.activePane) && g.focus == 0;
        const Color base = color("surface_container"), fg = color(sel ? "on_secondary_container" : "on_surface");
        if (sel || hov) { src(cr, sel ? mix(color("on_surface"), color("secondary_container"), hov ? 0.06 : 0.0) : mix(color("on_surface"), base, 0.07)); rrect(cr, row.x, row.y, row.w, row.h, 16); cairo_fill(cr); }
        if (cur && !sel) { src(cr, color("outline_variant")); cairo_set_line_width(cr, 1.5); rrect(cr, row.x + 0.75, row.y + 0.75, row.w - 1.5, row.h - 1.5, 15); cairo_stroke(cr); }
        dropRing(cr, row, 16, i);
        drawTile(cr, e, row.x + 14, row.y + 6, 36, 12, sel);
        text(cr, e.name, row.x + 62, row.y + (rowH - textHeight(e.name, 15, false)) / 2, 15, false, fg, e.hidden ? kHiddenInk : 1, (wide ? sizeX - 12 : row.x + row.w - 20) - (row.x + 62), 0);
        if (wide) {
            if (!e.dir) text(cr, formatSize(e.size), sizeX, row.y + (rowH - 18) / 2, 13, false, fg, e.hidden ? kHiddenInk : 0.75, sizeW, 2);
            const std::string date = dateSort == Sort::Created
                ? (e.created ? formatDate(e.created->tv_sec) : "—")
                : formatDate(dateSort == Sort::Accessed ? e.atime : e.mtime);
            text(cr, date, dateX, row.y + (rowH - 18) / 2, 13, false, fg, e.hidden ? kHiddenInk : 0.75, dateW, 2);
        }
    }
    cairo_restore(cr);
}

void drawGrid(cairo_t* cr, const Rect& area) {
    constexpr double tile = 96, cw = 128, ch = 148, gap = 6;
    const double usable = area.w - kBarW;
    pane().columns = std::max(1, static_cast<int>(usable / (cw + gap)));
    const double spread = usable / pane().columns;  // the cells share the width, so the right edge is tidy
    pane().cellW = spread;
    pane().cellH = ch + gap;
    const int rowsCount = (static_cast<int>(pane().view.size()) + pane().columns - 1) / pane().columns;
    const double content = rowsCount * (ch + gap);
    pane().scrollMax = std::max(0.0, content - area.h);
    pane().scroll = std::clamp(pane().scroll, 0.0, pane().scrollMax);
    const double off = pane().scroll + pane().band.over;
    prefetchThumbs(ch + gap, pane().columns, off, area.h);
    cairo_save(cr);
    cairo_rectangle(cr, area.x, area.y, area.w, area.h);
    cairo_clip(cr);
    const int firstRow = std::max(0, static_cast<int>(off / (ch + gap)) - 1), lastRow = std::min(rowsCount, static_cast<int>((off + area.h) / (ch + gap)) + 2);
    for (int r = firstRow; r < lastRow; r++)
        for (int c = 0; c < pane().columns; c++) {
            const int i = r * pane().columns + c;
            if (i >= static_cast<int>(pane().view.size())) break;
            const Entry& e = entryAt(i);
            const Rect cell{area.x + c * spread + 2, area.y + r * (ch + gap) - off, spread - 4, ch};
            const bool sel = isSelected(e), hov = hotIn(cell, area, Item, i), cur = pane().cursor == i && (!g.split || g.hitPane == g.activePane) && g.focus == 0;
            const Color base = color("surface_container");
            if (sel || hov) { src(cr, sel ? color("secondary_container") : mix(color("on_surface"), base, 0.07)); rrect(cr, cell.x, cell.y, cell.w, cell.h, 24); cairo_fill(cr); }
            dropRing(cr, cell, 24, i);
            if (cur && !sel) { src(cr, color("outline_variant")); cairo_set_line_width(cr, 1.5); rrect(cr, cell.x + 0.75, cell.y + 0.75, cell.w - 1.5, cell.h - 1.5, 23); cairo_stroke(cr); }
            drawTile(cr, e, cell.x + (cell.w - tile) / 2, cell.y + 10, tile, 26, sel);
            const Color fg = color(sel ? "on_secondary_container" : "on_surface");
            text(cr, e.name, cell.x + 6, cell.y + 10 + tile + 8, 13, false, fg, e.hidden ? kHiddenInk : 1, cell.w - 12, 1, true, 2);
        }
    cairo_restore(cr);
}

constexpr double kCompactRow = 34;

void drawCompact(cairo_t* cr, const Rect& area) {
    Pane& p = pane();
    p.rows = std::max(1, static_cast<int>((area.h - kBarW) / kCompactRow));
    p.cellH = kCompactRow;
    const int total = static_cast<int>(p.view.size());
    p.columns = (total + p.rows - 1) / p.rows;
    const int visibleColumns = std::max(1, static_cast<int>(area.w / 175));
    p.cellW = area.w / visibleColumns;
    p.scrollMax = std::max(0.0, p.columns * p.cellW - area.w);
    p.scroll = std::clamp(p.scroll, 0.0, p.scrollMax);
    const double off = p.scroll + p.band.over;
    const Rect clip{area.x, area.y, area.w, area.h - kBarW};
    cairo_save(cr);
    cairo_rectangle(cr, clip.x, clip.y, clip.w, clip.h);
    cairo_clip(cr);
    const int first = std::max(0, static_cast<int>(off / p.cellW));
    const int last = std::min(p.columns, static_cast<int>((off + area.w) / p.cellW) + 1);
    for (int column = first; column < last; ++column) {
        for (int row = 0; row < p.rows; ++row) {
            const int index = column * p.rows + row;
            if (index >= total) break;
            const Entry& e = entryAt(index);
            const Rect cell{area.x + column * p.cellW - off + 2, area.y + row * kCompactRow, p.cellW - 4, kCompactRow - 2};
            const bool selected = isSelected(e);
            const bool hovered = hotIn(cell, clip, Item, index);
            if (selected || hovered) {
                src(cr, selected ? color("secondary_container") : mix(color("on_surface"), color("surface_container"), 0.07));
                rrect(cr, cell.x, cell.y, cell.w, cell.h, 10);
                cairo_fill(cr);
            }
            dropRing(cr, cell, 10, index);
            if (g.hitPane == g.activePane && p.cursor == index && !selected && g.focus == 0) {
                src(cr, color("outline_variant"));
                cairo_set_line_width(cr, 1.5);
                rrect(cr, cell.x + 0.75, cell.y + 0.75, cell.w - 1.5, cell.h - 1.5, 9);
                cairo_stroke(cr);
            }
            drawTile(cr, e, cell.x + 5, cell.y + 5, 22, 6, selected);
            text(cr, e.name, cell.x + 34, cell.y + (cell.h - textHeight(e.name, 13, false)) / 2, 13, false,
                 color(selected ? "on_secondary_container" : "on_surface"), e.hidden ? kHiddenInk : 1, cell.w - 40);
        }
    }
    cairo_restore(cr);
}

std::string hoveredType(const Entry& entry) {
    static std::string lastPath, lastType;
    if (entry.path != lastPath) {
        lastPath = entry.path;
        lastType = entryType(entry);
    }
    return lastType;
}

std::string statusCounts(size_t folders, size_t files) {
    std::string label;
    if (folders) label = std::to_string(folders) + " " + i18n::tr(folders == 1 ? "folder" : "folders");
    if (files || label.empty()) {
        if (!label.empty()) label += ", ";
        label += std::to_string(files) + " " + i18n::tr(files == 1 ? "file" : "files");
    }
    return label;
}

std::string diskSpaceLabel(const fs::space_info& space, bool percent) {
    if (percent) {
        const double ratio = std::clamp(double(space.available) / space.capacity, 0.0, 1.0);
        return std::to_string(static_cast<int>(std::lround(ratio * 100))) + "% " + i18n::tr("free");
    }
    gchar* size = g_format_size(space.available);
    std::string label = std::string(size) + " " + i18n::tr("free");
    g_free(size);
    return label;
}

void drawStatus(cairo_t* cr, const Rect& bar) {
    const Pane& p = pane();
    if (g.pick.on) {
        const auto targets = pickTargets();
        const bool ready = g.pick.save || !targets.empty();
        const char* verb = g.pick.save ? i18n::tr("Save") : g.pick.dir ? i18n::tr("Select") : i18n::tr("Open");
        const Rect open{bar.x + bar.w - std::max(100.0, textWidth(verb, 14, true) + 48), bar.y, std::max(100.0, textWidth(verb, 14, true) + 48), bar.h};
        const Color ink = color(ready ? "on_primary" : "on_surface_variant");
        const bool hovered = ready && hot(open, PickOpen);
        rrect(cr, open.x, open.y, open.w, open.h, open.h / 2);
        src(cr, ready ? mix(ink, color("primary"), hovered ? 0.12 : 0) : color("surface_container_high"));
        cairo_fill(cr);
        text(cr, verb, open.x, open.y + (open.h - 19) / 2, 14, true, ink, ready ? 1 : 0.55, open.w, 1);
        std::string label = g.pick.title;
        if (targets.size() == 1) label = fs::path(targets[0]).filename().string();
        else if (targets.size() > 1) label = std::to_string(targets.size()) + " " + i18n::tr("selected");
        text(cr, label, bar.x + 8, bar.y + (bar.h - 18) / 2, 13, false, color("on_surface_variant"), 1, bar.w - open.w - 20);
        return;
    }
    std::string summary;
    if (p.loading) summary.clear();  // (it lasts a few milliseconds: nothing is drawn instead of a flash of text)
    else if (p.selectionFolders + p.selectionFiles > 0) {
        if (p.selectionFolders + p.selectionFiles == 1)
            summary = p.selectionName + " · " + p.selectionType;
        else summary = statusCounts(p.selectionFolders, p.selectionFiles) + " " + i18n::tr("selected");
        if (p.sizePending) summary += " · " + std::string(i18n::tr("Calculating size…"));
        else summary += " (" + std::string(p.sizePartial ? "≥ " : "") + formatSize(p.selectionBytes) + ")";
    } else if (g.hoverId == Item && g.hoverPane == g.hitPane && g.hoverArg >= 0 &&
               g.hoverArg < static_cast<int>(p.view.size())) {
        const Entry& entry = entryAt(g.hoverArg);
        if (entry.regular) summary = formatSize(entry.size) + " · ";
        summary += hoveredType(entry) + " · " + entry.name;
    } else summary = statusCounts(p.visibleFolders, p.view.size() - p.visibleFolders);

    constexpr double inset = 8, labelGap = 6, sectionGap = 12, meterHeight = 6;
    const double left = bar.x + inset, right = bar.x + bar.w - inset;
    const double center = bar.y + bar.h / 2;
    const Color fg = color("on_surface_variant");
    double summaryRight = right;
    if (p.space.capacity > 0 && p.space.capacity != static_cast<uintmax_t>(-1)) {
        const double ratio = std::clamp(double(p.space.available) / p.space.capacity, 0.0, 1.0);
        const std::string label = diskSpaceLabel(p.space, g.spaceAsPercent);
        const double labelW = std::min(textWidth(label, 12, false), (right - left) * 0.4);
        const double labelX = right - labelW;
        const double trackW = std::clamp(bar.w * 0.14, 30.0, 82.0);
        const double meterX = labelX - labelGap - trackW;
        const double meterY = center - meterHeight / 2;
        summaryRight = meterX - sectionGap;
        if (hot({meterX - 4, bar.y, right - meterX + 8, bar.h}, DiskSpace)) {
            src(cr, color("on_surface"), 0.07);
            rrect(cr, meterX - 4, bar.y + 2, right - meterX + 8, bar.h - 4, 8);
            cairo_fill(cr);
        }
        src(cr, color("surface_container_highest"));
        rrect(cr, meterX, meterY, trackW, meterHeight, meterHeight / 2);
        cairo_fill(cr);
        if (ratio > 0) {
            src(cr, color("primary"));
            rrect(cr, meterX, meterY, trackW * ratio, meterHeight, meterHeight / 2);
            cairo_fill(cr);
        }
        text(cr, label, labelX, center - textHeight(label, 12, false) / 2, 12, false, fg, 1, labelW);
    }
    if (summaryRight > left)
        text(cr, summary, left, center - textHeight(summary, 13, false) / 2, 13, false, fg, 1, summaryRight - left);
}

void drawOperation(cairo_t* cr, const Rect& bar) {
    bool busy;
    std::string label;
    double fraction;
    int done, total;
    {
        std::lock_guard<std::mutex> lock(g.worker.mutex);
        busy = g.worker.busy || g.worker.running;
        label = g.worker.label;
        fraction = g.worker.fraction;
        done = g.worker.done;
        total = g.worker.total;
    }
    if (!busy) return;
    const double bx = bar.x + 8, bw = bar.w - 60, by = bar.y + bar.h / 2;
    text(cr, label + (total > 1 ? "  " + std::to_string(std::min(done + 1, total)) + "/" + std::to_string(total) : ""), bx, bar.y + 2, 12, false, color("on_surface_variant"), 0.95, bw);
    src(cr, color("secondary_container"));
    rrect(cr, bx, by + 6, bw, 6, 3);
    cairo_fill(cr);
    src(cr, color("primary"));
    if (fraction >= 0) rrect(cr, bx, by + 6, std::max(6.0, bw * fraction), 6, 3);
    else {
        const double t = std::chrono::duration<double>(Clock::now() - g.start).count(), seg = bw * 0.3, pos = (std::sin(t * 3) * 0.5 + 0.5) * (bw - seg);
        rrect(cr, bx + pos, by + 6, seg, 6, 3);
    }
    cairo_fill(cr);
    discButton(cr, {bar.x + bar.w - 44, bar.y + (bar.h - 36) / 2, 36, 36}, StatusCancel, "close-circle", false, true);
}

// The rectangle of an entry in the content, before the scroll (the lasso asks for it): a cell of the grid or a row of the list.
Rect itemRect(int i) {
    if (horizontal()) {
        return {(i / pane().rows) * pane().cellW + 2, (i % pane().rows) * pane().cellH, pane().cellW - 4, pane().cellH - 2};
    }
    if (pane().mode == ViewMode::Icons) {
        const int c = i % pane().columns, r = i / pane().columns;
        return {c * pane().cellW + 2, r * pane().cellH, pane().cellW - 4, pane().cellH - 6};
    }
    return {0, 34 + i * pane().cellH, pane().content.w, pane().cellH - 2};
}
void drawLasso(cairo_t* cr) {
    if (!pane().lasso) return;
    const double xScroll = horizontal() ? pane().scroll : 0;
    const double yScroll = horizontal() ? 0 : pane().scroll;
    const double x0 = std::min(pane().lassoX0, pane().lassoX1) - xScroll, x1 = std::max(pane().lassoX0, pane().lassoX1) - xScroll;
    const double y0 = std::min(pane().lassoY0, pane().lassoY1) - yScroll, y1 = std::max(pane().lassoY0, pane().lassoY1) - yScroll;
    cairo_save(cr);
    cairo_rectangle(cr, pane().content.x, pane().content.y, pane().content.w, pane().content.h);
    cairo_clip(cr);
    const Rect r{pane().content.x + x0, pane().content.y + y0, x1 - x0, y1 - y0};
    src(cr, color("primary"), 0.14);
    rrect(cr, r.x, r.y, r.w, r.h, 8);
    cairo_fill(cr);
    src(cr, color("primary"), 0.75);
    cairo_set_line_width(cr, 1.5);
    rrect(cr, r.x + 0.75, r.y + 0.75, std::max(0.0, r.w - 1.5), std::max(0.0, r.h - 1.5), 8);
    cairo_stroke(cr);
    cairo_restore(cr);
}

void drawScrollbar(cairo_t* cr, const Rect& area) {
    Pane& p = pane();
    p.scrollTrack = {};
    if (p.scrollMax <= 0) return;
    const bool h = horizontal();
    const double header = p.mode == ViewMode::Details ? 34 : 0;
    const double start = h ? area.x : area.y + header, length = h ? area.w : area.h - header;
    p.thumbH = std::clamp(length * length / (length + p.scrollMax), 36.0, length);
    p.thumbTop = start + (length - p.thumbH) * (p.scroll / p.scrollMax);
    p.scrollTrack = h ? Rect{area.x, area.y + area.h - kBarW, length, kBarW}
                      : Rect{area.x + area.w - kBarW, start, kBarW, length};
    hot(p.scrollTrack, ScrollTrack);
    const Rect thumb = h ? Rect{p.thumbTop, p.scrollTrack.y, p.thumbH, kBarW}
                         : Rect{p.scrollTrack.x, p.thumbTop, kBarW, p.thumbH};
    const bool hovered = hot(thumb, ScrollThumb) || p.dragScroll;
    const double width = hovered ? 8 : 5;
    const double center = (kBarW - width) / 2;
    src(cr, color("on_surface_variant"), hovered ? 0.22 : 0.10);
    if (h) rrect(cr, start, p.scrollTrack.y + center, length, width, width / 2);
    else rrect(cr, p.scrollTrack.x + center, start, width, length, width / 2);
    cairo_fill(cr);
    src(cr, color(p.dragScroll ? "primary" : "on_surface_variant"), hovered ? 0.9 : 0.55);
    if (h) rrect(cr, p.thumbTop, thumb.y + center, p.thumbH, width, width / 2);
    else rrect(cr, thumb.x + center, p.thumbTop, width, p.thumbH, width / 2);
    cairo_fill(cr);
}

void drawContent(cairo_t* cr, const Rect& card) {
    Pane& p = pane();
    p.card = card;
    hot(card, None);
    src(cr, color("surface_container"));
    rrect(cr, card.x, card.y, card.w, card.h, kRadius);
    cairo_fill(cr);
    const double header = g.split ? 50 : 12;
    if (g.split) {
        drawCrumbs(cr, {card.x + 10, card.y + 8, card.w - 20, 34});
        if (g.hitPane == g.activePane) {
            src(cr, color("primary"), 0.55);
            cairo_set_line_width(cr, 1.5);
            rrect(cr, card.x + 0.75, card.y + 0.75, card.w - 1.5, card.h - 1.5, kRadius - 1);
            cairo_stroke(cr);
        }
    }
    bool operation = false;
    if (!g.split || g.hitPane == g.activePane) {
        std::lock_guard<std::mutex> lock(g.worker.mutex);
        operation = g.worker.busy || g.worker.running;
    }
    // The file chooser has a button in the bar: it gets the same gap above, below and at the side (the side is the 12 px of the card).
    constexpr double pickGap = 12, pickBar = 40;
    const bool picking = g.pick.on;
    const double footer = picking ? pickBar + 2 * pickGap : operation ? 74 : 34;
    const Rect statusBar{card.x + 12, card.y + card.h - footer + (picking ? pickGap : 0), card.w - 24, picking ? pickBar : 30};
    const Rect area{card.x + 12, card.y + header, card.w - 24, card.h - header - footer};
    p.content = area;
    const bool dashboard = dashboardOpen();
    if (!dashboard) hot(area, Empty);
    if (dashboard) drawRepoDashboard(cr, area);
    else if (p.view.empty()) {
        p.scroll = p.scrollMax = 0;
        const bool emptyFolder = !p.loading && p.loadError.empty() && p.search.s.empty();
        const std::string msg = p.loading ? std::string() : !p.loadError.empty() ? p.loadError : !p.search.s.empty() ? i18n::tr("No file matches your search") : i18n::tr("This folder is empty");
        if (!emptyFolder) text(cr, msg, area.x, area.y + area.h / 2 - 10, 16, false, color("on_surface_variant"), 0.8, area.w, 1);
        else {  // an empty folder: a Material shape with an empty box, what it says, and two buttons to put something in it
            const bool offer = !g.pick.on && !inTrash();
            const double shape = 120, textH = 24, btnH = 40, group = shape + 20 + textH + (offer ? 24 + btnH : 0);
            const double top = area.y + std::max(0.0, (area.h - group) / 2), cx = area.x + area.w / 2;
            shapePath(cr, "Cookie9Sided", cx - shape / 2, top, shape);
            src(cr, color("primary_container"));
            cairo_fill(cr);
            icon(cr, "box-minimalistic", cx - 30, top + shape / 2 - 30, 60, color("on_primary_container"));
            text(cr, msg, area.x, top + shape + 20, 17, false, color("on_surface_variant"), 0.9, area.w, 1);
            if (offer) {
                const std::string leftLabel = i18n::tr("New file"), rightLabel = i18n::tr("New folder");
                const double lw = textWidth(leftLabel, 15, true) + 48, rw = textWidth(rightLabel, 15, true) + 48, gap = 12, by = top + shape + 20 + textH + 24;
                const Rect left{cx - (lw + gap + rw) / 2, by, lw, btnH}, right{left.x + lw + gap, by, rw, btnH};
                // the left one only has a line around it, the right one is filled
                const bool hl = hot(left, EmptyNewFile), hr = hot(right, EmptyNewFolder);
                src(cr, color("outline"));
                cairo_set_line_width(cr, 1.5);
                rrect(cr, left.x + 0.75, left.y + 0.75, left.w - 1.5, left.h - 1.5, btnH / 2);
                cairo_stroke(cr);
                if (hl) { src(cr, color("primary"), 0.08); rrect(cr, left.x, left.y, left.w, left.h, btnH / 2); cairo_fill(cr); }
                text(cr, leftLabel, left.x, left.y + (btnH - 20) / 2, 15, true, color("primary"), 1, left.w, 1);
                src(cr, color("primary"));
                rrect(cr, right.x, right.y, right.w, right.h, btnH / 2);
                cairo_fill(cr);
                if (hr) { src(cr, color("on_primary"), 0.12); rrect(cr, right.x, right.y, right.w, right.h, btnH / 2); cairo_fill(cr); }
                text(cr, rightLabel, right.x, right.y + (btnH - 20) / 2, 15, true, color("on_primary"), 1, right.w, 1);
            }
        }
    } else if (p.mode == ViewMode::Icons) drawGrid(cr, area);
    else if (horizontal()) drawCompact(cr, area);
    else drawList(cr, area);
    drawScrollbar(cr, area);
    drawLasso(cr);
    drawStatus(cr, statusBar);
    if (g.dndActive && g.dndOk && g.dndItem < 0 && g.dndPlace < 0 && g.dndPane == (g.hitPane >= 0 ? g.hitPane : g.activePane)) {  // dropping into the folder that is shown
        src(cr, color("primary"));
        cairo_set_line_width(cr, 2.5);
        rrect(cr, card.x + 1.25, card.y + 1.25, card.w - 2.5, card.h - 2.5, kRadius - 1);
        cairo_stroke(cr);
    }
    if (operation) drawOperation(cr, {statusBar.x, statusBar.y + statusBar.h, statusBar.w, 40});
}

// ---- the menu, the dialog, the toast ---------------------------------------------------------------------------------------------------
constexpr double kMenuRowH = 32, kMenuW = 250;
constexpr double menuRowHeight(const MenuItem& row) { return row.separator ? 9 : kMenuRowH; }

const std::vector<MenuItem>& submenuRows() {
    const auto& children = g.menu[static_cast<size_t>(g.menuSub)].children;
    return g.menuNested < 0 ? children : children[static_cast<size_t>(g.menuNested)].children;
}

double panelWidth(const std::vector<MenuItem>& items, double minimum, int windowWidth) {
    double width = minimum;
    for (const MenuItem& row : items) {
        if (row.separator) continue;
        const int lead = row.application || row.icon[0] ? 46 : 16;
        const int trailing = row.children.empty() && !row.checked ? 12 : 36;
        width = std::max(width, std::ceil(textWidth(row.label, 15, false)) + lead + trailing + 16);
    }
    return std::min(width, windowWidth - 16.0);
}

double panelHeight(const std::vector<MenuItem>& items) {
    double h = 16;
    for (const MenuItem& m : items) h += menuRowHeight(m);
    return h;
}

int menuOffsetLimit(const std::vector<MenuItem>& rows, int height) {
    double used = 16;
    int first = static_cast<int>(rows.size());
    while (first > 0 && used + menuRowHeight(rows[static_cast<size_t>(first - 1)]) <= height - 16)
        used += menuRowHeight(rows[static_cast<size_t>(--first)]);
    return first;
}
// Draws one panel; the rows are hit areas (arg: index, 1000 + index inside the second panel).
cairo_surface_t* menuAppIcon(const MenuItem& row, int size) {
    if (!row.application) return nullptr;
    const int pixels = hidpi::bufferExtent(size, g_scale);
    if (row.appIconSize == pixels) return row.appIcon.get();
    row.appIconSize = pixels;
    row.appIcon.reset();

    GIcon* icon = g_app_info_get_icon(row.application.get());
    std::string path;
    if (G_IS_FILE_ICON(icon)) {
        gchar* file = g_file_get_path(g_file_icon_get_file(G_FILE_ICON(icon)));
        if (file) { path = file; g_free(file); }
    } else if (G_IS_THEMED_ICON(icon)) {
        for (const gchar* const* name = g_themed_icon_get_names(G_THEMED_ICON(icon)); name && *name; ++name) {
            path = icon_theme::lookup(*name, pixels, homeDir());
            if (!path.empty()) break;
        }
    }
    row.appIcon = fileIconSurface(path, pixels);
    return row.appIcon.get();
}

void drawPanel(cairo_t* cr, const Rect& r, const std::vector<MenuItem>& items, int argBase, int offset = 0) {
    hot(r, MenuRow, -1);  // (the panel itself: a click on its background must not reach what is under it)
    src(cr, color("surface_container_high"));
    rrect(cr, r.x, r.y, r.w, r.h, 18);
    cairo_fill(cr);
    double y = r.y + 8;
    for (size_t i = static_cast<size_t>(offset); i < items.size(); ++i) {
        const MenuItem& m = items[i];
        if (y + menuRowHeight(m) > r.y + r.h - 8) break;
        if (m.separator) {
            src(cr, color("outline_variant"), 0.7);
            cairo_rectangle(cr, r.x + 16, y + 4, r.w - 32, 1);
            cairo_fill(cr);
            y += menuRowHeight(m);
            continue;
        }
        const Rect row{r.x + 6, y, r.w - 12, kMenuRowH};
        const int arg = argBase + static_cast<int>(i);
        const bool hov = m.enabled && hot(row, MenuRow, arg);
        const bool open = !m.children.empty() && argBase == 0 && g.menuSub == static_cast<int>(i);
        if (hov || open) { src(cr, color("on_surface"), 0.08); rrect(cr, row.x, row.y, row.w, row.h, 14); cairo_fill(cr); }
        const Color fg = color("on_surface");
        const double a = m.enabled ? 1.0 : 0.38;
        constexpr int size = 22;
        cairo_surface_t* appIcon = menuAppIcon(m, size);
        if (appIcon) {
            const int w = cairo_image_surface_get_width(appIcon), h = cairo_image_surface_get_height(appIcon);
            const double scale = size / static_cast<double>(std::max(w, h));
            cairo_save(cr);
            cairo_translate(cr, row.x + 12 + (size - w * scale) / 2, row.y + (row.h - h * scale) / 2);
            cairo_scale(cr, scale, scale);
            cairo_set_source_surface(cr, appIcon, 0, 0);
            cairo_paint_with_alpha(cr, a);
            cairo_restore(cr);
        } else if (m.icon[0]) icon(cr, m.icon, row.x + 12, row.y + (row.h - size) / 2, size, m.swatch.value_or(color("on_surface_variant")), a);
        const int lead = appIcon || m.icon[0] ? 46 : 16;
        text(cr, m.label, row.x + lead, row.y + (row.h - textHeight(m.label, 15, false)) / 2, 15, false, fg, a, row.w - lead - (m.children.empty() && !m.checked ? 12 : 36));
        if (!m.children.empty() || m.checked)
            icon(cr, m.checked ? "check-circle" : "alt-arrow-right", row.x + row.w - 30, row.y + (row.h - 20) / 2, 20, color(m.checked ? "primary" : "on_surface_variant"), a);
        y += kMenuRowH;
    }
}

void drawMenu(cairo_t* cr, int W, int H) {
    if (!g.menuOpen) return;
    const double h = panelHeight(g.menu), w = panelWidth(g.menu, kMenuW, W);
    g.menuRect = {std::min(g.menuX, W - w - 8.0), std::min(g.menuY, H - h - 8.0), w, h};
    g.menuRect.x = std::max(8.0, g.menuRect.x);
    g.menuRect.y = std::max(8.0, g.menuRect.y);
    g.subRect = {};
    // The first panel, then the second one over it (so it is in front where they meet, and its hit areas win there).
    drawPanel(cr, g.menuRect, g.menu, 0);
    if (g.menuSub >= 0 && g.menuSub < static_cast<int>(g.menu.size()) && !g.menu[static_cast<size_t>(g.menuSub)].children.empty()) {
        const auto& kids = submenuRows();
        double rowY = g.menuRect.y + 8;
        for (int i = 0; i < g.menuSub; i++) rowY += menuRowHeight(g.menu[static_cast<size_t>(i)]);
        const double sh = std::min(panelHeight(kids), H - 16.0), sw = panelWidth(kids, 246, W);
        const int offsetLimit = menuOffsetLimit(kids, H);
        g.menuOffset = std::min(g.menuOffset, offsetLimit);
        double sx = g.menuRect.x + g.menuRect.w - 4;
        if (sx + sw > W - 8) sx = g.menuRect.x - sw + 4;
        g.subRect = {std::max(8.0, sx), std::clamp(rowY - 8, 8.0, std::max(8.0, H - sh - 8.0)), sw, sh};
        drawPanel(cr, g.subRect, kids, 1000, g.menuOffset);
        if (offsetLimit > 0) {
            const double track = g.subRect.h - 16;
            const double thumb = std::max(20.0, track * g.subRect.h / panelHeight(kids));
            const double y = g.subRect.y + 8 + (track - thumb) * g.menuOffset / offsetLimit;
            src(cr, color("on_surface_variant"), 0.6);
            rrect(cr, g.subRect.x + sw - 6, y, 3, thumb, 1.5);
            cairo_fill(cr);
        }
    }
}

void drawDialog(cairo_t* cr, int W, int H) {
    if (g.dialog == Dlg::None) return;
    src(cr, color("on_surface"), 0.0);
    cairo_set_source_rgba(cr, 0, 0, 0, 0.32);
    cairo_rectangle(cr, 0, 0, W, H);
    cairo_fill(cr);
    hot({0, 0, static_cast<double>(W), static_cast<double>(H)}, Scrim);
    const bool field = g.dialog != Dlg::ConfirmDelete;
    const double w = std::min(420.0, W - 48.0), h = field ? 210 : 190, x = (W - w) / 2, y = (H - h) / 2 - 20;
    src(cr, color("surface_container_high"));
    rrect(cr, x, y, w, h, 28);
    cairo_fill(cr);
    hot({x, y, w, h}, Scrim, 1);  // (a click inside the dialog is not a click on the scrim)
    std::string title, okLabel = i18n::tr("OK");
    switch (g.dialog) {
        case Dlg::NewFolder: title = i18n::tr("New folder"); okLabel = i18n::tr("Create"); break;
        case Dlg::NewFile: title = i18n::tr("New file"); okLabel = i18n::tr("Create"); break;
        case Dlg::Rename: title = i18n::tr("Rename"); okLabel = i18n::tr("Rename"); break;
        case Dlg::SaveAs: title = i18n::tr("Save"); okLabel = i18n::tr("Save"); break;
        case Dlg::NewBranch: title = i18n::tr("New branch"); okLabel = i18n::tr("Create"); break;
        default: title = i18n::tr("Delete forever?"); okLabel = i18n::tr("Delete"); break;
    }
    text(cr, title, x + 24, y + 22, 24, true, color("on_surface"));
    if (field) drawField(cr, {x + 24, y + 76, w - 48, 52}, DialogField, g.dialogField, 2, "", false, false);
    else text(cr, i18n::tr("The selected items will be deleted for good. This cannot be undone."), x + 24, y + 70, 15, false, color("on_surface_variant"), 1, w - 48, 0, true);
    const double bh = 40, by = y + h - 24 - bh;
    const double okW = textWidth(okLabel, 15, true) + 48, cancelW = textWidth(i18n::tr("Cancel"), 15, true) + 32;
    const Rect ok{x + w - 24 - okW, by, okW, bh}, cancel{ok.x - 8 - cancelW, by, cancelW, bh};
    const bool ch = hot(cancel, DialogCancel), oh = hot(ok, DialogOk);
    if (ch) { src(cr, color("primary"), 0.08); rrect(cr, cancel.x, cancel.y, cancel.w, cancel.h, 20); cairo_fill(cr); }
    text(cr, i18n::tr("Cancel"), cancel.x, cancel.y + (bh - 20) / 2, 15, true, color("primary"), 1, cancel.w, 1);
    const bool danger = g.dialog == Dlg::ConfirmDelete;
    src(cr, danger ? color("error") : color("primary"));
    rrect(cr, ok.x, ok.y, ok.w, ok.h, 20);
    cairo_fill(cr);
    if (oh) { src(cr, color(danger ? "on_error" : "on_primary"), 0.1); rrect(cr, ok.x, ok.y, ok.w, ok.h, 20); cairo_fill(cr); }
    text(cr, okLabel, ok.x, ok.y + (bh - 20) / 2, 15, true, color(danger ? "on_error" : "on_primary"), 1, ok.w, 1);
}

void drawToast(cairo_t* cr, int W, int H) {
    if (g.toast.empty()) return;
    const double age = std::chrono::duration<double>(Clock::now() - g.toastAt).count();
    if (age > 5) { g.toast.clear(); return; }
    const double w = std::min(W - 48.0, textWidth(g.toast, 15, false) + 48), x = (W - w) / 2, y = H - kPad - 44 - 56;
    src(cr, color("inverse_surface"));
    rrect(cr, x, y, w, 48, 14);
    cairo_fill(cr);
    text(cr, g.toast, x + 24, y + 14, 15, false, color("inverse_on_surface"), 1, w - 48);
}

// ---- the preview ------------------------------------------------------------------------------------------------------------------------
constexpr double kPreviewLine = 18;
void drawPreview(cairo_t* cr, int W, int H) {
    if (!g.previewOpen) return;
    cairo_set_source_rgba(cr, 0, 0, 0, 0.42);
    cairo_rectangle(cr, 0, 0, W, H);
    cairo_fill(cr);
    hot({0, 0, double(W), double(H)}, Scrim, 0);
    const double w = std::min(1000.0, W - 80.0), h = std::min(720.0, H - 80.0), x = (W - w) / 2, y = (H - h) / 2;
    src(cr, color("surface_container_high"));
    rrect(cr, x, y, w, h, 28);
    cairo_fill(cr);
    hot({x, y, w, h}, Scrim, 1);
    const std::string openLabel = i18n::tr("Open");
    const double openW = textWidth(openLabel, 14, true) + 40;
    text(cr, g.previewName, x + 28, y + 20, 18, true, color("on_surface"), 1, w - 56 - 52 - openW - 12);
    text(cr, g.previewMeta, x + 28, y + 48, 13, false, color("on_surface_variant"), 1, w - 56 - 52 - openW - 12);
    discButton(cr, {x + w - 28 - 40, y + 20, 40, 40}, PreviewClose, "close-circle");
    {  // Open: a tonal pill
        const Rect b{x + w - 28 - 40 - 12 - openW, y + 24, openW, 32};
        const bool hov = hot(b, PreviewOpen);
        src(cr, color("secondary_container"));
        rrect(cr, b.x, b.y, b.w, b.h, 16);
        cairo_fill(cr);
        if (hov) { src(cr, color("on_secondary_container"), 0.1); rrect(cr, b.x, b.y, b.w, b.h, 16); cairo_fill(cr); }
        text(cr, openLabel, b.x, b.y + 6, 14, true, color("on_secondary_container"), 1, b.w, 1);
    }
    const Rect area{x + 28, y + 76, w - 56, h - 76 - 28};
    src(cr, color("surface_container_lowest"));
    rrect(cr, area.x, area.y, area.w, area.h, 18);
    cairo_fill(cr);
    cairo_save(cr);
    rrect(cr, area.x, area.y, area.w, area.h, 18);
    cairo_clip(cr);
    if (g.previewLoading) {
        const double t = std::chrono::duration<double>(Clock::now().time_since_epoch()).count();
        src(cr, color("primary"));
        cairo_set_line_width(cr, 3);
        cairo_set_line_cap(cr, CAIRO_LINE_CAP_ROUND);
        cairo_new_path(cr);
        cairo_arc(cr, area.x + area.w / 2, area.y + area.h / 2 - 12, 14, t * 5, t * 5 + 4.2);
        cairo_stroke(cr);
        text(cr, i18n::tr("Loading…"), area.x, area.y + area.h / 2 + 14, 15, false, color("on_surface_variant"), 1, area.w, 1);
        g.animating = true;
    } else if (g.previewFailed) {
        text(cr, i18n::tr("No preview available"), area.x, area.y + area.h / 2 - 10, 16, false, color("on_surface_variant"), 1, area.w, 1);
    } else if (g.previewImage) {
        const double iw = cairo_image_surface_get_width(g.previewImage), ih = cairo_image_surface_get_height(g.previewImage);
        const double sc = std::min((area.w - 24) / iw, (area.h - 24) / ih);
        cairo_translate(cr, area.x + area.w / 2, area.y + area.h / 2);
        cairo_scale(cr, sc, sc);
        cairo_set_source_surface(cr, g.previewImage, -iw / 2, -ih / 2);
        cairo_pattern_set_filter(cairo_get_source(cr), CAIRO_FILTER_GOOD);
        cairo_paint(cr);
    } else if (!g.previewLines.empty()) {
        PangoLayout* l = pango_cairo_create_layout(cr);
        PangoFontDescription* d = pango_font_description_from_string("JetBrainsMono Nerd Font Mono,JetBrains Mono,DejaVu Sans Mono,Monospace");
        pango_font_description_set_absolute_size(d, 13 * PANGO_SCALE);
        pango_layout_set_font_description(l, d);
        pango_font_description_free(d);
        const int total = static_cast<int>(g.previewLines.size());
        const double max = std::max(0.0, total * kPreviewLine - area.h + 24);
        g.previewScroll = std::clamp(g.previewScroll, 0.0, max);
        const int first = std::max(0, static_cast<int>(g.previewScroll / kPreviewLine));
        const double gutter = 52;
        for (int i = first; i < total && area.y + 12 + i * kPreviewLine - g.previewScroll < area.y + area.h; i++) {
            const double ly = area.y + 12 + i * kPreviewLine - g.previewScroll;
            pango_layout_set_text(l, std::to_string(i + 1).c_str(), -1);
            src(cr, color("on_surface_variant"), 0.5);
            int tw = 0, th = 0;
            pango_layout_get_pixel_size(l, &tw, &th);
            cairo_move_to(cr, area.x + gutter - 12 - tw, ly);
            pango_cairo_show_layout(cr, l);
            pango_layout_set_text(l, g.previewLines[static_cast<size_t>(i)].c_str(), -1);
            src(cr, color("on_surface"));
            cairo_move_to(cr, area.x + gutter, ly);
            pango_cairo_show_layout(cr, l);
        }
        g_object_unref(l);
        if (max > 0) {
            const double th = std::max(36.0, area.h * area.h / (area.h + max)), ty = area.y + (area.h - th) * (g.previewScroll / max);
            src(cr, color("on_surface_variant"), 0.35);
            rrect(cr, area.x + area.w - 8, ty, 4, th, 2);
            cairo_fill(cr);
        }
    }
    cairo_restore(cr);
    // the arrows to the files beside this one
    for (int side = 0; side < 2; side++) {
        const Rect b{side == 0 ? area.x + 12 : area.x + area.w - 12 - 44, area.y + area.h / 2 - 22, 44, 44};
        const bool hov = hot(b, side == 0 ? PreviewPrev : PreviewNext);
        src(cr, color("surface_container_high"), hov ? 0.96 : 0.8);
        cairo_arc(cr, b.x + 22, b.y + 22, 22, 0, 2 * M_PI);
        cairo_fill(cr);
        icon(cr, side == 0 ? "alt-arrow-left" : "alt-arrow-right", b.x + 10, b.y + 10, 24, color("on_surface"));
    }
}

void drawWindow(cairo_t* cr, int W, int H) {
    g.hits.clear();
    g.animating = false;
    cairo_rectangle(cr, 0, 0, W, H);  // (square: the compositor rounds the corners of its windows)
    src(cr, color("background"));
    cairo_fill(cr);
    drawHeader(cr, W);
    const double top = kPad + 44 + 12, bottom = H - kPad;
    const double sidebarW = g.compactPlaces ? 200 : kSideW;
    g.sidebar = {kPad, top, sidebarW, bottom - top};
    drawSidebar(cr, g.sidebar);
    const double x = kPad + sidebarW + 12, width = W - kPad - x;
    if (g.split) {
        const double half = (width - 12) / 2;
        g.hitPane = 0;
        drawContent(cr, {x, top, half, bottom - top});
        g.hitPane = 1;
        drawContent(cr, {x + half + 12, top, half, bottom - top});
        g.hitPane = -1;
    } else drawContent(cr, {x, top, width, bottom - top});
    drawToast(cr, W, H);
    drawMenu(cr, W, H);
    drawDialog(cr, W, H);
    drawPreview(cr, W, H);
}
