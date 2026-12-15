// What View3r draws. Included once by view3r.cpp, inside its anonymous namespace (after doc.h).
#pragma once

bool hot(const Rect& r, int id, int arg = 0) {
    g.hits.push_back({r, id, arg});
    return g.hoverId == id && g.hoverArg == arg;
}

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

void chip(cairo_t* cr, const Rect& r, const std::string& label, bool on, int id, int arg = 0, double px = 14) {
    const bool hov = hot(r, id, arg);
    const Color bg = on ? color("secondary_container") : color("surface_container_high"), fg = on ? color("on_secondary_container") : color("on_surface");
    src(cr, hov ? mix(fg, bg, 0.1) : bg);
    rrect(cr, r.x, r.y, r.w, r.h, r.h / 2);
    cairo_fill(cr);
    text(cr, label, r.x, r.y + (r.h - textHeight(label, px, true)) / 2, px, true, fg, 1, r.w, 1);
}

// ---- the view ----------------------------------------------------------------------------------------------------------------------------
bool haveDoc() { return g.doc && !g.sizes.empty(); }
bool paged() { return !g.continuous && g.view != pv::View::Overview; }
double scrollMin() { return paged() && !g.layout.top.empty() ? g.layout.top[g.pagedPage] : 0; }
double scrollMax() {
    if (!paged() || g.layout.top.empty()) return std::max(0.0, g.layout.total + 2 * kEdge - g.area.h);
    double height = 0;
    for (int i = g.layout.rowFirst[g.pagedPage]; i <= g.layout.rowLast[g.pagedPage]; ++i)
        height = std::max(height, g.layout.h[i]);
    return scrollMin() + std::max(0.0, height + 2 * kEdge - g.area.h);
}
double columnWidth() { return std::max(g.area.w, g.layout.widest + 2 * kEdge); }
double panMax() { return std::max(0.0, columnWidth() - g.area.w); }
int currentPage() {
    if (!haveDoc() || g.layout.top.empty()) return 0;
    if (paged()) return g.pagedPage;
    return pv::pageAt(g.layout, g.scrollY + g.area.h / 3 - kEdge);
}
double pageLeft(int i) { return g.area.x + columnWidth() / 2 + g.layout.left[i] - g.panX; }
double pageTop(int i) { return g.area.y + kEdge + g.layout.top[i] - g.scrollY; }

double wantedZoom() {
    if (g.fit == Fit::Custom && g.view != pv::View::Overview) return pv::clampZoom(g.zoom);
    const auto points = pv::layoutPages(g.sizes, 1, g.rot, 0, g.view);
    const double gaps = (pv::columns(g.view) - 1) * kPageGap;
    const double widthZoom = (g.area.w - 2 * kPageMargin - gaps) / std::max(1.0, points.widest);
    if (g.fit == Fit::Width || g.view == pv::View::Overview) return std::max(0.025, std::min(8.0, widthZoom));
    const int page = currentPage();
    const int first = paged() ? points.rowFirst[page] : 0;
    const int end = paged() ? points.rowLast[page] + 1 : static_cast<int>(points.h.size());
    const double height = *std::max_element(points.h.begin() + first, points.h.begin() + end);
    return std::clamp(std::min(widthZoom, (g.area.h - 2 * kPageMargin) / std::max(1.0, height)), 0.025, 8.0);
}
// The layout for the zoom now. A change of zoom or turn keeps the page and the place in it that were at the top.
void updateLayout() {
    if (!haveDoc()) return;
    const int fitPage = g.fit == Fit::Page && paged() ? currentPage() : 0;
    if (g.layoutZoom > 0 && g.layoutFit == g.fit && g.layoutRot == g.rot && g.layoutView == g.view &&
        g.layoutW == g.area.w && g.layoutH == g.area.h && g.layoutFitPage == fitPage && g.zoom == g.layoutZoom) return;
    const double z = wantedZoom();

    int page = 0;
    double frac = 0, targetFrac = 0;
    int targetPage = 0;
    if (g.layoutZoom > 0 && !g.layout.top.empty()) {
        page = std::clamp(pv::pageAt(g.layout, g.scrollY), 0, static_cast<int>(g.layout.top.size()) - 1);
        frac = (g.scrollY - g.layout.top[static_cast<size_t>(page)]) / std::max(1.0, g.layout.h[static_cast<size_t>(page)]);
        targetPage = std::clamp(pv::pageAt(g.layout, g.scrollTarget), 0, static_cast<int>(g.layout.top.size()) - 1);
        targetFrac = (g.scrollTarget - g.layout.top[static_cast<size_t>(targetPage)]) / std::max(1.0, g.layout.h[static_cast<size_t>(targetPage)]);
    }
    const bool first = g.layoutZoom < 0;
    g.layout = pv::layoutPages(g.sizes, z, g.rot, kPageGap, g.view);
    g.layoutZoom = z;
    g.layoutRot = g.rot;
    g.layoutFit = g.fit;
    g.layoutView = g.view;
    g.layoutW = g.area.w;
    g.layoutH = g.area.h;
    g.layoutFitPage = fitPage;
    g.zoom = z;
    if (!first) {
        g.scrollY = g.layout.top[static_cast<size_t>(page)] + frac * g.layout.h[static_cast<size_t>(page)];
        g.scrollTarget = g.layout.top[static_cast<size_t>(targetPage)] + targetFrac * g.layout.h[static_cast<size_t>(targetPage)];
    }
    g.selDirty = true;
}
void clampScroll() {
    g.scrollY = std::clamp(g.scrollY, scrollMin(), scrollMax());
    g.scrollTarget = std::clamp(g.scrollTarget, scrollMin(), scrollMax());
    g.panX = std::clamp(g.panX, 0.0, panMax());
}
void scrollTo(double y, bool smooth = true) {
    g.scrollTarget = std::clamp(y, scrollMin(), scrollMax());
    if (!smooth) g.scrollY = g.scrollTarget;
    g.scrollAt = Clock::now();
    g.dirty = true;
}
void goPage(int page, bool smooth = true) {
    if (!haveDoc()) return;
    updateLayout();
    page = std::clamp(page, 0, static_cast<int>(g.sizes.size()) - 1);
    if (paged()) {
        g.pagedPage = page;
        updateLayout();
    }
    scrollTo(g.layout.top[page], smooth && !paged());
}

