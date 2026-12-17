// What Calculat3 does and its Wayland window: the expression being typed, working it out, the history, the keys, the mouse, the loop.
// Included once by calculat3.cpp, inside its anonymous namespace (after ui.h).
#pragma once

void say(const std::string& msg) { g.toast = msg; g.toastAt = Clock::now(); g.dirty = true; }
void wake() { const char c = 1; if (g_wakeFd >= 0 && write(g_wakeFd, &c, 1) < 0) {} }
void requestQuit() { g.running = false; }

// ---- what is kept between runs (~/.local/share/end4pC/calculat3*.txt) ---------------------------------------------------------------------
std::string settingsPath() { return dataDir() + "/calculat3.txt"; }
std::string historyPath() { return dataDir() + "/calculat3-history.txt"; }
std::string namesPath() { return dataDir() + "/calculat3-names.txt"; }

void saveSettings() {
    std::error_code ec;
    fs::create_directories(dataDir(), ec);
    std::ofstream f(settingsPath(), std::ios::trunc);
    f << "mode=" << static_cast<int>(g.mode) << "\nangle=" << static_cast<int>(g.env.angle) << "\nstyle=" << static_cast<int>(g.fmt.style) << "\ndigits=" << g.fmt.digits
      << "\nthousands=" << g.fmt.thousands << "\ntrailing=" << g.fmt.trailingZeros << "\nbase=" << g.fmt.base << "\nword=" << g.env.wordBits << "\nside=" << g.sideOpen
      << "\ntab=" << static_cast<int>(g.tab) << "\ncategory=" << g.category << "\n";
}
void loadSettings() {
    std::ifstream f(settingsPath());
    std::string line;
    while (std::getline(f, line)) {
        const size_t eq = line.find('=');
        if (eq == std::string::npos) continue;
        const std::string k = line.substr(0, eq);
        const int v = std::atoi(line.c_str() + eq + 1);
        if (k == "mode" && v >= 0 && v <= 3) g.mode = static_cast<Mode>(v);
        else if (k == "angle" && v >= 0 && v <= 2) g.env.angle = static_cast<calc::Angle>(v);
        else if (k == "style" && v >= 0 && v <= 3) g.fmt.style = static_cast<calc::Style>(v);
        else if (k == "digits" && v >= 1 && v <= 17) g.fmt.digits = v;
        else if (k == "thousands") g.fmt.thousands = v != 0;
        else if (k == "trailing") g.fmt.trailingZeros = v != 0;
        else if (k == "base" && (v == 2 || v == 8 || v == 10 || v == 16)) g.fmt.base = v;
        else if (k == "word" && (v == 8 || v == 16 || v == 32 || v == 64)) g.env.wordBits = g.fmt.wordBits = v;
        else if (k == "side") g.sideOpen = v != 0;
        else if (k == "tab" && v >= 0 && v <= 2) g.tab = static_cast<SideTab>(v);
        else if (k == "category" && v >= 1 && v < static_cast<int>(unitconv::unStaticCategories().size())) g.category = v;
    }
}
void saveHistory() {
    std::error_code ec;
    fs::create_directories(dataDir(), ec);
    std::ofstream f(historyPath(), std::ios::trunc);
    for (const HistoryItem& h : g.history) f << h.expr << '\t' << h.result << '\n';
}
void loadHistory() {
    std::ifstream f(historyPath());
    std::string line;
    while (std::getline(f, line) && g.history.size() < kHistoryMax) {
        const size_t tab = line.find('\t');
        if (tab != std::string::npos) g.history.push_back({line.substr(0, tab), line.substr(tab + 1)});
    }
}
// Variables and functions: "v name re im" and "f name params body".
void saveNames() {
    std::error_code ec;
    fs::create_directories(dataDir(), ec);
    std::ofstream f(namesPath(), std::ios::trunc);
    char buf[128];
    for (const auto& [name, v] : g.env.vars) {
        std::snprintf(buf, sizeof buf, "%.19Lg %.19Lg", v.real(), v.imag());
        f << "v\t" << name << '\t' << buf << '\n';
    }
    for (const auto& [name, fn] : g.env.fns) {
        std::string params;
        for (const std::string& p : fn.params) params += (params.empty() ? "" : ",") + p;
        f << "f\t" << name << '\t' << params << '\t' << fn.body << '\n';
    }
}
void loadNames() {
    std::ifstream f(namesPath());
    std::string line;
    while (std::getline(f, line)) {
        std::vector<std::string> part;
        size_t from = 0;
        for (size_t tab; (tab = line.find('\t', from)) != std::string::npos; from = tab + 1) part.push_back(line.substr(from, tab - from));
        part.push_back(line.substr(from));
        if (part.size() >= 3 && part[0] == "v") {
            char* end = nullptr;
            const long double re = std::strtold(part[2].c_str(), &end);
            const long double im = std::strtold(end, nullptr);
            if (!calc::reserved(part[1])) g.env.vars[part[1]] = {re, im};
        } else if (part.size() >= 4 && part[0] == "f" && !calc::reserved(part[1])) {
            calc::UserFn fn;
            size_t a = 0;
            for (size_t c; (c = part[2].find(',', a)) != std::string::npos; a = c + 1) fn.params.push_back(part[2].substr(a, c - a));
            if (a < part[2].size()) fn.params.push_back(part[2].substr(a));
            fn.body = part[3];
            g.env.fns[part[1]] = fn;
        }
    }
}

