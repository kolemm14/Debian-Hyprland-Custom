// What Calculat3 draws. Included once by calculat3.cpp, inside its anonymous namespace.
#pragma once

bool hot(const Rect& r, int id, int arg = 0) {
    g.hits.push_back({r, id, arg});
    return g.hoverId == id && g.hoverArg == arg;
}

void discButton(cairo_t* cr, const Rect& r, int id, const char* ic, bool active = false, bool danger = false, int arg = 0, bool enabled = true) {
    const bool hov = enabled && hot(r, id, arg);
    Color bg = active ? color("secondary_container") : color("surface_container_high");
    const Color fg = danger && hov ? color("on_error_container") : active ? color("on_secondary_container") : color("on_surface");
    if (danger && hov) bg = color("error_container");
    src(cr, hov ? mix(fg, bg, 0.12) : bg, enabled ? 1.0 : 0.5);
    cairo_arc(cr, r.x + r.w / 2, r.y + r.h / 2, r.w / 2, 0, 2 * M_PI);
    cairo_fill(cr);
    icon(cr, ic, r.x + (r.w - 22) / 2, r.y + (r.h - 22) / 2, 22, fg, enabled ? 1.0 : 0.38);
}

// A pill with a label: the chips of the modes, the units and the settings. Returns its width.
double chipWidth(const std::string& label, double px = 14) { return textWidth(label, px, true) + 32; }
void chip(cairo_t* cr, const Rect& r, const std::string& label, bool on, int id, int arg = 0, double px = 14) {
    const bool hov = hot(r, id, arg);
    const Color bg = on ? color("secondary_container") : color("surface_container_high"), fg = on ? color("on_secondary_container") : color("on_surface");
    src(cr, hov ? mix(fg, bg, 0.1) : bg);
    rrect(cr, r.x, r.y, r.w, r.h, r.h / 2);
    cairo_fill(cr);
    text(cr, label, r.x, r.y + (r.h - textHeight(label, px, true)) / 2, px, true, fg, 1, r.w, 1);
}

// ---- the expression, with its caret and selection ----------------------------------------------------------------------------------------
double g_textX = 0, g_exprPx = 32;
PangoLayout* exprLayout(cairo_t* cr, double px) {
    PangoLayout* l = pango_cairo_create_layout(cr);
    setFont(l, px, false);
    pango_layout_set_text(l, g.expr.c_str(), -1);
    return l;
}
size_t caretFromX(double x) {
    cairo_surface_t* s = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, 1, 1);
    cairo_t* cr = mkcr(s);
    PangoLayout* l = exprLayout(cr, g_exprPx);
    int idx = 0, trailing = 0;
    pango_layout_xy_to_index(l, static_cast<int>((x - g_textX) * PANGO_SCALE), 0, &idx, &trailing);
    size_t pos = static_cast<size_t>(idx);
    if (trailing) pos = utf8Next(g.expr, pos);
    if (x - g_textX >= textWidth(g.expr, g_exprPx, false)) pos = g.expr.size();
    if (x < g_textX) pos = 0;
    g_object_unref(l);
    cairo_destroy(cr);
    cairo_surface_destroy(s);
    return std::min(pos, g.expr.size());
}

void drawExpression(cairo_t* cr, const Rect& r) {
    const double inner = r.w - 32;
    double px = 34;
    while (px > 22 && textWidth(g.expr, px, false) > inner) px -= 2;
    g_exprPx = px;
    const double tw = textWidth(g.expr, px, false), th = textHeight("0", px, false), y = r.y + (r.h - th) / 2;
    cairo_save(cr);
    cairo_rectangle(cr, r.x + 8, r.y, r.w - 16, r.h);
    cairo_clip(cr);
    if (g.expr.empty()) {
        text(cr, "0", r.x, y, px, false, color("on_surface_variant"), 0.5, r.w - 16, 2);
        g_textX = r.x + r.w - 16;
    }
    PangoLayout* l = exprLayout(cr, px);
    PangoRectangle cp;
    pango_layout_index_to_pos(l, static_cast<int>(g.caret), &cp);
    const double caretX = cp.x / double(PANGO_SCALE);
    double x = r.x + r.w - 16 - tw;  // right aligned while it fits
    if (tw > inner) {                // longer than the display: the caret stays in view
        x = r.x + 16 - g.textOffset;
        if (x + caretX > r.x + r.w - 24) g.textOffset += x + caretX - (r.x + r.w - 24);
        if (x + caretX < r.x + 24) g.textOffset -= r.x + 24 - (x + caretX);
        g.textOffset = std::clamp(g.textOffset, 0.0, std::max(0.0, tw - inner));
        x = r.x + 16 - g.textOffset;
    } else g.textOffset = 0;
    g_textX = x;
    if (hasSelection()) {
        PangoRectangle a, b;
        pango_layout_index_to_pos(l, static_cast<int>(std::min(g.caret, g.anchor)), &a);
        pango_layout_index_to_pos(l, static_cast<int>(std::max(g.caret, g.anchor)), &b);
        src(cr, color("primary"), 0.28);
        cairo_rectangle(cr, x + a.x / double(PANGO_SCALE), y, (b.x - a.x) / double(PANGO_SCALE), th);
        cairo_fill(cr);
    }
    if (!g.expr.empty()) {
        src(cr, color("on_surface"));
        cairo_move_to(cr, x, y);
        pango_cairo_show_layout(cr, l);
    }
    if (g.caretOn && !hasSelection()) {
        src(cr, color("primary"));
        cairo_rectangle(cr, x + caretX, y + 2, 2, th - 4);
        cairo_fill(cr);
    }
    g_object_unref(l);
    cairo_restore(cr);
}

