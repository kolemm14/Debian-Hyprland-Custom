// Fil3s: drag and drop of files, the way every file manager does it. Included once by window.h, inside the anonymous namespace.
//   as the source: drag the selected items out of the window (to the other pane, to another Fil3s, to any program that takes files);
//   as the target: drop files from here or from another program on a folder, on a place of the sidebar, or on the folder shown.
// The files travel as a list of file:// addresses (text/uri-list); plain drops move them, Ctrl copies, Shift moves (the compositor says which).
#pragma once

constexpr uint32_t kDndCopy = WL_DATA_DEVICE_MANAGER_DND_ACTION_COPY, kDndMove = WL_DATA_DEVICE_MANAGER_DND_ACTION_MOVE;
const char* const kUriList = "text/uri-list";

std::string uriEncode(const std::string& path) {
    static const char* hex = "0123456789ABCDEF";
    std::string out = "file://";
    for (unsigned char c : path) {
        if (std::isalnum(c) || c == '-' || c == '.' || c == '_' || c == '~' || c == '/') out += static_cast<char>(c);
        else { out += '%'; out += hex[c >> 4]; out += hex[c & 15]; }
    }
    return out;
}
// A file:// address as a path; false for anything else (other schemes, a remote host, a relative path, a NUL).
bool uriDecode(const std::string& uri, std::string& out) {
    if (uri.rfind("file://", 0) != 0) return false;
    std::string rest = uri.substr(7);
    if (rest.rfind("localhost/", 0) == 0) rest = rest.substr(9);
    if (rest.empty() || rest[0] != '/') return false;
    out.clear();
    for (size_t i = 0; i < rest.size(); i++) {
        if (rest[i] == '%') {
            if (i + 2 >= rest.size() || !std::isxdigit(static_cast<unsigned char>(rest[i + 1])) || !std::isxdigit(static_cast<unsigned char>(rest[i + 2]))) return false;
            const int v = std::stoi(rest.substr(i + 1, 2), nullptr, 16);
            if (v == 0) return false;
            out += static_cast<char>(v);
            i += 2;
        } else out += rest[i];
    }
    return !out.empty() && out.size() < 4096;
}

// ---- the source -------------------------------------------------------------------------------------------------------------------------
void onIconBufferRelease(void*, wl_buffer* b) { wl_buffer_destroy(b); }
const wl_buffer_listener kIconBufferListener = {onIconBufferRelease};

// The little pill that follows the pointer: what is carried, and what dropping it will do.
void drawDragIcon() {
    if (!g.dragIcon) return;
    const std::string first = fs::path(g.dragPaths.empty() ? "" : g.dragPaths.front()).filename().string();
    std::string label = g.dragPaths.size() == 1 ? first : std::to_string(g.dragPaths.size()) + " " + i18n::tr("items");
    label += "  ·  " + std::string(g.dragAction == kDndCopy ? i18n::tr("Copy") : i18n::tr("Move"));
    const int margin = 14, pillW = static_cast<int>(std::clamp(textWidth(label, 14, true) + 36, 120.0, 380.0)), pillH = 38;
    hidpi::Frame f;
    if (!hidpi::begin(f, pillW + margin, pillH + margin, 1.0, "end4pC-fil3s-drag")) return;
    cairo_t* cr = mkcr(f.surface);
    cairo_set_operator(cr, CAIRO_OPERATOR_SOURCE);
    cairo_set_source_rgba(cr, 0, 0, 0, 0);
    cairo_paint(cr);
    cairo_set_operator(cr, CAIRO_OPERATOR_OVER);
    src(cr, color("secondary_container"), 0.97);
    rrect(cr, margin, margin, pillW, pillH, pillH / 2.0);
    cairo_fill(cr);
    text(cr, label, margin, margin + (pillH - 20) / 2.0, 14, true, color("on_secondary_container"), 1, pillW, 1);
    cairo_destroy(cr);
    wl_buffer* b = hidpi::buffer(f, g.shm);
    if (!b) return;
    wl_buffer_add_listener(b, &kIconBufferListener, nullptr);
    wl_surface_attach(g.dragIcon, b, 0, 0);
    wl_surface_damage(g.dragIcon, 0, 0, pillW + margin, pillH + margin);
    wl_surface_commit(g.dragIcon);
}