// ---- the expression ----------------------------------------------------------------------------------------------------------------------
size_t utf8Prev(const std::string& s, size_t i) {
    if (i == 0) return 0;
    i--;
    while (i > 0 && (static_cast<unsigned char>(s[i]) & 0xC0) == 0x80) i--;
    return i;
}
size_t utf8Next(const std::string& s, size_t i) {
    if (i >= s.size()) return s.size();
    i++;
    while (i < s.size() && (static_cast<unsigned char>(s[i]) & 0xC0) == 0x80) i++;
    return i;
}
bool hasSelection() { return g.caret != g.anchor; }
std::string selectedText() { return hasSelection() ? g.expr.substr(std::min(g.caret, g.anchor), std::max(g.caret, g.anchor) - std::min(g.caret, g.anchor)) : std::string(); }
void touchCaret() { g.caretReset = Clock::now(); g.caretOn = true; g.dirty = true; }

std::string trimmed(const std::string& s) {
    const size_t a = s.find_first_not_of(" \t"), b = s.find_last_not_of(" \t");
    return a == std::string::npos ? std::string() : s.substr(a, b - a + 1);
}

// A number that can be typed again: no separators in other bases, and the prefix of the base.
std::string entryText(const calc::Num& v) {
    if (g.fmt.base != 10 && v.imag() == 0 && calc::detail::isInteger(v.real())) {
        try {
            const uint64_t w = calc::detail::toWord(g.env, v);
            return std::string(g.fmt.base == 16 ? "0x" : g.fmt.base == 8 ? "0o" : "0b") + calc::baseText(w, g.fmt.base, g.env.wordBits);
        } catch (const calc::detail::Fail&) {}
    }
    calc::Format decimal = g.fmt;
    decimal.base = 10;
    return calc::format(v, decimal, g.env);
}
std::string resultText(const calc::Num& v) { g.fmt.wordBits = g.env.wordBits; return calc::format(v, g.fmt, g.env); }

std::string errorText(const calc::Result& r) {
    switch (r.err) {
        case calc::Err::DivZero: return i18n::tr("Cannot divide by zero");
        case calc::Err::Domain: return i18n::tr("This is not defined for that value");
        case calc::Err::Overflow: return i18n::tr("The number is too large");
        case calc::Err::Unknown: return std::string(i18n::tr("Unknown name")) + ": " + r.detail;
        case calc::Err::Args: return std::string(i18n::tr("Wrong number of values for")) + " " + r.detail;
        case calc::Err::NeedInt: return i18n::tr("This operation needs a whole number");
        case calc::Err::Depth: return i18n::tr("The function calls itself too deeply");
        case calc::Err::Reserved: return std::string(i18n::tr("This name is reserved")) + ": " + r.detail;
        default: return i18n::tr("This is not a valid expression");
    }
}

// The live result under the expression (nothing for a definition, and nothing when it would only repeat what is typed).
void refresh() {
    g.preview.clear();
    g.valueOk = false;
    g.error.clear();
    g.historyPos = -1;
    const std::string text = trimmed(g.expr);
    if (text.empty()) return;
    std::string name, body;
    std::vector<std::string> params;
    bool isFn = false;
    if (calc::detail::splitDefinition(text, name, params, body, isFn)) return;
    calc::Env scratch = g.env;
    const calc::Result r = calc::evaluate(text, scratch);
    if (!r.ok()) return;
    g.value = r.value;
    g.valueOk = true;
    const std::string shown = resultText(r.value);
    auto squeezed = [](const std::string& t) { std::string o; for (char c : t) if (c != ' ') o += c; return o; };
    if (squeezed(shown) != squeezed(text)) g.preview = shown;
}

void setExpr(const std::string& text) {
    g.expr = text;
    g.caret = g.anchor = text.size();
    g.fresh = false;
    g.textOffset = 0;
    refresh();
    touchCaret();
}
void deleteSelection() {
    if (!hasSelection()) return;
    const size_t a = std::min(g.caret, g.anchor), b = std::max(g.caret, g.anchor);
    g.expr.erase(a, b - a);
    g.caret = g.anchor = a;
}
bool startsLikeOperator(const std::string& t) {
    if (t.empty()) return false;
    const char c = t[0];
    if (std::strchr("+-*/^%!&|<>", c)) return true;
    return t.compare(0, 2, "\xC3\x97") == 0 || t.compare(0, 2, "\xC3\xB7") == 0 || t.compare(0, 3, "\xE2\x88\x92") == 0 || t.compare(0, 2, "\xC2\xB2") == 0 || t.compare(0, 2, "\xC2\xB3") == 0 ||
           t.compare(0, 4, " mod") == 0 || t.compare(0, 4, " and") == 0 || t.compare(0, 3, " or") == 0 || t.compare(0, 4, " xor") == 0 || t.compare(0, 5, " nand") == 0 ||
           t.compare(0, 4, " nor") == 0 || t.compare(0, 5, " xnor") == 0;
}
void insertText(const std::string& text) {
    if (g.fresh) {  // a result is on the display: an operator goes on from it, anything else starts again
        g.fresh = false;
        if (!startsLikeOperator(text)) { g.expr.clear(); g.caret = g.anchor = 0; }
    }
    deleteSelection();
    g.expr.insert(g.caret, text);
    g.caret = g.anchor = g.caret + text.size();
    refresh();
    touchCaret();
}
void backspace() {
    if (g.fresh) { g.fresh = false; }
    if (hasSelection()) deleteSelection();
    else if (g.caret > 0) { const size_t p = utf8Prev(g.expr, g.caret); g.expr.erase(p, g.caret - p); g.caret = g.anchor = p; }
    refresh();
    touchCaret();
}
void deleteForward() {
    if (hasSelection()) deleteSelection();
    else if (g.caret < g.expr.size()) { const size_t n = utf8Next(g.expr, g.caret); g.expr.erase(g.caret, n - g.caret); }
    refresh();
    touchCaret();
}
void moveCaret(size_t pos, bool extend) {
    g.caret = std::min(pos, g.expr.size());
    if (!extend) g.anchor = g.caret;
    g.fresh = false;
    touchCaret();
}
void clearAll() {
    g.expr.clear();
    g.caret = g.anchor = 0;
    g.fresh = false;
    g.textOffset = 0;
    g.historyPos = -1;
    refresh();
    touchCaret();
}
// ±: flips the sign of a plain number, wraps anything else.
void negate() {
    const std::string t = trimmed(g.expr);
    if (t.empty()) { insertText("-"); return; }
    bool plain = true;
    for (size_t i = (t[0] == '-') ? 1 : 0; i < t.size() && plain; i++) plain = std::isdigit(static_cast<unsigned char>(t[i])) || t[i] == '.' || t[i] == 'e';
    if (plain) setExpr(t[0] == '-' ? t.substr(1) : "-" + t);
    else if (t.compare(0, 2, "-(") == 0 && t.back() == ')') setExpr(t.substr(2, t.size() - 3));
    else setExpr("-(" + t + ")");
}

