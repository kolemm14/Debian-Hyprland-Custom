// The change of page of the Tools window, for the programs that have pages of their own (Softwar3, Play3r): the page that leaves slides a little away from where
// the new one comes and fades, the new one slides in and fades in; 0.26 s, eased out. Included after draw.h, inside the anonymous namespace of the program.
#pragma once

#include <functional>

struct PageSlide {
    static constexpr double kSeconds = 0.26, kDistance = 64;
    cairo_surface_t* old = nullptr;  // the picture of the page that is leaving
    cairo_surface_t* incoming = nullptr;  // optional snapshot of the page that is entering
    Clock::time_point start{};
    int dir = 1;
    bool active = false;

    void reset() {
        if (old) cairo_surface_destroy(old);
        if (incoming) cairo_surface_destroy(incoming);
        old = incoming = nullptr;
        active = false;
    }
    double progress() const { return std::clamp(std::chrono::duration<double>(Clock::now() - start).count() / kSeconds, 0.0, 1.0); }
    // True while it runs; when the time is up it lets go of the picture.
    bool running() {
        if (!active) return false;
        if (progress() >= 1) { reset(); return false; }
        return true;
    }
    // Starts it with the picture of the page that leaves (takes it over) and the direction the pages go: 1 forward, -1 back.
    void begin(cairo_surface_t* picture, int direction) {
        reset();
        if (!picture) return;
        old = picture;
        dir = direction;
        start = Clock::now();
        active = true;
    }
};

// A picture of what `draw` paints inside the rectangle r (it paints in window coordinates; they are shifted so that r is at the corner of the picture).
cairo_surface_t* snapshotRegion(const Rect& r, double scale, const std::function<void(cairo_t*)>& draw) {
    cairo_surface_t* image = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, hidpi::bufferExtent(r.w, scale), hidpi::bufferExtent(r.h, scale));
    if (cairo_surface_status(image) != CAIRO_STATUS_SUCCESS) { cairo_surface_destroy(image); return nullptr; }
    cairo_surface_set_device_scale(image, scale, scale);
    cairo_t* c = mkcr(image);
    cairo_translate(c, -r.x, -r.y);
    draw(c);
    cairo_destroy(c);
    return image;
}

// One frame of the change: the old picture goes out, `drawNew` paints the page that comes in. The hit areas of what is drawn while it moves are dropped
// (they would not be where the eye sees them), so a click on a page that is still moving does nothing.
void drawSlide(cairo_t* cr, const Rect& r, PageSlide& s, std::vector<Hit>& hits, const std::function<void()>& drawNew) {
    const double e = 1 - std::pow(1 - s.progress(), 3);
    cairo_save(cr);
    cairo_rectangle(cr, r.x, r.y, r.w, r.h);
    cairo_clip(cr);
    const double from = r.x - s.dir * PageSlide::kDistance * e;
    const double to = r.x + s.dir * PageSlide::kDistance * (1 - e);
    if (s.incoming) {
        // Whole buffer pixels let Cairo composite the two snapshots without resampling.
        const double scale = hidpi::scaleOf(cr);
        if (e < 1) {
            cairo_set_source_surface(cr, s.old, hidpi::snap(from, scale), hidpi::snap(r.y, scale));
            cairo_pattern_set_filter(cairo_get_source(cr), CAIRO_FILTER_NEAREST);
            cairo_paint_with_alpha(cr, 1 - e);
        }
        if (e > 0) {
            cairo_set_source_surface(cr, s.incoming, hidpi::snap(to, scale), hidpi::snap(r.y, scale));
            cairo_pattern_set_filter(cairo_get_source(cr), CAIRO_FILTER_NEAREST);
            cairo_paint_with_alpha(cr, e);
        }
        cairo_restore(cr);
        return;
    }
    if (s.old) {
        cairo_set_source_surface(cr, s.old, from, r.y);
        cairo_paint_with_alpha(cr, 1 - e);
    }
    const size_t keep = hits.size();
    cairo_push_group(cr);
    cairo_translate(cr, s.dir * PageSlide::kDistance * (1 - e), 0);
    drawNew();
    cairo_pop_group_to_source(cr);
    cairo_paint_with_alpha(cr, e);
    cairo_restore(cr);
    hits.resize(keep);
}
