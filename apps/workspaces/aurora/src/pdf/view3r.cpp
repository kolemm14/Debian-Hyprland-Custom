// View3r: the document viewer of the shell. A window of its own (a separate program, like Play3r, Fil3s, T3xt, Imag3s, Vid3os and Calculat3): it shows a PDF
// in pages or spreads you can scroll through, zooms, turns, searches, follows the links and selects text to copy. poppler (poppler-glib) reads and
// draws the pages in a thread of its own, so the window never waits for one. No toolkit.
//   end4pC-view3r [file.pdf]     without arguments it asks for a document
#include <cairo.h>
#include <fcntl.h>
#include <gdk-pixbuf/gdk-pixbuf.h>
#include <glib.h>
#include <librsvg/rsvg.h>
#include <locale.h>
#include <pango/pangocairo.h>
#include <poll.h>
#include <poppler.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>
#include <wayland-client.h>
#include <xkbcommon/xkbcommon-compose.h>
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
#include <deque>
#include <filesystem>
#include <fstream>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <set>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include "../hidpi.h"
#include "../i18n.h"
#include "../shellfont.h"
#include "cursor-shape-v1-client-protocol.h"
#include "model.h"
#include "xdg-shell-client-protocol.h"

namespace {
using Clock = std::chrono::steady_clock;
namespace fs = std::filesystem;

#include "../gui/draw.h"
#include "../gui/proc.h"

constexpr int kDefaultW = 1100, kDefaultH = 800, kMinW = 640, kMinH = 440;
constexpr double kPad = 16, kRadius = 28, kHead = 44;
constexpr double kPageGap = 14, kPageMargin = 22, kEdge = 16;  // between pages, around a fitted page, the column from the card's edge
constexpr double kSideW = 236, kThumbW = 150;
constexpr size_t kKeepImages = 14;

enum class Overlay { None, Find, Goto, Password };
enum class Fit { Width, Page, Custom };
enum class SideTab { Pages, Outline };
enum class Style { Glyph, Word, Line };
enum class Selection { Browse, Text, Area };
enum class PageColor { Light, Invert, InvertLuma, Grayscale };
enum class Menu { None, File, Recent, Modes, View, Select, Color };

enum Id { None, BtnClose, BtnSide, BtnFind, BtnRotate, BtnInvert, BtnZoomIn, BtnZoomOut, ZoomChip, PageChip, Pages, Thumb, OutlineRow, TabBtn, FindPrev, FindNext, FindCase,
          FindClose, FieldBox, DlgOk, DlgCancel, Scrim, ScrollTrack, FullBtn, BtnFile, BtnModes, MenuItem };
struct Hit { Rect r; int id, arg; };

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

struct OutlineItem { std::string title; int page = 0; int depth = 0; };
struct LinkArea { pv::Box r; int page = -1; std::string uri; };  // in points on its page

// A page drawn by the thread: what it was drawn for, so a later zoom or turn knows it is out of date.
struct Want { uint64_t doc = 0; int page = 0; double scale = 1; int rot = 0; PageColor pageColor = PageColor::Light; bool thumb = false; };
struct PageImage {
    cairo_surface_t* s = nullptr;
    double scale = 0;
    int rot = 0;
    PageColor pageColor = PageColor::Light;
    void clear() { if (s) cairo_surface_destroy(s); s = nullptr; }
};
struct Done { Want w; cairo_surface_t* s = nullptr; };

// What the loading thread hands over.
struct Loaded {
    uint64_t serial = 0;
    PopplerDocument* doc = nullptr;
    std::string path, title, error;
    bool encrypted = false;
    std::vector<pv::Size> sizes;
    std::vector<OutlineItem> outline;
};

struct Field {
    std::string s;
    size_t caret = 0, anchor = 0;
};

// A place in the document: a page and a point of it (points, from the top left).
struct Spot { int page = -1; pv::Pt p; };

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
    bool configured = false, running = true, dirty = true, fullscreen = false;

    xkb_context* xkbCtx = nullptr;
    xkb_keymap* xkbMap = nullptr;
    xkb_state* xkbState = nullptr;
    xkb_compose_table* composeTable = nullptr;
    xkb_compose_state* composeState = nullptr;
    int kbRate = 25, kbDelay = 500;
    uint32_t repeatKey = 0;
    Clock::time_point repeatAt;

