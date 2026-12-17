// What View3r does and its Wayland window: opening, the zoom and the scroll, searching, the links, the selection, the keys, the mouse, the loop.
// Included once by view3r.cpp, inside its anonymous namespace (after ui.h).
#pragma once

void say(const std::string& msg) { g.toast = msg; g.toastAt = Clock::now(); g.dirty = true; }

// ---- what is kept between runs (~/.local/share/end4pC/view3r*.txt) ------------------------------------------------------------------------
std::string settingsPath() { return dataDir() + "/view3r.txt"; }
std::string recentPath() { return dataDir() + "/view3r-recent.txt"; }

void saveSettings() {
    std::error_code ec;
    fs::create_directories(dataDir(), ec);
    std::ofstream f(settingsPath(), std::ios::trunc);
    f << "side=" << g.sideOpen << "\ntab=" << static_cast<int>(g.tab) << "\ninvert=" << (g.pageColor != PageColor::Light)
      << "\ndarkColor=" << static_cast<int>(g.darkColor) << "\nview=" << static_cast<int>(g.view)
      << "\nreadingView=" << static_cast<int>(g.readingView) << "\ncontinuous=" << g.continuous << "\nselection=" << static_cast<int>(g.selection) << '\n';
}
void loadSettings() {
    std::ifstream f(settingsPath());
    std::string line;
    while (std::getline(f, line)) {
        const size_t eq = line.find('=');
        if (eq == std::string::npos) continue;
        const std::string k = line.substr(0, eq);
        const int v = std::atoi(line.c_str() + eq + 1);
        if (k == "side") g.sideOpen = v != 0;
        else if (k == "tab" && v >= 0 && v <= 1) g.tab = static_cast<SideTab>(v);
        else if (k == "invert") g.pageColor = v ? g.darkColor : PageColor::Light;
        else if (k == "darkColor" && v >= 1 && v <= 3) {
            g.darkColor = static_cast<PageColor>(v);
            if (g.pageColor != PageColor::Light) g.pageColor = g.darkColor;
        } else if (k == "view" && v >= 0 && v <= 3) {
            g.view = static_cast<pv::View>(v);
            if (g.view != pv::View::Overview) g.readingView = g.view;
        } else if (k == "readingView" && v >= 0 && v <= 2) g.readingView = static_cast<pv::View>(v);
        else if (k == "continuous") g.continuous = v != 0;
        else if (k == "selection" && v >= 0 && v <= 2) g.selection = static_cast<Selection>(v);
    }
}

// Where each document was left: the page, the zoom and the turn (the last hundred).
struct Place { std::string path; int page = 0, fit = 0, rot = 0; double zoom = 1; };
std::vector<Place> loadPlaces() {
    std::vector<Place> out;
    std::ifstream f(recentPath());
    std::string line;
    while (std::getline(f, line) && out.size() < 100) {
        std::vector<std::string> p;
        size_t from = 0;
        for (size_t tab; (tab = line.find('\t', from)) != std::string::npos; from = tab + 1) p.push_back(line.substr(from, tab - from));
        p.push_back(line.substr(from));
        if (p.size() < 5) continue;
        out.push_back({p[0], std::atoi(p[1].c_str()), std::atoi(p[2].c_str()), std::atoi(p[4].c_str()), std::atof(p[3].c_str())});
    }
    return out;
}
void savePlace() {
    if (!haveDoc() || g.path.empty()) return;
    std::vector<Place> places = loadPlaces();
    places.erase(std::remove_if(places.begin(), places.end(), [](const Place& p) { return p.path == g.path; }), places.end());
    places.insert(places.begin(), {g.path, g.restorePage >= 0 ? g.restorePage : currentPage(), static_cast<int>(g.fit), g.rot, g.zoom});
    if (places.size() > 100) places.resize(100);
    std::error_code ec;
    fs::create_directories(dataDir(), ec);
    std::ofstream f(recentPath(), std::ios::trunc);
    for (const Place& p : places) f << p.path << '\t' << p.page << '\t' << p.fit << '\t' << p.zoom << '\t' << p.rot << '\n';
}

// ---- opening -----------------------------------------------------------------------------------------------------------------------------
void clearDocumentState() {
    for (auto& [i, im] : g.images) im.clear();
    for (auto& [i, im] : g.thumbs) im.clear();
    g.images.clear();
    g.thumbs.clear();
    g.links.clear();
    g.haveSelection = g.selecting = false;
    g.selRects.clear();
    {
        std::lock_guard<std::mutex> lock(g.workMutex);
        g.wanted.clear();
    }
    g.pending.clear();
    ++g.searchSerial;
    {
        std::lock_guard<std::mutex> lock(g.searchMutex);
        g.found.clear();
    }
    g.matchCur = -1;
    g.searching = false;
    g.layout = {};
    g.layoutZoom = -1;
    g.layoutRot = -1;
    g.pagedPage = 0;
    g.scrollY = g.scrollTarget = g.panX = 0;
    g.sideScroll = 0;
}

void openField(Overlay o, const std::string& initial = "") {
    g.menu = Menu::None;
    g.overlay = o;
    g.field = {initial, initial.size(), 0};
    g.error.clear();
    g.caretReset = Clock::now();
    g.dirty = true;
}
void closeOverlay() {
    if (g.overlay == Overlay::Find) { ++g.searchSerial; g.searching = false; g.matchCur = -1; std::lock_guard<std::mutex> lock(g.searchMutex); g.found.clear(); }
    g.overlay = Overlay::None;
    g.error.clear();
    g.dirty = true;
}

