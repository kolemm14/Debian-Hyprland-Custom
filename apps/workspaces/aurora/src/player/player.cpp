// Play3r: the music player of the shell. A window of its own (a separate program, like the Tools window) that plays your music with the
// engine of src/player/engine.cpp, shows the cover, the synced lyrics and the queue, and looks like the rest of the shell.
//   end4pC-play3r [files or folders...]     without arguments it opens ~/Music paused
#include <cairo.h>
#include <fcntl.h>
#include <gdk-pixbuf/gdk-pixbuf.h>
#include <librsvg/rsvg.h>
#include <pango/pangocairo.h>
#include <poll.h>
#include <sys/file.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <wayland-client.h>
#include <xkbcommon/xkbcommon-keysyms.h>
#include <xkbcommon/xkbcommon.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <csignal>
#include <cstring>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <map>
#include <memory>
#include <mutex>
#include <random>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include "../elastic.h"
#include "../hidpi.h"
#include "../i18n.h"
#include "../shellfont.h"
#include "engine.h"
#include "mpris.h"
#include "queueedit.h"
#include "cursor-shape-v1-client-protocol.h"
#include "xdg-shell-client-protocol.h"

namespace {
using Clock = std::chrono::steady_clock;

#include "../gui/draw.h"
#include "shapemenu.h"
#include "library.h"
#include "downloads.h"

struct Field {
    std::string s;
    size_t cur = 0;
};

constexpr int kDefaultW = 1000, kDefaultH = 640, kMinW = 820, kMinH = 520;
// kPad: the padding inside the cards. kEdge, kGap and kTop: the margin of the window, the space between the cards and where they start: the same as in Fil3s.
constexpr double kDragEdge = 36, kDragScroll = 10;  // dragging a song: the strip at the edge of the list that scrolls it, and how much per turn of the loop
constexpr double kPad = 24, kRadius = 36, kLeftW = 400, kEdge = 16, kGap = 12, kTop = 72;

enum Id { None, BtnOpen, BtnClose, TabLyrics, TabQueue, TabPlaylists, BtnShuffle, BtnPrev, BtnPlay, BtnNext, BtnRepeat, Progress, VolumeBar, QueueRow, LyricRow, SearchField, SearchClear, NameField, SaveList, PlaylistRow, PlaylistDelete, TabFavorites, ScrollThumb, SongRow, SongFav, SongRemove, ListBack, PlayAll, MenuItem, MenuBg, QueueFav, QueueRemove, QueueGrip, UpNext, BtnLyricStyle, ShapeTile, ShapeMenuBg, LyStyleItem, LyStyleMenuBg, TabDownloads, DlUrl, DlUrlClear, DlAdd, DlFormat, DlQuality, DlFolder, DlCancel, DlRetry, DlPlay, DlClear, DlCopy };
struct Hit { Rect r; int id, arg; };
#include "../gui/pageslide.h"
enum class Drag { None, Seek, Volume, Reorder };

struct Buffer {
    hidpi::Frame frame;
    wl_buffer* buffer = nullptr;
    bool busy = false;
    void clear() {
        if (buffer) wl_buffer_destroy(buffer);
        hidpi::abandon(frame);
        buffer = nullptr;
        busy = false;
    }
};

struct App {
    wl_display* display = nullptr;
    wl_registry* registry = nullptr;
    wl_compositor* compositor = nullptr;
    wl_shm* shm = nullptr;
    wl_seat* seat = nullptr;
    wl_pointer* pointer = nullptr;
    wl_keyboard* keyboard = nullptr;
    xdg_wm_base* wm = nullptr;
    wp_viewporter* viewporter = nullptr;
    wp_fractional_scale_manager_v1* fscaleMgr = nullptr;
    wp_cursor_shape_manager_v1* cursorMgr = nullptr;
    wp_cursor_shape_device_v1* cursorDev = nullptr;
    uint32_t enterSerial = 0;
    int cursorShape = -1;
    wl_surface* surface = nullptr;
    xdg_surface* xsurface = nullptr;
    xdg_toplevel* toplevel = nullptr;
    wl_callback* frameCallback = nullptr;
    hidpi::SurfaceScale scale;
    Buffer buffers[3];
    int width = kDefaultW, height = kDefaultH;
    bool configured = false, running = true, dirty = true;