// ---- the keypad --------------------------------------------------------------------------------------------------------------------------
Key mk(const char* label, const char* insert, KeyKind kind = KeyKind::Func, Act act = Act::Insert) {
    Key k;
    k.label = label;
    k.insert = insert;
    k.kind = kind;
    k.act = act;
    return k;
}
std::vector<Key> basicKeys() {
    return {mk("C", "", KeyKind::Clear, Act::Clear), mk("(", "(", KeyKind::Func), mk(")", ")", KeyKind::Func), mk("\xE2\x8C\xAB", "", KeyKind::Back, Act::Back),
            mk("%", "%", KeyKind::Func), mk("\xE2\x88\x9A", "\xE2\x88\x9A(", KeyKind::Func), mk("x\xC2\xB2", "\xC2\xB2", KeyKind::Func), mk("\xC3\xB7", "\xC3\xB7", KeyKind::Op),
            mk("7", "7", KeyKind::Digit), mk("8", "8", KeyKind::Digit), mk("9", "9", KeyKind::Digit), mk("\xC3\x97", "\xC3\x97", KeyKind::Op),
            mk("4", "4", KeyKind::Digit), mk("5", "5", KeyKind::Digit), mk("6", "6", KeyKind::Digit), mk("\xE2\x88\x92", "\xE2\x88\x92", KeyKind::Op),
            mk("1", "1", KeyKind::Digit), mk("2", "2", KeyKind::Digit), mk("3", "3", KeyKind::Digit), mk("+", "+", KeyKind::Op),
            mk("\xC2\xB1", "", KeyKind::Digit, Act::Negate), mk("0", "0", KeyKind::Digit), mk(".", ".", KeyKind::Digit), mk("=", "", KeyKind::Equals, Act::Equals)};
}
std::vector<Key> scientificKeys() {
    return {mk("\xCF\x80", "\xCF\x80"), mk("e", "e"), mk("i", "i"), mk("ans", "ans"), mk("n!", "!"),
            mk("sin", "sin("), mk("cos", "cos("), mk("tan", "tan("), mk("sinh", "sinh("), mk("cosh", "cosh("),
            mk("sin\xE2\x81\xBB\xC2\xB9", "asin("), mk("cos\xE2\x81\xBB\xC2\xB9", "acos("), mk("tan\xE2\x81\xBB\xC2\xB9", "atan("), mk("tanh", "tanh("), mk("mod", " mod "),
            mk("ln", "ln("), mk("log", "log("), mk("log\xE2\x82\x82", "log2("), mk("e\xCB\xA3", "e^"), mk("10\xCB\xA3", "10^"),
            mk("x\xCA\xB8", "^"), mk("\xCA\xB8\xE2\x88\x9Ax", "root("), mk("|x|", "abs("), mk("1/x", "1\xC3\xB7("), mk("nCr", "ncr("),
            mk("floor", "floor("), mk("ceil", "ceil("), mk("round", "round("), mk("gcd", "gcd("), mk("nPr", "npr(")};
}
std::vector<Key> programmingKeys() {
    return {mk("A", "A", KeyKind::Digit), mk("B", "B", KeyKind::Digit), mk("<<", "<<"), mk(">>", ">>"),
            mk("C", "C", KeyKind::Digit), mk("D", "D", KeyKind::Digit), mk("AND", " and "), mk("OR", " or "),
            mk("E", "E", KeyKind::Digit), mk("F", "F", KeyKind::Digit), mk("XOR", " xor "), mk("NOT", "not "),
            mk("NAND", " nand "), mk("NOR", " nor "), mk("XNOR", " xnor "), mk("ones", "ones("),
            mk("twos", "twos("), mk("0x", "0x"), mk("0b", "0b"), mk("0o", "0o"),
            mk("ans", "ans"), mk("mod", " mod "), mk("x\xCA\xB8", "^"), mk("\xE2\x88\x9A", "\xE2\x88\x9A(")};
}