void applyLoaded() {
    std::vector<Loaded> done;
    {
        std::lock_guard<std::mutex> lock(g.loadedMutex);
        done.swap(g.loaded);
    }
    for (Loaded& l : done) {
        g.loading = false;
        if (!l.doc) {
            if (l.encrypted) { g.pendingPath = l.path; openField(Overlay::Password); if (g.passwordTried) g.error = i18n::tr("That password does not open it"); g.passwordTried = false; }
            else say(fs::path(l.path).filename().string() + ": " + l.error);
            continue;
        }
        savePlace();
        closeOverlay();
        {
            std::lock_guard<std::mutex> lock(g.docMutex);
            if (g.doc) g_object_unref(g.doc);
            g.doc = l.doc;
            g.docSerial = l.serial;
        }
        clearDocumentState();
        g.path = l.path;
        g.title = l.title;
        g.sizes = std::move(l.sizes);
        g.outline = std::move(l.outline);
        g.pendingPath.clear();
        g.fit = Fit::Width;
        g.rot = 0;
        g.restorePage = 0;
        for (const Place& p : loadPlaces()) {
            if (p.path != g.path) continue;
            g.fit = static_cast<Fit>(std::clamp(p.fit, 0, 2));
            g.zoom = pv::clampZoom(p.zoom);
            g.rot = p.rot & 3;
            g.restorePage = std::clamp(p.page, 0, std::max(0, static_cast<int>(g.sizes.size()) - 1));
            break;
        }
        if (g.toplevel) xdg_toplevel_set_title(g.toplevel, (shownName() + " — View3r").c_str());
        g.dirty = true;
    }
}

void applyDone() {
    std::vector<Done> done;
    {
        std::lock_guard<std::mutex> lock(g.doneMutex);
        done.swap(g.done);
    }
    for (Done& d : done) {
        g.pending.erase(std::remove_if(g.pending.begin(), g.pending.end(), [&](const Want& p) { return sameWant(p, d.w); }), g.pending.end());
        if (!d.s) continue;
        if (d.w.doc != g.docSerial.load() || d.w.rot != g.rot || d.w.pageColor != g.pageColor) { cairo_surface_destroy(d.s); continue; }  // (for a document or a turn that is gone)
        auto& slot = d.w.thumb ? g.thumbs[d.w.page] : g.images[d.w.page];
        slot.clear();
        slot.s = d.s;
        slot.scale = d.w.scale;
        slot.rot = d.w.rot;
        slot.pageColor = d.w.pageColor;
        g.dirty = true;
    }
}

void openPath(const std::string& given, const std::string& password = "") {
    char real[4096];
    const std::string path = realpath(given.c_str(), real) ? std::string(real) : given;
    struct stat st{};
    if (stat(path.c_str(), &st) != 0 || !S_ISREG(st.st_mode)) { say(fs::path(given).filename().string() + ": " + i18n::tr("This file is not a document that can be shown")); return; }
    g.passwordTried = !password.empty();
    startLoad(path, password);
}

void startDialogThread(std::vector<std::string> argv) {
    std::thread([argv = std::move(argv)] {
        bool ok = false;
        std::string out = runCapture(argv, 0, ok);
        while (!out.empty() && (out.back() == '\n' || out.back() == '\r')) out.pop_back();
        if (ok && !out.empty()) {
            std::lock_guard<std::mutex> lock(g.chosenMutex);
            g.chosenOpen.push_back(out);
        }
        wake();
    }).detach();
}
void chooseFile() {
    startDialogThread({"zenity", "--file-selection", std::string("--file-filter=") + i18n::tr("Documents") + " | *.pdf *.PDF", "--title=View3r"});
}

// ---- the view ----------------------------------------------------------------------------------------------------------------------------
void zoomAround(double factor, double cx, double cy) {
    if (!haveDoc() || g.view == pv::View::Overview) return;
    updateLayout();
    const Spot at = spotAt(cx, cy);
    const double target = pv::clampZoom(g.zoom * factor);
    g.fit = Fit::Custom;
    g.zoom = target;
    updateLayout();
    if (at.page >= 0) {  // the point under the pointer stays under it
        const pv::Pt s = screenOf(at.page, at.p);
        g.scrollY += s.y - cy;
        g.panX += s.x - cx;
        g.scrollTarget = g.scrollY;
        clampScroll();
    }
    g.dirty = true;
}
void zoomCentre(double factor) { zoomAround(factor, g.area.x + g.area.w / 2, g.area.y + g.area.h / 2); }
void setFit(Fit f) { g.fit = f; g.panX = 0; g.dirty = true; }
void rotate(int quarters) { if (!haveDoc()) return; g.rot = (g.rot + quarters) & 3; g.selDirty = true; g.lastSidePage = -1; g.dirty = true; }
void setPageColor(PageColor mode) {
    g.pageColor = mode;
    if (mode != PageColor::Light) g.darkColor = mode;
    saveSettings();
    g.dirty = true;
}
void toggleInvert() { setPageColor(g.pageColor == PageColor::Light ? g.darkColor : PageColor::Light); }
void setView(pv::View view, bool continuous, int page) {
    g.view = view;
    if (view != pv::View::Overview) g.readingView = view;
    g.continuous = continuous;
    g.panX = 0;
    goPage(page, false);
    saveSettings();
    g.dirty = true;
}
// Scroll inside an oversized spread before switching to its neighbour.
int adjacentPage(int direction) {
    const int page = currentPage();
    if (!paged() || g.layout.top.empty()) return page + direction;
    return direction > 0 ? g.layout.rowLast[page] + 1 : g.layout.rowFirst[page] - 1;
}
void scrollBy(double delta) {
    if (g.layout.top.empty()) return;
    if (paged() && ((delta > 0 && g.scrollTarget >= scrollMax()) ||
                    (delta < 0 && g.scrollTarget <= scrollMin()))) {
        const int next = adjacentPage(delta > 0 ? 1 : -1);
        if (next >= 0 && next < static_cast<int>(g.sizes.size())) {
            goPage(next, false);
            if (delta < 0) scrollTo(scrollMax(), false);
        }
        return;
    }
    scrollTo(g.scrollTarget + delta);
}
void toggleFullscreen() {
    g.fullscreen = !g.fullscreen;
    if (g.fullscreen) xdg_toplevel_set_fullscreen(g.toplevel, nullptr);
    else xdg_toplevel_unset_fullscreen(g.toplevel);
    g.dirty = true;
}
void requestQuit() { savePlace(); g.running = false; }

