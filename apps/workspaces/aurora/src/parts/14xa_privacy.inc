// The "privacy" bar module: shows which apps are using the microphone, a camera or the screen (a screen share or a recording). It is invisible while
// nothing does, so it takes no room in the bar. A PipeWire monitor reports capture changes over a pipe.
constexpr double kPrivStep = 20, kPrivIcon = 16;

bool privacyShown(const App& app) {
    return inBarLayout(app, "privacy") && (app.cfg.privacyMic || app.cfg.privacyCam || app.cfg.privacyScreen);
}

// The kinds in use now, in a fixed order: "mic", "cam", "screen".
// Always, when "always show" is on: then the kinds that are on in the settings, in use or not (the one in use is lit).
std::vector<std::string> privacyKinds(const App& app) {
    const Config& c = app.cfg;
    std::vector<std::string> k;
    if (c.privacyMic && (c.privacyAlways || !app.privacy.mic.empty())) k.push_back("mic");
    if (c.privacyCam && (c.privacyAlways || !app.privacy.cam.empty())) k.push_back("cam");
    if (c.privacyScreen && (c.privacyAlways || !app.privacy.screen.empty())) k.push_back("screen");
    return k;
}
bool privacyUsed(const App& app, const std::string& k) { return !(k == "mic" ? app.privacy.mic : k == "cam" ? app.privacy.cam : app.privacy.screen).empty(); }
bool privacyVisible(const App& app) { return !privacyKinds(app).empty(); }
// The icon row/column is kQuickBox wide for one kind and grows by a step for each other kind.
double privacyExtent(const App& app) { return privacyVisible(app) ? kQuickBox + (privacyKinds(app).size() - 1) * kPrivStep : 0; }
double privacyBarW(const App& app) { return privacyVisible(app) ? privacyExtent(app) + softExtra(app, "privacy") : 0; }
double privacySideH(const App& app) { return privacyVisible(app) ? std::max(40.0, privacyExtent(app) + 14) : 0; }

void privacyApply(App& app) {
    PrivacyBar& P = app.privacy;
    if (P.test || (P.mic == P.observed[0] && P.cam == P.observed[1] && P.screen == P.observed[2])) return;
    P.mic = P.observed[0];
    P.cam = P.observed[1];
    P.screen = P.observed[2];
    drawAll(app);
}

void privacyStop(PrivacyBar& P) {
    if (P.fd >= 0) close(P.fd);
    if (P.pid > 0) kill(P.pid, SIGTERM);
    P.fd = -1;
    P.pid = -1;
    P.pending.clear();
    P.observed = {};
}

void privacyStart(PrivacyBar& P) {
    int pipe[2];
    if (pipe2(pipe, O_CLOEXEC) < 0) return;
    if (fcntl(pipe[0], F_SETFL, O_NONBLOCK) < 0) { close(pipe[0]); close(pipe[1]); return; }
    const std::string script = assetsDir() + "/../scripts/privacy_watch.py";
    const pid_t parent = getpid();
    P.pid = fork();
    if (P.pid == 0) {
        childSignalReset();
        if (prctl(PR_SET_PDEATHSIG, SIGTERM) < 0 || getppid() != parent) _exit(1);
        dup2(pipe[1], STDOUT_FILENO);
        execlp("python3", "python3", script.c_str(), nullptr);
        _exit(127);
    }
    close(pipe[1]);
    if (P.pid > 0) P.fd = pipe[0];
    else close(pipe[0]);
}

void privacyRead(App& app) {
    PrivacyBar& P = app.privacy;
    char buf[4096];
    ssize_t len;
    while ((len = read(P.fd, buf, sizeof buf)) > 0) P.pending.append(buf, len);
    if (len == 0 || (len < 0 && errno != EAGAIN && errno != EINTR)) {
        // The child may already have exited and its PID may have been recycled.
        P.pid = -1;
        privacyStop(P);
        P.retry = std::chrono::steady_clock::now() + std::chrono::seconds(10);
    } else if (const auto end = P.pending.rfind('\n'); end != std::string::npos) {
        const auto previous = end == 0 ? std::string::npos : P.pending.rfind('\n', end - 1);
        const size_t start = previous == std::string::npos ? 0 : previous + 1;
        std::istringstream row(P.pending.substr(start, end - start));
        P.observed = {};
        for (auto& value : P.observed) std::getline(row, value, '\t');
        P.pending.erase(0, end + 1);
    }
    privacyApply(app);
}

void privacyTick(App& app, std::chrono::steady_clock::time_point now) {
    PrivacyBar& P = app.privacy;
    if (!privacyShown(app)) {
        if (P.fd >= 0) { privacyStop(P); privacyApply(app); }
    } else if (P.fd < 0 && now >= P.retry) {
        privacyStart(P);
        P.retry = now + std::chrono::seconds(10);
    }
}

std::chrono::steady_clock::time_point privacyWake(const App& app) {
    return privacyShown(app) && app.privacy.fd < 0 ? app.privacy.retry : std::chrono::steady_clock::time_point::max();
}

// One frame, whatever the style, with the icons of the kinds in use and a dot of the kind's color on each.
void privacyPaint(cairo_t* cr, App& app, double x, double y, double w, double h, bool side) {
    const Color ink = styleFrame(cr, app, widgetStyle(app, "privacy"), x, y, w, h, false, side);
    const std::vector<std::string> kinds = privacyKinds(app);
    const double span = (kinds.size() - 1) * kPrivStep;
    for (size_t i = 0; i < kinds.size(); i++) {
        const double off = -span / 2 + i * kPrivStep;
        const double cx = side ? x + w / 2 : x + w / 2 + off, cy = side ? y + h / 2 + off : y + h / 2;
        const std::string& k = kinds[i];
        const bool used = privacyUsed(app, k);
        drawIcon(cr, k == "mic" ? "microphone" : k == "cam" ? "camera" : "monitor", cx - kPrivIcon / 2, cy - kPrivIcon / 2, kPrivIcon, ink);
        if (!used) continue;  // (an idle icon, shown on purpose, has no dot)
        cairo_arc(cr, cx + kPrivIcon / 2 - 1, cy - kPrivIcon / 2 + 1, 3.2, 0, 2 * M_PI);
        setSource(cr, app.color(k == "mic" ? "tertiary" : k == "cam" ? "primary" : "error"));
        cairo_fill(cr);
    }
}
void privacyBarPaint(cairo_t* cr, App& app, const Bar& bar) {
    if (!privacyVisible(app)) return;
    privacyPaint(cr, app, slotX(bar, "privacy"), (bar.height - kQuickBox) / 2.0, privacyBarW(app), kQuickBox, false);
}
void privacySidePaint(cairo_t* cr, App& app, Rect r) {
    if (!privacyVisible(app)) return;
    const double w = kQuickBox, h = privacyExtent(app);
    privacyPaint(cr, app, r.x + (r.w - w) / 2.0, r.y + (r.h - h) / 2.0, w, h, true);
}