bool digitAllowed(const Key& k) {
    if (g.mode != Mode::Programming || k.kind != KeyKind::Digit || k.insert.size() != 1 || !std::isxdigit(static_cast<unsigned char>(k.insert[0]))) return true;
    const char c = k.insert[0];
    const int v = std::isdigit(static_cast<unsigned char>(c)) ? c - '0' : std::toupper(static_cast<unsigned char>(c)) - 'A' + 10;
    return v < g.fmt.base;
}

// A block of keys, `cols` wide, in `area`. The keys are added to g.keys (a click carries the index).
void drawKeyBlock(cairo_t* cr, const Rect& area, std::vector<Key> keys, int cols) {
    const int rows = (static_cast<int>(keys.size()) + cols - 1) / cols;
    const double kw = (area.w - kGap * (cols - 1)) / cols, kh = (area.h - kGap * (rows - 1)) / rows;
    for (size_t i = 0; i < keys.size(); i++) {
        Key& k = keys[i];
        if (k.kind == KeyKind::Digit && k.act == Act::Insert) k.enabled = digitAllowed(k);
        const Rect r{area.x + (i % static_cast<size_t>(cols)) * (kw + kGap), area.y + (i / static_cast<size_t>(cols)) * (kh + kGap), kw, kh};
        const int idx = static_cast<int>(g.keys.size());
        g.keys.push_back(k);
        const bool hov = k.enabled && hot(r, KeyBtn, idx);
        Color bg, fg;
        switch (k.kind) {
            case KeyKind::Digit: bg = color("surface_container_highest"); fg = color("on_surface"); break;
            case KeyKind::Op: bg = color("secondary_container"); fg = color("on_secondary_container"); break;
            case KeyKind::Equals: bg = color("primary"); fg = color("on_primary"); break;
            case KeyKind::Clear: bg = color("tertiary_container"); fg = color("on_tertiary_container"); break;
            case KeyKind::Back: bg = color("tertiary_container"); fg = color("on_tertiary_container"); break;
            default: bg = color("surface_container_high"); fg = color("on_surface_variant"); break;
        }
        src(cr, hov ? mix(fg, bg, 0.12) : bg, k.enabled ? 1.0 : 0.45);
        rrect(cr, r.x, r.y, r.w, r.h, std::min(kh, kw) * 0.36);
        cairo_fill(cr);
        double px = std::min(22.0, kh * 0.4);
        const bool symbol = k.kind == KeyKind::Digit || k.kind == KeyKind::Op || k.kind == KeyKind::Equals;
        if (!symbol) while (px > 11 && textWidth(k.label, px, false) > kw - 10) px -= 1;
        const bool bold = k.kind == KeyKind::Equals || k.kind == KeyKind::Op;
        text(cr, k.label, r.x, r.y + (r.h - textHeight(k.label, px, bold)) / 2, px, bold, fg, k.enabled ? 1.0 : 0.4, r.w, 1);
    }
}

// The keypad of the mode: the whole width of the card, so its edges line up with the display above it.
void drawKeypad(cairo_t* cr, const Rect& area) {
    if (g.mode == Mode::Basic) { drawKeyBlock(cr, area, basicKeys(), 4); return; }
    const int leftCols = g.mode == Mode::Scientific ? 5 : 4, cols = leftCols + 4;
    const double gap = 16, leftW = (area.w - gap) * leftCols / cols, rightW = area.w - gap - leftW;
    drawKeyBlock(cr, {area.x, area.y, leftW, area.h}, g.mode == Mode::Scientific ? scientificKeys() : programmingKeys(), leftCols);
    drawKeyBlock(cr, {area.x + leftW + gap, area.y, rightW, area.h}, basicKeys(), 4);
}

// ---- the display card --------------------------------------------------------------------------------------------------------------------
const char* angleName(calc::Angle a) { return a == calc::Angle::Deg ? "DEG" : a == calc::Angle::Rad ? "RAD" : "GRAD"; }

// The result of the conversion in the display of the converter.
std::string convertedLine() {
    double v;
    if (!convertedValue(v)) return "";
    return unitconv::unFmt(v) + " " + category().units[static_cast<size_t>(g.toUnit)].sym;
}