// ---- searching ---------------------------------------------------------------------------------------------------------------------------
void jumpToMatch() {
    int page = 0;
    pv::Box box;
    if (!matchAt(g.matchCur, page, box)) return;
    updateLayout();
    if (paged()) goPage(page, false);
    const pv::Box v = pv::boxToView(box, g.sizes[static_cast<size_t>(page)], g.rot, g.zoom);
    scrollTo(g.layout.top[static_cast<size_t>(page)] + v.y - g.area.h / 3);
}
void findStep(int delta) {
    const int total = matchTotal();
    if (total == 0) return;
    g.matchCur = g.matchCur < 0 ? (delta > 0 ? firstMatchFrom(currentPage()) : total - 1) : ((g.matchCur + delta) % total + total) % total;
    if (g.matchCur < 0) g.matchCur = 0;
    jumpToMatch();
}
void findChanged() { startSearch(g.field.s); }
void openFind() {
    if (!haveDoc()) return;
    std::string initial;
    if (g.haveSelection) { initial = selectionText(); initial = initial.substr(0, initial.find('\n')); if (initial.size() > 80) initial.clear(); }
    openField(Overlay::Find, initial);
    if (!initial.empty()) findChanged();
}

// ---- the keys ----------------------------------------------------------------------------------------------------------------------------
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

size_t utf8Prev(const std::string& s, size_t i) {
    if (i == 0) return 0;
    i--;
    while (i > 0 && (static_cast<unsigned char>(s[i]) & 0xC0) == 0x80) i--;
    return i;
}
size_t utf8Next(const std::string& s, size_t i) {
    if (i >= s.size()) return s.size();
    i++;
    while (i < s.size() && (static_cast<unsigned char>(s[i]) & 0xC0) == 0x80) i++;
    return i;
}

void submitOverlay();
// A key while a field is open. True when the key can repeat.
bool fieldKey(uint32_t key, xkb_keysym_t sym, bool ctrl, bool shift) {
    Field& f = g.field;
    g.caretReset = Clock::now();
    g.caretOn = true;
    g.dirty = true;
    auto hasSel = [&] { return f.caret != f.anchor; };
    auto eraseSel = [&] { if (hasSel()) { const size_t a = std::min(f.caret, f.anchor), b = std::max(f.caret, f.anchor); f.s.erase(a, b - a); f.caret = f.anchor = a; } };
    auto changed = [&] { if (g.overlay == Overlay::Find) findChanged(); g.error.clear(); };
    auto move = [&](size_t to) { f.caret = std::min(to, f.s.size()); if (!shift) f.anchor = f.caret; };
    switch (sym) {
        case XKB_KEY_Escape: closeOverlay(); return false;
        case XKB_KEY_Return: case XKB_KEY_KP_Enter:
            if (g.overlay == Overlay::Find) findStep(shift ? -1 : 1);
            else submitOverlay();
            return g.overlay == Overlay::Find;
        case XKB_KEY_BackSpace:
            if (hasSel()) eraseSel();
            else if (f.caret > 0) { const size_t p = utf8Prev(f.s, f.caret); f.s.erase(p, f.caret - p); f.caret = f.anchor = p; }
            changed();
            return true;
        case XKB_KEY_Delete:
            if (hasSel()) eraseSel();
            else if (f.caret < f.s.size()) f.s.erase(f.caret, utf8Next(f.s, f.caret) - f.caret);
            changed();
            return true;
        case XKB_KEY_Left: move(hasSel() && !shift ? std::min(f.caret, f.anchor) : utf8Prev(f.s, f.caret)); return true;
        case XKB_KEY_Right: move(hasSel() && !shift ? std::max(f.caret, f.anchor) : utf8Next(f.s, f.caret)); return true;
        case XKB_KEY_Home: move(0); return false;
        case XKB_KEY_End: move(f.s.size()); return false;
        case XKB_KEY_Up: if (g.overlay == Overlay::Find) findStep(-1); return g.overlay == Overlay::Find;
        case XKB_KEY_Down: if (g.overlay == Overlay::Find) findStep(1); return g.overlay == Overlay::Find;
        case XKB_KEY_a: case XKB_KEY_A: if (ctrl) { f.anchor = 0; f.caret = f.s.size(); return false; } break;
        case XKB_KEY_f: case XKB_KEY_F: if (ctrl && g.overlay == Overlay::Find) { f.anchor = 0; f.caret = f.s.size(); return false; } break;
        case XKB_KEY_v: case XKB_KEY_V:
            if (ctrl) {
                bool ok = false;
                std::string t = runCapture({"wl-paste", "--no-newline"}, 800, ok);
                for (char& c : t) if (c == '\n' || c == '\r' || c == '\t') c = ' ';
                if (ok && t.size() < 500) { eraseSel(); f.s.insert(f.caret, t); f.caret = f.anchor = f.caret + t.size(); changed(); }
                return false;
            }
            break;
        case XKB_KEY_c: case XKB_KEY_C:
            if (ctrl) { if (hasSel() && g.overlay != Overlay::Password) runWrite({"wl-copy"}, f.s.substr(std::min(f.caret, f.anchor), std::max(f.caret, f.anchor) - std::min(f.caret, f.anchor))); return false; }
            break;
        default: break;
    }
    if (ctrl) return false;
    bool consumed;
    const std::string t = keyText(key, sym, consumed);
    if (t.empty() || f.s.size() > 500) return consumed;
    if (g.overlay == Overlay::Goto && !std::isdigit(static_cast<unsigned char>(t[0]))) return false;
    eraseSel();
    f.s.insert(f.caret, t);
    f.caret = f.anchor = f.caret + t.size();
    changed();
    return true;
}