void pushHistory(const std::string& expr, const std::string& result) {
    if (!g.history.empty() && g.history.back().expr == expr && g.history.back().result == result) return;
    g.history.push_back({expr, result});
    if (g.history.size() > kHistoryMax) g.history.erase(g.history.begin());
    saveHistory();
}

void evaluateNow() {
    const std::string text = trimmed(g.expr);
    if (text.empty()) return;
    const calc::Result r = calc::evaluate(text, g.env);
    if (!r.ok()) { g.error = errorText(r); g.dirty = true; return; }
    std::string name, body;
    std::vector<std::string> params;
    bool isFn = false;
    const bool definition = calc::detail::splitDefinition(text, name, params, body, isFn);
    if (definition && isFn) {
        saveNames();
        say(std::string(i18n::tr("Function defined")) + ": " + name);
        pushHistory(text, "");
        clearAll();
        return;
    }
    g.env.ans = r.value;
    if (definition) { saveNames(); say(std::string(i18n::tr("Saved")) + ": " + name); }
    pushHistory(text, entryText(r.value));
    setExpr(entryText(r.value));
    g.fresh = true;
    g.preview.clear();
    g.dirty = true;
}

void setAngle(calc::Angle a) { g.env.angle = a; refresh(); saveSettings(); g.dirty = true; }
void setWord(int bits) { g.env.wordBits = g.fmt.wordBits = bits; refresh(); saveSettings(); g.dirty = true; }
void setBase(int base) { g.fmt.base = base; refresh(); saveSettings(); g.dirty = true; }
void setMode(Mode m) {
    g.mode = m;
    g.settingsOpen = false;
    refresh();
    saveSettings();
    g.dirty = true;
}

// ---- the clipboard -----------------------------------------------------------------------------------------------------------------------
void copyText(const std::string& text) {
    if (text.empty()) return;
    say(runWrite({"wl-copy"}, text) ? i18n::tr("Copied") : i18n::tr("It could not be copied (is wl-clipboard installed?)"));
}
bool convertedValue(double& out);
// What "copy" gives when nothing is selected: the result, or the expression when there is none.
void copyResult() {
    if (!g.error.empty()) return;
    if (g.mode == Mode::Convert) { double v; if (convertedValue(v)) copyText(unitconv::unFmt(v)); return; }
    copyText(g.preview.empty() ? trimmed(g.expr) : g.preview);
}
void pasteText() {
    bool ok = false;
    std::string t = runCapture({"wl-paste", "--no-newline"}, 800, ok);
    if (!ok || t.empty() || t.size() > 4000) return;
    for (char& c : t) if (c == '\n' || c == '\r' || c == '\t') c = ' ';
    insertText(t);
}

// ---- the keys of the keypad -------------------------------------------------------------------------------------------------------------
void pressKey(const Key& k) {
    if (!k.enabled) return;
    switch (k.act) {
        case Act::Clear: clearAll(); break;
        case Act::Back: backspace(); break;
        case Act::Equals: evaluateNow(); break;
        case Act::Negate: negate(); break;
        case Act::Insert: {
            std::string text = k.insert;
            // in another base a digit starts a number of that base: the prefix goes first
            if (g.mode == Mode::Programming && g.fmt.base != 10 && k.kind == KeyKind::Digit && text.size() == 1 && std::isxdigit(static_cast<unsigned char>(text[0])) && !g.fresh) {
                const std::string before = g.expr.substr(0, g.caret);
                const bool inNumber = !before.empty() && (std::isalnum(static_cast<unsigned char>(before.back())) || before.back() == '.');
                if (!inNumber) text = std::string(g.fmt.base == 16 ? "0x" : g.fmt.base == 8 ? "0o" : "0b") + text;
            } else if (g.mode == Mode::Programming && g.fmt.base != 10 && k.kind == KeyKind::Digit && g.fresh) {
                g.fresh = false;
                g.expr.clear();
                g.caret = g.anchor = 0;
                text = std::string(g.fmt.base == 16 ? "0x" : g.fmt.base == 8 ? "0o" : "0b") + text;
            }
            insertText(text);
            break;
        }
    }
    g.dirty = true;
}

// ---- the keyboard -----------------------------------------------------------------------------------------------------------------------
bool modActive(const char* name) { return g.xkbState && xkb_state_mod_name_is_active(g.xkbState, name, XKB_STATE_MODS_EFFECTIVE) > 0; }