void endDrag() {
    if (g.dragSource) { wl_data_source_destroy(g.dragSource); g.dragSource = nullptr; }
    if (g.dragIcon) { wl_surface_destroy(g.dragIcon); g.dragIcon = nullptr; }
    g.dragPaths.clear();
    g.dragAction = kDndMove;
    g.dirty = true;
}

void onSourceTarget(void*, wl_data_source*, const char*) {}
void onSourceSend(void*, wl_data_source*, const char* mime, int32_t fd) {
    if (!std::strcmp(mime, kUriList)) {
        std::string data;
        for (const std::string& p : g.dragPaths) data += uriEncode(p) + "\r\n";
        for (size_t done = 0; done < data.size();) {
            const ssize_t n = write(fd, data.data() + done, data.size() - done);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) break;
            done += static_cast<size_t>(n);
        }
    }
    close(fd);
}
void onSourceCancelled(void*, wl_data_source*) { endDrag(); }
void onSourcePerformed(void*, wl_data_source*) {}
void onSourceFinished(void*, wl_data_source*) { endDrag(); }
void onSourceAction(void*, wl_data_source*, uint32_t action) { g.dragAction = action; drawDragIcon(); }
const wl_data_source_listener kSourceListener = {onSourceTarget, onSourceSend, onSourceCancelled, onSourcePerformed, onSourceFinished, onSourceAction};

void startDrag() {
    if (g.dragSource || !g.ddm || !g.dd || !g.buttonSerial) return;
    g.dragPaths = selectedPaths();
    g.dragPending = false;
    g.collapseOn = -1;
    if (g.dragPaths.empty()) return;
    g.dragSource = wl_data_device_manager_create_data_source(g.ddm);
    wl_data_source_add_listener(g.dragSource, &kSourceListener, nullptr);
    wl_data_source_offer(g.dragSource, kUriList);
    if (wl_data_source_get_version(g.dragSource) >= 3) wl_data_source_set_actions(g.dragSource, kDndCopy | kDndMove);
    g.dragIcon = wl_compositor_create_surface(g.compositor);
    g.dragAction = kDndMove;
    drawDragIcon();
    wl_data_device_start_drag(g.dd, g.dragSource, g.surface, g.dragIcon, g.buttonSerial);
    g.dirty = true;
}

// ---- the target -------------------------------------------------------------------------------------------------------------------------
bool isDragged(const std::string& path) { return std::find(g.dragPaths.begin(), g.dragPaths.end(), path) != g.dragPaths.end(); }

// What is under the pointer: a folder of the list, a place of the sidebar, or the folder the pane shows. Fills g.dndPane / dndItem / dndPlace / dndDest.
void dndLocate(double x, double y) {
    g.px = x; g.py = y;
    g.dndPane = -1; g.dndItem = -1; g.dndPlace = -1;
    g.dndDest.clear();
    for (auto it = g.hits.rbegin(); it != g.hits.rend(); ++it) {
        if (!it->r.contains(x, y)) continue;
        if (it->id == Item) {
            const int p = it->pane >= 0 ? it->pane : g.activePane;
            g.hitPane = p;
            const bool valid = it->arg >= 0 && it->arg < static_cast<int>(g.panes[p].view.size());
            const Entry* e = valid ? &entryAt(it->arg) : nullptr;
            g.hitPane = -1;
            g.dndPane = p;
            if (e && e->dir && !isDragged(e->path)) { g.dndItem = it->arg; g.dndDest = e->path; }
            else g.dndDest = g.panes[p].cwd;
            return;
        }
        if (it->id == PlaceRow && it->arg >= 0 && it->arg < static_cast<int>(g_sideRows.size())) {
            g.dndPlace = it->arg;
            g.dndDest = g_sideRows[static_cast<size_t>(it->arg)].path;
            return;
        }
        if (it->pane >= 0) { g.dndPane = it->pane; g.dndDest = g.panes[it->pane].cwd; return; }
    }
    if (!g.split) { g.dndPane = g.activePane; g.dndDest = g.panes[g.activePane].cwd; }
}
bool dndDestOk(const std::string& dest) {
    if (dest.empty() || dest == trashFiles() || dest.rfind(trashFiles() + "/", 0) == 0) return false;
    std::error_code ec;
    return fs::is_directory(dest, ec) && access(dest.c_str(), W_OK) == 0;
}