void submitOverlay() {
    if (g.overlay == Overlay::Goto) {
        const int n = std::atoi(g.field.s.c_str());
        if (n >= 1 && n <= static_cast<int>(g.sizes.size())) { closeOverlay(); goPage(n - 1); }
        else g.error = std::string(i18n::tr("The pages go from 1 to")) + " " + std::to_string(g.sizes.size());
    } else if (g.overlay == Overlay::Password) {
        const std::string pass = g.field.s, path = g.pendingPath;
        if (pass.empty()) return;
        g.overlay = Overlay::None;
        openPath(path, pass);
    }
    g.dirty = true;
}

void copySelection() {
    const std::string t = selectionText();
    if (t.empty()) return;
    say(runWrite({"wl-copy"}, t) ? i18n::tr("Copied") : i18n::tr("It could not be copied (is wl-clipboard installed?)"));
}
void clearSelection() { g.haveSelection = g.selecting = false; g.selRects.clear(); g.dirty = true; }

// True when the key can repeat while it is held.
bool handleKey(uint32_t key) {
    if (!g.xkbState) return false;
    const xkb_keysym_t sym = xkb_state_key_get_one_sym(g.xkbState, key + 8);
    const bool ctrl = modActive(XKB_MOD_NAME_CTRL), shift = modActive(XKB_MOD_NAME_SHIFT);
    g.dirty = true;
    if (g.menu != Menu::None) {
        if (sym == XKB_KEY_Escape) g.menu = Menu::None;
        return false;
    }
    if (g.overlay != Overlay::None) return fieldKey(key, sym, ctrl, shift);
    const double step = 70, page = std::max(100.0, g.area.h - 60);
    if (ctrl) {
        switch (sym) {
            case XKB_KEY_o: case XKB_KEY_O: chooseFile(); return false;
            case XKB_KEY_f: case XKB_KEY_F: openFind(); return false;
            case XKB_KEY_g: case XKB_KEY_G: if (haveDoc()) openField(Overlay::Goto); return false;
            case XKB_KEY_c: case XKB_KEY_C: copySelection(); return false;
            case XKB_KEY_a: case XKB_KEY_A: return false;
            case XKB_KEY_q: case XKB_KEY_Q: case XKB_KEY_w: case XKB_KEY_W: requestQuit(); return false;
            case XKB_KEY_plus: case XKB_KEY_equal: case XKB_KEY_KP_Add: zoomCentre(1.2); return true;
            case XKB_KEY_minus: case XKB_KEY_KP_Subtract: zoomCentre(1 / 1.2); return true;
            case XKB_KEY_0: setFit(Fit::Width); return false;
            case XKB_KEY_9: setFit(Fit::Page); return false;
            case XKB_KEY_1: zoomCentre(1.0 / g.zoom * (96.0 / 72.0)); return false;  // 100%: the size on paper at 96 dpi
            case XKB_KEY_i: case XKB_KEY_I: toggleInvert(); return false;
            case XKB_KEY_b: case XKB_KEY_B: g.sideOpen = !g.sideOpen; saveSettings(); return false;
            case XKB_KEY_Home: goPage(0); return false;
            case XKB_KEY_End: goPage(static_cast<int>(g.sizes.size()) - 1); return false;
            default: return false;
        }
    }
    switch (sym) {
        case XKB_KEY_Escape:
            if (g.fullscreen) toggleFullscreen();
            else if (g.haveSelection) clearSelection();
            return false;
        case XKB_KEY_Down: case XKB_KEY_j: scrollBy(step); return true;
        case XKB_KEY_Up: case XKB_KEY_k: scrollBy(-step); return true;
        case XKB_KEY_Left: case XKB_KEY_h: if (panMax() > 0) { g.panX = std::clamp(g.panX - step, 0.0, panMax()); return true; } goPage(adjacentPage(-1)); return false;
        case XKB_KEY_Right: case XKB_KEY_l: if (panMax() > 0) { g.panX = std::clamp(g.panX + step, 0.0, panMax()); return true; } goPage(adjacentPage(1)); return false;
        case XKB_KEY_Page_Down: scrollBy(page); return true;
        case XKB_KEY_Page_Up: scrollBy(-page); return true;
        case XKB_KEY_space: scrollBy(shift ? -page : page); return true;
        case XKB_KEY_Home: goPage(0); return false;
        case XKB_KEY_End: if (paged()) goPage(static_cast<int>(g.sizes.size()) - 1); else scrollTo(scrollMax()); return false;
        case XKB_KEY_plus: case XKB_KEY_equal: case XKB_KEY_KP_Add: zoomCentre(1.2); return true;
        case XKB_KEY_minus: case XKB_KEY_KP_Subtract: zoomCentre(1 / 1.2); return true;
        case XKB_KEY_F11: case XKB_KEY_f: case XKB_KEY_F: toggleFullscreen(); return false;
        case XKB_KEY_F9: g.sideOpen = !g.sideOpen; saveSettings(); return false;
        case XKB_KEY_r: case XKB_KEY_R: rotate(shift ? 3 : 1); return false;
        case XKB_KEY_slash: openFind(); return false;
        default: break;
    }
    return false;
}