std::string keyText(uint32_t key, xkb_keysym_t sym, bool& consumed) {
    consumed = false;
    if (g.composeState && !modActive(XKB_MOD_NAME_CTRL) && !modActive(XKB_MOD_NAME_ALT)) {
        xkb_compose_state_feed(g.composeState, sym);
        switch (xkb_compose_state_get_status(g.composeState)) {
            case XKB_COMPOSE_COMPOSING: consumed = true; return "";
            case XKB_COMPOSE_CANCELLED: xkb_compose_state_reset(g.composeState); consumed = true; return "";
            case XKB_COMPOSE_COMPOSED: {
                char buf[64];
                const int n = xkb_compose_state_get_utf8(g.composeState, buf, sizeof buf);
                xkb_compose_state_reset(g.composeState);
                return n > 0 ? std::string(buf, static_cast<size_t>(n)) : "";
            }
            default: break;
        }
    }
    char buf[16];
    const int n = xkb_state_key_get_utf8(g.xkbState, key + 8, buf, sizeof buf);
    if (n <= 0 || static_cast<unsigned char>(buf[0]) < 0x20 || buf[0] == 0x7f) return "";
    return std::string(buf, static_cast<size_t>(n));
}

void walkHistory(int delta) {
    if (g.history.empty()) return;
    int pos = g.historyPos;
    if (pos < 0) pos = delta < 0 ? static_cast<int>(g.history.size()) - 1 : -1;
    else pos += delta;
    if (pos >= static_cast<int>(g.history.size()) || pos < 0) { clearAll(); return; }
    setExpr(g.history[static_cast<size_t>(pos)].expr);
    g.historyPos = pos;
}

// True when the key can repeat while it is held.
bool handleKey(uint32_t key) {
    if (!g.xkbState) return false;
    const xkb_keysym_t sym = xkb_state_key_get_one_sym(g.xkbState, key + 8);
    const bool ctrl = modActive(XKB_MOD_NAME_CTRL), shift = modActive(XKB_MOD_NAME_SHIFT);
    g.dirty = true;
    if (ctrl) {
        switch (sym) {
            case XKB_KEY_a: case XKB_KEY_A: g.anchor = 0; g.caret = g.expr.size(); touchCaret(); return false;
            case XKB_KEY_c: case XKB_KEY_C: if (hasSelection()) copyText(selectedText()); else copyResult(); return false;
            case XKB_KEY_x: case XKB_KEY_X: if (hasSelection()) { copyText(selectedText()); deleteSelection(); refresh(); } return false;
            case XKB_KEY_v: case XKB_KEY_V: pasteText(); return false;
            case XKB_KEY_q: case XKB_KEY_Q: case XKB_KEY_w: case XKB_KEY_W: requestQuit(); return false;
            case XKB_KEY_h: case XKB_KEY_H: g.sideOpen = !g.sideOpen; saveSettings(); return false;
            case XKB_KEY_1: setMode(Mode::Basic); return false;
            case XKB_KEY_2: setMode(Mode::Scientific); return false;
            case XKB_KEY_3: setMode(Mode::Programming); return false;
            case XKB_KEY_4: setMode(Mode::Convert); return false;
            default: return false;
        }
    }
    switch (sym) {
        case XKB_KEY_Escape:
            if (g.settingsOpen) g.settingsOpen = false;
            else if (!g.expr.empty()) clearAll();
            else requestQuit();
            return false;
        case XKB_KEY_Return: case XKB_KEY_KP_Enter: evaluateNow(); return false;
        case XKB_KEY_BackSpace: backspace(); return true;
        case XKB_KEY_Delete: deleteForward(); return true;
        case XKB_KEY_Left: moveCaret(hasSelection() && !shift ? std::min(g.caret, g.anchor) : utf8Prev(g.expr, g.caret), shift); return true;
        case XKB_KEY_Right: moveCaret(hasSelection() && !shift ? std::max(g.caret, g.anchor) : utf8Next(g.expr, g.caret), shift); return true;
        case XKB_KEY_Home: moveCaret(0, shift); return false;
        case XKB_KEY_End: moveCaret(g.expr.size(), shift); return false;
        case XKB_KEY_Up: walkHistory(-1); return true;
        case XKB_KEY_Down: walkHistory(1); return true;
        default: break;
    }
    bool consumed;
    std::string t = keyText(key, sym, consumed);
    if (t.empty()) return consumed;
    if (t == "*") t = "\xC3\x97";
    else if (t == "/") t = "\xC3\xB7";
    insertText(t);
    return true;
}

// ---- the conversion mode -----------------------------------------------------------------------------------------------------------------
const unitconv::UnCategory& category() { return unitconv::unStaticCategories()[static_cast<size_t>(g.category)]; }
bool convertedValue(double& out) {
    if (!g.valueOk || g.value.imag() != 0) return false;
    const auto& units = category().units;
    if (g.fromUnit < 0 || g.toUnit < 0 || g.fromUnit >= static_cast<int>(units.size()) || g.toUnit >= static_cast<int>(units.size())) return false;
    out = unitconv::unConvert(g.category == unitconv::kUnTemperature, static_cast<double>(g.value.real()), units[static_cast<size_t>(g.fromUnit)], units[static_cast<size_t>(g.toUnit)]);
    return std::isfinite(out);
}
void setCategory(int c) {
    g.category = c;
    g.fromUnit = 0;
    g.toUnit = std::min<int>(1, static_cast<int>(category().units.size()) - 1);
    g.fromScroll = g.toScroll = 0;
    saveSettings();
    g.dirty = true;
}

// ---- the mouse ---------------------------------------------------------------------------------------------------------------------------
void setHoverImpl() {
    int id = None, arg = 0;
    if (g.inside) for (auto it = g.hits.rbegin(); it != g.hits.rend(); ++it) if (it->r.contains(g.px, g.py)) { id = it->id; arg = it->arg; break; }
    if (id != g.hoverId || arg != g.hoverArg) { g.hoverId = id; g.hoverArg = arg; g.dirty = true; }
}
void updateCursor();
void setHover() { setHoverImpl(); updateCursor(); }