    xkb_context* xkbCtx = nullptr;
    xkb_keymap* xkbMap = nullptr;
    xkb_state* xkbState = nullptr;
    int kbRate = 25, kbDelay = 500;
    uint32_t repeatKey = 0;
    Clock::time_point repeatAt;

    double px = 0, py = 0;
    bool inside = false;
    int hoverId = None, hoverArg = 0;
    std::vector<Hit> hits;

    // The music.
    std::unique_ptr<player::Engine> engine;
    std::vector<Track> queue;
    int current = -1;
    std::vector<int> history;  // the tracks played before, for Previous when shuffling
    std::vector<std::string> context;    // the list being played (the favorites, a playlist): Next, Previous and the end of a song follow it; empty: the queue
    std::vector<std::string> favorites;  // the files that have a heart, in the order they got it (kept in play3r/favorites.m3u)
    int dragFrom = -1, dragTo = -1;      // the row being dragged to another place of the queue, and the place it would land
    Rect queueArea;                      // where the rows of the queue are drawn (set when the window is drawn)
    std::map<std::string, player::TrackInfo> tags;  // the tags of the songs shown in a list that are not in the queue (read once, when first drawn)
    std::string openList, openName;      // the playlist whose songs the Playlists tab shows (empty: the list of playlists)
    std::vector<std::string> openSongs;
    struct ScrollBar { Rect track; double top = 0, height = 0; };
    ScrollBar bars[4];                   // the scroll mark of the queue, of the playlists, of the other song lists and of the downloads (where they were drawn)
    int scrollDrag = 0;                  // 1 + the one being dragged, 0 none
    double scrollGrab = 0;               // where on the mark the pointer took it
    Elastic listBand;                    // the scroll of the songs of the Favorites tab and of an open playlist
    double listPos = 0, listMax = 0;
    struct MenuEntry { std::string name, file; bool has = false; };
    bool songMenu = false, songMenuBusy = false;  // the menu of a right click on a song: which playlist to add it to
    std::string songMenuPath;
    std::vector<MenuEntry> songMenuItems;
    double songMenuX = 0, songMenuY = 0, songMenuScroll = 0;
    Clock::time_point songMenuOpened = Clock::now(), songMenuScrolled = Clock::now() - std::chrono::seconds(10);
    std::mt19937 rng{std::random_device{}()};
    Saved saved;
    cairo_surface_t* cover = nullptr;
    cairo_surface_t* coverShaped = nullptr;  // the cover cut to its shape at the size it is drawn
    cairo_surface_t* coverShapedFor = nullptr;
    int coverShapedPx = 0;
    int tab = 1;  // 0 lyrics, 1 queue, 2 playlists (it opens on the queue)
    int focus = 0;  // the text field that has the keyboard: 0 none, 1 search, 2 name of a playlist, 3 link to download
    Field search, plName;
    std::vector<int> view;  // the rows of the queue that pass the search, in order
    int nextIndex = -1;     // the song that comes next (chosen once per song, so "Up next" and Next agree even when shuffling)
    int selPos = 0;         // the row of the view that Enter plays (moved with the arrows while searching)
    bool viewDirty = true;
    std::vector<PlaylistInfo> playlists;
    bool playlistsDirty = true;
    double plPos = 0, plMax = 0;
    Elastic plBand;
    Field dlUrl;                         // the link typed or pasted in the Downloader tab
    Elastic dlBand;
    double dlPos = 0, dlMax = 0;
    std::string dlNote;                  // what is wrong with the link (shown above the list)
    bool dlMissing = false;              // yt-dlp is not installed (checked when the tab opens and when a link is added)
    std::string plNote;
    bool caretOn = true;
    Clock::time_point caretReset = Clock::now();
    Drag drag = Drag::None;
    double dragFrac = 0;
    uint64_t lyricsSeen = 0;
    std::vector<LyricLine> lyrics;
    std::string lyricsStatus = "idle";
    double lyScroll = 0, lyHeightsWidth = 0, lyPillY = 0, lyPillH = 0, tabHx = 0, tabHw = 0;
    bool shapeMenu = false, shapeMenuBusy = false, morphing = false;  // the menu of the shape of the cover; the cover is changing shape
    double shapeMenuX = 0, shapeMenuY = 0;
    Clock::time_point shapeMenuOpened = Clock::now(), morphStart = Clock::now();
    std::string morphFrom;
    Rect coverRect;
    std::string lyTitle, lyArtist;
    double lyDuration = 0;
    bool lyPending = false;  // the lyrics of this track were not asked for yet
    bool styleMenu = false;  // the drop-down of the look of the lyrics is open
    PageSlide slide;       // the change of tab (the content slides and fades like the pages of the Tools window)
    bool tabBusy = false;  // the highlight of the tabs is gliding
    std::vector<double> lyHeights;
    Elastic queueBand;
    double queuePos = 0, queueMax = 0;
    bool queueToCurrent = false;
    Clock::time_point start = Clock::now(), lastTick = Clock::now();
    double shownPosition = 0;
    Rect bar;               // where the progress is (set when the window is drawn)
    bool barHot = false;
    int timeDrawn = -1;     // the second shown in the time label
    bool lyBusy = false;    // the lyrics are still gliding to their place
    int lyCurrentDrawn = -2;
    bool waveDirty = false; // only the progress changed: it can be drawn over the saved picture of the rest
    std::vector<unsigned char> base;
    int baseW = 0, baseH = 0;
    double baseScale = 0;
    Clock::time_point lastRender = Clock::now(), lastWave = Clock::now();
} g;

mpris::Service g_mpris;
std::string g_artUrl;
uint64_t g_trackSerial = 0;


std::string fmtTime(double s) {
    const int t = std::max(0, static_cast<int>(s));
    char b[16];
    std::snprintf(b, sizeof b, "%d:%02d", t / 60, t % 60);
    return b;
}
// The text of a queue row: the tags once the scanner got to the file, the name of the file until then.
player::TrackInfo trackInfo(int i) {
    player::TrackInfo info;
    if (i < 0 || i >= static_cast<int>(g.queue.size())) return info;
    const TagSlot slot = g_scanner.get(i);
    info.title = slot.done && !slot.title.empty() ? slot.title : std::filesystem::path(g.queue[static_cast<size_t>(i)].path).stem().string();
    info.artist = slot.artist;
    info.album = slot.album;
    info.duration = slot.duration;
    return info;
}

// ---- playing -------------------------------------------------------------------------------------------------------------------------
int pickNext();
int appendToQueue(const std::string& path);
void playIndex(int index, bool pushHistory = true, bool autoplay = true) {
    if (index < 0 || index >= static_cast<int>(g.queue.size())) return;
    if (pushHistory && g.current >= 0) g.history.push_back(g.current);
    if (g.history.size() > 200) g.history.erase(g.history.begin());
    // The cover and the tags of this file (the queue rows keep only the text).
    player::TrackInfo full = player::readTags(g.queue[static_cast<size_t>(index)].path);
    if (g.cover) { cairo_surface_destroy(g.cover); g.cover = nullptr; }
    if (g.coverShaped) { cairo_surface_destroy(g.coverShaped); g.coverShaped = nullptr; }
    g.cover = loadCover(g.queue[static_cast<size_t>(index)].path, full);
    g_artUrl = artFile(g.queue[static_cast<size_t>(index)].path, full, ++g_trackSerial);
    full.cover.clear();
    g_scanner.put(index, full);
    g.current = index;
    g.nextIndex = pickNext();
    if (!g.engine->open(g.queue[static_cast<size_t>(index)].path, autoplay)) {
        std::fprintf(stderr, "play3r: %s: %s\n", g.queue[static_cast<size_t>(index)].path.c_str(), g.engine->error().c_str());
    }
    // The lyrics are only asked for (and drawn, and animated) while their tab is open: tick() does it when the tab is shown.
    g.lyTitle = full.title;
    g.lyArtist = full.artist;
    g.lyDuration = g.engine->duration() > 0 ? g.engine->duration() : full.duration;
    g.lyPending = true;
    requestLyrics(g.lyTitle, g.lyArtist, g.lyDuration, false);
    g.lyrics.clear();
    g.lyricsStatus = "idle";
    g.lyScroll = 0;
    g.lyPillH = 0;
    g.queueToCurrent = true;
    g.dirty = true;
}
// Where the song that plays is in the list being played (-1: there is no such list, or it is not in it).
int contextPos() {
    if (g.context.empty() || g.current < 0 || g.current >= static_cast<int>(g.queue.size())) return -1;
    const auto it = std::find(g.context.begin(), g.context.end(), g.queue[static_cast<size_t>(g.current)].path);
    return it == g.context.end() ? -1 : static_cast<int>(it - g.context.begin());
}
int pickNext() {
    const int total = static_cast<int>(g.context.size()), at = contextPos();
    if (at >= 0) {  // playing a list: the next song is the next of that list (it joins the end of the queue when it was not there)
        int to;
        if (g.saved.shuffle && total > 1) { do to = static_cast<int>(g.rng() % total); while (to == at); }
        else if (at + 1 < total) to = at + 1;
        else if (g.saved.repeat == 1) to = 0;
        else return -1;
        return appendToQueue(g.context[static_cast<size_t>(to)]);
    }
    const int n = static_cast<int>(g.queue.size());
    if (n == 0) return -1;
    if (g.saved.shuffle && n > 1) {
        int i;
        do i = static_cast<int>(g.rng() % n); while (i == g.current);
        return i;
    }
    if (g.current + 1 < n) return g.current + 1;
    return g.saved.repeat == 1 ? 0 : -1;
}
void nextTrack() {
    const int i = g.nextIndex >= 0 && g.nextIndex < static_cast<int>(g.queue.size()) ? g.nextIndex : pickNext();
    if (i >= 0) playIndex(i);
    else { g.engine->stop(); g.dirty = true; }
}
void previousTrack() {
    if (g.engine->position() > 3 || g.queue.empty()) { g.engine->seek(0); return; }
    if (g.saved.shuffle && !g.history.empty()) { const int i = g.history.back(); g.history.pop_back(); playIndex(i, false); return; }
    if (const int at = contextPos(); at >= 0) {  // playing a list: the one before in that list
        if (at > 0) playIndex(appendToQueue(g.context[static_cast<size_t>(at - 1)]), false);
        else g.engine->seek(0);
        return;
    }
    if (g.current > 0) playIndex(g.current - 1, false);
    else g.engine->seek(0);
}
void togglePlay() {
    if (g.current < 0 && !g.queue.empty()) { playIndex(0); return; }
    if (g.engine->state() == player::State::Stopped) { if (g.current >= 0) playIndex(g.current, false); return; }
    g.engine->toggle();
    g.dirty = true;
}
void seekAbs(double seconds) {
    g.engine->seek(seconds);
    g_mpris.seeked(std::max(0.0, seconds));
    g.dirty = true;
}
std::string pathFromUri(const std::string& uri) {
    if (uri.rfind("file://", 0) != 0) return uri;
    std::string out;
    for (size_t i = 7; i < uri.size(); i++) {
        if (uri[i] == '%' && i + 2 < uri.size()) { out += static_cast<char>(std::strtol(uri.substr(i + 1, 2).c_str(), nullptr, 16)); i += 2; }
        else out += uri[i];
    }
    return out;
}
void openMusic(const std::vector<std::string>& inputs, bool autoplay);
mpris::State mprisState() {
    mpris::State s;
    const auto st = g.engine->state();
    s.status = st == player::State::Playing ? "Playing" : st == player::State::Paused ? "Paused" : "Stopped";
    s.hasTrack = g.current >= 0;
    s.trackId = g_trackSerial;
    if (s.hasTrack) {
        const player::TrackInfo info = trackInfo(g.current);
        s.title = info.title;
        s.artist = info.artist;
        s.album = info.album;
        s.url = "file://" + g.queue[static_cast<size_t>(g.current)].path;
        s.length = g.engine->duration() > 0 ? g.engine->duration() : info.duration;
        s.artUrl = g_artUrl;
    }
    s.position = g.engine->position();
    s.volume = std::min(1.0, static_cast<double>(g.engine->volume()));
    s.shuffle = g.saved.shuffle;
    s.loop = g.saved.repeat;
    s.canNext = !g.queue.empty();
    s.canPrevious = !g.queue.empty();
    return s;
}
mpris::Control mprisControl() {
    mpris::Control c;
    c.state = mprisState;
    c.play = [] { if (g.engine->state() == player::State::Playing) return; togglePlay(); };
    c.pause = [] { if (g.engine->state() == player::State::Playing) g.engine->pause(); g.dirty = true; };
    c.playPause = [] { togglePlay(); };
    c.stop = [] { g.engine->stop(); g.dirty = true; };
    c.next = [] { nextTrack(); };
    c.previous = [] { previousTrack(); };
    c.quit = [] { g.running = false; };
    c.seekBy = [](double d) { seekAbs(g.engine->position() + d); };
    c.seekTo = [](double s) { seekAbs(s); };
    c.setVolume = [](double v) { g.engine->setVolume(static_cast<float>(v)); g.saved.volume = g.engine->volume(); saveSaved(g.saved); g.dirty = true; };
    c.setShuffle = [](bool on) { g.saved.shuffle = on; saveSaved(g.saved); g.dirty = true; };
    c.setLoop = [](int l) { g.saved.repeat = std::clamp(l, 0, 2); saveSaved(g.saved); g.dirty = true; };
    c.openUri = [](const std::string& uri) { openMusic({pathFromUri(uri)}, true); };
    return c;
}

// ---- the search and the playlists ---------------------------------------------------------------------------------------------------------
std::string lowerAscii(std::string t) {
    for (char& c : t) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return t;
}
// The rows of the queue that contain every word of the search (in the title, the artist, the album or the file name).
void rebuildView() {
    g.view.clear();
    std::vector<std::string> words;
    {
        std::istringstream in(lowerAscii(g.search.s));
        for (std::string w; in >> w;) words.push_back(w);
    }
    for (int i = 0; i < static_cast<int>(g.queue.size()); i++) {
        if (!words.empty()) {
            const player::TrackInfo info = trackInfo(i);
            const std::string hay = lowerAscii(info.title + "\n" + info.artist + "\n" + info.album + "\n" + g.queue[static_cast<size_t>(i)].path.substr(g.queue[static_cast<size_t>(i)].path.rfind('/') + 1));
            bool all = true;
            for (const std::string& w : words) if (hay.find(w) == std::string::npos) { all = false; break; }
            if (!all) continue;
        }
        g.view.push_back(i);
    }
    g.viewDirty = false;
    g.selPos = 0;
}
void refreshPlaylists() { g.playlists = listPlaylists(); g.playlistsDirty = false; }
void saveQueueAsPlaylist() {
    const std::string name = cleanPlaylistName(g.plName.s);
    if (name.empty() || g.queue.empty()) return;
    std::vector<std::string> paths;
    for (const Track& t : g.queue) paths.push_back(t.path);
    g.plNote = writeM3u(playlistsDir() + "/" + name + ".m3u", paths) ? std::string(i18n::tr("Saved")) + ": " + name : i18n::tr("The playlist could not be saved");
    g.plName = {};
    g.focus = 0;
    refreshPlaylists();
    g.dirty = true;
}
void deletePlaylist(const std::string& path) {
    std::error_code ec;
    std::filesystem::remove(path, ec);
    if (g.openList == path) { g.openList.clear(); g.openSongs.clear(); }
    refreshPlaylists();
    g.dirty = true;
}

void setQueue(std::vector<Track> tracks, bool autoplay) {
    if (tracks.empty()) return;
    g.queue = std::move(tracks);
    g.context.clear();  // a folder or a playlist opened by hand: the queue is what plays
    g_scanner.set(g.queue);
    g.current = -1;
    g.history.clear();
    g.queuePos = 0;
    g.viewDirty = true;
    if (autoplay) playIndex(0, false);
    g.dirty = true;
}
void openMusic(const std::vector<std::string>& inputs, bool autoplay) { setQueue(collectTracks(inputs), autoplay); }
void saveLastQueue() {
    std::vector<std::string> paths;
    for (const Track& t : g.queue) paths.push_back(t.path);
    if (!paths.empty()) writeM3u(lastQueuePath(), paths);
    g.saved.current = g.current;
    saveSaved(g.saved);
}
// ---- editing the queue and the favorites ----------------------------------------------------------------------------------------------------
std::string favoritesPath() { return dataDir() + "/play3r/favorites.m3u"; }
bool isFavoriteAt(int i) { return i >= 0 && i < static_cast<int>(g.queue.size()) && queueedit::isFavorite(g.favorites, g.queue[static_cast<size_t>(i)].path); }
void toggleFavoriteAt(int i) {
    if (i < 0 || i >= static_cast<int>(g.queue.size())) return;
    queueedit::toggleFavorite(g.favorites, g.queue[static_cast<size_t>(i)].path);
    writeM3u(favoritesPath(), g.favorites);
    g.playlistsDirty = true;
    g.dirty = true;
}
// A song of the queue is taken out. When it is the one that plays, the one that was after it takes its place (and plays if the music was playing).
void removeFromQueue(int at) {
    const int n = static_cast<int>(g.queue.size());
    if (at < 0 || at >= n) return;
    const bool wasCurrent = at == g.current, wasPlaying = g.engine->state() == player::State::Playing;
    g.queue.erase(g.queue.begin() + at);
    g_scanner.erase(at);
    queueedit::remapErase(g.history, at);
    g.current = wasCurrent ? -1 : queueedit::afterErase(g.current, at);
    if (wasCurrent) {
        if (g.queue.empty()) g.engine->stop();
        else playIndex(std::min(at, n - 2), false, wasPlaying);
    } else g.nextIndex = pickNext();
    rebuildView();  // (not through viewDirty: that one scrolls the list back to the top)
    g.dirty = true;
}
void moveInQueue(int from, int to) {
    const int n = static_cast<int>(g.queue.size());
    if (from < 0 || from >= n || to < 0 || to >= n || from == to) return;
    queueedit::moveItem(g.queue, from, to);
    g_scanner.move(from, to);
    queueedit::remapMove(g.history, from, to);
    g.current = queueedit::afterMove(g.current, from, to);
    g.nextIndex = pickNext();
    rebuildView();
    g.dirty = true;
}

// ---- songs outside the queue: the Favorites tab, the playlists, the menu of a right click -------------------------------------------------------
// The tags of a song that is not (necessarily) in the queue.
const player::TrackInfo& tagsOf(const std::string& path) {
    auto it = g.tags.find(path);
    if (it == g.tags.end()) {
        player::TrackInfo info = player::readTags(path, false);
        if (info.title.empty()) info.title = std::filesystem::path(path).stem().string();
        it = g.tags.emplace(path, std::move(info)).first;
    }
    return it->second;
}
std::vector<std::string> existingSongs(const std::vector<std::string>& paths) {
    std::vector<std::string> out;
    for (const std::string& p : paths) { std::error_code ec; if (std::filesystem::is_regular_file(p, ec)) out.push_back(p); }
    return out;
}
// Plays a song of a list without touching the queue: it plays where it is, or goes to the end of the queue when it was not there. (A playlist or the
// favorites never take the queue away: the folder that was opened stays.)
int indexInQueue(const std::string& path) {
    for (size_t i = 0; i < g.queue.size(); i++) if (g.queue[i].path == path) return static_cast<int>(i);
    return -1;
}
int appendToQueue(const std::string& path) {
    const int at = indexInQueue(path);
    if (at >= 0) return at;
    g.queue.push_back({path});
    g_scanner.append(path);
    rebuildView();
    g.dirty = true;
    return static_cast<int>(g.queue.size()) - 1;
}
// Plays a song of a list, and goes on with that list (Next, Previous and the end of the song follow it, not the queue).
void playFromList(const std::vector<std::string>& list, const std::string& path) {
    g.context = list;
    playIndex(appendToQueue(path));
}
void playAllOf(const std::vector<std::string>& paths) {
    if (!paths.empty()) playFromList(paths, paths.front());
}

// ---- the Downloader tab ------------------------------------------------------------------------------------------------------------------------
std::string downloadDir() { return g.saved.downloadDir.empty() ? homeDir() + "/Music" : g.saved.downloadDir; }
void checkDownloader() { g.dlMissing = findInPath("yt-dlp").empty(); }
void addDownload() {
    const std::string url = download::trimmed(g.dlUrl.s);
    g.dlNote.clear();
    g.dirty = true;
    if (url.empty()) return;
    checkDownloader();
    if (!download::validUrl(url)) { g.dlNote = i18n::tr("That is not a link."); return; }
    if (g.dlMissing) return;
    g_downloads.add(url, downloadDir(), g.saved.downloadFormat, g.saved.downloadQuality);
    g.dlUrl = {};
}
// The songs that finished downloading go to the end of the queue.
void queueDownloaded() {
    for (const std::string& file : g_downloads.takeFinished()) appendToQueue(file);
    g.dirty = true;
}
// The text of the clipboard (wl-paste; it gives up after a second when nobody answers).
std::string clipboardText() {
    std::string out;
    if (FILE* f = popen("timeout 1 wl-paste --no-newline 2>/dev/null", "r")) {
        char buf[4096];
        size_t n;
        while (out.size() < 4096 && (n = fread(buf, 1, sizeof buf, f)) > 0) out.append(buf, n);
        pclose(f);
    }
    return out;
}
void pasteLink() {
    std::string t = clipboardText();
    t = download::trimmed(t.substr(0, t.find('\n')));
    t.erase(std::remove_if(t.begin(), t.end(), [](unsigned char c) { return c < 0x20 || c == 0x7f; }), t.end());
    if (t.empty()) return;
    g.dlUrl.cur = std::min(g.dlUrl.cur, g.dlUrl.s.size());
    g.dlUrl.s.insert(g.dlUrl.cur, t);
    g.dlUrl.cur += t.size();
    g.dlNote.clear();
}
// Puts a short text on the clipboard (wl-copy; it stays there after it leaves).
void copyText(const std::string& text) {
    if (FILE* f = popen("wl-copy 2>/dev/null", "w")) {
        fwrite(text.data(), 1, text.size(), f);
        pclose(f);
    }
}
std::string packageManager() {
    for (const char* m : {"pacman", "dnf", "apt"}) if (!findInPath(m).empty()) return m;
    return "";
}

// A playlist file, or the favorites, holds the song or not; the toggle adds it or takes it out. True when it holds it afterwards.
bool listHolds(const std::string& file, const std::string& song) {
    return file == favoritesPath() ? queueedit::isFavorite(g.favorites, song) : queueedit::isFavorite(readM3u(file), song);
}
bool toggleInList(const std::string& file, const std::string& song) {
    bool now;
    if (file == favoritesPath()) {
        now = queueedit::toggleFavorite(g.favorites, song);
        writeM3u(file, g.favorites);
    } else {
        std::vector<std::string> paths = readM3u(file);
        now = queueedit::toggleFavorite(paths, song);
        writeM3u(file, paths);
        if (file == g.openList) g.openSongs = existingSongs(paths);
    }
    g.playlistsDirty = true;
    g.dirty = true;
    return now;
}
void openSongMenu(const std::string& path) {
    if (g.playlistsDirty) refreshPlaylists();
    g.songMenuPath = path;
    g.songMenuItems.clear();
    g.songMenuItems.push_back({i18n::tr("Favorites"), favoritesPath(), listHolds(favoritesPath(), path)});
    for (const PlaylistInfo& pl : g.playlists) g.songMenuItems.push_back({pl.name, pl.path, listHolds(pl.path, path)});
    g.songMenu = true;
    g.songMenuScroll = 0;
    g.songMenuX = g.px;
    g.songMenuY = g.py;
    g.songMenuOpened = Clock::now();
    g.dirty = true;
}
void closeSongMenu() { g.songMenu = false; g.dirty = true; }
void openPlaylistSongs(const PlaylistInfo& pl) {
    g.openList = pl.path;
    g.openName = pl.name;
    g.openSongs = existingSongs(readM3u(pl.path));
    g.listPos = 0;
    g.dirty = true;
}

std::string g_chosen;      // the folder the dialog gave (set by its thread, taken by the window loop)
bool g_chosenForDownloads = false;  // that folder is where the downloads go, not music to open
std::mutex g_chosenMutex;
int g_wakeFd = -1;         // written by that thread to wake the loop
void chooseFolder(bool forDownloads = false) {
    std::thread([forDownloads] {
        std::string out;
        if (FILE* f = popen("zenity --file-selection --directory --title='Play3r' 2>/dev/null", "r")) {
            char buf[4096];
            size_t n;
            while ((n = fread(buf, 1, sizeof buf, f)) > 0) out.append(buf, n);
            pclose(f);
        }
        while (!out.empty() && (out.back() == '\n' || out.back() == '\r')) out.pop_back();
        if (out.empty()) return;
        {
            std::lock_guard<std::mutex> lock(g_chosenMutex);
            g_chosen = out;
            g_chosenForDownloads = forDownloads;
        }
        const char c = 1;
        if (write(g_wakeFd, &c, 1) < 0) {}
    }).detach();
}

#include "ui.h"
#include "window.h"
}  // namespace

int main(int argc, char** argv) {
    {
        const int lock = open((runtimeDir() + "/end4pC-play3r.lock").c_str(), O_CREAT | O_RDWR | O_CLOEXEC, 0600);
        if (lock >= 0 && flock(lock, LOCK_EX | LOCK_NB) != 0) {  // already open: a song or folder given now is played by that window
            if (argc > 1) {
                char real[4096];
                if (realpath(argv[1], real)) {
                    const std::string uri = std::string("file://") + real;
                    execlp("playerctl", "playerctl", "-p", "play3r", "open", uri.c_str(), static_cast<char*>(nullptr));
                }
            }
            return 0;
        }
    }
    return run(argc, argv);
}