// Where on the screen a point of a page is.
pv::Pt screenOf(int page, pv::Pt p) {
    const pv::Pt v = pv::toView(p, g.sizes[static_cast<size_t>(page)], g.rot, g.zoom);
    return {pageLeft(page) + v.x, pageTop(page) + v.y};
}
int pageUnder(double x, double y, bool clampToPage = false) {
    if (!haveDoc() || g.layout.top.empty()) return -1;
    const int first = paged() ? g.layout.rowFirst[g.pagedPage] : pv::pageAt(g.layout, y - g.area.y - kEdge + g.scrollY);
    int nearest = -1;
    double distance = HUGE_VAL;
    for (int page = first; page <= g.layout.rowLast[first]; ++page) {
        const Rect box{pageLeft(page), pageTop(page), g.layout.w[page], g.layout.h[page]};
        if (box.contains(x, y)) return page;
        if (!clampToPage) continue;
        const double d = std::abs(x - std::clamp(x, box.x, box.x + box.w));
        if (d < distance) { nearest = page; distance = d; }
    }
    return nearest;
}
// The page under a point of the window and the place in it (clamped to the page: a drag that leaves the page still reaches its edge).
Spot spotAt(double x, double y) {
    Spot s;
    if (!haveDoc() || g.layout.top.empty()) return s;
    const int page = pageUnder(x, y, true);
    if (page < 0) return s;
    const pv::Pt v{x - pageLeft(page), y - pageTop(page)};
    pv::Pt p = pv::fromView(v, g.sizes[static_cast<size_t>(page)], g.rot, g.zoom);
    const pv::Size sz = g.sizes[static_cast<size_t>(page)];
    p.x = std::clamp(p.x, 0.0, sz.w);
    p.y = std::clamp(p.y, 0.0, sz.h);
    s.page = page;
    s.p = p;
    return s;
}
const LinkArea* linkAt(double x, double y) {
    if (!haveDoc()) return nullptr;
    const int page = pageUnder(x, y);
    if (page < 0) return nullptr;
    const double top = pageTop(page), left = pageLeft(page);
    if (y < top || y > top + g.layout.h[static_cast<size_t>(page)] || x < left || x > left + g.layout.w[static_cast<size_t>(page)]) return nullptr;
    const pv::Pt p = pv::fromView({x - left, y - top}, g.sizes[static_cast<size_t>(page)], g.rot, g.zoom);
    for (const LinkArea& l : linksOf(page)) if (p.x >= l.r.x && p.x <= l.r.x + l.r.w && p.y >= l.r.y && p.y <= l.r.y + l.r.h) return &l;
    return nullptr;
}