void updateCursor() {
    if (!g.cursorMgr || !g.pointer || !g.inside) return;
    if (!g.cursorDev) g.cursorDev = wp_cursor_shape_manager_v1_get_pointer(g.cursorMgr, g.pointer);
    int shape = WP_CURSOR_SHAPE_DEVICE_V1_SHAPE_DEFAULT;
    if (g.hoverId == DisplayBox) shape = WP_CURSOR_SHAPE_DEVICE_V1_SHAPE_TEXT;
    else if (g.hoverId != None && g.hoverId != Scrim && g.hoverId != SidePanel && g.hoverId != PanelCard) shape = WP_CURSOR_SHAPE_DEVICE_V1_SHAPE_POINTER;
    if (shape == g.cursorShape) return;
    g.cursorShape = shape;
    wp_cursor_shape_device_v1_set_shape(g.cursorDev, g.enterSerial, shape);
}

void onMotion() { setHover(); }
void onRelease(uint32_t) {}

void onClick(uint32_t button) {
    setHoverImpl();  // (what is under the pointer now, not at the last motion)
    const int id = g.hoverId, arg = g.hoverArg;
    if (button != 0x110) return;
    if (g.settingsOpen && id == Scrim) { g.settingsOpen = false; g.dirty = true; return; }
    switch (id) {
        case BtnClose: requestQuit(); break;
        case BtnSide: g.sideOpen = !g.sideOpen; saveSettings(); break;
        case BtnSettings: g.settingsOpen = !g.settingsOpen; break;
        case ModeBtn: setMode(static_cast<Mode>(arg)); break;
        case DisplayBox: {
            const auto now = Clock::now();
            static Clock::time_point last{};
            const bool twice = std::chrono::duration<double>(now - last).count() < 0.4;
            last = now;
            if (twice) { g.anchor = 0; g.caret = g.expr.size(); }
            else { g.caret = g.anchor = caretFromX(g.px); g.fresh = false; }
            touchCaret();
            break;
        }
        case ResultLine: copyResult(); break;
        case KeyBtn: if (arg >= 0 && arg < static_cast<int>(g.keys.size())) pressKey(g.keys[static_cast<size_t>(arg)]); break;
        case AngleChip: setAngle(static_cast<calc::Angle>((static_cast<int>(g.env.angle) + 1) % 3)); break;
        case SetAngle: setAngle(static_cast<calc::Angle>(arg)); break;
        case SetStyle: g.fmt.style = static_cast<calc::Style>(arg); refresh(); saveSettings(); break;
        case SetDigits: g.fmt.digits = arg; refresh(); saveSettings(); break;
        case SetThousands: g.fmt.thousands = !g.fmt.thousands; refresh(); saveSettings(); break;
        case SetTrailing: g.fmt.trailingZeros = !g.fmt.trailingZeros; refresh(); saveSettings(); break;
        case BaseChip: setBase(arg); break;
        case WordChip: setWord(arg); break;
        case BaseLine: copyText(arg < 0 ? std::string() : calc::baseText(g.valueOk ? calc::detail::toWord(g.env, g.value) : 0, arg, g.env.wordBits)); break;
        case TabBtn: g.tab = static_cast<SideTab>(arg); g.sideScroll = 0; saveSettings(); break;
        case HistLoad: if (arg >= 0 && arg < static_cast<int>(g.history.size())) setExpr(g.history[static_cast<size_t>(arg)].expr); break;
        case HistInsert: if (arg >= 0 && arg < static_cast<int>(g.history.size()) && !g.history[static_cast<size_t>(arg)].result.empty()) insertText(g.history[static_cast<size_t>(arg)].result); break;
        case HistClear: g.history.clear(); saveHistory(); break;
        case VarInsert: if (arg >= 0 && arg < static_cast<int>(g.names.size())) insertText(g.names[static_cast<size_t>(arg)]); break;
        case FnInsert: if (arg >= 0 && arg < static_cast<int>(g.names.size())) insertText(g.names[static_cast<size_t>(arg)] + "("); break;
        case VarDelete: if (arg >= 0 && arg < static_cast<int>(g.names.size())) { g.env.vars.erase(g.names[static_cast<size_t>(arg)]); saveNames(); refresh(); } break;
        case FnDelete: if (arg >= 0 && arg < static_cast<int>(g.names.size())) { g.env.fns.erase(g.names[static_cast<size_t>(arg)]); saveNames(); refresh(); } break;
        case CatBtn: setCategory(arg); break;
        case FromItem: g.fromUnit = arg; break;
        case ToItem: g.toUnit = arg; break;
        case SwapBtn: std::swap(g.fromUnit, g.toUnit); break;
        case CopyBtn: { double v; if (convertedValue(v)) copyText(unitconv::unFmt(v)); break; }
        default: return;
    }
    g.dirty = true;
}

void onWheel(double v) {
    g.scrollAt = Clock::now();
    if (g.mode == Mode::Convert && g.fromRect.contains(g.px, g.py)) g.fromScroll = std::max(0.0, g.fromScroll + v);
    else if (g.mode == Mode::Convert && g.toRect.contains(g.px, g.py)) g.toScroll = std::max(0.0, g.toScroll + v);
    else if (g.sideOpen && g.sideRect.contains(g.px, g.py)) g.sideScroll = std::clamp(g.sideScroll + v, 0.0, std::max(0.0, g.sideMax));
    g.dirty = true;
}