void dndAnswer() {
    if (!g.dndOffer) return;
    const auto it = g.offers.find(g.dndOffer);
    g.dndOk = it != g.offers.end() && it->second.mimes.count(kUriList) && dndDestOk(g.dndDest);
    wl_data_offer_accept(g.dndOffer, g.dndSerial, g.dndOk ? kUriList : nullptr);
    if (wl_data_offer_get_version(g.dndOffer) >= 3) wl_data_offer_set_actions(g.dndOffer, kDndCopy | kDndMove, kDndMove);
    g.dirty = true;
}

void dndForget(bool destroyOffer) {
    if (destroyOffer && g.dndOffer) { g.offers.erase(g.dndOffer); wl_data_offer_destroy(g.dndOffer); }
    g.dndOffer = nullptr;
    g.dndActive = g.dndOk = false;
    g.dndPane = g.dndItem = g.dndPlace = -1;
    g.dndDest.clear();
    g.dirty = true;
}

// Does what was dropped: moves or copies the files into `dest` (the worker shows the progress and handles the names that already exist).
void performDrop(const std::vector<std::string>& given, const std::string& dest, uint32_t action) {  // (Ctrl or Shift choose copy or move when the compositor lets them; otherwise it moves inside a drive and copies to another one)
    std::vector<std::string> paths;
    std::error_code ec;
    const std::string destSlash = dest + "/";
    for (const std::string& p : given) {
        if (p.empty() || p[0] != '/' || p == "/") continue;
        if (!fs::exists(fs::symlink_status(p, ec)) || ec) { ec.clear(); continue; }  // (gone)
        if (action == kDndMove && fs::path(p).parent_path() == fs::path(dest)) continue;           // already there
        if (p == dest || destSlash.rfind(p + "/", 0) == 0) continue;                                // a folder into itself
        if (std::find(paths.begin(), paths.end(), p) == paths.end()) paths.push_back(p);
    }
    if (paths.empty() || !dndDestOk(dest)) { say(i18n::tr("Nothing to drop here")); return; }
    if (action == kDndMove) {
        struct stat from{}, to{};
        if (stat(paths.front().c_str(), &from) == 0 && stat(dest.c_str(), &to) == 0 && from.st_dev != to.st_dev) action = kDndCopy;  // another drive: copy, do not take it away
    }
    g.worker.submit({action == kDndMove ? Op::Move : Op::Copy, paths, dest, {}});
}

void finishOffer(wl_data_offer* offer, uint32_t action) {
    if ((action == kDndCopy || action == kDndMove) && wl_data_offer_get_version(offer) >= 3) wl_data_offer_finish(offer);
    g.offers.erase(offer);
    wl_data_offer_destroy(offer);
}

void dndReadDone() {
    std::vector<std::string> paths;
    std::istringstream in(g.dndBuf);
    for (std::string line; std::getline(in, line);) {
        while (!line.empty() && (line.back() == '\r' || line.back() == ' ')) line.pop_back();
        std::string path;
        if (!line.empty() && line[0] != '#' && uriDecode(line, path) && paths.size() < 5000) paths.push_back(path);
    }
    close(g.dndReadFd);
    g.dndReadFd = -1;
    g.dndBuf.clear();
    performDrop(paths, g.dndReadDest, g.dndReadAction);
    if (g.dndReadOffer) finishOffer(g.dndReadOffer, g.dndReadAction);
    g.dndReadOffer = nullptr;
    dndForget(false);
}
// Called by the loop when the address list sent by another program can be read.
void dndReadReady() {
    char buf[4096];
    while (true) {
        const ssize_t n = read(g.dndReadFd, buf, sizeof buf);
        if (n > 0) {
            if (g.dndBuf.size() + static_cast<size_t>(n) > (1u << 20)) { g.dndBuf.clear(); dndReadDone(); return; }  // (too much: nothing is taken)
            g.dndBuf.append(buf, static_cast<size_t>(n));
            continue;
        }
        if (n < 0 && (errno == EAGAIN || errno == EINTR)) return;
        break;  // the end (or an error): what came is what there is
    }
    dndReadDone();
}