// ---- a text field ------------------------------------------------------------------------------------------------------------------------
void drawField(cairo_t* cr, const Rect& r, const Field& f, const char* placeholder, bool mask = false) {
    src(cr, color("surface_container_highest"));
    rrect(cr, r.x, r.y, r.w, r.h, r.h / 2);
    cairo_fill(cr);
    src(cr, color("primary"));
    cairo_set_line_width(cr, 2);
    rrect(cr, r.x + 1, r.y + 1, r.w - 2, r.h - 2, r.h / 2 - 1);
    cairo_stroke(cr);
    hot(r, FieldBox);
    const double px = 16, pad = 18;
    const std::string shown = mask ? std::string(f.s.size() ? static_cast<size_t>(std::count_if(f.s.begin(), f.s.end(), [](char c) { return (static_cast<unsigned char>(c) & 0xC0) != 0x80; })) : 0, '*') : f.s;
    const double th = textHeight("Ag", px, false), y = r.y + (r.h - th) / 2;
    if (f.s.empty()) { text(cr, placeholder, r.x + pad, y, px, false, color("on_surface_variant"), 0.7, r.w - 2 * pad); }
    cairo_save(cr);
    cairo_rectangle(cr, r.x + pad - 2, r.y, r.w - 2 * pad + 4, r.h);
    cairo_clip(cr);
    PangoLayout* l = pango_cairo_create_layout(cr);
    setFont(l, px, false);
    pango_layout_set_text(l, shown.c_str(), -1);
    size_t caretIdx = f.caret, anchorIdx = f.anchor;
    if (mask) {  // the stars are one byte each: count the characters before the caret
        auto chars = [&](size_t upTo) { size_t n = 0; for (size_t i = 0; i < upTo && i < f.s.size(); i++) if ((static_cast<unsigned char>(f.s[i]) & 0xC0) != 0x80) n++; return n; };
        caretIdx = chars(f.caret);
        anchorIdx = chars(f.anchor);
    }
    PangoRectangle cp;
    pango_layout_index_to_pos(l, static_cast<int>(caretIdx), &cp);
    const double caretX = cp.x / double(PANGO_SCALE), tw = textWidth(shown, px, false), inner = r.w - 2 * pad;
    const double shift = tw > inner ? std::clamp(caretX - inner + 6, 0.0, tw - inner + 6) : 0;
    const double x = r.x + pad - shift;
    if (caretIdx != anchorIdx) {
        PangoRectangle a, b;
        pango_layout_index_to_pos(l, static_cast<int>(std::min(caretIdx, anchorIdx)), &a);
        pango_layout_index_to_pos(l, static_cast<int>(std::max(caretIdx, anchorIdx)), &b);
        src(cr, color("primary"), 0.28);
        cairo_rectangle(cr, x + a.x / double(PANGO_SCALE), y, (b.x - a.x) / double(PANGO_SCALE), th);
        cairo_fill(cr);
    }
    src(cr, color("on_surface"));
    cairo_move_to(cr, x, y);
    pango_cairo_show_layout(cr, l);
    if (g.caretOn && caretIdx == anchorIdx) {
        src(cr, color("primary"));
        cairo_rectangle(cr, x + caretX, y + 1, 1.6, th - 2);
        cairo_fill(cr);
    }
    g_object_unref(l);
    cairo_restore(cr);
}

// ---- the pages ---------------------------------------------------------------------------------------------------------------------------
double scrollAlpha() {
    if (g.dragScroll) return 1;
    const double since = std::chrono::duration<double>(Clock::now() - g.scrollAt).count();
    if (g.hoverId == ScrollTrack) return 1;
    return since < 0.9 ? 1.0 : std::max(0.0, 1.0 - (since - 0.9) / 0.5);
}

void placeholder(cairo_t* cr, const Rect& r, const char* ic, const std::string& msg) {
    const double size = 128, cx = r.x + r.w / 2, top = r.y + r.h / 2 - size / 2 - 24;
    shapePath(cr, "Cookie12Sided", cx - size / 2, top, size);
    src(cr, color("primary_container"));
    cairo_fill(cr);
    icon(cr, ic, cx - 32, top + size / 2 - 32, 64, color("on_primary_container"));
    text(cr, msg, r.x, top + size + 22, 18, false, color("on_surface_variant"), 1, r.w, 1);
}

void dropFarImages(int first, int last) {
    const int centre = (first + last) / 2;
    const size_t limit = std::max(kKeepImages, static_cast<size_t>(last - first + 3));
    while (g.images.size() > limit) {
        auto far = g.images.begin();
        for (auto it = g.images.begin(); it != g.images.end(); ++it) if (std::abs(it->first - centre) > std::abs(far->first - centre)) far = it;
        far->second.clear();
        g.images.erase(far);
    }
}

void drawPage(cairo_t* cr, int i, double x, double y, double w, double h, int curMatchPage, const pv::Box& curMatch, bool hasCur) {
    const Color paper = g.pageColor != PageColor::Light ? Color{0, 0, 0} : Color{1, 1, 1};
    cairo_set_source_rgb(cr, paper.r, paper.g, paper.b);
    cairo_rectangle(cr, x, y, w, h);
    cairo_fill(cr);
    const auto it = g.images.find(i);
    if (it != g.images.end() && it->second.s && it->second.rot == g.rot && it->second.pageColor == g.pageColor) {
        cairo_save(cr);
        cairo_translate(cr, x, y);
        cairo_scale(cr, w / cairo_image_surface_get_width(it->second.s), h / cairo_image_surface_get_height(it->second.s));
        cairo_set_source_surface(cr, it->second.s, 0, 0);
        cairo_pattern_set_filter(cairo_get_source(cr), CAIRO_FILTER_GOOD);
        cairo_paint(cr);
        cairo_restore(cr);
    }
    const pv::Size sz = g.sizes[static_cast<size_t>(i)];
    auto paintBox = [&](const pv::Box& b, const Color& c, double alpha) {
        const pv::Box v = pv::boxToView(b, sz, g.rot, g.zoom);
        src(cr, c, alpha);
        cairo_rectangle(cr, x + v.x, y + v.y, v.w, v.h);
        cairo_fill(cr);
    };
    if (g.haveSelection) {
        if (g.selDirty) rebuildSelection();
        const auto s = g.selRects.find(i);
        if (s != g.selRects.end()) for (const pv::Box& b : s->second) paintBox(b, color("primary"), 0.32);
    }
    if (g.overlay == Overlay::Find) {
        for (const pv::Box& b : matchesOf(i)) paintBox(b, color("tertiary"), 0.4);
        if (hasCur && curMatchPage == i) paintBox(curMatch, color("primary"), 0.55);
    }
}

