// Softwar3: the software store of the shell. A window of its own (a separate program, like Play3r, Fil3s, T3xt, Imag3s and Vid3os): apps from Flathub,
// packages of the pacman repositories and (when you switch it on in its settings) the AUR, found in one place, with their updates. No toolkit.
//   end4pC-softwar3     the window; the sources are chosen in its own Settings tab
#include <cairo.h>
#include <fcntl.h>
#include <gdk-pixbuf/gdk-pixbuf.h>
#include <glib.h>
#ifdef SOFTWAR3_HAVE_JXL
#include <jxl/decode.h>
#endif
#include <librsvg/rsvg.h>
#include <locale.h>
#include <pango/pangocairo.h>
#include <poll.h>
#include <pty.h>
#include <termios.h>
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

#include "../elastic.h"
#include "../hidpi.h"
#include "../i18n.h"
#include "../icontheme.h"
#include "../shellfont.h"
#include "cursor-shape-v1-client-protocol.h"
#include "model.h"
#include "txn.h"
#include "xdg-shell-client-protocol.h"

namespace {
using Clock = std::chrono::steady_clock;
namespace fs = std::filesystem;
using sw::Pkg;
using sw::Source;

#include "../gui/draw.h"
#include "../gui/proc.h"

constexpr int kDefaultW = 1100, kDefaultH = 760, kMinW = 720, kMinH = 520;
constexpr double kPad = 16, kHead = 44, kTabsY = 76, kTabH = 36, kContentY = 126, kRadius = 28;

enum Id { None, BtnSettings, BtnHelp, BtnClose, SearchBox, SearchClear, TabBtn, FilterBtn, CatBtn, Card, HeroCard, ToggleBtn, AurHelperBtn, DialogClose, DialogMain, DialogSecond, DialogThird, PackageWebsite, AurPageLink, AurConfirm, AurRetry,
          AurCopy, UpdateAll, UpdateWithAur, Refresh, TransactionDetails, TransactionClose, TransactionYes, TransactionNo, TransactionSend, Scrim, Content };
struct Hit { Rect r; int id, arg; };
#include "../gui/pageslide.h"
enum class AurAction { Install, Update, Rebuild };
enum class PkgbuildCopy { Ready, Pending, Copied, Failed };
enum class Tab { Discover = 0, Installed = 1, Updates = 2, Settings = 3 };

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

struct Job { std::string kind; Pkg pkg; };  // kind: install, remove, update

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
    xkb_compose_table* composeTable = nullptr;
    xkb_compose_state* composeState = nullptr;
    int kbRate = 25, kbDelay = 500;
    uint32_t repeatKey = 0;
    Clock::time_point repeatAt;

    double px = 0, py = 0;
    bool inside = false;
    int hoverId = None, hoverArg = 0;
    std::vector<Hit> hits;
    PageSlide slide;  // the change of page (Discover, Installed, Updates, Settings)

    // What the user chose (Settings tab, kept in softwar3.txt).
    bool useFlatpak = true, usePacman = true, useAur = false, showFeatured = true;
    bool haveFlatpak = false, havePacman = false;
    bool haveYay = false, haveParu = false;
    std::string aurHelperPreference = "auto";
    std::string aurHelper;  // active helper, empty when neither is available
    uint64_t aurLoadSerial = 0;

    // What the tools told us.
    std::vector<Pkg> catalog, flatpakInstalled, pacmanInstalled, aurInstalled, updFlatpak, updPacman, updAur;
    std::vector<Pkg> pacmanCatalog, aurCatalog;
    bool loadingPacmanCatalog = false, loadingAurCatalog = false;
    std::map<std::string, std::string> remoteInst;  // flatpak remote -> installation
    bool loadingFlatpak = false, loadingPacman = false, loadingAur = false;
    bool loadedFlatpak = false, loadedPacman = false, loadedAur = false;
    std::string updatesNote;
    // Searching.
    std::string query;
    size_t cursor = 0;
    Clock::time_point queryAt{};
    bool queryPending = false;
    uint64_t searchSerial = 0;
    std::string searchedQuery;
    std::vector<Pkg> searchPacman, searchAur;
    bool searchingPacman = false, searchingAur = false;

    // What is shown.
    Tab tab = Tab::Discover;
    int filter = 0;     // 0 all, 1 flatpak, 2 pacman, 3 aur
    int category = 0;
    std::vector<Pkg> shown;  // the packages of the cards drawn in this frame (a click on a card says which by its number)
    Elastic band;
    double contentMax = 0;
    std::map<std::string, cairo_surface_t*> icons;
    int iconBudget = 0;

    // The dialog of one package, and the other dialogs.
    bool detailOpen = false;
    Pkg detail;
    std::vector<std::pair<std::string, std::string>> detailInfo;
    bool detailLoading = false;
    std::string pkgbuild;   // the PKGBUILD shown for review
    bool pkgbuildOpen = false, pkgbuildLoading = false, pkgbuildConfirmed = false;
    PkgbuildCopy pkgbuildCopy = PkgbuildCopy::Ready;
    std::string detailInstalledVersion;
    uint64_t detailSerial = 0;
    uint64_t pkgbuildSerial = 0;
    double pkgbuildScroll = 0, pkgbuildScrollMax = 0, pkgbuildViewport = 0;
    bool helpOpen = false;

    // Jobs.
    bool transactionOpen = false, transactionDetails = false, transactionOk = false;
    std::deque<std::string> transactionLog;
    sw::TxnState txn;                // what the transaction says it is doing (steps, packages, counters)
    Clock::time_point txnStart = Clock::now();
    int txnLogRows = 11;
    std::string transactionPartial, transactionInput;
    int transactionScroll = 0;
    int transactionFd = -1;   // accessed under jobMutex
    std::string jobText;            // what the running job says
    std::string jobName;
    bool jobRunning = false;
    std::set<std::string> busyKeys;  // "src:id" of what is queued or running
    std::string toast;
    Clock::time_point toastAt{};
    Clock::time_point start = Clock::now();

    std::mutex postMutex;
    std::vector<std::function<void()>> posted;
    std::mutex jobMutex;
} g;

int g_wakeFd = -1;

#include "ui.h"
#include "window.h"
}  // namespace

int main(int argc, char** argv) {
    (void)argc; (void)argv;
    setlocale(LC_ALL, "");
    return run();
}
