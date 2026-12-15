// What View3r asks of poppler: opening a document, drawing a page, the links, the outline, searching and the selected text. Every call into poppler
// holds g.docMutex (the drawing and search threads work at the same time as the window). Included once by view3r.cpp, inside its anonymous namespace.
#pragma once

void wake() { const char c = 1; if (g_wakeFd >= 0 && write(g_wakeFd, &c, 1) < 0) {} }

bool sameWant(const Want& a, const Want& b) {
    return a.doc == b.doc && a.page == b.page && a.thumb == b.thumb && a.rot == b.rot && a.pageColor == b.pageColor && std::fabs(a.scale - b.scale) < 1e-6;
}

// ---- opening -----------------------------------------------------------------------------------------------------------------------------
// The page a link or an outline entry leads to (0 based), or -1.
int pageOfAction(PopplerDocument* doc, PopplerAction* a, int from, int pages) {
    if (!a) return -1;
    if (a->type == POPPLER_ACTION_GOTO_DEST) {
        PopplerDest* dest = a->goto_dest.dest;
        if (!dest) return -1;
        int num = dest->page_num;
        if (dest->type == POPPLER_DEST_NAMED && dest->named_dest) {
            PopplerDest* real = poppler_document_find_dest(doc, dest->named_dest);
            num = real ? real->page_num : 0;
            if (real) poppler_dest_free(real);
        }
        return num >= 1 && num <= pages ? num - 1 : -1;
    }
    if (a->type == POPPLER_ACTION_NAMED && a->named.named_dest) {
        const std::string n = a->named.named_dest;
        if (n == "NextPage") return std::min(from + 1, pages - 1);
        if (n == "PrevPage") return std::max(from - 1, 0);
        if (n == "FirstPage") return 0;
        if (n == "LastPage") return pages - 1;
    }
    return -1;
}

void collectOutline(PopplerDocument* doc, PopplerIndexIter* iter, int depth, int pages, std::vector<OutlineItem>& out) {
    do {
        PopplerAction* a = poppler_index_iter_get_action(iter);
        if (a) {
            const int page = pageOfAction(doc, a, 0, pages);
            if (page >= 0 && a->any.title && out.size() < 5000) out.push_back({a->any.title, page, depth});
            poppler_action_free(a);
        }
        if (PopplerIndexIter* child = poppler_index_iter_get_child(iter)) {
            if (depth < 8) collectOutline(doc, child, depth + 1, pages, out);
            poppler_index_iter_free(child);
        }
    } while (poppler_index_iter_next(iter) && out.size() < 5000);
}

// Opens a document in a thread (a long one takes a moment to read): the result waits in g.loaded for the loop.
void startLoad(const std::string& path, const std::string& password) {
    const uint64_t serial = g.docSerial.load() + 1;
    g.loading = true;
    g.dirty = true;
    std::thread([path, password, serial] {
        Loaded out;
        out.serial = serial;
        out.path = path;
        GError* err = nullptr;
        gchar* uri = g_filename_to_uri(path.c_str(), nullptr, nullptr);
        out.doc = uri ? poppler_document_new_from_file(uri, password.empty() ? nullptr : password.c_str(), &err) : nullptr;
        g_free(uri);
        if (!out.doc) {
            out.encrypted = err && err->code == POPPLER_ERROR_ENCRYPTED;
            out.error = out.encrypted ? i18n::tr("This document is locked with a password") : i18n::tr("This file is not a document that can be shown");
            if (err) g_error_free(err);
        } else {
            const int n = poppler_document_get_n_pages(out.doc);
            for (int i = 0; i < n; i++) {
                PopplerPage* page = poppler_document_get_page(out.doc, i);
                double w = 612, h = 792;
                if (page) { poppler_page_get_size(page, &w, &h); g_object_unref(page); }
                out.sizes.push_back({w, h});
            }
            if (n == 0) { g_object_unref(out.doc); out.doc = nullptr; out.error = i18n::tr("This document has no pages"); }
            else {
                if (gchar* t = poppler_document_get_title(out.doc)) { out.title = t; g_free(t); }
                if (PopplerIndexIter* iter = poppler_index_iter_new(out.doc)) {
                    collectOutline(out.doc, iter, 0, n, out.outline);
                    poppler_index_iter_free(iter);
                }
            }
        }
        {
            std::lock_guard<std::mutex> lock(g.loadedMutex);
            g.loaded.push_back(std::move(out));
        }
        wake();
    }).detach();
}