void drawPages(cairo_t* cr, const Rect& r) {
    g.area = r;
    if (!g.fullscreen) {
        src(cr, color("surface_container_low"));
        rrect(cr, r.x, r.y, r.w, r.h, kRadius);
        cairo_fill(cr);
    } else {
        cairo_rectangle(cr, r.x, r.y, r.w, r.h);
        src(cr, color("surface_container_lowest"));
        cairo_fill(cr);
    }
    hot(r, Pages);
    if (!haveDoc()) {
        g.scrollTrack = {};
        placeholder(cr, r, "document-text", g.loading ? i18n::tr("Loading…") : i18n::tr("Open a document to read it here"));
        return;
    }
    updateLayout();
    if (g.restorePage >= 0) { const int page = g.restorePage; g.restorePage = -1; goPage(page, false); }
    clampScroll();
    cairo_save(cr);
    if (!g.fullscreen) rrect(cr, r.x, r.y, r.w, r.h, kRadius); else cairo_rectangle(cr, r.x, r.y, r.w, r.h);
    cairo_clip(cr);
    const int n = static_cast<int>(g.sizes.size());
    const int first = paged() ? g.layout.rowFirst[g.pagedPage] : pv::pageAt(g.layout, g.scrollY - kEdge);
    const int last = g.layout.rowLast[paged() ? g.pagedPage : pv::pageAt(g.layout, g.scrollY + r.h)];
    int curMatchPage = -1;
    pv::Box curMatch;
    const bool hasCur = g.overlay == Overlay::Find && g.matchCur >= 0 && matchAt(g.matchCur, curMatchPage, curMatch);
    std::vector<Want> desired;
    const double dev = g_scale;
    auto want = [&](int page) {
        const double scale = std::round(g.zoom * dev * 100) / 100;
        const auto it = g.images.find(page);
        const bool fresh = it != g.images.end() && it->second.s && it->second.rot == g.rot && it->second.pageColor == g.pageColor && std::fabs(it->second.scale - scale) < 0.005;
        if (!fresh) desired.push_back({g.docSerial.load(), page, scale, g.rot, g.pageColor, false});
    };
    for (int i = first; i <= last; i++) {
        drawPage(cr, i, pageLeft(i), pageTop(i), g.layout.w[static_cast<size_t>(i)], g.layout.h[static_cast<size_t>(i)], curMatchPage, curMatch, hasCur);
        want(i);
    }
    if (last + 1 < n) want(last + 1);
    if (first > 0) want(first - 1);
    cairo_restore(cr);
    desired.insert(desired.end(), g.wantThumbs.begin(), g.wantThumbs.end());  // (the side panel was drawn first)
    requestPages(desired);
    dropFarImages(first, last);
    while (g.thumbs.size() > 80) {  // the thumbnails far from the page in view go first
        auto far = g.thumbs.begin();
        for (auto it = g.thumbs.begin(); it != g.thumbs.end(); ++it) if (std::abs(it->first - currentPage()) > std::abs(far->first - currentPage())) far = it;
        far->second.clear();
        g.thumbs.erase(far);
    }
    // the page number, at the bottom
    {
        const std::string label = std::to_string(currentPage() + 1) + " / " + std::to_string(n);
        const double w = textWidth(label, 14, true) + 32, h = 34;
        const Rect c{r.x + (r.w - w) / 2, r.y + r.h - h - 16, w, h};
        const bool hov = hot(c, PageChip);
        src(cr, color("surface_container_high"), hov ? 0.98 : 0.88);
        rrect(cr, c.x, c.y, c.w, c.h, h / 2);
        cairo_fill(cr);
        text(cr, label, c.x, c.y + (h - textHeight(label, 14, true)) / 2, 14, true, color("on_surface"), 1, c.w, 1);
    }
    // the scroll mark: it shows while the wheel moves (or the pointer is on it), then fades; it can be dragged
    g.scrollTrack = {};
    const double extent = scrollMax() - scrollMin();
    if (extent > 0) {
        const double h = r.h - 2 * 18;
        g.thumbH = std::max(40.0, h * r.h / (r.h + extent));
        g.thumbTop = r.y + 18 + (h - g.thumbH) * ((g.scrollY - scrollMin()) / extent);
        g.scrollTrack = {r.x + r.w - 18, r.y + 18, 18, h};
        const bool over = hot({g.scrollTrack.x, g.thumbTop, g.scrollTrack.w, g.thumbH}, ScrollTrack);
        const double alpha = (over || g.dragScroll) ? 1.0 : scrollAlpha();
        if (alpha > 0) {
            src(cr, color(g.dragScroll ? "primary" : "on_surface_variant"), (g.dragScroll ? 0.9 : over ? 0.7 : 0.45) * alpha);
            const double bw = over || g.dragScroll ? 8 : 5;
            rrect(cr, g.scrollTrack.x + (g.scrollTrack.w - bw) / 2, g.thumbTop, bw, g.thumbH, bw / 2);
            cairo_fill(cr);
        }
    }
}