double drawDisplay(cairo_t* cr, const Rect& r) {
    src(cr, color("surface_container"));
    rrect(cr, r.x, r.y, r.w, r.h, 22);
    cairo_fill(cr);
    const double exprH = 64, resultH = 34;
    const Rect eb{r.x, r.y + 14, r.w, exprH};
    hot(eb, DisplayBox);
    drawExpression(cr, eb);
    const Rect rb{r.x + 16, eb.y + eb.h + 4, r.w - 32, resultH};
    std::string line = g.mode == Mode::Convert ? convertedLine() : g.preview;
    if (!g.error.empty()) line = g.error;
    if (!line.empty()) {
        const bool bad = !g.error.empty();
        const bool hov = !bad && hot(rb, ResultLine);
        double px = 24;
        while (px > 14 && textWidth(line, px, !bad) > rb.w) px -= 1;
        text(cr, line, rb.x, rb.y + (rb.h - textHeight(line, px, !bad)) / 2, px, !bad, color(bad ? "error" : hov ? "primary" : "on_surface_variant"), 1, rb.w, 2);
    }
    if (g.mode == Mode::Scientific) {  // the angle unit: a click goes to the next
        const std::string label = angleName(g.env.angle);
        const Rect a{r.x + 14, r.y + 12, chipWidth(label, 12), 28};
        chip(cr, a, label, false, AngleChip, 0, 12);
    }
    return r.h;
}

// The bases of the programming mode: chips for the base and the word size, and the value in the four bases.
void drawBases(cairo_t* cr, const Rect& r) {
    src(cr, color("surface_container"));
    rrect(cr, r.x, r.y, r.w, r.h, 22);
    cairo_fill(cr);
    double x = r.x + 14;
    const double y = r.y + 12, h = 32;
    for (auto [label, base] : {std::pair<const char*, int>{"HEX", 16}, {"DEC", 10}, {"OCT", 8}, {"BIN", 2}}) {
        const double w = chipWidth(label, 13);
        chip(cr, {x, y, w, h}, label, g.fmt.base == base, BaseChip, base, 13);
        x += w + 6;
    }
    double rx = r.x + r.w - 14;
    for (int bits : {64, 32, 16, 8}) {
        const std::string label = std::to_string(bits);
        const double w = std::max(chipWidth(label, 13) - 8, h);
        chip(cr, {rx - w, y, w, h}, label, g.env.wordBits == bits, WordChip, bits, 13);
        rx -= w + 6;
    }
    text(cr, "bit", rx - textWidth("bit", 12, false), y + (h - textHeight("bit", 12, false)) / 2, 12, false, color("on_surface_variant"));
    uint64_t word = 0;
    bool ok = g.valueOk;
    if (ok) { try { word = calc::detail::toWord(g.env, g.value); } catch (const calc::detail::Fail&) { ok = false; } }
    const double rowTop = y + h + 10, rowH = (r.y + r.h - 10 - rowTop) / 4;
    int row = 0;
    for (auto [label, base] : {std::pair<const char*, int>{"HEX", 16}, {"DEC", 10}, {"OCT", 8}, {"BIN", 2}}) {
        const Rect line{r.x + 8, rowTop + row * rowH, r.w - 16, rowH};
        const bool hov = hot(line, BaseLine, base);
        if (hov) { src(cr, color("on_surface"), 0.06); rrect(cr, line.x, line.y, line.w, line.h, 10); cairo_fill(cr); }
        text(cr, label, line.x + 8, line.y + (line.h - textHeight(label, 12, true)) / 2, 12, true, color("on_surface_variant"), 0.8);
        std::string v = ok ? calc::groupedBase(calc::baseText(word, base, g.env.wordBits), base) : "—";
        double px = 15;
        while (px > 10 && textWidth(v, px, false) > line.w - 64) px -= 1;
        text(cr, v, line.x + 52, line.y + (line.h - textHeight(v, px, false)) / 2, px, false, color("on_surface"), 1, line.w - 60, 2);
        row++;
    }
}