// ---- drawing a page (in the thread) ------------------------------------------------------------------------------------------------------
cairo_surface_t* renderPage(const Want& w) {
    std::unique_lock<std::mutex> lock(g.docMutex);
    if (!g.doc || w.doc != g.docSerial.load()) return nullptr;
    PopplerPage* page = poppler_document_get_page(g.doc, w.page);
    if (!page) return nullptr;
    double pw = 0, ph = 0;
    poppler_page_get_size(page, &pw, &ph);
    double s = w.scale;
    const pv::Size t = pv::turned({pw, ph}, w.rot);
    if (t.w * s * t.h * s > 80e6) s = std::sqrt(80e6 / (t.w * t.h));  // (a poster at a big zoom: not more than this in memory)
    const int iw = std::max(1, static_cast<int>(std::lround(t.w * s))), ih = std::max(1, static_cast<int>(std::lround(t.h * s)));
    cairo_surface_t* img = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, iw, ih);
    if (cairo_surface_status(img) != CAIRO_STATUS_SUCCESS) { cairo_surface_destroy(img); g_object_unref(page); return nullptr; }
    cairo_t* cr = cairo_create(img);
    cairo_set_source_rgb(cr, 1, 1, 1);
    cairo_paint(cr);
    switch (w.rot & 3) {
        case 1: cairo_translate(cr, ph * s, 0); cairo_rotate(cr, M_PI / 2); break;
        case 2: cairo_translate(cr, pw * s, ph * s); cairo_rotate(cr, M_PI); break;
        case 3: cairo_translate(cr, 0, pw * s); cairo_rotate(cr, -M_PI / 2); break;
        default: break;
    }
    cairo_scale(cr, s, s);
    poppler_page_render(page, cr);
    cairo_destroy(cr);
    g_object_unref(page);
    lock.unlock();
    if (w.pageColor != PageColor::Light) {
        cairo_surface_flush(img);
        auto* data = cairo_image_surface_get_data(img);
        const int stride = cairo_image_surface_get_stride(img);
        for (int y = 0; y < ih; ++y) {
            auto* pixels = reinterpret_cast<uint32_t*>(data + static_cast<size_t>(y) * stride);
            for (int x = 0; x < iw; ++x) {
                const uint32_t rgb = pixels[x];
                if (w.pageColor == PageColor::Invert) {
                    pixels[x] = rgb ^ 0x00ffffff;
                    continue;
                }
                const int r = (rgb >> 16) & 255, g = (rgb >> 8) & 255, b = rgb & 255;
                const int luma = (54 * r + 183 * g + 19 * b + 128) >> 8;
                const int target = 255 - luma;
                const auto channel = [&](int value) -> uint32_t {
                    if (w.pageColor == PageColor::Grayscale) return target;
                    return std::clamp(value + target - luma, 0, 255);
                };
                pixels[x] = 0xff000000 | (channel(r) << 16) | (channel(g) << 8) | channel(b);
            }
        }
        cairo_surface_mark_dirty(img);
    }
    return img;
}

void workerLoop() {
    for (;;) {
        Want w;
        {
            std::unique_lock<std::mutex> lock(g.workMutex);
            g.workCv.wait(lock, [] { return g.quitWork || !g.wanted.empty(); });
            if (g.quitWork) return;
            w = g.wanted.front();
            g.wanted.erase(g.wanted.begin());
        }
        cairo_surface_t* s = renderPage(w);
        {
            std::lock_guard<std::mutex> lock(g.doneMutex);
            g.done.push_back({w, s});
        }
        wake();
    }
}

// What the window needs drawn now, nearest first. New requests go to the front of the queue; what is no longer needed leaves it.
void requestPages(const std::vector<Want>& desired) {
    std::vector<Want> fresh;
    for (const Want& d : desired) {
        const bool known = std::any_of(g.pending.begin(), g.pending.end(), [&](const Want& p) { return sameWant(p, d); });
        if (!known) fresh.push_back(d);
    }
    std::lock_guard<std::mutex> lock(g.workMutex);
    // leave the queue what is still wanted, then put the new ones before it
    std::vector<Want> keep;
    for (const Want& q : g.wanted) if (std::any_of(desired.begin(), desired.end(), [&](const Want& d) { return sameWant(q, d); })) keep.push_back(q);
    const bool changed = !fresh.empty() || keep.size() != g.wanted.size();
    if (!changed) return;
    g.wanted = fresh;
    g.wanted.insert(g.wanted.end(), keep.begin(), keep.end());
    // pending is what is queued or being drawn: forget the cancelled ones
    std::vector<Want> pend;
    for (const Want& p : g.pending) if (std::any_of(desired.begin(), desired.end(), [&](const Want& d) { return sameWant(p, d); })) pend.push_back(p);
    pend.insert(pend.end(), fresh.begin(), fresh.end());
    g.pending = pend;
    g.workCv.notify_one();
}