// ---- the side panel ----------------------------------------------------------------------------------------------------------------------
void drawSide(cairo_t* cr, const Rect& r) {
    src(cr, color("surface_container_low"));
    rrect(cr, r.x, r.y, r.w, r.h, kRadius);
    cairo_fill(cr);
    const double pad = 16;
    const bool outline = !g.outline.empty();
    double x = r.x + pad;
    int idx = 0;
    for (const char* label : {"Pages", "Outline"}) {
        if (idx == 1 && !outline) break;
        const std::string t = i18n::tr(label);
        const double w = textWidth(t, 13, true) + 28;
        chip(cr, {x, r.y + pad, w, 34}, t, static_cast<int>(g.tab) == idx, TabBtn, idx, 13);
        x += w + 6;
        idx++;
    }
    if (!outline && g.tab == SideTab::Outline) g.tab = SideTab::Pages;
    const Rect list{r.x + pad, r.y + pad + 34 + 10, r.w - 2 * pad, r.h - pad - 34 - 10 - 12};
    g.sideRect = list;
    cairo_save(cr);
    cairo_rectangle(cr, r.x + 4, list.y, r.w - 8, list.h);
    cairo_clip(cr);
    double y = list.y - g.sideScroll;
    const double startY = y;
    const int n = static_cast<int>(g.sizes.size());
    const int cur = currentPage();
    double curTop = 0, curH = 0;  // where the current page's thumbnail sits in the list
    if (g.tab == SideTab::Pages) {
        const double cell = list.w;
        const double dev = g_scale;
        for (int i = 0; i < n; i++) {
            const pv::Size t = pv::turned(g.sizes[static_cast<size_t>(i)], g.rot);
            const double tw = std::min(kThumbW, cell - 16), scale = tw / t.w, th = t.h * scale, itemH = th + 16 + 30;
            const Rect item{list.x, y, list.w, itemH};
            if (i == cur) { curTop = y - startY; curH = itemH; }
            y += itemH + 4;
            if (item.y + item.h < list.y || item.y > list.y + list.h) continue;
            const bool on = i == cur, hov = hot(item, Thumb, i);
            if (on || hov) { src(cr, color(on ? "secondary_container" : "on_surface"), on ? 1.0 : 0.06); rrect(cr, item.x - 8, item.y, item.w + 16, item.h, 16); cairo_fill(cr); }
            const double px = item.x + (item.w - tw) / 2, py = item.y + 8;
            const double paper = g.pageColor == PageColor::Light ? 1 : 0;
            cairo_set_source_rgb(cr, paper, paper, paper);
            cairo_rectangle(cr, px, py, tw, th);
            cairo_fill(cr);
            const auto it = g.thumbs.find(i);
            if (it != g.thumbs.end() && it->second.s && it->second.rot == g.rot && it->second.pageColor == g.pageColor) {
                cairo_save(cr);
                cairo_translate(cr, px, py);
                cairo_scale(cr, tw / cairo_image_surface_get_width(it->second.s), th / cairo_image_surface_get_height(it->second.s));
                cairo_set_source_surface(cr, it->second.s, 0, 0);
                cairo_pattern_set_filter(cairo_get_source(cr), CAIRO_FILTER_GOOD);
                cairo_paint(cr);
                cairo_restore(cr);
            }
            const std::string label = std::to_string(i + 1);
            text(cr, label, item.x, py + th + 6, 13, on, color(on ? "on_secondary_container" : "on_surface_variant"), 1, item.w, 1);
            const double thumbScale = std::round(scale * dev * 100) / 100;
            const bool fresh = it != g.thumbs.end() && it->second.s && it->second.rot == g.rot && it->second.pageColor == g.pageColor && std::fabs(it->second.scale - thumbScale) < 0.005;
            if (!fresh) g.wantThumbs.push_back({g.docSerial.load(), i, thumbScale, g.rot, g.pageColor, true});
        }
    } else {
        const double rowH = 38;
        for (size_t i = 0; i < g.outline.size(); i++) {
            const OutlineItem& o = g.outline[i];
            const Rect row{list.x, y, list.w, rowH};
            y += rowH;
            if (row.y + row.h < list.y || row.y > list.y + list.h) continue;
            const bool hov = hot(row, OutlineRow, static_cast<int>(i));
            if (hov) { src(cr, color("on_surface"), 0.06); rrect(cr, row.x - 8, row.y, row.w + 16, row.h, 14); cairo_fill(cr); }
            const double indent = std::min(o.depth, 5) * 14.0;
            text(cr, o.title, row.x + indent, row.y + (rowH - textHeight("Ag", 14, o.depth == 0)) / 2, 14, o.depth == 0, color(hov ? "primary" : "on_surface"), 1, row.w - indent - 34);
            text(cr, std::to_string(o.page + 1), row.x + row.w - 32, row.y + (rowH - textHeight("0", 12, false)) / 2, 12, false, color("on_surface_variant"), 0.7, 32, 2);
        }
    }
    cairo_restore(cr);
    g.sideMax = std::max(0.0, (y - startY) - list.h + 8);
    g.sideScroll = std::clamp(g.sideScroll, 0.0, g.sideMax);
    if (g.tab == SideTab::Pages && cur != g.lastSidePage && curH > 0) {  // the page changed: bring its thumbnail into view
        g.lastSidePage = cur;
        if (curTop < g.sideScroll || curTop + curH > g.sideScroll + list.h) {
            g.sideScroll = std::clamp(curTop - (list.h - curH) / 2, 0.0, g.sideMax);
            g.dirty = true;
        }
    }
    if (g.sideMax > 0 && scrollAlpha() > 0) {
        const double total = g.sideMax + list.h, th = std::max(30.0, list.h * list.h / total), ty = list.y + (list.h - th) * (g.sideScroll / g.sideMax);
        src(cr, color("on_surface_variant"), 0.45 * scrollAlpha());
        rrect(cr, list.x + list.w - 3, ty, 4, th, 2);
        cairo_fill(cr);
    }
}