// ---- the converter -----------------------------------------------------------------------------------------------------------------------
void drawUnitList(cairo_t* cr, const Rect& r, double& scroll, int selected, int id, const char* title, Rect& store) {
    store = r;
    text(cr, title, r.x + 6, r.y, 13, true, color("on_surface_variant"));
    const Rect box{r.x, r.y + 24, r.w, r.h - 24};
    src(cr, color("surface_container"));
    rrect(cr, box.x, box.y, box.w, box.h, 22);
    cairo_fill(cr);
    const auto& units = category().units;
    const double rowH = 44, pad = 8, total = units.size() * rowH + 2 * pad;
    scroll = std::clamp(scroll, 0.0, std::max(0.0, total - box.h));
    cairo_save(cr);
    rrect(cr, box.x, box.y, box.w, box.h, 22);
    cairo_clip(cr);
    for (size_t i = 0; i < units.size(); i++) {
        const Rect row{box.x + pad, box.y + pad + i * rowH - scroll, box.w - 2 * pad, rowH - 4};
        if (row.y + row.h < box.y || row.y > box.y + box.h) continue;
        const bool on = static_cast<int>(i) == selected, hov = hot(row, id, static_cast<int>(i));
        const Color bg = on ? color("secondary_container") : color("surface_container"), fg = on ? color("on_secondary_container") : color("on_surface");
        if (on || hov) { src(cr, hov && !on ? mix(color("on_surface"), bg, 0.08) : bg); rrect(cr, row.x, row.y, row.w, row.h, row.h / 2); cairo_fill(cr); }
        text(cr, units[i].name, row.x + 16, row.y + (row.h - textHeight(units[i].name, 15, on)) / 2, 15, on, fg, 1, row.w - 90);
        text(cr, units[i].sym, row.x + row.w - 76, row.y + (row.h - textHeight(units[i].sym, 13, false)) / 2, 13, false, fg, 0.7, 60, 2);
    }
    cairo_restore(cr);
    if (total > box.h && std::chrono::duration<double>(Clock::now() - g.scrollAt).count() < 1.2) {  // the scroll mark: only while the wheel moves
        const double th = std::max(30.0, box.h * box.h / total), ty = box.y + (box.h - th) * (scroll / (total - box.h));
        src(cr, color("on_surface_variant"), 0.45);
        rrect(cr, box.x + box.w - 9, ty, 4, th, 2);
        cairo_fill(cr);
    }
}

void drawConverter(cairo_t* cr, const Rect& r) {
    // the categories, in rows that wrap
    const auto& cats = unitconv::unStaticCategories();
    double x = r.x, y = r.y;
    const double ch = 34;
    for (size_t i = 1; i < cats.size(); i++) {
        const std::string label = cats[i].name;
        const double w = chipWidth(label, 13);
        if (x + w > r.x + r.w) { x = r.x; y += ch + 6; }
        chip(cr, {x, y, w, ch}, label, static_cast<int>(i) == g.category, CatBtn, static_cast<int>(i), 13);
        x += w + 6;
    }
    const double top = y + ch + 14, h = r.y + r.h - top, swap = 44, listW = (r.w - swap - 16) / 2;
    drawUnitList(cr, {r.x, top, listW, h}, g.fromScroll, g.fromUnit, FromItem, "From", g.fromRect);
    drawUnitList(cr, {r.x + listW + 16 + swap, top, listW, h}, g.toScroll, g.toUnit, ToItem, "To", g.toRect);
    discButton(cr, {r.x + listW + 8, top + 24 + (h - 24) / 2 - swap / 2, swap, swap}, SwapBtn, "square-transfer-horizontal");
}

// ---- the main card -----------------------------------------------------------------------------------------------------------------------
void drawMain(cairo_t* cr, const Rect& r) {
    src(cr, color("surface_container_low"));
    rrect(cr, r.x, r.y, r.w, r.h, kRadius);
    cairo_fill(cr);
    const double pad = 16;
    Rect in{r.x + pad, r.y + pad, r.w - 2 * pad, r.h - 2 * pad};
    // the modes
    double x = in.x;
    const double mh = 38;
    int idx = 0;
    for (const char* label : {"Basic", "Scientific", "Programming", "Convert"}) {
        const std::string t = i18n::tr(label);
        const double w = chipWidth(t);
        chip(cr, {x, in.y, w, mh}, t, static_cast<int>(g.mode) == idx, ModeBtn, idx);
        x += w + 6;
        idx++;
    }
    double y = in.y + mh + 12;
    g.keys.clear();
    if (g.mode == Mode::Convert) {
        drawDisplay(cr, {in.x, y, in.w, 124});
        drawConverter(cr, {in.x, y + 124 + 12, in.w, in.y + in.h - (y + 124 + 12)});
        return;
    }
    const double displayH = 124;
    drawDisplay(cr, {in.x, y, in.w, displayH});
    y += displayH + 12;
    if (g.mode == Mode::Programming) {
        const double basesH = 12 + 32 + 10 + 4 * 26 + 6;
        drawBases(cr, {in.x, y, in.w, basesH});
        y += basesH + 12;
    }
    drawKeypad(cr, {in.x, y, in.w, in.y + in.h - y});
}