// ---- the mouse ---------------------------------------------------------------------------------------------------------------------------
void setHoverImpl() {
    int id = None, arg = 0;
    if (g.inside) for (auto it = g.hits.rbegin(); it != g.hits.rend(); ++it) if (it->r.contains(g.px, g.py)) { id = it->id; arg = it->arg; break; }
    if (id != g.hoverId || arg != g.hoverArg) { g.hoverId = id; g.hoverArg = arg; g.dirty = true; }
}
void updateCursor();
void setHover() { setHoverImpl(); updateCursor(); }

void updateCursor() {
    if (!g.cursorMgr || !g.pointer || !g.inside) return;
    if (!g.cursorDev) g.cursorDev = wp_cursor_shape_manager_v1_get_pointer(g.cursorMgr, g.pointer);
    int shape = WP_CURSOR_SHAPE_DEVICE_V1_SHAPE_DEFAULT;
    if (g.panning) shape = WP_CURSOR_SHAPE_DEVICE_V1_SHAPE_GRABBING;
    else if (g.hoverId == Pages && haveDoc()) {
        if (g.view == pv::View::Overview || linkAt(g.px, g.py)) shape = WP_CURSOR_SHAPE_DEVICE_V1_SHAPE_POINTER;
        else if (g.selection == Selection::Browse) shape = WP_CURSOR_SHAPE_DEVICE_V1_SHAPE_GRAB;
        else if (g.selection == Selection::Area) shape = WP_CURSOR_SHAPE_DEVICE_V1_SHAPE_CROSSHAIR;
        else shape = WP_CURSOR_SHAPE_DEVICE_V1_SHAPE_TEXT;
    }
    else if (g.hoverId == FieldBox) shape = WP_CURSOR_SHAPE_DEVICE_V1_SHAPE_TEXT;
    else if (g.hoverId != None && g.hoverId != Scrim) shape = WP_CURSOR_SHAPE_DEVICE_V1_SHAPE_POINTER;
    if (shape == g.cursorShape) return;
    g.cursorShape = shape;
    wp_cursor_shape_device_v1_set_shape(g.cursorDev, g.enterSerial, shape);
}

void updateSelection() {
    Spot s = spotAt(g.px, g.py);
    if (g.selection == Selection::Area) {
        const int page = g.selA.page;
        const auto size = g.sizes[page];
        auto p = pv::fromView({g.px - pageLeft(page), g.py - pageTop(page)}, size, g.rot, g.zoom);
        s = {page, {std::clamp(p.x, 0.0, size.w), std::clamp(p.y, 0.0, size.h)}};
    }
    if (s.page < 0) return;
    g.selB = s;
    g.haveSelection = true;
    g.selDirty = true;
    g.dirty = true;
}

void onMotion() {
    if (g.panning) {
        g.panX = std::clamp(g.panStartX - (g.px - g.panFromX), 0.0, panMax());
        g.scrollY = g.scrollTarget = std::clamp(g.panStartY - (g.py - g.panFromY), scrollMin(), scrollMax());
        g.dirty = true;
        return;
    }
    if (g.dragScroll && g.scrollTrack.h > g.thumbH) {
        const double frac = std::clamp((g.py - g.dragOffset - g.scrollTrack.y) / (g.scrollTrack.h - g.thumbH), 0.0, 1.0);
        g.scrollY = g.scrollTarget = scrollMin() + frac * (scrollMax() - scrollMin());
        g.scrollAt = Clock::now();
        g.dirty = true;
        return;
    }
    if (g.selecting) {
        if (std::hypot(g.px - g.pressX, g.py - g.pressY) > 3) g.moved = true;
        if (g.moved) updateSelection();
        return;
    }
    setHover();
}
void beginPan() {
    g.panning = true;
    g.panFromX = g.px; g.panFromY = g.py; g.panStartX = g.panX; g.panStartY = g.scrollY;
    updateCursor();
}
void followLink(const LinkArea& l) {
    if (l.page >= 0) { goPage(l.page); return; }
    const std::string& u = l.uri;
    const bool safe = u.rfind("http://", 0) == 0 || u.rfind("https://", 0) == 0 || u.rfind("mailto:", 0) == 0 || u.rfind("ftp://", 0) == 0;
    if (!safe) { say(i18n::tr("This link is not opened from here")); return; }
    std::thread([u] { bool ok = false; runCapture({"xdg-open", u}, 4000, ok); }).detach();
}
void onRelease(uint32_t button) {
    if (button == 0x110) {
        g.dragScroll = false;
        if (g.selecting) {
            g.selecting = false;
            if (!g.moved && g.clickCount < 2) {
                if (const LinkArea* l = linkAt(g.px, g.py)) { const LinkArea copy = *l; clearSelection(); followLink(copy); }
                else clearSelection();
            }
            g.dirty = true;
        }
    }
    if (g.panning) {
        g.panning = false;
        if (button == 0x110 && g.selection == Selection::Browse && std::hypot(g.px - g.panFromX, g.py - g.panFromY) <= 3)
            if (const LinkArea* link = linkAt(g.px, g.py)) followLink(*link);
        setHover();
    }
}

void scrollRecent(int delta) {
    g.recentOffset = std::clamp(g.recentOffset + delta, 0, std::max(0, static_cast<int>(g.recent.size()) - recentRows()));
    g.dirty = true;
}

