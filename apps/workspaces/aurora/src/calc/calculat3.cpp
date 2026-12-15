// Calculat3: the calculator of the shell. A window of its own (a separate program, like Play3r, Fil3s, T3xt, Imag3s and Vid3os): basic, scientific
// and programming modes, unit conversion, a history, variables and functions of your own. The maths is in engine.h. No toolkit.
//   end4pC-calculat3 [expression]     with an expression it opens with it typed (and worked out)
#include <cairo.h>
#include <fcntl.h>
#include <gdk-pixbuf/gdk-pixbuf.h>
#include <glib.h>
#include <librsvg/rsvg.h>
#include <locale.h>
#include <pango/pangocairo.h>
#include <poll.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>
#include <wayland-client.h>
#include <xkbcommon/xkbcommon-compose.h>
#include <xkbcommon/xkbcommon-keysyms.h>
#include <xkbcommon/xkbcommon.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <csignal>
#include <cstring>
#include <ctime>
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
#include "../units.h"
#include "cursor-shape-v1-client-protocol.h"
#include "engine.h"
#include "xdg-shell-client-protocol.h"

namespace {
using Clock = std::chrono::steady_clock;
namespace fs = std::filesystem;

#include "../gui/draw.h"
#include "../gui/proc.h"

constexpr int kDefaultW = 980, kDefaultH = 720, kMinW = 560, kMinH = 600;
constexpr double kPad = 16, kRadius = 28, kHead = 44, kGap = 8;
constexpr size_t kHistoryMax = 200;

enum class Mode { Basic, Scientific, Programming, Convert };
enum class SideTab { History, Variables, Functions };
enum class KeyKind { Digit, Op, Func, Equals, Clear, Back };
enum class Act { Insert, Clear, Back, Equals, Negate };

enum Id { None, BtnClose, BtnSide, BtnSettings, ModeBtn, DisplayBox, KeyBtn, AngleChip, TabBtn, HistLoad, HistInsert, HistClear, VarInsert, VarDelete, FnInsert, BaseLine, BaseChip,
          WordChip, FnDelete, CatBtn, FromItem, ToItem, SwapBtn, CopyBtn, SetAngle, SetStyle, SetDigits, SetThousands, SetTrailing, Scrim, SidePanel, PanelCard, ResultLine };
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

struct Key {
    std::string label, insert;
    KeyKind kind = KeyKind::Digit;
    Act act = Act::Insert;
    bool enabled = true;
};
struct HistoryItem { std::string expr, result; };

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

    // What is typed, and what it comes to.
    calc::Env env;
    calc::Format fmt;
    Mode mode = Mode::Basic;
    std::string expr;
    size_t caret = 0;
    size_t anchor = 0;           // the other end of the selection (== caret: none)
    bool fresh = false;          // the expression on the display is a result: a digit replaces it, an operator goes on from it
    std::string preview, error;  // the live result under the expression, and what went wrong at "="
    calc::Num value{0, 0};       // the value of the expression now (for the bases)
    bool valueOk = false;
    bool caretOn = true;
    Clock::time_point caretReset = Clock::now();
    double textOffset = 0;       // how far a long expression is scrolled

    std::vector<HistoryItem> history;
    int historyPos = -1;         // the Up and Down keys walk through the history
    std::vector<Key> keys;       // the keys of the keypad as drawn now (a click carries the index)
    std::vector<std::string> names;  // the names listed in the side panel (a click carries the index)

    // The panels.
    bool sideOpen = true, settingsOpen = false;
    SideTab tab = SideTab::History;
    double sideScroll = 0, sideMax = 0;
    Rect sideRect;
    Clock::time_point scrollAt{};
    int category = 1, fromUnit = 0, toUnit = 1;
    double fromScroll = 0, toScroll = 0;
    Rect fromRect, toRect;

    std::string toast;
    Clock::time_point toastAt{};
} g;

int g_wakeFd = -1;

// (what the drawing asks of the logic in window.h)
size_t utf8Next(const std::string& s, size_t i);
bool hasSelection();
bool convertedValue(double& out);
const unitconv::UnCategory& category();
std::string resultText(const calc::Num& v);

#include "ui.h"
#include "window.h"
}  // namespace

int main(int argc, char** argv) {
    setlocale(LC_ALL, "");
    return run(argc, argv);
}
