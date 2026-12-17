// Fil3s: the preview that the space bar opens on a file, like the quick look of macOS. Only what can be shown without trouble: pictures, videos (a frame),
// text and code, and PDFs (the first page). For anything else the space bar does nothing here. Included once by window.h, inside the anonymous namespace.
#pragma once

constexpr uint64_t kPreviewMaxPicture = 80ull * 1024 * 1024, kPreviewMaxText = 2ull * 1024 * 1024, kPreviewMaxPdf = 100ull * 1024 * 1024;

// 0: nothing to show; 1 picture, 2 video, 3 text, 4 PDF.
int previewKindOf(const Entry& e) {
    if (e.dir || !e.regular) return 0;
    switch (e.kind) {
        case Kind::Image: return e.size < kPreviewMaxPicture ? 1 : 0;
        case Kind::Video: return e.size > 0 && haveTool("ffmpeg") ? 2 : 0;
        case Kind::Text: case Kind::Code: return e.size > 0 && e.size <= kPreviewMaxText ? 3 : 0;
        case Kind::Pdf: return e.size < kPreviewMaxPdf && haveTool("pdftocairo") ? 4 : 0;
        default: return 0;
    }
}

cairo_surface_t* surfaceFromImageBytes(const std::string& bytes) {
    GdkPixbuf* pb = pixbufFromImageBytes(bytes);
    if (!pb) return nullptr;
    cairo_surface_t* surface = surfaceFromPixbuf(pb);
    g_object_unref(pb);
    return surface;
}

std::string humanSize(uint64_t bytes) {
    gchar* s = g_format_size(bytes);
    std::string out = s;
    g_free(s);
    return out;
}
std::string durationText(double seconds) {
    const long total = static_cast<long>(seconds + 0.5);
    char buf[32];
    if (total >= 3600) std::snprintf(buf, sizeof buf, "%ld:%02ld:%02ld", total / 3600, total / 60 % 60, total % 60);
    else std::snprintf(buf, sizeof buf, "%ld:%02ld", total / 60, total % 60);
    return buf;
}
// Valid UTF-8 without control characters (but tabs and line ends): what can be shown as text.
bool plainText(const std::string& s) {
    size_t i = 0;
    while (i < s.size()) {
        const unsigned char c = static_cast<unsigned char>(s[i]);
        if (c == 0 || (c < 32 && c != '\n' && c != '\r' && c != '\t' && c != '\f') || c == 127) return false;
        size_t n = c < 0x80 ? 1 : (c >> 5) == 6 ? 2 : (c >> 4) == 14 ? 3 : (c >> 3) == 30 ? 4 : 0;
        if (n == 0 || i + n > s.size()) return false;
        for (size_t k = 1; k < n; k++) if ((static_cast<unsigned char>(s[i + k]) & 0xC0) != 0x80) return false;
        i += n;
    }
    return true;
}

void previewWake() { const char c = 1; if (g_wakeFd >= 0 && write(g_wakeFd, &c, 1) < 0) {} }

void closePreview() {
    g.previewOpen = false;
    ++g.previewSerial;  // (what was being made is not wanted any more)
    if (g.previewImage) { cairo_surface_destroy(g.previewImage); g.previewImage = nullptr; }
    g.previewLines.clear();
    g.dirty = true;
}