void openMenu(Menu menu) {
    const int button = menu == Menu::Color ? BtnInvert : menu == Menu::Modes ? BtnModes : BtnFile;
    for (const Hit& hit : g.hits) {
        if (hit.id != button) continue;
        g.menuAnchor = hit.r.x;
        break;
    }
    g.menu = menu;
    g.dirty = true;
}

void chooseMenuItem(int arg) {
    const Menu menu = g.menu;
    g.menu = Menu::None;
    if (arg == -1) { g.menu = menu == Menu::Recent ? Menu::File : Menu::Modes; return; }
    switch (menu) {
        case Menu::File:
            if (arg == 0) chooseFile();
            else if (arg == 1) {
                g.recent.clear();
                g.recentOffset = 0;
                if (haveDoc()) g.recent.push_back(g.path);
                for (const Place& place : loadPlaces()) {
                    std::error_code ec;
                    if (!fs::is_regular_file(place.path, ec) || std::find(g.recent.begin(), g.recent.end(), place.path) != g.recent.end()) continue;
                    g.recent.push_back(place.path);
                }
                g.menu = Menu::Recent;
            }
            break;
        case Menu::Modes:
            g.menu = arg == 0 ? Menu::View : Menu::Select;
            break;
        case Menu::Recent:
            if (arg == -2 || arg == -3) { g.menu = Menu::Recent; scrollRecent(arg == -2 ? -1 : 1); }
            else if (arg >= 0 && arg < static_cast<int>(g.recent.size()) && g.recent[arg] != g.path) openPath(g.recent[arg]);
            break;
        case Menu::View:
            setView(arg == 4 ? g.view : static_cast<pv::View>(arg), arg == 4 ? !g.continuous : g.continuous, currentPage());
            break;
        case Menu::Select:
            clearSelection();
            g.selection = static_cast<Selection>(arg);
            saveSettings();
            break;
        case Menu::Color: setPageColor(static_cast<PageColor>(arg)); break;
        case Menu::None: break;
    }
}

void onClick(uint32_t button) {
    setHoverImpl();  // (what is under the pointer now, not at the last motion)
    const int id = g.hoverId, arg = g.hoverArg;
    if (g.menu != Menu::None) {
        if (button != 0x110) return;
        if (id == MenuItem) chooseMenuItem(arg);
        else if (id != Scrim || arg == 0) g.menu = Menu::None;
        g.dirty = true;
        return;
    }
    if (g.overlay == Overlay::Password || g.overlay == Overlay::Goto) {
        if (button != 0x110) return;
        if (id == DlgOk) submitOverlay();
        else if (id == DlgCancel || (id == Scrim && arg == 0)) closeOverlay();
        g.dirty = true;
        return;
    }
    if (id == Pages && haveDoc()) {
        if (button == 0x111 || button == 0x112) { beginPan(); return; }  // right or middle button: drag the page
        if (button != 0x110) return;
        const int page = pageUnder(g.px, g.py);
        if (page < 0) return;
        if (g.view == pv::View::Overview) { setView(g.readingView, g.continuous, page); return; }
        if (g.selection == Selection::Browse) { clearSelection(); beginPan(); return; }
        const auto now = Clock::now();
        g.clickCount = g.selection == Selection::Text && std::chrono::duration<double>(now - g.lastClick).count() < 0.4 ? g.clickCount + 1 : 1;
        g.lastClick = now;
        g.pressX = g.px; g.pressY = g.py;
        g.moved = false;
        const Spot s = spotAt(g.px, g.py);
        if (s.page < 0) return;
        g.selStyle = g.clickCount == 2 ? Style::Word : g.clickCount >= 3 ? Style::Line : Style::Glyph;
        g.selA = g.selB = s;
        g.selecting = true;
        if (g.clickCount >= 2) { g.haveSelection = true; g.selDirty = true; g.moved = true; }  // (a word or a line is chosen at once)
        else { g.haveSelection = false; g.selRects.clear(); }
        g.dirty = true;
        return;
    }
    if (id == ScrollTrack && button == 0x110) {
        if (g.py >= g.thumbTop && g.py <= g.thumbTop + g.thumbH) { g.dragScroll = true; g.dragOffset = g.py - g.thumbTop; }
        else if (g.scrollTrack.h > g.thumbH) {  // a click on the track: the page goes there
            const double frac = std::clamp((g.py - g.thumbH / 2 - g.scrollTrack.y) / (g.scrollTrack.h - g.thumbH), 0.0, 1.0);
            scrollTo(scrollMin() + frac * (scrollMax() - scrollMin()));
        }
        g.dirty = true;
        return;
    }
    if (button != 0x110) return;
    switch (id) {
        case BtnClose: requestQuit(); break;
        case BtnFile: openMenu(Menu::File); break;
        case BtnModes: openMenu(Menu::Modes); break;
        case BtnSide: g.sideOpen = !g.sideOpen; saveSettings(); break;
        case BtnFind: if (g.overlay == Overlay::Find) closeOverlay(); else openFind(); break;
        case BtnRotate: rotate(1); break;
        case BtnInvert: openMenu(Menu::Color); break;
        case FullBtn: toggleFullscreen(); break;
        case BtnZoomIn: zoomCentre(1.2); break;
        case BtnZoomOut: zoomCentre(1 / 1.2); break;
        case ZoomChip: setFit(g.fit == Fit::Width ? Fit::Page : Fit::Width); break;
        case PageChip: if (haveDoc()) openField(Overlay::Goto); break;
        case TabBtn: g.tab = static_cast<SideTab>(arg); g.sideScroll = 0; saveSettings(); break;
        case Thumb: goPage(arg, false); break;
        case OutlineRow: if (arg >= 0 && arg < static_cast<int>(g.outline.size())) goPage(g.outline[static_cast<size_t>(arg)].page); break;
        case FindPrev: findStep(-1); break;
        case FindNext: findStep(1); break;
        case FindCase: g.matchCase = !g.matchCase; findChanged(); break;
        case FindClose: closeOverlay(); break;
        case FieldBox: break;
        default: return;
    }
    g.dirty = true;
}