    double px = 0, py = 0;
    bool inside = false;
    int hoverId = None, hoverArg = 0;
    std::vector<Hit> hits;

    // The document.
    PopplerDocument* doc = nullptr;
    std::mutex docMutex;               // every call into poppler holds it (the drawing thread, the search thread and this one)
    std::atomic<uint64_t> docSerial{0};
    std::string path, title;
    std::vector<pv::Size> sizes;
    std::vector<OutlineItem> outline;
    bool loading = false;
    std::mutex loadedMutex;
    std::vector<Loaded> loaded;
    std::string pendingPath;           // a document that asked for its password
    bool passwordTried = false;

    // The view.
    Fit fit = Fit::Width;
    double zoom = 1;
    int rot = 0;
    PageColor pageColor = PageColor::Light;
    PageColor darkColor = PageColor::Invert;
    pv::View view = pv::View::Single, readingView = pv::View::Single;
    bool continuous = true;
    int pagedPage = 0;
    Menu menu = Menu::None;
    double menuAnchor = kPad;
    int recentOffset = 0;
    std::vector<std::string> recent;
    Selection selection = Selection::Text;
    pv::Layout layout;
    double layoutZoom = -1;
    int layoutRot = -1;
    Fit layoutFit = Fit::Width;
    pv::View layoutView = pv::View::Single;
    double layoutW = 0, layoutH = 0;
    int layoutFitPage = 0;
    double scrollY = 0, scrollTarget = 0, panX = 0;
    Clock::time_point scrollAt{}, lastStep = Clock::now();
    Rect area;                         // where the pages are drawn
    bool panning = false;
    double panFromX = 0, panFromY = 0, panStartX = 0, panStartY = 0;
    bool dragScroll = false;
    double dragOffset = 0;
    Rect scrollTrack;
    double thumbTop = 0, thumbH = 0;

    // The pages drawn so far (and the thread that draws them).
    std::map<int, PageImage> images, thumbs;
    std::vector<Want> pending;         // asked of the thread, not yet back
    std::vector<Want> wantThumbs;      // the thumbnails the side panel shows and does not have yet
    int restorePage = -1;              // a document that was read before opens on the page it was left on
    std::mutex workMutex;
    std::condition_variable workCv;
    std::vector<Want> wanted;
    bool quitWork = false;
    std::mutex doneMutex;
    std::vector<Done> done;
    std::thread worker;

    // The side panel.
    bool sideOpen = true;
    SideTab tab = SideTab::Pages;
    double sideScroll = 0, sideMax = 0;
    int lastSidePage = -1;
    Rect sideRect;

    // Links.
    std::map<int, std::vector<LinkArea>> links;

    // The selection of text.
    bool selecting = false, haveSelection = false;
    Spot selA, selB;
    Style selStyle = Style::Glyph;
    double pressX = 0, pressY = 0;
    bool moved = false;
    int clickCount = 0;
    Clock::time_point lastClick{};
    std::map<int, std::vector<pv::Box>> selRects;  // on screen, relative to each page, rebuilt when the selection or the zoom changes
    bool selDirty = true;
    double selZoom = 0;
    int selRot = -1;

    // Searching.
    Overlay overlay = Overlay::None;
    Field field;
    bool matchCase = false;
    std::atomic<uint64_t> searchSerial{0};
    std::mutex searchMutex;
    std::map<int, std::vector<pv::Box>> found;  // by page, in points from the top left of the page
    bool searching = false;
    int matchCur = -1;                           // among all the matches, in the order of the document
    std::string searchText;
    std::string error;                           // a message under the field of a dialog

    std::string toast;
    Clock::time_point toastAt{};
    std::mutex chosenMutex;
    std::vector<std::string> chosenOpen;
    bool caretOn = true;
    Clock::time_point caretReset = Clock::now();
} g;

int g_wakeFd = -1;

#include "doc.h"
#include "ui.h"
#include "window.h"
}  // namespace

int main(int argc, char** argv) {
    setlocale(LC_ALL, "");
    return run(argc, argv);
}