// ---- Wayland ---------------------------------------------------------------------------------------------------------------------------
void onFrameDone(void*, wl_callback* cb, uint32_t) { wl_callback_destroy(cb); g.frameCallback = nullptr; }
const wl_callback_listener kFrameListener = {onFrameDone};
void onBufferRelease(void* data, wl_buffer*) { static_cast<Buffer*>(data)->busy = false; }
const wl_buffer_listener kBufferListener = {onBufferRelease};

Buffer* acquireBuffer(int width, int height, double scale) {
    Buffer* spare = nullptr;
    for (auto& slot : g.buffers) {
        if (slot.busy) continue;
        if (slot.buffer && slot.frame.lw == width && slot.frame.lh == height && slot.frame.scale == scale) return &slot;
        if (!spare) spare = &slot;
    }
    if (!spare) return nullptr;
    spare->clear();
    auto& frame = spare->frame;
    if (!hidpi::begin(frame, width, height, scale, "end4pC-calculat3")) return nullptr;
    wl_shm_pool* pool = wl_shm_create_pool(g.shm, frame.fd, static_cast<int32_t>(frame.size));
    if (pool) {
        spare->buffer = wl_shm_pool_create_buffer(pool, 0, frame.pw, frame.ph, frame.stride, WL_SHM_FORMAT_ARGB8888);
        wl_shm_pool_destroy(pool);
    }
    close(frame.fd);
    frame.fd = -1;
    if (!spare->buffer) { spare->clear(); return nullptr; }
    wl_buffer_add_listener(spare->buffer, &kBufferListener, spare);
    return spare;
}

void render() {
    if (!g.configured || !g.surface || g.frameCallback) return;
    Buffer* slot = acquireBuffer(g.width, g.height, g.scale.factor());
    if (!slot) return;
    g_scale = g.scale.factor();
    hidpi::Frame& f = slot->frame;
    cairo_t* cr = mkcr(f.surface);
    cairo_set_operator(cr, CAIRO_OPERATOR_SOURCE);
    cairo_set_source_rgba(cr, 0, 0, 0, 0);
    cairo_paint(cr);
    cairo_set_operator(cr, CAIRO_OPERATOR_OVER);
    drawWindow(cr, g.width, g.height);
    cairo_destroy(cr);
    cairo_surface_flush(f.surface);
    g.frameCallback = wl_surface_frame(g.surface);
    if (g.frameCallback) wl_callback_add_listener(g.frameCallback, &kFrameListener, nullptr);
    slot->busy = true;
    hidpi::present(g.surface, slot->buffer, f, g.scale);
    g.dirty = false;
    setHover();
}

void onWmPing(void*, xdg_wm_base* wm, uint32_t serial) { xdg_wm_base_pong(wm, serial); }
const xdg_wm_base_listener kWmListener = {onWmPing};
void onXdgConfigure(void*, xdg_surface* s, uint32_t serial) { xdg_surface_ack_configure(s, serial); g.configured = true; g.dirty = true; }
const xdg_surface_listener kXdgSurfaceListener = {onXdgConfigure};
void onTopConfigure(void*, xdg_toplevel*, int32_t w, int32_t h, wl_array*) {
    if (w > 0 && h > 0) { g.width = std::max(kMinW, w); g.height = std::max(kMinH, h); }
    g.dirty = true;
}
void onTopClose(void*, xdg_toplevel*) { requestQuit(); }
const xdg_toplevel_listener kToplevelListener = {onTopConfigure, onTopClose, nullptr, nullptr};

void onPEnter(void*, wl_pointer*, uint32_t serial, wl_surface*, wl_fixed_t x, wl_fixed_t y) { g.enterSerial = serial; g.cursorShape = -1; g.inside = true; g.px = wl_fixed_to_double(x); g.py = wl_fixed_to_double(y); setHover(); }
void onPLeave(void*, wl_pointer*, uint32_t, wl_surface*) { g.inside = false; setHover(); }
void onPMotion(void*, wl_pointer*, uint32_t, wl_fixed_t x, wl_fixed_t y) { g.px = wl_fixed_to_double(x); g.py = wl_fixed_to_double(y); onMotion(); }
void onPButton(void*, wl_pointer*, uint32_t, uint32_t, uint32_t button, uint32_t state) { if (state == WL_POINTER_BUTTON_STATE_PRESSED) onClick(button); else onRelease(button); }
void onPAxis(void*, wl_pointer*, uint32_t, uint32_t axis, wl_fixed_t value) { if (axis == WL_POINTER_AXIS_VERTICAL_SCROLL) onWheel(wl_fixed_to_double(value)); }
const wl_pointer_listener kPointerListener = {onPEnter, onPLeave, onPMotion, onPButton, onPAxis, [](void*, wl_pointer*) {}, [](void*, wl_pointer*, uint32_t) {},
                                              [](void*, wl_pointer*, uint32_t, uint32_t) {}, [](void*, wl_pointer*, uint32_t, int32_t) {}, nullptr, nullptr, nullptr};

