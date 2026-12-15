// The look of the lyrics tab of Play3r: eight styles (the user picks one with the button of the tab, the choice is kept between runs).
// Included once by ui.h, inside the anonymous namespace of player.cpp.
#pragma once
#include <array>

enum LyricStyle { LyClassic, LyCentre, LyLeft, LyKaraoke, LyTwoLines, LyTimes, LyPill, LyStyleCount };

const char* lyricStyleName(int s) {
    static const std::string names[LyStyleCount] = {i18n::tr("Classic"),   i18n::tr("Centred"),  i18n::tr("Left"),       i18n::tr("Karaoke"),
                                                    i18n::tr("Two lines"), i18n::tr("Timestamps"), i18n::tr("Pill")};
    return names[std::clamp(s, 0, static_cast<int>(LyStyleCount) - 1)].c_str();
}

// How a list style looks: the size of the text, how it is aligned, where the current line rests, and how the other lines step back.
struct LySpec {
    double px = 26, padV = 22, padX = 24, frac = 0.42, minAlpha = 0.28;
    int align = 0;  // 0 left, 1 centre
    double alpha[5] = {1, 0.62, 0.52, 0.42, 0.32};
    double scale[5] = {1, 1, 1, 1, 1};
    double rowRadius = 16;
};

LySpec lySpecOf(int style) {
    LySpec s;
    switch (style) {
        case LyCentre: s.px = 28; s.padV = 28; s.align = 1; s.frac = 0.5; s.padX = 24;
            for (int i = 0; i < 5; i++) { s.alpha[i] = std::array<double, 5>{1, 0.6, 0.38, 0.26, 0.2}[i]; s.scale[i] = std::array<double, 5>{1, 0.95, 0.9, 0.86, 0.84}[i]; }
            s.rowRadius = 20; break;
        case LyLeft: s.px = 30; s.padV = 24; s.frac = 0.38; s.padX = 28;
            for (int i = 0; i < 5; i++) { s.alpha[i] = std::array<double, 5>{1, 0.55, 0.45, 0.36, 0.3}[i]; s.scale[i] = std::array<double, 5>{1, 0.97, 0.95, 0.93, 0.92}[i]; }
            break;
        case LyKaraoke: s.px = 30; s.padV = 24; s.align = 1; s.frac = 0.42; break;
        case LyPill: s.px = 26; s.padV = 24; s.padX = 52; s.frac = 0.42; s.rowRadius = 28; break;
        default:
            for (int i = 0; i < 5; i++) s.alpha[i] = std::max(0.28, 0.62 - i * 0.1);
            s.alpha[0] = 1;
            break;
    }
    return s;
}

// A paragraph of text with its top-left corner at (x, y); `fill` in 0..1 paints that share of the characters (line after line) in `fillColor`
// over the base colour: the karaoke fill.
void lyricParagraph(cairo_t* cr, const std::string& s, double x, double y, double px, double wrap, int align, const Color& base, double baseAlpha, const Color* fillColor, double fill) {
    PangoLayout* l = pango_cairo_create_layout(cr);
    setFont(l, px, true);
    pango_layout_set_width(l, static_cast<int>(wrap * PANGO_SCALE));
    pango_layout_set_wrap(l, PANGO_WRAP_WORD_CHAR);
    pango_layout_set_alignment(l, align == 1 ? PANGO_ALIGN_CENTER : PANGO_ALIGN_LEFT);
    pango_layout_set_text(l, s.c_str(), -1);
    src(cr, base, baseAlpha);
    cairo_move_to(cr, x, y);
    pango_cairo_show_layout(cr, l);
    if (fillColor && fill > 0) {
        const double total = static_cast<double>(std::max<size_t>(1, s.size()));
        double done = fill * total;
        PangoLayoutIter* it = pango_layout_get_iter(l);
        do {
            if (done <= 0) break;
            PangoLayoutLine* ln = pango_layout_iter_get_line_readonly(it);
            PangoRectangle logical;
            pango_layout_iter_get_line_extents(it, nullptr, &logical);
            const double len = std::max(1, ln->length);
            const double share = std::clamp(done / len, 0.0, 1.0);
            done -= len;
            const double lx = x + static_cast<double>(logical.x) / PANGO_SCALE, ly = y + static_cast<double>(logical.y) / PANGO_SCALE;
            cairo_save(cr);
            cairo_rectangle(cr, lx, ly, logical.width / static_cast<double>(PANGO_SCALE) * share + 1, logical.height / static_cast<double>(PANGO_SCALE) + 2);
            cairo_clip(cr);
            src(cr, *fillColor);
            cairo_move_to(cr, x, y);
            pango_cairo_show_layout(cr, l);
            cairo_restore(cr);
        } while (pango_layout_iter_next_line(it));
        pango_layout_iter_free(it);
    }
    g_object_unref(l);
}