// Shows the preview of the file at `viewIndex` of the pane (nothing happens when it has none).
bool openPreview(int viewIndex) {
    if (viewIndex < 0 || viewIndex >= static_cast<int>(pane().view.size())) return false;
    const Entry& e = entryAt(viewIndex);
    const int kind = previewKindOf(e);
    if (!kind) return false;
    const uint64_t serial = ++g.previewSerial;
    g.previewOpen = true;
    g.previewKind = kind;
    g.previewIndex = viewIndex;
    g.previewPath = e.path;
    g.previewName = e.name;
    g.previewMeta = entryType(e) + "  ·  " + humanSize(e.size);
    g.previewLoading = true;
    g.previewFailed = false;
    g.previewScroll = 0;
    if (g.previewImage) { cairo_surface_destroy(g.previewImage); g.previewImage = nullptr; }
    g.previewLines.clear();
    g.dirty = true;
    const std::string path = e.path, base = g.previewMeta;
    std::thread([serial, kind, path, base] {
        App::PreviewResult r;
        r.serial = serial;
        r.meta = base;
        if (kind == 1) {
            int w = 0, h = 0;
            if (gdk_pixbuf_get_file_info(path.c_str(), &w, &h) && double(w) * double(h) < 120e6) {
                GError* err = nullptr;
                GdkPixbuf* raw = gdk_pixbuf_new_from_file_at_scale(path.c_str(), 2000, 2000, TRUE, &err);
                if (err) g_error_free(err);
                if (raw) {
                    GdkPixbuf* pb = gdk_pixbuf_apply_embedded_orientation(raw);
                    g_object_unref(raw);
                    if (pb) { r.surface = surfaceFromPixbuf(pb); g_object_unref(pb); }
                    r.meta = std::to_string(w) + " × " + std::to_string(h) + "  ·  " + base;
                }
            }
            r.ok = r.surface != nullptr;
        } else if (kind == 2) {
            std::string png;
            for (const char* at : {"1", "0"}) {
                png = runPreviewTool({"ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-ss", at, "-i", path, "-frames:v", "1", "-vf", "scale='min(1400,iw)':-2",
                                      "-f", "image2pipe", "-vcodec", "png", "-"}, 9000, 40u << 20);
                if (!png.empty()) break;
            }
            r.surface = surfaceFromImageBytes(png);
            const std::string info = runPreviewTool({"ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0", "-show_entries", "format=duration:stream=width,height", "-of", "default=nw=1", path}, 6000, 64 * 1024);
            double duration = 0;
            int w = 0, h = 0;
            std::istringstream in(info);
            for (std::string line; std::getline(in, line);) {
                if (line.rfind("duration=", 0) == 0) duration = std::atof(line.c_str() + 9);
                else if (line.rfind("width=", 0) == 0) w = std::atoi(line.c_str() + 6);
                else if (line.rfind("height=", 0) == 0) h = std::atoi(line.c_str() + 7);
            }
            std::string extra;
            if (w > 0 && h > 0) extra += std::to_string(w) + " × " + std::to_string(h) + "  ·  ";
            if (duration > 0) extra += durationText(duration) + "  ·  ";
            r.meta = extra + base;
            r.ok = r.surface != nullptr;
        } else if (kind == 3) {
            std::ifstream f(path, std::ios::binary);
            std::string data(static_cast<size_t>(kPreviewMaxText), '\0');
            f.read(data.data(), static_cast<std::streamsize>(data.size()));
            data.resize(static_cast<size_t>(f.gcount()));
            if (plainText(data)) {
                std::string line;
                for (size_t i = 0; i <= data.size() && r.lines.size() < 1500; i++) {
                    const char c = i < data.size() ? data[i] : '\n';
                    if (c == '\n') { r.lines.push_back(std::move(line)); line.clear(); }
                    else if (c == '\r') {}
                    else if (c == '\t') line += "    ";
                    else if (line.size() < 500) line += c;
                }
                if (!r.lines.empty() && r.lines.back().empty()) r.lines.pop_back();
                r.meta = std::to_string(r.lines.size()) + " " + i18n::tr("lines") + "  ·  " + base;
            }
            r.ok = !r.lines.empty();
        } else if (kind == 4) {
            const std::string png = runPreviewTool({"pdftocairo", "-png", "-singlefile", "-f", "1", "-l", "1", "-scale-to", "1400", path, "-"}, 12000, 40u << 20);
            r.surface = surfaceFromImageBytes(png);
            r.ok = r.surface != nullptr;
        }
        { std::lock_guard<std::mutex> lock(g.previewMutex); g.previewDone.push_back(std::move(r)); }
        previewWake();
    }).detach();
    return true;
}

// From the loop: what the threads finished.
void applyPreviewResults() {
    std::vector<App::PreviewResult> done;
    { std::lock_guard<std::mutex> lock(g.previewMutex); done.swap(g.previewDone); }
    for (App::PreviewResult& r : done) {
        if (!g.previewOpen || r.serial != g.previewSerial) { if (r.surface) cairo_surface_destroy(r.surface); continue; }
        g.previewLoading = false;
        g.previewFailed = !r.ok;
        g.previewImage = r.surface;
        g.previewLines = std::move(r.lines);
        if (r.ok) g.previewMeta = r.meta;
        g.dirty = true;
    }
}

// Space on the file in focus; the file the preview is showing moves with the arrows.
bool spacePreview() {
    const Pane& p = pane();
    int index = p.cursor;
    if (p.selected.size() == 1)
        for (size_t i = 0; i < p.view.size(); i++) if (p.selected.count(entryAt(static_cast<int>(i)).path)) { index = static_cast<int>(i); break; }
    return openPreview(index);
}
void previewStep(int dir) {
    const int total = static_cast<int>(pane().view.size());
    for (int i = g.previewIndex + dir; i >= 0 && i < total; i += dir) {
        if (!previewKindOf(entryAt(i))) continue;  // (the ones without a preview are skipped)
        selectOnly(i);
        scrollToCursor();
        openPreview(i);
        return;
    }
}
void previewKey(xkb_keysym_t sym) {
    switch (sym) {
        case XKB_KEY_Escape: case XKB_KEY_space: closePreview(); break;
        case XKB_KEY_Left: previewStep(-1); break;
        case XKB_KEY_Right: previewStep(1); break;
        case XKB_KEY_Up: if (g.previewKind == 3 || g.previewKind == 0) g.previewScroll -= kPreviewLine * 3; else previewStep(-1); g.dirty = true; break;
        case XKB_KEY_Down: if (g.previewKind == 3) g.previewScroll += kPreviewLine * 3; else previewStep(1); g.dirty = true; break;
        case XKB_KEY_Page_Up: g.previewScroll -= 400; g.dirty = true; break;
        case XKB_KEY_Page_Down: g.previewScroll += 400; g.dirty = true; break;
        case XKB_KEY_Return: case XKB_KEY_KP_Enter: { const std::string path = g.previewPath; closePreview(); launchDetached("xdg-open", path.c_str()); break; }
        default: break;
    }
}