void onKKeymap(void*, wl_keyboard*, uint32_t format, int32_t fd, uint32_t size) {
    if (format == WL_KEYBOARD_KEYMAP_FORMAT_XKB_V1) {
        void* map = mmap(nullptr, size, PROT_READ, MAP_PRIVATE, fd, 0);
        if (map != MAP_FAILED) {
            if (!g.xkbCtx) g.xkbCtx = xkb_context_new(XKB_CONTEXT_NO_FLAGS);
            xkb_keymap* km = xkb_keymap_new_from_string(g.xkbCtx, static_cast<const char*>(map), XKB_KEYMAP_FORMAT_TEXT_V1, XKB_KEYMAP_COMPILE_NO_FLAGS);
            munmap(map, size);
            if (km) {
                if (g.xkbState) xkb_state_unref(g.xkbState);
                if (g.xkbMap) xkb_keymap_unref(g.xkbMap);
                g.xkbMap = km;
                g.xkbState = xkb_state_new(km);
            }
        }
    }
    close(fd);
}
void onKKey(void*, wl_keyboard*, uint32_t, uint32_t, uint32_t key, uint32_t state) {
    if (state == WL_KEYBOARD_KEY_STATE_RELEASED) { if (key == g.repeatKey) g.repeatKey = 0; return; }
    if (handleKey(key) && g.kbRate > 0) { g.repeatKey = key; g.repeatAt = Clock::now() + std::chrono::milliseconds(g.kbDelay); }
    else g.repeatKey = 0;
}
void onKMods(void*, wl_keyboard*, uint32_t, uint32_t dep, uint32_t lat, uint32_t lock, uint32_t group) { if (g.xkbState) xkb_state_update_mask(g.xkbState, dep, lat, lock, 0, 0, group); }
void onKRepeat(void*, wl_keyboard*, int32_t rate, int32_t delay) { g.kbRate = rate; g.kbDelay = delay; }
const wl_keyboard_listener kKeyboardListener = {onKKeymap, [](void*, wl_keyboard*, uint32_t, wl_surface*, wl_array*) {}, [](void*, wl_keyboard*, uint32_t, wl_surface*) { g.repeatKey = 0; },
                                                onKKey, onKMods, onKRepeat};

void onSeatCaps(void*, wl_seat* seat, uint32_t caps) {
    if ((caps & WL_SEAT_CAPABILITY_POINTER) && !g.pointer) { g.pointer = wl_seat_get_pointer(seat); wl_pointer_add_listener(g.pointer, &kPointerListener, nullptr); }
    if ((caps & WL_SEAT_CAPABILITY_KEYBOARD) && !g.keyboard) { g.keyboard = wl_seat_get_keyboard(seat); wl_keyboard_add_listener(g.keyboard, &kKeyboardListener, nullptr); }
}
const wl_seat_listener kSeatListener = {onSeatCaps, [](void*, wl_seat*, const char*) {}};

void onGlobal(void*, wl_registry* reg, uint32_t name, const char* iface, uint32_t version) {
    if (!std::strcmp(iface, wl_compositor_interface.name)) g.compositor = static_cast<wl_compositor*>(wl_registry_bind(reg, name, &wl_compositor_interface, std::min(version, 4u)));
    else if (!std::strcmp(iface, wl_shm_interface.name)) g.shm = static_cast<wl_shm*>(wl_registry_bind(reg, name, &wl_shm_interface, 1));
    else if (!std::strcmp(iface, wp_viewporter_interface.name) && !hidpi::disabled()) g.viewporter = static_cast<wp_viewporter*>(wl_registry_bind(reg, name, &wp_viewporter_interface, 1));
    else if (!std::strcmp(iface, wp_fractional_scale_manager_v1_interface.name) && !hidpi::disabled())
        g.fscaleMgr = static_cast<wp_fractional_scale_manager_v1*>(wl_registry_bind(reg, name, &wp_fractional_scale_manager_v1_interface, 1));
    else if (!std::strcmp(iface, wp_cursor_shape_manager_v1_interface.name)) g.cursorMgr = static_cast<wp_cursor_shape_manager_v1*>(wl_registry_bind(reg, name, &wp_cursor_shape_manager_v1_interface, 1));
    else if (!std::strcmp(iface, wl_seat_interface.name)) {
        g.seat = static_cast<wl_seat*>(wl_registry_bind(reg, name, &wl_seat_interface, std::min(version, 5u)));
        wl_seat_add_listener(g.seat, &kSeatListener, nullptr);
    } else if (!std::strcmp(iface, xdg_wm_base_interface.name)) {
        g.wm = static_cast<xdg_wm_base*>(wl_registry_bind(reg, name, &xdg_wm_base_interface, 1));
        xdg_wm_base_add_listener(g.wm, &kWmListener, nullptr);
    }
}
const wl_registry_listener kRegistryListener = {onGlobal, [](void*, wl_registry*, uint32_t) {}};

bool connectWayland() {
    g.display = wl_display_connect(nullptr);
    if (!g.display) { std::fprintf(stderr, "end4pC-calculat3: no Wayland display\n"); return false; }
    g.registry = wl_display_get_registry(g.display);
    wl_registry_add_listener(g.registry, &kRegistryListener, nullptr);
    if (wl_display_roundtrip(g.display) < 0 || !g.compositor || !g.shm || !g.wm) { std::fprintf(stderr, "end4pC-calculat3: missing Wayland globals\n"); return false; }
    wl_display_roundtrip(g.display);
    g.surface = wl_compositor_create_surface(g.compositor);
    hidpi::attach(g.scale, g.surface, g.viewporter, g.fscaleMgr, [] { g.dirty = true; });
    g.xsurface = xdg_wm_base_get_xdg_surface(g.wm, g.surface);
    xdg_surface_add_listener(g.xsurface, &kXdgSurfaceListener, nullptr);
    g.toplevel = xdg_surface_get_toplevel(g.xsurface);
    xdg_toplevel_add_listener(g.toplevel, &kToplevelListener, nullptr);
    xdg_toplevel_set_title(g.toplevel, "Calculat3");
    xdg_toplevel_set_app_id(g.toplevel, "end4pC-calculat3");
    xdg_toplevel_set_min_size(g.toplevel, kMinW, kMinH);
    wl_surface_commit(g.surface);
    return true;
}