// How much of line i is sung, from 0 to 1: with the times of its words, word by word (a word fills while it is sung); without them evenly over the line.
double lyricFill(size_t i) {
    const LyricLine& l = g.lyrics[i];
    const double pos = g.shownPosition;
    if (!l.words.empty()) {
        double done = 0, total = 0;
        for (const LyricWord& w : l.words) {
            total += w.bytes;
            if (pos >= w.to) done += w.bytes;
            else if (pos > w.from) done += w.bytes * (pos - w.from) / std::max(0.05, w.to - w.from);
        }
        return std::clamp(done / std::max(1.0, total), 0.0, 1.0);
    }
    const double t0 = l.time, t1 = i + 1 < g.lyrics.size() ? g.lyrics[i + 1].time : t0 + 5;
    return std::clamp((pos - t0) / std::max(0.5, t1 - t0), 0.0, 1.0);
}

void lyricsEmpty(cairo_t* cr, const Rect& area) {
    const std::string msg = g.lyricsStatus == "loading" ? i18n::tr("Searching the lyrics…") : g.current < 0 ? i18n::tr("Play something to see its lyrics") : i18n::tr("No synced lyrics for this song");
    placeholder(cr, area, "music-notes", msg);
}

// The two-line style: the line before, the current one (big), a bar with the progress of the line, and the next one.
void drawTwoLines(cairo_t* cr, const Rect& area, int cur) {
    const double wrap = area.w - 56;
    const std::string prev = cur - 1 >= 0 ? g.lyrics[static_cast<size_t>(cur - 1)].text : "";
    const std::string now = cur >= 0 ? (g.lyrics[static_cast<size_t>(cur)].text.empty() ? "♪" : g.lyrics[static_cast<size_t>(cur)].text) : "";
    const std::string next = cur + 1 < static_cast<int>(g.lyrics.size()) ? g.lyrics[static_cast<size_t>(cur + 1)].text : "";
    const double hPrev = prev.empty() ? 0 : textHeight(prev, 18, true, wrap), hNow = now.empty() ? 0 : std::max(textHeight(now, 34, true, wrap), 84.0),
                 hNext = next.empty() ? 0 : textHeight(next, 22, true, wrap);
    constexpr double gap = 12, bar = 4;
    const double total = hPrev + hNow + hNext + bar + 12 + gap * 3;
    double y = area.y + (area.h - total) / 2;
    auto row = [&](const std::string& s, double h, double px, int idx, const Color& c, double alpha) {
        if (s.empty()) return;
        const Rect r{area.x + 16, y, area.w - 32, h};
        const bool hov = hotIn(r, area, LyricRow, idx);
        if (hov) { src(cr, color("on_surface"), 0.06); rrect(cr, r.x, r.y, r.w, r.h, 16); cairo_fill(cr); }
        const double th = textHeight(s, px, true, wrap);
        lyricParagraph(cr, s, area.x + 28, y + (h - th) / 2, px, wrap, 1, c, hov ? std::max(alpha, 0.75) : alpha, nullptr, 0);
        y += h + gap;
    };
    row(prev, hPrev, 18, cur - 1, color("on_surface"), 0.4);
    row(now, hNow, 34, cur, color("primary"), 1);
    if (cur >= 0) {
        const double t0 = g.lyrics[static_cast<size_t>(cur)].time;
        const double t1 = cur + 1 < static_cast<int>(g.lyrics.size()) ? g.lyrics[static_cast<size_t>(cur + 1)].time : t0 + 5;
        const double f = std::clamp((g.shownPosition - t0) / std::max(0.5, t1 - t0), 0.0, 1.0);
        const double bx = area.x + (area.w - 120) / 2, by = y + 6 - gap;
        src(cr, color("surface_container_highest"));
        rrect(cr, bx, by, 120, bar, 2);
        cairo_fill(cr);
        src(cr, color("primary"));
        rrect(cr, bx, by, std::max(4.0, 120 * f), bar, 2);
        cairo_fill(cr);
    }
    y += bar + 12;
    row(next, hNext, 22, cur + 1, color("on_surface_variant"), 0.75);
}