// ---- the side panel ----------------------------------------------------------------------------------------------------------------------
void placeholder(cairo_t* cr, const Rect& r, const char* ic, const char* msg) {
    const double size = 88, cx = r.x + r.w / 2, top = r.y + r.h / 2 - size / 2 - 22;
    shapePath(cr, "Cookie12Sided", cx - size / 2, top, size);
    src(cr, color("primary_container"));
    cairo_fill(cr);
    icon(cr, ic, cx - 22, top + size / 2 - 22, 44, color("on_primary_container"));
    text(cr, msg, r.x + 16, top + size + 16, 15, false, color("on_surface_variant"), 1, r.w - 32, 1, true);
}

std::string signature(const calc::FnInfo& f) {
    std::string s = std::string(f.name) + "(";
    static const char* names[] = {"x", "y", "z"};
    if (f.maxArgs > 3) s += "x, \xE2\x80\xA6";
    else for (int i = 0; i < f.maxArgs; i++) s += std::string(i ? ", " : "") + names[i];
    return s + ")";
}

void drawSide(cairo_t* cr, const Rect& r) {
    src(cr, color("surface_container_low"));
    rrect(cr, r.x, r.y, r.w, r.h, kRadius);
    cairo_fill(cr);
    hot(r, SidePanel);
    const double pad = 16;
    double x = r.x + pad;
    int idx = 0;
    for (const char* label : {"History", "Variables", "Functions"}) {
        const std::string t = i18n::tr(label);
        const double w = std::min(chipWidth(t, 13) - 4, (r.w - 2 * pad - 12) / 3);
        chip(cr, {x, r.y + pad, w, 34}, t, static_cast<int>(g.tab) == idx, TabBtn, idx, 13);
        x += w + 6;
        idx++;
    }
    const Rect list{r.x + pad, r.y + pad + 34 + 10, r.w - 2 * pad, r.h - pad - 34 - 10 - 12};
    auto highlight = [&](const Rect& it, double rad) { src(cr, color("on_surface"), 0.06); rrect(cr, it.x - 10, it.y, it.w + 20, it.h, rad); cairo_fill(cr); };
    g.sideRect = list;
    cairo_save(cr);
    cairo_rectangle(cr, r.x + 4, list.y, r.w - 8, list.h);
    cairo_clip(cr);
    double y = list.y - g.sideScroll;
    const double startY = y;
    g.names.clear();
    if (g.tab == SideTab::History) {
        if (g.history.empty()) placeholder(cr, list, "history", "No calculations yet");
        else {
            const double clearH = 34;
            const std::string label = i18n::tr("Clear history");
            const double cw = chipWidth(label, 13);
            chip(cr, {list.x + list.w - cw, y, cw, clearH}, label, false, HistClear, 0, 13);
            y += clearH + 8;
            for (int i = static_cast<int>(g.history.size()) - 1; i >= 0; i--) {
                const HistoryItem& h = g.history[static_cast<size_t>(i)];
                const double itemH = h.result.empty() ? 52 : 70;
                const Rect item{list.x, y, list.w, itemH - 4};
                y += itemH;
                if (item.y + item.h < list.y || item.y > list.y + list.h) continue;
                const Rect top{item.x, item.y, item.w, h.result.empty() ? item.h : 30}, bottom{item.x, item.y + 30, item.w, item.h - 30};
                const bool hovTop = hot(top, HistLoad, i), hovBottom = !h.result.empty() && hot(bottom, HistInsert, i);
                if (hovTop || hovBottom) highlight(item, 18);
                text(cr, h.expr, item.x, top.y + 8, 13, false, color(hovTop ? "primary" : "on_surface_variant"), 1, item.w, 2);
                if (!h.result.empty()) text(cr, h.result, item.x, bottom.y + 2, 20, true, color(hovBottom ? "primary" : "on_surface"), 1, item.w, 2);
            }
        }
    } else if (g.tab == SideTab::Variables) {
        if (g.env.vars.empty()) placeholder(cr, list, "hashtag", "No variables yet. Type x = 5 and press Enter");
        else {
            int i = 0;
            for (const auto& [name, v] : g.env.vars) {
                g.names.push_back(name);
                const Rect item{list.x, y, list.w, 52};
                y += 56;
                const bool hov = hot(item, VarInsert, i);
                if (hov) highlight(item, 18);
                text(cr, name, item.x, item.y + 8, 16, true, color(hov ? "primary" : "on_surface"), 1, item.w - 44);
                const std::string value = resultText(v);
                text(cr, value, item.x, item.y + 29, 14, false, color("on_surface_variant"), 1, item.w - 44);
                if (hov || g.hoverId == VarDelete) {
                    const Rect del{item.x + item.w - 32, item.y + 8, 32, 32};
                    const bool dh = hot(del, VarDelete, i);
                    if (dh) { src(cr, color("error_container")); cairo_arc(cr, del.x + 16, del.y + 16, 16, 0, 2 * M_PI); cairo_fill(cr); }
                    icon(cr, "trash-bin-2", del.x + 6, del.y + 6, 20, color(dh ? "on_error_container" : "on_surface_variant"));
                }
                i++;
            }
        }
    } else {
        int i = 0;
        for (const auto& [name, fn] : g.env.fns) {
            std::string sig = name + "(";
            for (size_t p = 0; p < fn.params.size(); p++) sig += (p ? ", " : "") + fn.params[p];
            sig += ")";
            g.names.push_back(name);
            const Rect item{list.x, y, list.w, 52};
            y += 56;
            const bool hov = hot(item, FnInsert, i);
            if (hov) highlight(item, 18);
            text(cr, sig, item.x, item.y + 8, 16, true, color(hov ? "primary" : "on_surface"), 1, item.w - 44);
            text(cr, "= " + fn.body, item.x, item.y + 29, 14, false, color("on_surface_variant"), 1, item.w - 44);
            if (hov || g.hoverId == FnDelete) {
                const Rect del{item.x + item.w - 32, item.y + 8, 32, 32};
                const bool dh = hot(del, FnDelete, i);
                if (dh) { src(cr, color("error_container")); cairo_arc(cr, del.x + 16, del.y + 16, 16, 0, 2 * M_PI); cairo_fill(cr); }
                icon(cr, "trash-bin-2", del.x + 6, del.y + 6, 20, color(dh ? "on_error_container" : "on_surface_variant"));
            }
            i++;
        }
        const size_t userCount = g.names.size();
        for (const calc::FnInfo& f : calc::builtins()) {
            g.names.push_back(f.name);
            const Rect item{list.x, y, list.w, 38};
            y += 40;
            const bool hov = hot(item, FnInsert, static_cast<int>(g.names.size()) - 1);
            if (hov) highlight(item, 14);
            text(cr, signature(f), item.x, item.y + (item.h - textHeight("x", 15, false)) / 2, 15, false, color(hov ? "primary" : "on_surface"), 1, item.w);
        }
        (void)userCount;
    }
    cairo_restore(cr);
    g.sideMax = std::max(0.0, (y - startY) - list.h + 8);
    g.sideScroll = std::clamp(g.sideScroll, 0.0, g.sideMax);
    if (g.sideMax > 0 && std::chrono::duration<double>(Clock::now() - g.scrollAt).count() < 1.2) {  // the scroll mark: only while the wheel moves
        const double total = g.sideMax + list.h, th = std::max(30.0, list.h * list.h / total), ty = list.y + (list.h - th) * (g.sideScroll / g.sideMax);
        src(cr, color("on_surface_variant"), 0.45);
        rrect(cr, list.x + list.w - 6, ty, 4, th, 2);
        cairo_fill(cr);
    }
}