// ---- the links of a page -----------------------------------------------------------------------------------------------------------------
const std::vector<LinkArea>& linksOf(int page) {
    auto it = g.links.find(page);
    if (it != g.links.end()) return it->second;
    std::vector<LinkArea> out;
    {
        std::lock_guard<std::mutex> lock(g.docMutex);
        if (g.doc) if (PopplerPage* p = poppler_document_get_page(g.doc, page)) {
            double pw = 0, ph = 0;
            poppler_page_get_size(p, &pw, &ph);
            GList* list = poppler_page_get_link_mapping(p);
            const int pages = static_cast<int>(g.sizes.size());
            for (GList* l = list; l; l = l->next) {
                auto* m = static_cast<PopplerLinkMapping*>(l->data);
                LinkArea a;
                a.r = {m->area.x1, ph - m->area.y2, m->area.x2 - m->area.x1, m->area.y2 - m->area.y1};  // (the document counts from the bottom)
                if (m->action && m->action->type == POPPLER_ACTION_URI && m->action->uri.uri) a.uri = m->action->uri.uri;
                else a.page = pageOfAction(g.doc, m->action, page, pages);
                if (a.page >= 0 || !a.uri.empty()) out.push_back(a);
            }
            poppler_page_free_link_mapping(list);
            g_object_unref(p);
        }
    }
    return g.links[page] = std::move(out);
}

// ---- searching ---------------------------------------------------------------------------------------------------------------------------
std::atomic<uint64_t> g_searchDone{0};

void startSearch(const std::string& text) {
    const uint64_t serial = ++g.searchSerial;
    {
        std::lock_guard<std::mutex> lock(g.searchMutex);
        g.found.clear();
    }
    g.matchCur = -1;
    g.searchText = text;
    g.searching = !text.empty() && g.doc;
    g.dirty = true;
    if (!g.searching) return;
    const bool matchCase = g.matchCase;
    const uint64_t docSerial = g.docSerial.load();
    const int pages = static_cast<int>(g.sizes.size());
    std::thread([text, matchCase, serial, docSerial, pages] {
        for (int i = 0; i < pages; i++) {
            if (serial != g.searchSerial.load()) return;
            std::vector<pv::Box> boxes;
            {
                std::lock_guard<std::mutex> lock(g.docMutex);
                if (!g.doc || docSerial != g.docSerial.load()) return;
                PopplerPage* p = poppler_document_get_page(g.doc, i);
                if (p) {
                    double pw = 0, ph = 0;
                    poppler_page_get_size(p, &pw, &ph);
                    GList* list = poppler_page_find_text_with_options(p, text.c_str(), matchCase ? POPPLER_FIND_CASE_SENSITIVE : POPPLER_FIND_DEFAULT);
                    for (GList* l = list; l; l = l->next) {
                        auto* r = static_cast<PopplerRectangle*>(l->data);
                        boxes.push_back({r->x1, ph - r->y2, r->x2 - r->x1, r->y2 - r->y1});
                    }
                    g_list_free_full(list, reinterpret_cast<GDestroyNotify>(poppler_rectangle_free));
                    g_object_unref(p);
                }
            }
            if (!boxes.empty()) {
                std::lock_guard<std::mutex> lock(g.searchMutex);
                if (serial == g.searchSerial.load()) g.found[i] = std::move(boxes);
                wake();
            }
        }
        g_searchDone = serial;
        wake();
    }).detach();
}

