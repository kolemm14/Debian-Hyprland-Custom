// The shape of the cover: the list of shapes the user can pick from (right click on the cover), the morph between two outlines, and the menu.
// Included once by ui.h, inside the anonymous namespace of player.cpp.
#pragma once

inline const char* const kCoverShapes[] = {"Cookie12Sided", "Cookie9Sided", "Cookie7Sided", "Cookie6Sided", "Cookie4Sided", "Circle", "Square", "Pill",
                                           "Clover4Leaf", "Clover8Leaf", "Sunny", "Flower", "SoftBurst", "Puffy", "Heart", "Diamond", "Pentagon", "Gem", "Slanted", "Bun"};
constexpr int kCoverShapeCount = static_cast<int>(sizeof(kCoverShapes) / sizeof(kCoverShapes[0]));

bool validCoverShape(const std::string& s) {
    for (const char* n : kCoverShapes) if (s == n) return true;
    return false;
}

// An outline as kMorphPoints points (x, y in the unit square), all starting at the top and going the same way round, so two of them can be blended point by point.
constexpr int kMorphPoints = 360;
const std::vector<double>& shapePoints(const std::string& name) {
    static std::map<std::string, std::vector<double>> cache;
    static const auto table = loadShapes();
    if (auto it = cache.find(name); it != cache.end()) return it->second;
    std::vector<double> out(static_cast<size_t>(kMorphPoints) * 2, 0.5);
    const auto t = table.find(name);
    if (t != table.end()) {
        const auto& n = t->second;
        std::vector<std::pair<double, double>> dense;
        double px = n[0], py = n[1];
        dense.push_back({px, py});
        for (size_t i = 2; i + 5 < n.size(); i += 6) {
            for (int k = 1; k <= 24; k++) {
                const double u = k / 24.0, v = 1 - u;
                const double x = v * v * v * px + 3 * v * v * u * n[i] + 3 * v * u * u * n[i + 2] + u * u * u * n[i + 4];
                const double y = v * v * v * py + 3 * v * v * u * n[i + 1] + 3 * v * u * u * n[i + 3] + u * u * u * n[i + 5];
                dense.push_back({x, y});
            }
            px = n[i + 4];
            py = n[i + 5];
        }
        double area = 0;  // the direction: clockwise on the screen is positive here (y goes down)
        for (size_t i = 0; i + 1 < dense.size(); i++) area += dense[i].first * dense[i + 1].second - dense[i + 1].first * dense[i].second;
        if (area < 0) std::reverse(dense.begin(), dense.end());
        std::vector<double> len(dense.size(), 0);
        for (size_t i = 1; i < dense.size(); i++) len[i] = len[i - 1] + std::hypot(dense[i].first - dense[i - 1].first, dense[i].second - dense[i - 1].second);
        const double total = std::max(1e-9, len.back());
        // where the outline crosses the top (straight above the centre): that is point zero
        size_t startIdx = 0;
        double best = 1e9;
        for (size_t i = 0; i < dense.size(); i++) {
            const double d = std::abs(std::atan2(dense[i].first - 0.5, 0.5 - dense[i].second));  // 0 at the top
            if (d < best) { best = d; startIdx = i; }
        }
        const double base = len[startIdx];
        size_t seg = 0;
        for (int k = 0; k < kMorphPoints; k++) {
            double want = base + total * k / kMorphPoints;
            if (want > total) want -= total;
            if (k == 0 || want < len[seg]) seg = 0;
            while (seg + 2 < dense.size() && len[seg + 1] < want) seg++;
            const double span = std::max(1e-9, len[seg + 1] - len[seg]), f = std::clamp((want - len[seg]) / span, 0.0, 1.0);
            out[static_cast<size_t>(k) * 2] = dense[seg].first + (dense[seg + 1].first - dense[seg].first) * f;
            out[static_cast<size_t>(k) * 2 + 1] = dense[seg].second + (dense[seg + 1].second - dense[seg].second) * f;
        }
    }
    return cache[name] = std::move(out);
}

// The path of the blend of two outlines (e = 0: the first, 1: the second; it can go past 1 for the overshoot of the spring).
void morphPath(cairo_t* cr, const std::string& a, const std::string& b, double e, double x, double y, double size) {
    const auto& pa = shapePoints(a);
    const auto& pb = shapePoints(b);
    cairo_new_sub_path(cr);
    for (int k = 0; k < kMorphPoints; k++) {
        const size_t i = static_cast<size_t>(k) * 2;
        const double px = x + (pa[i] + (pb[i] - pa[i]) * e) * size, py = y + (pa[i + 1] + (pb[i + 1] - pa[i + 1]) * e) * size;
        if (k == 0) cairo_move_to(cr, px, py); else cairo_line_to(cr, px, py);
    }
    cairo_close_path(cr);
}

constexpr double kMorphSeconds = 0.32;
// A spring: it goes past the target a little and settles (the same overshoot as the tab menu of the Tools window).
double morphEase(double t) {
    t = std::clamp(t, 0.0, 1.0);
    constexpr double c1 = 3.6, c3 = c1 + 1;
    const double u = t - 1;
    return 1 + c3 * u * u * u + c1 * u * u;
}