void tick() {
    const auto now = Clock::now();
    if (g.repeatKey && now >= g.repeatAt) {
        if (!handleKey(g.repeatKey)) g.repeatKey = 0;
        g.repeatAt = now + std::chrono::milliseconds(std::max(1, 1000 / std::max(1, g.kbRate)));
    }
    if (mtimeOf(colorsPath()) != g_colorsStamp) { loadColors(); g.dirty = true; }
    if (!g.toast.empty()) g.dirty = true;
    if (std::chrono::duration<double>(now - g.scrollAt).count() < 1.4) g.dirty = true;  // the scroll marks fade
    const bool on = std::chrono::duration_cast<std::chrono::milliseconds>(now - g.caretReset).count() / 530 % 2 == 0;  // the caret blinks (a key press keeps it on)
    if (on != g.caretOn) { g.caretOn = on; g.dirty = true; }
}

// The loop wakes when the caret changes or the next key repeat is due.
int pollTimeout() {
    int t = !g.toast.empty() ? 100 : 250;
    if (g.repeatKey) {
        const auto left = std::chrono::duration_cast<std::chrono::milliseconds>(g.repeatAt - Clock::now()).count();
        t = std::min<int>(t, static_cast<int>(std::max<long long>(1, left)));
    }
    return t;
}

void teardown() {
    if (g.cursorDev) wp_cursor_shape_device_v1_destroy(g.cursorDev);
    if (g.frameCallback) wl_callback_destroy(g.frameCallback);
    if (g.toplevel) xdg_toplevel_destroy(g.toplevel);
    if (g.xsurface) xdg_surface_destroy(g.xsurface);
    hidpi::detach(g.scale);
    if (g.surface) wl_surface_destroy(g.surface);
    for (auto& b : g.buffers) b.clear();
    if (g.display) { wl_display_flush(g.display); wl_display_disconnect(g.display); }
    if (g.composeState) xkb_compose_state_unref(g.composeState);
    if (g.composeTable) xkb_compose_table_unref(g.composeTable);
    if (g.xkbState) xkb_state_unref(g.xkbState);
    if (g.xkbMap) xkb_keymap_unref(g.xkbMap);
    if (g.xkbCtx) xkb_context_unref(g.xkbCtx);
}

volatile sig_atomic_t g_term = 0;
void onTermSignal(int) { g_term = 1; }

int run(int argc, char** argv) {
    std::string lang;
    const std::string cfg = readFile(configPath());
    jsonValue(cfg, "language", lang);
    std::string mat, style, scale;
    matsym::assetsDir() = assetsDir();
    matsym::enabled() = jsonValue(cfg, "materialIcons", mat) && mat == "1";
    if (jsonValue(cfg, "iconScale", scale) && !scale.empty()) g_iconScale = std::clamp(std::atoi(scale.c_str()), 60, 150);
    if (jsonValue(cfg, "iconStyle", style) && !style.empty()) g_iconStyle = style;
    i18n::load(lang, assetsDir(), dataDir() + "/i18n");
    applyShellFont(fontFamilyFromConfig(dataDir() + "/config.json"), fontWeightFromConfig(dataDir() + "/config.json", "fontWeightText", 450), fontWeightFromConfig(dataDir() + "/config.json", "fontWeightTitle", 550));
    loadColors();
    loadSettings();
    loadHistory();
    loadNames();
    if (!connectWayland()) return 1;
    g.xkbCtx = g.xkbCtx ? g.xkbCtx : xkb_context_new(XKB_CONTEXT_NO_FLAGS);
    {
        const char* loc = std::getenv("LC_ALL");
        if (!loc || !*loc) loc = std::getenv("LC_CTYPE");
        if (!loc || !*loc) loc = std::getenv("LANG");
        g.composeTable = xkb_compose_table_new_from_locale(g.xkbCtx, loc && *loc ? loc : "C", XKB_COMPOSE_COMPILE_NO_FLAGS);
        if (g.composeTable) g.composeState = xkb_compose_state_new(g.composeTable, XKB_COMPOSE_STATE_NO_FLAGS);
    }
    cairo_surface_t* dummy = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, 1, 1);
    cairo_t* dcr = mkcr(dummy);
    g_measure = pango_cairo_create_layout(dcr);

    int wake[2];
    if (pipe2(wake, O_CLOEXEC | O_NONBLOCK) < 0) return 1;
    g_wakeFd = wake[1];
    g.fmt.wordBits = g.env.wordBits;
    if (argc > 1) {  // an expression on the command line: typed, and worked out
        std::string given;
        for (int i = 1; i < argc; i++) given += (i > 1 ? " " : "") + std::string(argv[i]);
        setExpr(given);
        evaluateNow();
    }

    std::signal(SIGTERM, onTermSignal);
    std::signal(SIGINT, onTermSignal);
    std::signal(SIGHUP, onTermSignal);
    std::signal(SIGPIPE, SIG_IGN);
    while (g.running && !g_term) {
        while (wl_display_prepare_read(g.display) != 0) wl_display_dispatch_pending(g.display);
        wl_display_flush(g.display);
        pollfd fds[] = {{wl_display_get_fd(g.display), POLLIN, 0}, {wake[0], POLLIN, 0}};
        if (poll(fds, 2, pollTimeout()) < 0 && errno != EINTR) { wl_display_cancel_read(g.display); break; }
        if (fds[0].revents & POLLIN) wl_display_read_events(g.display);
        else wl_display_cancel_read(g.display);
        wl_display_dispatch_pending(g.display);
        if (fds[0].revents & (POLLERR | POLLHUP)) break;
        if (fds[1].revents & POLLIN) {
            char junk[64];
            while (read(wake[0], junk, sizeof junk) > 0) {}
            g.dirty = true;
        }
        tick();
        if (g.dirty) render();
    }
    teardown();
    g_object_unref(g_measure);
    cairo_destroy(dcr);
    cairo_surface_destroy(dummy);
    return 0;
}