// ---- the settings ------------------------------------------------------------------------------------------------------------------------
void switchRow(cairo_t* cr, const Rect& r, const char* label, bool on, int id) {
    const bool hov = hot(r, id);
    if (hov) { src(cr, color("on_surface"), 0.06); rrect(cr, r.x, r.y, r.w, r.h, 16); cairo_fill(cr); }
    text(cr, label, r.x + 12, r.y + (r.h - textHeight(label, 15, false)) / 2, 15, false, color("on_surface"));
    const double tw = 52, th = 32, tx = r.x + r.w - tw - 12, ty = r.y + (r.h - th) / 2;
    src(cr, color(on ? "primary" : "surface_container_highest"));
    rrect(cr, tx, ty, tw, th, th / 2);
    cairo_fill(cr);
    if (!on) { src(cr, color("outline")); cairo_set_line_width(cr, 2); rrect(cr, tx + 1, ty + 1, tw - 2, th - 2, th / 2 - 1); cairo_stroke(cr); }
    const double hr = on ? 12 : 8;
    src(cr, color(on ? "on_primary" : "outline"));
    cairo_arc(cr, on ? tx + tw - 16 : tx + 16, ty + th / 2, hr, 0, 2 * M_PI);
    cairo_fill(cr);
}

void drawSettings(cairo_t* cr, int W, int H) {
    cairo_set_source_rgba(cr, 0, 0, 0, 0.32);
    cairo_rectangle(cr, 0, 0, W, H);
    cairo_fill(cr);
    hot({0, 0, double(W), double(H)}, Scrim);
    const double w = std::min(460.0, W - 48.0), pad = 24, rowH = 36;
    const double h = pad + 28 + 14 + 3 * (18 + rowH + 14) + 2 * 48 + pad;
    const double x = (W - w) / 2, y = std::max(16.0, (H - h) / 2);
    src(cr, color("surface_container_high"));
    rrect(cr, x, y, w, h, 28);
    cairo_fill(cr);
    hot({x, y, w, h}, PanelCard);
    text(cr, i18n::tr("Settings"), x + pad, y + pad, 22, true, color("on_surface"));
    double cy = y + pad + 28 + 14;
    auto section = [&](const char* label) { text(cr, label, x + pad, cy, 13, true, color("on_surface_variant")); cy += 18; };
    auto chipRow = [&](std::vector<std::pair<std::string, int>> items, int id, int current) {
        double cx = x + pad;
        for (auto& [label, v] : items) {
            const double cw = chipWidth(label, 13);
            if (cx + cw > x + w - pad) { cx = x + pad; cy += rowH + 6; }
            chip(cr, {cx, cy, cw, rowH}, label, v == current, id, v, 13);
            cx += cw + 6;
        }
        cy += rowH + 14;
    };
    section("Angle unit");
    chipRow({{i18n::tr("Degrees"), 0}, {i18n::tr("Radians"), 1}, {i18n::tr("Gradians"), 2}}, SetAngle, static_cast<int>(g.env.angle));
    section("Number format");
    chipRow({{i18n::tr("Automatic"), 0}, {i18n::tr("Fixed"), 1}, {i18n::tr("Scientific"), 2}, {i18n::tr("Engineering"), 3}}, SetStyle, static_cast<int>(g.fmt.style));
    section("Accuracy");
    chipRow({{"6", 6}, {"8", 8}, {"10", 10}, {"12", 12}, {"15", 15}, {"17", 17}}, SetDigits, g.fmt.digits);
    switchRow(cr, {x + pad - 12, cy, w - 2 * pad + 24, 48}, i18n::tr("Thousands separators"), g.fmt.thousands, SetThousands);
    cy += 48;
    switchRow(cr, {x + pad - 12, cy, w - 2 * pad + 24, 48}, i18n::tr("Trailing zeros"), g.fmt.trailingZeros, SetTrailing);
}