void onWheel(uint32_t axis, double v) {
    if (g.menu != Menu::None) {
        if (g.menu == Menu::Recent && axis == WL_POINTER_AXIS_VERTICAL_SCROLL && v != 0) scrollRecent(v < 0 ? -1 : 1);
        return;
    }
    if (!haveDoc()) return;
    if (g.sideRect.contains(g.px, g.py) && g.sideOpen) { g.sideScroll = std::clamp(g.sideScroll + v * 4, 0.0, std::max(0.0, g.sideMax)); g.scrollAt = Clock::now(); g.dirty = true; return; }
    if (modActive(XKB_MOD_NAME_CTRL)) { zoomAround(std::pow(1.1, -v / 10.0), g.px, g.py); return; }
    if (axis == WL_POINTER_AXIS_HORIZONTAL_SCROLL || modActive(XKB_MOD_NAME_SHIFT)) { g.panX = std::clamp(g.panX + v * 4, 0.0, panMax()); g.dirty = true; return; }
    scrollBy(v * 5);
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
    if (!hidpi::begin(frame, width, height, scale, "end4pC-view3r")) return nullptr;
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
    if (w > 0 && h > 0) { g.width = std::max(kMinW, w); g.height = std::max(kMinH, h); }
    g.dirty = true;
}
void onTopClose(void*, xdg_toplevel*) { requestQuit(); }
const xdg_toplevel_listener kToplevelListener = {onTopConfigure, onTopClose, nullptr, nullptr};

void onPEnter(void*, wl_pointer*, uint32_t serial, wl_surface*, wl_fixed_t x, wl_fixed_t y) { g.enterSerial = serial; g.cursorShape = -1; g.inside = true; g.px = wl_fixed_to_double(x); g.py = wl_fixed_to_double(y); setHover(); }
void onPLeave(void*, wl_pointer*, uint32_t, wl_surface*) { g.inside = false; setHover(); }
void onPMotion(void*, wl_pointer*, uint32_t, wl_fixed_t x, wl_fixed_t y) { g.px = wl_fixed_to_double(x); g.py = wl_fixed_to_double(y); onMotion(); }
void onPButton(void*, wl_pointer*, uint32_t, uint32_t, uint32_t button, uint32_t state) { if (state == WL_POINTER_BUTTON_STATE_PRESSED) onClick(button); else onRelease(button); }
void onPAxis(void*, wl_pointer*, uint32_t, uint32_t axis, wl_fixed_t value) { onWheel(axis, wl_fixed_to_double(value)); }
const wl_pointer_listener kPointerListener = {onPEnter, onPLeave, onPMotion, onPButton, onPAxis, [](void*, wl_pointer*) {}, [](void*, wl_pointer*, uint32_t) {},
                                              [](void*, wl_pointer*, uint32_t, uint32_t) {}, [](void*, wl_pointer*, uint32_t, int32_t) {}, nullptr, nullptr, nullptr};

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
const wl_keyboard_listener kKeyboardListener = {onKKeymap, [](void*, wl_keyboard*, uint32_t, wl_surface*, wl_array*) {}, [](void*, wl_keyboard*, uint32_t, wl_surface*) { g.repeatKey = 0; },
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
    if (!g.display) { std::fprintf(stderr, "end4pC-view3r: no Wayland display\n"); return false; }
    g.registry = wl_display_get_registry(g.display);
    wl_registry_add_listener(g.registry, &kRegistryListener, nullptr);
    if (wl_display_roundtrip(g.display) < 0 || !g.compositor || !g.shm || !g.wm) { std::fprintf(stderr, "end4pC-view3r: missing Wayland globals\n"); return false; }
    wl_display_roundtrip(g.display);
    g.surface = wl_compositor_create_surface(g.compositor);
    hidpi::attach(g.scale, g.surface, g.viewporter, g.fscaleMgr, [] { g.dirty = true; });
    g.xsurface = xdg_wm_base_get_xdg_surface(g.wm, g.surface);
    xdg_surface_add_listener(g.xsurface, &kXdgSurfaceListener, nullptr);
    g.toplevel = xdg_surface_get_toplevel(g.xsurface);
    xdg_toplevel_add_listener(g.toplevel, &kToplevelListener, nullptr);
    xdg_toplevel_set_title(g.toplevel, "View3r");
    xdg_toplevel_set_app_id(g.toplevel, "end4pC-view3r");
    xdg_toplevel_set_min_size(g.toplevel, kMinW, kMinH);
    wl_surface_commit(g.surface);
    return true;
}


