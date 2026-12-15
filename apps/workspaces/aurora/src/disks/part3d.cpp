// Disk Manag3r: the disk manager of the shell. A window of its own (a separate program, like Calculat3, View3r, Fil3s and Play3r): it shows the disks of the
// machine, their partitions and how full each one is. `lsblk` reads them in a thread of its own; what may be written to is decided in diskmodel.h (tested).
// No toolkit. Always floating (a rule of the Hyprland config). It writes to a disk only to make a bootable USB drive: a separate program (bootwrite.cpp) does it as root and checks the drive again.
//   end4pC-part3d     opens on the first disk that is not the system one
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
#include <atomic>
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
#include "cursor-shape-v1-client-protocol.h"
#include "bootimage.h"
#include "diskmodel.h"
#include "xdg-shell-client-protocol.h"

namespace {
using Clock = std::chrono::steady_clock;
namespace fs = std::filesystem;

#include "../gui/draw.h"
#include "../gui/proc.h"

constexpr int kDefaultW = 1040, kDefaultH = 700, kMinW = 720, kMinH = 520;
constexpr double kPad = 16, kHead = 44, kGap = 12, kListW = 280, kCard = 28;
constexpr std::chrono::milliseconds kReadEvery{2000};

enum Id { None, BtnClose, BtnRefresh, DiskCard, PartRow, BarSeg, CopyPath, BtnBoot, BtnBack, ChooseIso, StartWrite, StopWrite, Retry };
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

// Making a bootable drive: the image, what was typed to confirm, and how far the writing is (the program that writes runs as root, see bootrun.h).
struct Boot {
    enum Step { Setup, Running, Done, Failed };
    bool open = false, choosing = false, hasInfo = false;
    Step step = Setup;
    std::string iso, typed, stage, error;
    dm::IsoInfo info;
    uint64_t done = 0, total = 0;
    Clock::time_point started{}, stageStarted{};
    int stopFd = -1;  // a line written here stops the program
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

    // The disks, read in a thread of its own.
    std::mutex mutex;
    std::vector<dm::Disk> disks;
    bool reading = false, loaded = false;
    Clock::time_point lastRead{};

    std::string selected;  // the path of the disk shown (it stays selected while it is there)
    int selPart = -1;      // the partition picked in the list or the bar
    double listScroll = 0, listMax = 0, tableScroll = 0, tableMax = 0;
    Rect listRect, tableRect;
    Clock::time_point scrollAt{};

    Boot boot;

    std::string toast;
    Clock::time_point toastAt{};
} g;

int g_wakeFd = -1;

#include "ui.h"
#include "bootrun.h"
#include "bootview.h"
#include "window.h"
}  // namespace

int main(int argc, char** argv) {
    setlocale(LC_ALL, "");
    return run(argc, argv);
}