// ---- the bars and dialogs ----------------------------------------------------------------------------------------------------------------
std::string shownName() {
    if (g.path.empty()) return "";
    return g.title.empty() ? fs::path(g.path).filename().string() : g.title;
}

void drawHeader(cairo_t* cr, int W) {
    const double y = kPad, h = kHead;
    double x = kPad;
    shapePath(cr, "Cookie12Sided", x, y, h);
    src(cr, color("primary_container"));
    cairo_fill(cr);
    icon(cr, "document-text", x + (h - 24) / 2, y + (h - 24) / 2, 24, color("on_primary_container"));
    x += h + 10;
    const double nameW = textWidth("View3r", 20, true);
    const bool doc = haveDoc();
    double rx = W - kPad - h;
    discButton(cr, {rx, y, h, h}, BtnClose, "close-circle", false, true);
    rx -= h + 6;
    discButton(cr, {rx, y, h, h}, FullBtn, "full-screen", false, false, 0, doc);
    rx -= h + 6;
    discButton(cr, {rx, y, h, h}, BtnInvert, "moon", g.pageColor != PageColor::Light, false, 0, doc);
    rx -= h + 6;
    discButton(cr, {rx, y, h, h}, BtnRotate, "restart", false, false, 0, doc);
    rx -= h + 6;
    discButton(cr, {rx, y, h, h}, BtnFind, "magnifer", g.overlay == Overlay::Find, false, 0, doc);
    rx -= h + 6;
    discButton(cr, {rx, y, h, h}, BtnZoomIn, "magnifer-zoom-in", false, false, 0, doc);
    {
        const std::string label = std::to_string(static_cast<int>(std::lround(g.zoom * 100))) + "%";
        const double w = std::max(64.0, textWidth(label, 14, true) + 28);
        rx -= w + 6;
        chip(cr, {rx, y + (h - 36) / 2, w, 36}, doc ? label : "—", g.fit != Fit::Custom, ZoomChip);
    }
    rx -= h + 6;
    discButton(cr, {rx, y, h, h}, BtnZoomOut, "magnifer-zoom-out", false, false, 0, doc);
    rx -= h + 6;
    discButton(cr, {rx, y, h, h}, BtnFile, "folder-open");
    rx -= h + 6;
    discButton(cr, {rx, y, h, h}, BtnSide, "sidebar-minimalistic", g.sideOpen, false, 0, doc);
    rx -= h + 6;
    discButton(cr, {rx, y, h, h}, BtnModes, "book", false, false, 0, doc);
    rx -= 14;
    if (rx - x >= nameW) {
        text(cr, "View3r", x, y + (h - textHeight("View3r", 20, true)) / 2, 20, true, color("on_surface"));
        x += nameW + 18;
    }
    const double room = rx - x;
    const std::string name = shownName();
    if (room > 80 && !name.empty()) {
        const std::string meta = std::to_string(g.sizes.size()) + " " + i18n::tr("pages");
        const double nh = textHeight(name, 16, true), mh = textHeight(meta, 12, false), gap = 2, top = y + (h - nh - mh - gap) / 2;
        text(cr, name, x, top, 16, true, color("on_surface"), 1, room);
        text(cr, meta, x, top + nh + gap, 12, false, color("on_surface_variant"), 1, room);
    }
}