int matchTotal() {
    std::lock_guard<std::mutex> lock(g.searchMutex);
    int n = 0;
    for (const auto& [page, boxes] : g.found) n += static_cast<int>(boxes.size());
    return n;
}
// The page and the place in the page of match number `index`.
bool matchAt(int index, int& page, pv::Box& box) {
    std::lock_guard<std::mutex> lock(g.searchMutex);
    for (const auto& [p, boxes] : g.found) {
        if (index < static_cast<int>(boxes.size())) { page = p; box = boxes[static_cast<size_t>(index)]; return true; }
        index -= static_cast<int>(boxes.size());
    }
    return false;
}
std::vector<pv::Box> matchesOf(int page) {
    std::lock_guard<std::mutex> lock(g.searchMutex);
    const auto it = g.found.find(page);
    return it == g.found.end() ? std::vector<pv::Box>() : it->second;
}
// The number of the first match that is on `page` or after it.
int firstMatchFrom(int page) {
    std::lock_guard<std::mutex> lock(g.searchMutex);
    int n = 0;
    for (const auto& [p, boxes] : g.found) {
        if (p >= page) return n;
        n += static_cast<int>(boxes.size());
    }
    return -1;
}

// ---- the selected text -------------------------------------------------------------------------------------------------------------------
PopplerSelectionStyle popplerStyle() { return g.selStyle == Style::Word ? POPPLER_SELECTION_WORD : g.selStyle == Style::Line ? POPPLER_SELECTION_LINE : POPPLER_SELECTION_GLYPH; }

// The two ends of the selection in reading order.
void orderedSelection(Spot& a, Spot& b) {
    a = g.selA;
    b = g.selB;
    const bool sameLine = a.page == b.page && std::fabs(a.p.y - b.p.y) < 8;
    if (a.page > b.page || (a.page == b.page && (sameLine ? a.p.x > b.p.x : a.p.y > b.p.y))) std::swap(a, b);
}
// The part of `page` that is selected, as the rectangle poppler wants.
PopplerRectangle selectionRect(int page, const Spot& a, const Spot& b) {
    const pv::Size sz = g.sizes[static_cast<size_t>(page)];
    PopplerRectangle r{0, 0, sz.w, sz.h};
    if (page == a.page) { r.x1 = a.p.x; r.y1 = a.p.y; }
    if (page == b.page) { r.x2 = b.p.x; r.y2 = b.p.y; }
    return r;
}
PopplerRectangle areaSelection() {
    const auto a = g.selA.p, b = g.selB.p;
    return {std::min(a.x, b.x), std::min(a.y, b.y), std::max(a.x, b.x), std::max(a.y, b.y)};
}
std::string selectionText() {
    if (!g.haveSelection || !g.doc) return "";
    Spot a, b;
    orderedSelection(a, b);
    std::string out;
    std::lock_guard<std::mutex> lock(g.docMutex);
    for (int page = a.page; page <= b.page && page < static_cast<int>(g.sizes.size()); page++) {
        PopplerPage* p = poppler_document_get_page(g.doc, page);
        if (!p) continue;
        const bool area = g.selection == Selection::Area;
        PopplerRectangle r = area ? areaSelection() : selectionRect(page, a, b);
        if (gchar* t = area ? poppler_page_get_text_for_area(p, &r) : poppler_page_get_selected_text(p, popplerStyle(), &r)) {
            if (!out.empty() && *t) out += '\n';
            out += t;
            g_free(t);
        }
        g_object_unref(p);
    }
    return out;
}
// What is selected on the pages in view, as boxes in points (a page that is not in view is not asked).
void rebuildSelection() {
    g.selRects.clear();
    g.selDirty = false;
    if (!g.haveSelection || !g.doc) return;
    if (g.selection == Selection::Area) {
        const auto r = areaSelection();
        g.selRects[g.selA.page] = {{r.x1, r.y1, r.x2 - r.x1, r.y2 - r.y1}};
        return;
    }
    Spot a, b;
    orderedSelection(a, b);
    std::lock_guard<std::mutex> lock(g.docMutex);
    for (int page = std::max(0, a.page); page <= b.page && page < static_cast<int>(g.sizes.size()); page++) {
        PopplerPage* p = poppler_document_get_page(g.doc, page);
        if (!p) continue;
        PopplerRectangle r = selectionRect(page, a, b);
        if (cairo_region_t* region = poppler_page_get_selected_region(p, 1.0, popplerStyle(), &r)) {
            std::vector<pv::Box> boxes;
            for (int i = 0; i < cairo_region_num_rectangles(region); i++) {
                cairo_rectangle_int_t ri;
                cairo_region_get_rectangle(region, i, &ri);
                boxes.push_back({double(ri.x), double(ri.y), double(ri.width), double(ri.height)});
            }
            cairo_region_destroy(region);
            if (!boxes.empty()) g.selRects[page] = std::move(boxes);
        }
        g_object_unref(p);
    }
}
