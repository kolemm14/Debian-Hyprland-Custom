#include "../../config/waybar/nova-mini/module.c"
#include <assert.h>
int main(void) {
    const int widths[]={60,1280,1920,2560};
    for (guint i=0;i<G_N_ELEMENTS(widths);i++) for(int step=0;step<=20;step++) {
        int w=widths[i]; show.x=step/20.;
        cairo_region_t *r=input_region(w,FALSE,FALSE);
        cairo_surface_t *s=cairo_image_surface_create(CAIRO_FORMAT_A8,w,band+depth);
        cairo_t *cr=cairo_create(s); path(cr,w);
        assert(cairo_status(cr)==CAIRO_STATUS_SUCCESS);
        for(int y=0;y<band+depth;y++) for(int x=0;x<w;x++) {
            gboolean hit=cairo_region_contains_point(r,x,y);
            assert(hit==cairo_region_contains_point(r,w-1-x,y));
            assert(hit==(y<band||(cairo_in_fill(cr,x+.5,y+.5)&&cairo_in_fill(cr,w-x-.5,y+.5))));
        }
        assert(!cairo_region_contains_point(r,w/2,band+depth));
        cairo_destroy(cr); cairo_surface_destroy(s); cairo_region_destroy(r);
        r=input_region(w,TRUE,TRUE); assert(cairo_region_is_empty(r)); cairo_region_destroy(r);
    }
    /* The early shape must fall vertically before widening to a capsule. */
    show.x=.4;
    cairo_surface_t *drop=cairo_image_surface_create(CAIRO_FORMAT_A8,1920,64);
    cairo_t *dc=cairo_create(drop);path(dc,1920);
    double x1,y1,x2,y2;cairo_path_extents(dc,&x1,&y1,&x2,&y2);
    assert(y2-y1>x2-x1);assert(y1==0);
    cairo_destroy(dc);cairo_surface_destroy(drop);
    fullscreen=TRUE;show.x=0;
    cairo_region_t *r=input_region(1920,FALSE,FALSE);
    assert(cairo_region_is_empty(r)); cairo_region_destroy(r);
    puts("PASS 84 morph geometries, exact symmetric input masks, fullscreen passthrough");
}