// The bar of the search, at the top right of the pages.
void drawFindBar(cairo_t* cr, const Rect& area) {
    const double h = 56, w = std::min(area.w - 40, 520.0), x = area.x + area.w - w - 22, y = area.y + 14;
    for (int i = 5; i >= 1; i--) { src(cr, color("on_surface"), 0.03); rrect(cr, x - i, y - i + 3, w + 2 * i, h + 2 * i, 24 + i); cairo_fill(cr); }
    src(cr, color("surface_container_high"));
    rrect(cr, x, y, w, h, 24);
    cairo_fill(cr);
    hot({x, y, w, h}, Scrim, 2);  // (a click on the bar is not a click on the page under it)
    const double bw = 40, gap = 4;
    const Rect field{x + 8, y + 7, w - 8 - 8 - 4 * bw - 3 * gap - 6, 42};
    drawField(cr, field, g.field, i18n::tr("Find"));
    const int total = matchTotal();
    std::string count;
    if (!g.field.s.empty()) count = g.searching && total == 0 ? "…" : total == 0 ? "0" : std::to_string(std::max(0, g.matchCur) + 1) + "/" + std::to_string(total);
    if (!count.empty()) text(cr, count, field.x + field.w - 100, y + (h - textHeight("0", 12, false)) / 2, 12, false, color(total || g.searching ? "on_surface_variant" : "error"), 0.9, 80, 2);
    double bx = field.x + field.w + 6;
    {  // "Aa": the case matters when it is lit
        const Rect r{bx, y + 8, bw, 40};
        const bool hov = hot(r, FindCase), on = g.matchCase;
        const Color bg = on ? color("secondary_container") : color("surface_container_highest"), fg = on ? color("on_secondary_container") : color("on_surface");
        src(cr, hov ? mix(fg, bg, 0.12) : bg);
        cairo_arc(cr, r.x + 20, r.y + 20, 20, 0, 2 * M_PI);
        cairo_fill(cr);
        text(cr, "Aa", r.x, r.y + (r.h - 18) / 2, 14, true, fg, 1, r.w, 1);
    }
    bx += bw + gap;
    discButton(cr, {bx, y + 8, bw, 40}, FindPrev, "alt-arrow-up", false, false, 0, total > 0);
    bx += bw + gap;
    discButton(cr, {bx, y + 8, bw, 40}, FindNext, "alt-arrow-down", false, false, 0, total > 0);
    bx += bw + gap;
    discButton(cr, {bx, y + 8, bw, 40}, FindClose, "close-circle", false, true);
}

void dialogButtons(cairo_t* cr, double x, double y, double w, double h, const char* ok) {
    const double bh = 40, by = y + h - 24 - bh;
    double rx = x + w - 24;
    for (auto [label, id, primary] : {std::tuple<const char*, int, bool>{ok, DlgOk, true}, {"Cancel", DlgCancel, false}}) {
        const double bwid = textWidth(i18n::tr(label), 15, true) + (primary ? 48 : 32);
        const Rect b{rx - bwid, by, bwid, bh};
        rx -= bwid + 8;
        const bool hov = hot(b, id);
        if (primary) { src(cr, color("primary")); rrect(cr, b.x, b.y, b.w, b.h, 20); cairo_fill(cr); if (hov) { src(cr, color("on_primary"), 0.1); rrect(cr, b.x, b.y, b.w, b.h, 20); cairo_fill(cr); } }
        else if (hov) { src(cr, color("primary"), 0.08); rrect(cr, b.x, b.y, b.w, b.h, 20); cairo_fill(cr); }
        text(cr, i18n::tr(label), b.x, b.y + (bh - 20) / 2, 15, true, color(primary ? "on_primary" : "primary"), 1, b.w, 1);
    }
}

// A card in the middle with a field and two buttons: the password and the page to go to.
void drawDialog(cairo_t* cr, int W, int H) {
    if (g.overlay != Overlay::Password && g.overlay != Overlay::Goto) return;
    const bool pass = g.overlay == Overlay::Password;
    cairo_set_source_rgba(cr, 0, 0, 0, 0.32);
    cairo_rectangle(cr, 0, 0, W, H);
    cairo_fill(cr);
    hot({0, 0, double(W), double(H)}, Scrim);
    const double w = std::min(440.0, W - 48.0), h = pass ? 232 : 208, x = (W - w) / 2, y = (H - h) / 2 - 20;
    src(cr, color("surface_container_high"));
    rrect(cr, x, y, w, h, 28);
    cairo_fill(cr);
    hot({x, y, w, h}, Scrim, 1);
    text(cr, pass ? i18n::tr("Password required") : i18n::tr("Go to page"), x + 24, y + 22, 24, true, color("on_surface"));
    const std::string hint = pass ? i18n::tr("This document is locked with a password") : std::string("1 – ") + std::to_string(g.sizes.size());
    text(cr, hint, x + 24, y + 58, 14, false, color("on_surface_variant"), 1, w - 48);
    drawField(cr, {x + 24, y + 88, w - 48, 44}, g.field, pass ? i18n::tr("Password") : i18n::tr("Page number"), pass);
    if (!g.error.empty()) text(cr, g.error, x + 28, y + 138, 13, false, color("error"), 1, w - 56);
    dialogButtons(cr, x, y, w, h, pass ? "Open" : "Go");
}

void drawToast(cairo_t* cr, int W, int H) {
    if (g.toast.empty()) return;
    if (std::chrono::duration<double>(Clock::now() - g.toastAt).count() > 4) { g.toast.clear(); return; }
    const double w = std::min(W - 48.0, textWidth(g.toast, 15, false) + 48), x = (W - w) / 2, y = H - kPad - 70;
    src(cr, color("inverse_surface"));
    rrect(cr, x, y, w, 48, 14);
    cairo_fill(cr);
    text(cr, g.toast, x + 24, y + 14, 15, false, color("inverse_on_surface"), 1, w - 48);
}

int recentRows() { return std::max(1, std::min(10, (g.height - 152) / 34)); }