void tick() {
    const auto now = Clock::now();
    applyLoaded();
    applyDone();
    {  // what the file dialog answered
        std::vector<std::string> opened;
        {
            std::lock_guard<std::mutex> lock(g.chosenMutex);
            opened.swap(g.chosenOpen);
        }
        for (const std::string& p : opened) openPath(p);
    }
    if (g.searching || g.overlay == Overlay::Find) {  // the search found more, or is over
        const int total = matchTotal();
        static int seen = 0;
        if (total != seen) { seen = total; g.dirty = true; }
        if (g.matchCur < 0 && total > 0 && g.overlay == Overlay::Find) {
            const int from = firstMatchFrom(currentPage());
            if (from >= 0 || g_searchDone.load() == g.searchSerial.load()) { g.matchCur = from >= 0 ? from : 0; jumpToMatch(); }
        }
        if (g.searching && g_searchDone.load() == g.searchSerial.load()) { g.searching = false; g.dirty = true; }
    }
    if (g.repeatKey && now >= g.repeatAt) {
        if (!handleKey(g.repeatKey)) g.repeatKey = 0;
        g.repeatAt = now + std::chrono::milliseconds(std::max(1, 1000 / std::max(1, g.kbRate)));
    }
    // the scroll glides to where it was sent
    const double dt = std::clamp(std::chrono::duration<double>(now - g.lastStep).count(), 0.0, 0.1);
    g.lastStep = now;
    if (g.scrollY != g.scrollTarget) {
        const double diff = g.scrollTarget - g.scrollY;
        g.scrollY = std::fabs(diff) < 0.5 ? g.scrollTarget : g.scrollY + diff * (1 - std::exp(-dt * 18));
        g.dirty = true;
    }
    if (mtimeOf(colorsPath()) != g_colorsStamp) { loadColors(); g.dirty = true; }
    if (!g.toast.empty()) g.dirty = true;
    if (scrollAlpha() > 0 && scrollAlpha() < 1) g.dirty = true;  // the scroll mark fades
    if (g.overlay != Overlay::None) {  // the caret blinks (a key press keeps it on)
        const bool on = std::chrono::duration_cast<std::chrono::milliseconds>(now - g.caretReset).count() / 530 % 2 == 0;
        if (on != g.caretOn) { g.caretOn = on; g.dirty = true; }
    }
}

// The loop wakes for the glide of the scroll, the fade of the scroll mark and the next key repeat.
int pollTimeout() {
    int t = g.loading ? 100 : !g.toast.empty() ? 100 : g.overlay != Overlay::None ? 120 : 300;
    if (g.scrollY != g.scrollTarget || (scrollAlpha() > 0 && scrollAlpha() < 1) || (std::chrono::duration<double>(Clock::now() - g.scrollAt).count() < 1.5)) t = std::min(t, 16);
    if (g.repeatKey) {
        const auto left = std::chrono::duration_cast<std::chrono::milliseconds>(g.repeatAt - Clock::now()).count();
        t = std::min<int>(t, static_cast<int>(std::max<long long>(1, left)));
    }
    return t;
}

void teardown() {
    {
        std::lock_guard<std::mutex> lock(g.workMutex);
        g.quitWork = true;
    }
    g.workCv.notify_all();
    if (g.worker.joinable()) g.worker.join();
    ++g.searchSerial;
    if (g.cursorDev) wp_cursor_shape_device_v1_destroy(g.cursorDev);
    if (g.frameCallback) wl_callback_destroy(g.frameCallback);
    if (g.toplevel) xdg_toplevel_destroy(g.toplevel);
    if (g.xsurface) xdg_surface_destroy(g.xsurface);
    hidpi::detach(g.scale);
    if (g.surface) wl_surface_destroy(g.surface);
    for (auto& b : g.buffers) b.clear();
    if (g.display) { wl_display_flush(g.display); wl_display_disconnect(g.display); }
    for (auto& [i, im] : g.images) im.clear();
    for (auto& [i, im] : g.thumbs) im.clear();
    if (g.composeState) xkb_compose_state_unref(g.composeState);
    if (g.composeTable) xkb_compose_table_unref(g.composeTable);
    if (g.xkbState) xkb_state_unref(g.xkbState);
    if (g.xkbMap) xkb_keymap_unref(g.xkbMap);
    if (g.xkbCtx) xkb_context_unref(g.xkbCtx);
}

volatile sig_atomic_t g_term = 0;
void onTermSignal(int) { g_term = 1; }

int run(int argc, char** argv) {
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

    int wake[2];
    if (pipe2(wake, O_CLOEXEC | O_NONBLOCK) < 0) return 1;
    g_wakeFd = wake[1];
    g.worker = std::thread(workerLoop);
    if (argc > 1) openPath(argv[1]);  // (without one it waits: the documents are opened from the window)

    std::signal(SIGTERM, onTermSignal);
    std::signal(SIGINT, onTermSignal);
    std::signal(SIGHUP, onTermSignal);
    std::signal(SIGPIPE, SIG_IGN);
    while (g.running && !g_term) {
        while (wl_display_prepare_read(g.display) != 0) wl_display_dispatch_pending(g.display);
        wl_display_flush(g.display);
        pollfd fds[] = {{wl_display_get_fd(g.display), POLLIN, 0}, {wake[0], POLLIN, 0}};
        if (poll(fds, 2, pollTimeout()) < 0 && errno != EINTR) { wl_display_cancel_read(g.display); break; }
        if (fds[0].revents & POLLIN) wl_display_read_events(g.display);
        else wl_display_cancel_read(g.display);
        wl_display_dispatch_pending(g.display);
        if (fds[0].revents & (POLLERR | POLLHUP)) break;
        if (fds[1].revents & POLLIN) {
            char junk[64];
            while (read(wake[0], junk, sizeof junk) > 0) {}
            g.dirty = true;
        }
        tick();
        if (g.dirty) render();
    }
    savePlace();
    teardown();
    {
        std::lock_guard<std::mutex> lock(g.docMutex);
        if (g.doc) g_object_unref(g.doc);
        g.doc = nullptr;
    }
    g_object_unref(g_measure);
    cairo_destroy(dcr);
    cairo_surface_destroy(dummy);
    return 0;
}