void onOfferMime(void*, wl_data_offer* o, const char* mime) { g.offers[o].mimes.insert(mime); }
void onOfferSourceActions(void*, wl_data_offer* o, uint32_t actions) { g.offers[o].actions = actions; }
void onOfferAction(void*, wl_data_offer*, uint32_t action) { g.dndAction = action; g.dirty = true; }
const wl_data_offer_listener kOfferListener = {onOfferMime, onOfferSourceActions, onOfferAction};

void onDataOffer(void*, wl_data_device*, wl_data_offer* o) { g.offers[o]; wl_data_offer_add_listener(o, &kOfferListener, nullptr); }
void onDndEnter(void*, wl_data_device*, uint32_t serial, wl_surface*, wl_fixed_t x, wl_fixed_t y, wl_data_offer* o) {
    if (!o) return;
    if (g.dndReadFd >= 0) return;
    if (o != g.dndOffer) g.dndAction = 0;  // (a second enter with the same offer keeps what was agreed)
    g.dndOffer = o;
    g.dndSerial = serial;
    g.dndActive = true;
    dndLocate(wl_fixed_to_double(x), wl_fixed_to_double(y));
    dndAnswer();
}
void onDndLeave(void*, wl_data_device*) { if (g.dndReadFd < 0) dndForget(true); }
void onDndMotion(void*, wl_data_device*, uint32_t, wl_fixed_t x, wl_fixed_t y) {
    if (!g.dndOffer || g.dndReadFd >= 0) return;
    dndLocate(wl_fixed_to_double(x), wl_fixed_to_double(y));
    dndAnswer();
}
void onDndDrop(void*, wl_data_device*) {
    wl_data_offer* offer = g.dndOffer;
    if (!offer || !g.dndOk || g.dndDest.empty() || g.dndReadFd >= 0) { dndForget(true); return; }
    // What the compositor settled on (Ctrl copies, Shift moves). If it has not said yet, a drop moves when the source allows it (it is what a plain drop means).
    const auto info = g.offers.find(offer);
    const bool sourceMoves = info != g.offers.end() && (info->second.actions & kDndMove);
    const uint32_t action = g.dndAction == kDndCopy ? kDndCopy : g.dndAction == kDndMove ? kDndMove : sourceMoves ? kDndMove : kDndCopy;
    if (g.dragSource) {  // our own files: no need to ask for them
        const std::vector<std::string> paths = g.dragPaths;
        const std::string dest = g.dndDest;
        performDrop(paths, dest, action);
        finishOffer(offer, g.dndAction);
        dndForget(false);
        return;
    }
    int fds[2];
    if (pipe2(fds, O_CLOEXEC) != 0) { dndForget(true); return; }
    wl_data_offer_receive(offer, kUriList, fds[1]);
    close(fds[1]);
    fcntl(fds[0], F_SETFL, fcntl(fds[0], F_GETFL) | O_NONBLOCK);
    g.dndReadFd = fds[0];
    g.dndReadOffer = offer;
    g.dndReadDest = g.dndDest;
    g.dndReadAction = action;
    g.dndReadAt = Clock::now();
    g.dndBuf.clear();
    g.dndActive = false;
    wl_display_flush(g.display);
}
void onDndSelection(void*, wl_data_device*, wl_data_offer* o) { if (o) { g.offers.erase(o); wl_data_offer_destroy(o); } }  // (the clipboard of other programs: not used here)
const wl_data_device_listener kDataDeviceListener = {onDataOffer, onDndEnter, onDndLeave, onDndMotion, onDndDrop, onDndSelection};