void drawMenu(cairo_t* cr, int W, int H) {
    if (g.menu == Menu::None) return;
    g.hits.clear();
    hot({0, 0, double(W), double(H)}, Scrim);
    struct Item { std::string name; int action; bool checked = false; bool enabled = true; };
    std::vector<Item> rows;
    switch (g.menu) {
        case Menu::File:
            rows = {{i18n::tr("Open document…"), 0}, {i18n::tr("Recent documents"), 1}};
            break;
        case Menu::Modes:
            rows = {{i18n::tr("View mode"), 0}, {i18n::tr("Selection mode"), 1}};
            break;
        case Menu::Recent:
            for (int i = g.recentOffset; i < static_cast<int>(g.recent.size()) && i < g.recentOffset + recentRows(); ++i)
                rows.push_back({fs::path(g.recent[i]).filename().string(), i});
            if (rows.empty()) rows.push_back({i18n::tr("No recent documents"), 0, false, false});
            break;
        case Menu::View:
            rows = {{i18n::tr("Single page"), 0, g.view == pv::View::Single},
                    {i18n::tr("Facing pages"), 1, g.view == pv::View::Facing},
                    {i18n::tr("Facing pages (center first page)"), 2, g.view == pv::View::FacingCover},
                    {i18n::tr("Overview"), 3, g.view == pv::View::Overview},
                    {i18n::tr("Continuous"), 4, g.continuous, g.view != pv::View::Overview}};
            break;
        case Menu::Select:
            rows = {{i18n::tr("Browse"), 0, g.selection == Selection::Browse},
                    {i18n::tr("Text selection"), 1, g.selection == Selection::Text},
                    {i18n::tr("Area selection"), 2, g.selection == Selection::Area}};
            break;
        case Menu::Color:
            rows = {{i18n::tr("Light"), 0, g.pageColor == PageColor::Light},
                    {i18n::tr("Dark (invert colors)"), 1, g.pageColor == PageColor::Invert},
                    {i18n::tr("Dark (invert luma)"), 2, g.pageColor == PageColor::InvertLuma},
                    {i18n::tr("Dark (inverted grayscale)"), 3, g.pageColor == PageColor::Grayscale}};
            break;
        case Menu::None: return;
    }
    const double w = g.menu == Menu::Recent ? 420 : 290;
    const double x = std::clamp(g.menuAnchor, kPad, W - kPad - w), y = kPad + kHead + 6;
    const int maxOffset = std::max(0, static_cast<int>(g.recent.size()) - recentRows());
    const bool scrollable = g.menu == Menu::Recent && maxOffset > 0;
    const bool back = g.menu == Menu::Recent || g.menu == Menu::View || g.menu == Menu::Select;
    const double h = 16 + 34 * (rows.size() + back + scrollable);
    src(cr, color("surface_container_high"));
    rrect(cr, x, y, w, h, 16);
    cairo_fill(cr);
    hot({x, y, w, h}, Scrim, 1);
    double rowY = y + 8;
    auto drawRow = [&](const Item& item) {
        const Rect rect{x + 8, rowY, w - 16, 34};
        const bool hovered = item.enabled && hot(rect, MenuItem, item.action);
        if (hovered || item.checked) {
            src(cr, color(hovered ? "surface_container_highest" : "secondary_container"));
            rrect(cr, rect.x, rect.y, rect.w, rect.h, 9);
            cairo_fill(cr);
        }
        const Color fg = color(item.checked && !hovered ? "on_secondary_container" : "on_surface");
        if (item.checked) text(cr, "✓", rect.x + 9, rect.y + 8, 14, true, fg);
        text(cr, item.name, rect.x + 30, rect.y + 8, 14, false, fg, item.enabled ? 1 : 0.55, rect.w - 42);
        rowY += 34;
    };
    if (back) drawRow({g.menu == Menu::Recent ? i18n::tr("‹  File") : i18n::tr("‹  Reading modes"), -1});
    for (const Item& item : rows) drawRow(item);
    if (scrollable) {
        const double half = (w - 16) / 2;
        chip(cr, {x + 8, rowY + 3, half - 3, 28}, "↑", false, MenuItem, -2);
        chip(cr, {x + 8 + half + 3, rowY + 3, half - 3, 28}, "↓", false, MenuItem, -3);
    }
}

void drawWindow(cairo_t* cr, int W, int H) {
    g.hits.clear();
    g.wantThumbs.clear();
    cairo_rectangle(cr, 0, 0, W, H);
    src(cr, color(g.fullscreen ? "surface_container_lowest" : "background"));
    cairo_fill(cr);
    Rect pages;
    if (g.fullscreen) pages = {0, 0, double(W), double(H)};
    else {
        drawHeader(cr, W);
        const double top = kPad + kHead + 12, bodyH = H - kPad - top;
        const bool side = g.sideOpen && haveDoc() && W >= 760;
        const double gap = 12;
        g.sideRect = {};
        if (side) { drawSide(cr, {kPad, top, kSideW, bodyH}); pages = {kPad + kSideW + gap, top, W - 2 * kPad - kSideW - gap, bodyH}; }
        else pages = {kPad, top, W - 2.0 * kPad, bodyH};
    }
    drawPages(cr, pages);
    if (g.overlay == Overlay::Find) drawFindBar(cr, pages);
    drawToast(cr, W, H);
    drawDialog(cr, W, H);
    drawMenu(cr, W, H);
}
