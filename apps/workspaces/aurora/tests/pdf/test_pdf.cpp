// Tests of the layout of View3r (src/pdf/model.h): the column of pages, the page at a height, the zoom that fits.
#include <cstdio>
#include <cstdlib>

#include "../../src/pdf/model.h"

static int failures = 0;
#define CHECK(c) do { if (!(c)) { std::fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #c); failures++; } } while (0)
static bool near(double a, double b) { return std::fabs(a - b) < 1e-9; }

int main() {
    const std::vector<pv::Size> pages = {{600, 800}, {600, 800}, {800, 600}};
    const pv::Layout l = pv::layoutPages(pages, 1.0, 0, 10);
    CHECK(l.top.size() == 3);
    CHECK(near(l.top[0], 0) && near(l.top[1], 810) && near(l.top[2], 1620));
    CHECK(near(l.total, 1620 + 600));
    CHECK(near(l.widest, 800));
    CHECK(pv::pageAt(l, 0) == 0 && pv::pageAt(l, 799) == 0 && pv::pageAt(l, 805) == 0 && pv::pageAt(l, 810) == 1 && pv::pageAt(l, 5000) == 2 && pv::pageAt(l, -5) == 0);
    // zoom scales the pages and the column, not the gap
    const pv::Layout z = pv::layoutPages(pages, 2.0, 0, 10);
    CHECK(near(z.h[0], 1600) && near(z.top[1], 1610) && near(z.w[2], 1600));
    // a quarter turn swaps width and height
    const pv::Layout r = pv::layoutPages(pages, 1.0, 1, 10);
    CHECK(near(r.w[0], 800) && near(r.h[0], 600) && near(r.w[2], 600) && near(r.h[2], 800));
    CHECK(near(pv::layoutPages(pages, 1.0, 2, 10).w[0], 600));
    // fitting
    CHECK(near(pv::fitWidth(pages, 0, 1000, 20), 960.0 / 800));
    CHECK(near(pv::fitWidth(pages, 1, 1000, 20), 960.0 / 800));
    CHECK(near(pv::fitPage({600, 800}, 0, 700, 900, 50), std::min(600.0 / 600, 800.0 / 800)));
    CHECK(near(pv::fitPage({600, 800}, 1, 700, 900, 50), std::min(600.0 / 800, 800.0 / 600)));
    CHECK(pv::pageAt(pv::layoutPages({}, 1, 0, 10), 5) == -1);
    const auto facing = pv::layoutPages(pages, 1, 0, 10, pv::View::Facing);
    CHECK(near(facing.top[0], facing.top[1]) && near(facing.top[2], 810));
    CHECK(near(facing.left[1] - facing.left[0], 610) && near(facing.widest, 1210));
    CHECK(pv::pageAt(facing, 5) == 0 && facing.rowLast[0] == 1 && facing.rowLast[2] == 2);
    const auto cover = pv::layoutPages(pages, 1, 0, 10, pv::View::FacingCover);
    CHECK(near(cover.left[0], -300) && near(cover.top[1], cover.top[2]));
    CHECK(pv::pageAt(cover, 810) == 1 && cover.rowLast[1] == 2);
    const auto grid = pv::layoutPages(pages, 1, 1, 10, pv::View::Overview);
    CHECK(near(grid.total, 800) && grid.rowLast[0] == 2 && near(grid.left[2] - grid.left[1], 810));
    // a point goes to the screen and back, in every turn; the corners of the page land on the corners of the turned page
    const pv::Size page{600, 800};
    for (int rot = 0; rot < 4; rot++) {
        const pv::Size t = pv::turned(page, rot);
        for (pv::Pt p : {pv::Pt{0, 0}, {600, 800}, {120, 340}, {599, 1}}) {
            const pv::Pt v = pv::toView(p, page, rot, 1.5);
            CHECK(v.x > -1e-9 && v.x < t.w * 1.5 + 1e-9 && v.y > -1e-9 && v.y < t.h * 1.5 + 1e-9);
            const pv::Pt back = pv::fromView(v, page, rot, 1.5);
            CHECK(near(back.x, p.x) && near(back.y, p.y));
        }
    }
    CHECK(near(pv::toView({0, 0}, page, 1, 1).x, 800) && near(pv::toView({0, 0}, page, 1, 1).y, 0));  // a quarter turn clockwise: the top left goes to the top right
    CHECK(near(pv::toView({0, 0}, page, 3, 1).x, 0) && near(pv::toView({0, 0}, page, 3, 1).y, 600));
    const pv::Box b = pv::boxToView({100, 200, 50, 20}, page, 1, 2.0);  // 90 degrees: width and height swap
    CHECK(near(b.w, 40) && near(b.h, 100) && near(b.x, (800 - 220) * 2.0) && near(b.y, 200));
    CHECK(near(pv::clampZoom(100), 8.0) && near(pv::clampZoom(0.001), 0.1));
    if (failures == 0) std::puts("pdf: all passed");
    return failures ? 1 : 0;
}