// The styles that are a list that glides so that the current line rests at `spec.frac` of the height.
void drawLyricList(cairo_t* cr, const Rect& area, int style, int cur) {
    const LySpec sp = lySpecOf(style);
    const bool times = style == LyTimes;
    const double wrap = area.w - sp.padX - (style == LyPill ? 20 : sp.padX);
    const double textWrap = times ? 0 : wrap;
    if (g.lyHeights.size() != g.lyrics.size() || std::abs(g.lyHeightsWidth - wrap - style * 1000.0) > 0.5) {
        g.lyHeights.assign(g.lyrics.size(), 0);
        for (size_t i = 0; i < g.lyrics.size(); i++)
            g.lyHeights[i] = times ? 44 : textHeight(g.lyrics[i].text.empty() ? "♪" : g.lyrics[i].text, sp.px, true, textWrap) + sp.padV;
        g.lyHeightsWidth = wrap + style * 1000.0;
    }
    double offsetOfCur = 0;
    for (int i = 0; i < cur; i++) offsetOfCur += g.lyHeights[static_cast<size_t>(i)];
    const double curH = cur >= 0 ? g.lyHeights[static_cast<size_t>(cur)] : 0;
    const double target = offsetOfCur + curH / 2 - area.h * sp.frac;
    g.lyBusy = std::abs(target - g.lyScroll) > 0.4;
    g.lyScroll += (target - g.lyScroll) * 0.14;
    g.lyCurrentDrawn = cur;
    // The pill of the expressive style glides to the current row (its own easing, a little slower).
    if (style == LyPill && cur >= 0) {
        const double ty = offsetOfCur - g.lyScroll, th = curH;
        if (g.lyPillH <= 0) { g.lyPillY = ty; g.lyPillH = th; }
        if (std::abs(ty - g.lyPillY) > 0.3 || std::abs(th - g.lyPillH) > 0.3) g.lyBusy = true;
        g.lyPillY += (ty - g.lyPillY) * 0.2;
        g.lyPillH += (th - g.lyPillH) * 0.2;
    }
    cairo_save(cr);
    cairo_rectangle(cr, area.x, area.y, area.w, area.h);
    cairo_clip(cr);
    if (style == LyPill && cur >= 0) {
        src(cr, color("primary_container"));
        rrect(cr, area.x + 4, area.y + g.lyPillY + 2, area.w - 8, g.lyPillH - 4, 28);
        cairo_fill(cr);
    }
    double y = area.y - g.lyScroll;
    for (size_t i = 0; i < g.lyrics.size(); i++) {
        const double h = g.lyHeights[i];
        if (y + h < area.y - 4 || y > area.y + area.h + 4) { y += h; continue; }
        const int idx = static_cast<int>(i);
        const int k = cur < 0 ? 4 : std::min(4, std::abs(idx - cur));
        const bool now = idx == cur;
        const Rect row{area.x + 8, y, area.w - 16, h};
        const bool hov = hotIn(row, area, LyricRow, idx);
        const std::string line = g.lyrics[i].text.empty() ? "♪" : g.lyrics[i].text;
        if (times) {
            const Rect pillR{row.x, row.y + 2, row.w, row.h - 4};
            if (now) { src(cr, color("primary_container")); rrect(cr, pillR.x, pillR.y, pillR.w, pillR.h, pillR.h / 2); cairo_fill(cr); }
            else if (hov) { src(cr, color("surface_container_highest")); rrect(cr, pillR.x, pillR.y, pillR.w, pillR.h, pillR.h / 2); cairo_fill(cr); }
            const double a = now ? 1.0 : idx < cur ? 0.5 : 0.85;
            char ts[16];
            const int t = static_cast<int>(g.lyrics[i].time);
            std::snprintf(ts, sizeof ts, "%d:%02d", t / 60, t % 60);
            text(cr, ts, pillR.x + 18, pillR.y + (pillR.h - textHeight(ts, 13, false)) / 2, 13, false, color(now ? "primary" : "on_surface_variant"), a);
            text(cr, line, pillR.x + 18 + 56 + 12, pillR.y + (pillR.h - textHeight(line, 16, false)) / 2, 16, false, color(now ? "on_primary_container" : "on_surface"), a, pillR.w - 18 - 56 - 12 - 18);
            y += h;
            continue;
        }
        const Color onBg = color("on_surface");
        double alpha;
        if (style == LyKaraoke) alpha = now ? 1.0 : idx < cur ? 0.9 : 0.45;
        else alpha = sp.alpha[k];
        if (hov && !now) {
            if (style == LyPill) { src(cr, color("on_surface"), 0.08); rrect(cr, row.x, row.y + 2, row.w, row.h - 4, sp.rowRadius); cairo_fill(cr); }
            else if (style != LyLeft && style != LyCentre) { src(cr, color("on_surface"), 0.06); rrect(cr, row.x, row.y + 2, row.w, row.h - 4, sp.rowRadius); cairo_fill(cr); }
            else alpha = std::max(alpha, 0.8);
        }
        const double ink = sp.padV / 2;
        const double tx = area.x + sp.padX, ty = y + ink;
        const double sc = sp.scale[k];
        cairo_save(cr);
        if (sc != 1.0) {
            const double cx = sp.align == 1 ? area.x + area.w / 2 : area.x + sp.padX, cy = y + h / 2;
            cairo_translate(cr, cx, cy);
            cairo_scale(cr, sc, sc);
            cairo_translate(cr, -cx, -cy);
        }
        const Color base = now ? (style == LyPill ? color("on_primary_container") : color(style == LyKaraoke ? "on_surface" : "primary")) : onBg;
        if (style == LyKaraoke && now) {
            const double f = lyricFill(i);
            const Color pri = color("primary");
            lyricParagraph(cr, line, tx, ty, sp.px, wrap, sp.align, base, 0.38, &pri, f);
        } else {
            lyricParagraph(cr, line, tx, ty, sp.px, wrap, sp.align, base, alpha, nullptr, 0);
        }
        cairo_restore(cr);
        if (style == LyPill && now) {  // the marker: a turning cookie
            const double ang = std::chrono::duration<double>(Clock::now() - g.start).count() * 2 * M_PI / 9.0;
            const double cx = row.x + 26, cy = y + h / 2;
            cairo_save(cr);
            cairo_translate(cr, cx, cy);
            cairo_rotate(cr, ang);
            src(cr, color("primary"));
            shapePath(cr, "Cookie9Sided", -10, -10, 20);
            cairo_fill(cr);
            cairo_restore(cr);
        }
        y += h;
    }
    cairo_restore(cr);
}

void drawLyrics(cairo_t* cr, const Rect& area) {
    if (g.lyrics.empty()) { lyricsEmpty(cr, area); return; }
    const int style = std::clamp(g.saved.lyricStyle, 0, static_cast<int>(LyStyleCount) - 1);
    const int cur = currentLyric(g.shownPosition);
    if (style == LyTwoLines) {
        g.lyBusy = false;
        g.lyCurrentDrawn = cur;
        drawTwoLines(cr, area, cur);
    } else {
        drawLyricList(cr, area, style, cur);
    }
}