// ---- the window --------------------------------------------------------------------------------------------------------------------------
void drawHeader(cairo_t* cr, int W) {
    const double y = kPad, h = kHead;
    double x = kPad;
    shapePath(cr, "Cookie12Sided", x, y, h);
    src(cr, color("primary_container"));
    cairo_fill(cr);
    icon(cr, "calculator", x + (h - 24) / 2, y + (h - 24) / 2, 24, color("on_primary_container"));
    x += h + 10;
    text(cr, "Calculat3", x, y + (h - textHeight("Calculat3", 20, true)) / 2, 20, true, color("on_surface"));
    double rx = W - kPad - h;
    discButton(cr, {rx, y, h, h}, BtnClose, "close-circle", false, true);
    rx -= h + 6;
    discButton(cr, {rx, y, h, h}, BtnSettings, "settings", g.settingsOpen);
    rx -= h + 6;
    discButton(cr, {rx, y, h, h}, BtnSide, "history", g.sideOpen);
}

void drawToast(cairo_t* cr, int W, int H) {
    if (g.toast.empty()) return;
    if (std::chrono::duration<double>(Clock::now() - g.toastAt).count() > 3) { g.toast.clear(); return; }
    const double w = std::min(W - 48.0, textWidth(g.toast, 15, false) + 48), x = (W - w) / 2, y = H - kPad - 62;
    src(cr, color("inverse_surface"));
    rrect(cr, x, y, w, 48, 14);
    cairo_fill(cr);
    text(cr, g.toast, x + 24, y + 14, 15, false, color("inverse_on_surface"), 1, w - 48);
}

void drawWindow(cairo_t* cr, int W, int H) {
    g.hits.clear();
    cairo_rectangle(cr, 0, 0, W, H);
    src(cr, color("background"));
    cairo_fill(cr);
    drawHeader(cr, W);
    const double top = kPad + kHead + 12, bodyH = H - kPad - top, bodyW = W - 2 * kPad;
    const bool side = g.sideOpen && W >= 820;
    const double sideW = 320, gap = 12;
    drawMain(cr, {kPad, top, side ? bodyW - sideW - gap : bodyW, bodyH});
    if (side) drawSide(cr, {kPad + bodyW - sideW, top, sideW, bodyH});
    else g.sideRect = {};
    if (g.settingsOpen) drawSettings(cr, W, H);
    drawToast(cr, W, H);
}
