/* Nova Liquid Flow: public GTK3 drawing API, Cairo, layer-shell. One process/output. */
#define _GNU_SOURCE
#include <gtk/gtk.h>
#include <gtk-layer-shell.h>
#include <glib-unix.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>
#include <stdlib.h>
#include <string.h>
#include "liquid.h"

typedef struct { GtkWidget *widget; int x,y,w,h; LiquidSpring motion; cairo_surface_t *snapshot; } Island;
static GtkWidget *full,*mini;
static GPtrArray *islands;
static GHashTable *holds,*popups;
static guint deadline,hide_deadline,trigger,frame,control_source,setup_source;
static guint64 frames,animation_us;
static gint64 last_frame;
static LiquidMotion show,spread;
static LiquidState state=HIDDEN;
static int target,control_fd=-1;
static char *socket_name;
static int band=6,depth=32,notch=190,delay=4000,hide_delay=2000,trigger_delay=100;
static int appearance=380,expansion=450,collapse_ms=400,retraction=350,stagger=18,settling=180;
static int fps=60,overshoot=4;
static char *panel_socket;
static int panel_fd=-1;
static gboolean inside_full,inside_mini,always,compact_always,fullscreen,auto_fullscreen,manual_fullscreen=TRUE;
static gboolean edge_enabled=TRUE,accent_auto=TRUE,adaptive;
static double render_cost_us;
static int expensive_frames;
static gboolean dragging,key_focus,reduced,liquid=TRUE,glass=TRUE,dynamic=TRUE,spring=TRUE,slime=TRUE;
static GdkRGBA accent={.8,.18,.25,.32};
static void schedule_close(void);
static void shape_input(void);
static void request_target(int next);
static void cancel(guint *source) { if (*source) { g_source_remove(*source); *source=0; } }
static void panel_state(void) {
    if (!panel_socket||!*panel_socket) return;
    if(panel_fd<0)panel_fd=socket(AF_UNIX,SOCK_DGRAM|SOCK_CLOEXEC|SOCK_NONBLOCK,0);
    if(panel_fd<0)return;
    struct sockaddr_un address={.sun_family=AF_UNIX};
    if(strlen(panel_socket)<sizeof(address.sun_path)) {
        strcpy(address.sun_path,panel_socket);
        char message[96];g_snprintf(message,sizeof(message),"state %s %.4f",liquid_names[state],spread.x);
        sendto(panel_fd,message,strlen(message),MSG_DONTWAIT,(struct sockaddr*)&address,sizeof(address));
    }
}
static gboolean is_bottom_dock(void) {
    return full &&
        gtk_layer_get_anchor(GTK_WINDOW(full), GTK_LAYER_SHELL_EDGE_BOTTOM) &&
        !gtk_layer_get_anchor(GTK_WINDOW(full), GTK_LAYER_SHELL_EDGE_TOP);
}
static gboolean held(void) {
    return always||inside_full||inside_mini||dragging||key_focus||
        g_hash_table_size(holds)||g_hash_table_size(popups)||gtk_grab_get_current()!=NULL;
}
#include "clock.h"
static double visibility(void) { return CLAMP(show.x,0.,1.); }
static double expansion_value(void) { return CLAMP(spread.x,0.,1.); }
/* The neck stays attached to y=0 until the droplet widens into the capsule. */
static void path(cairo_t *cr,int width) {
    cairo_set_tolerance(cr,fps<=30?.35:fps<=60?.04:.01);
    double p=visibility(), c=width/2., h=band+depth;
    if (p<=0) return;
    if (clock_label&&expansion_value()>0) {
        int lx=0,ly=0;gtk_widget_translate_coordinates(clock_label,full,0,0,&lx,&ly);
        double q=expansion_value();
        double left=gtk_layer_get_margin(GTK_WINDOW(full),GTK_LAYER_SHELL_EDGE_LEFT);
        double top=gtk_layer_get_margin(GTK_WINDOW(full),GTK_LAYER_SHELL_EDGE_TOP);
        double x=(c-notch/2.)*(1-q)+(left+lx)*q;
        double y=2*(1-q)+(top+ly)*q;
        double w=notch*(1-q)+gtk_widget_get_allocated_width(clock_label)*q;
        double h=depth*(1-q)+gtk_widget_get_allocated_height(clock_label)*q;
        double press=(!reduced&&liquid)?sin(G_PI*CLAMP(q/.18,0.,1.)):0;
        x+=2*press;w-=4*press;y+=.5*press;h-=press;
        double r=MIN(w,h)/2.;
        cairo_arc(cr,x+w-r,y+r,r,-G_PI/2,0);cairo_arc(cr,x+w-r,y+h-r,r,0,G_PI/2);
        cairo_arc(cr,x+r,y+h-r,r,G_PI/2,G_PI);cairo_arc(cr,x+r,y+r,r,G_PI,3*G_PI/2);
        cairo_close_path(cr);return;
    }
    double squeeze=(!reduced&&liquid)?sin(G_PI*CLAMP(expansion_value()/.18,0.,1.)):0;
    double widen=CLAMP((p-.35)/.65,0.,1.);
    widen=widen*widen*(3-2*widen);
    double w=MAX(1,MIN(notch,width-2))*(.045+.955*widen*widen)*(1-.025*squeeze);
    double y=h*sin(p*G_PI/2.);
    if (!slime || reduced || !liquid) {
        double top=2*p, bottom=y-(band-2)*p*p, cy=(top+bottom)/2.;
        double r=MIN((bottom-top)/2,w/2);
        cairo_arc(cr,c+w/2-r,cy,r,-G_PI/2,G_PI/2);
        cairo_arc(cr,c-w/2+r,cy,r,G_PI/2,3*G_PI/2); cairo_close_path(cr); return;
    }
    double detach=CLAMP((p-.55)/.45,0.,1.);detach=detach*detach*(3-2*detach);
    double top=2*detach, bottom=y-(band-2)*p*p, cy=(top+bottom)/2.;
    double radius=MIN(w/2,MAX(0,(bottom-top)/2.));
    double flat=MAX(0,w/2-radius);
    double neck=(1-p)*w*.10+p*flat, floor=(1-p)*w*.23+p*flat;
    double k=radius*.55228475;
    cairo_move_to(cr,c-neck,top);
    cairo_curve_to(cr,c-MIN(w/2,neck+k),top,c-w/2,cy-k,c-w/2,cy);
    cairo_curve_to(cr,c-w/2,cy+k,c-MIN(w/2,floor+k),bottom,c-floor,bottom);
    cairo_line_to(cr,c+floor,bottom);
    cairo_curve_to(cr,c+MIN(w/2,floor+k),bottom,c+w/2,cy+k,c+w/2,cy);
    cairo_curve_to(cr,c+w/2,cy-k,c+MIN(w/2,neck+k),top,c+neck,top);
    cairo_close_path(cr);
}
static GdkRGBA background(void) {
    GdkRGBA c={.078,.082,.133,.90};
    if (dynamic&&full) gtk_style_context_lookup_color(gtk_widget_get_style_context(full),"nova_bg",&c);
    /* Keep theme hue while bounding luminance: window titles must not bleed
     * through the compact surface, including light/maximized applications. */
    double peak=MAX(c.red,MAX(c.green,c.blue));
    if (peak>.13) { c.red*=.13/peak;c.green*=.13/peak;c.blue*=.13/peak; }
    c.alpha=glass?CLAMP(c.alpha,.80,.88):1;
    return c;
}
static void fill_glass(cairo_t *cr,GdkRGBA c) {
    if (glass) {
        cairo_pattern_t *gradient=cairo_pattern_create_linear(0,0,0,band+depth);
        cairo_pattern_add_color_stop_rgba(gradient,0,MIN(1,c.red+.045),MIN(1,c.green+.045),MIN(1,c.blue+.055),c.alpha);
        cairo_pattern_add_color_stop_rgba(gradient,1,c.red,c.green,c.blue,c.alpha);
        cairo_set_source(cr,gradient);cairo_fill_preserve(cr);cairo_pattern_destroy(gradient);
    } else { cairo_set_source_rgba(cr,c.red,c.green,c.blue,c.alpha); cairo_fill_preserve(cr); }
    /* Thin spectral rim, independent of theme opacity. No screen-wide line. */
    double x1,y1,x2,y2;cairo_path_extents(cr,&x1,&y1,&x2,&y2);
    GdkRGBA edge=accent;
    if (dynamic&&accent_auto&&full) gtk_style_context_lookup_color(gtk_widget_get_style_context(full),"nova_accent",&edge);
    if (glass) {
        cairo_save(cr);cairo_clip_preserve(cr);
        cairo_pattern_t *shine=cairo_pattern_create_radial(x2-8,y2-2,0,x2-8,y2-2,MAX(12,(x2-x1)*.35));
        cairo_pattern_add_color_stop_rgba(shine,0,edge.red,edge.green,edge.blue,.36);
        cairo_pattern_add_color_stop_rgba(shine,1,edge.red,edge.green,edge.blue,0);
        cairo_set_source(cr,shine);cairo_paint(cr);cairo_pattern_destroy(shine);cairo_restore(cr);
    }
    double rhi=MIN(1,edge.red+.28),ghi=MIN(1,edge.green+.28),bhi=MIN(1,edge.blue+.28);
    cairo_pattern_t *rim=cairo_pattern_create_linear(x1,y1,x2,y2);
    cairo_pattern_add_color_stop_rgba(rim,0,rhi,ghi,bhi,.78);
    cairo_pattern_add_color_stop_rgba(rim,.45,edge.red,edge.green,edge.blue,.46);
    cairo_pattern_add_color_stop_rgba(rim,1,rhi,ghi,bhi,.68);
    cairo_set_source(cr,rim);cairo_pattern_destroy(rim);
    cairo_set_line_width(cr,.9); cairo_stroke(cr);
}
static void collect(GtkWidget *widget,gpointer data) {
    if (!widget) return;
    GtkStyleContext *context=gtk_widget_get_style_context(widget);
    if (gtk_style_context_has_class(context,"modules-left") ||
        gtk_style_context_has_class(context,"modules-center") ||
        gtk_style_context_has_class(context,"modules-right")) {
        GList *children=gtk_container_get_children(GTK_CONTAINER(widget));
        for (GList *p=children;p;p=p->next) {
            Island *i=g_new0(Island,1); i->widget=g_object_ref(p->data);
            i->motion.x=i->motion.target=expansion_value(); g_ptr_array_add(islands,i);
        }
        g_list_free(children); return;
    }
    if (GTK_IS_CONTAINER(widget)) gtk_container_foreach(GTK_CONTAINER(widget),collect,NULL);
}
static void free_island(gpointer p) { Island *i=p; g_object_unref(i->widget); if (i->snapshot) cairo_surface_destroy(i->snapshot); g_free(i); }
static void clear_snapshots(void) {
    if (!islands) return;
    for (guint k=0;k<islands->len;k++) {
        Island *i=g_ptr_array_index(islands,k);
        if (i->snapshot) { cairo_surface_destroy(i->snapshot); i->snapshot=NULL; }
    }
}
static void geometry(void) {
    if (!full||!islands) return;
    if (!islands->len) collect(gtk_bin_get_child(GTK_BIN(full)),NULL);
    for (guint k=0;k<islands->len;k++) {
        Island *i=g_ptr_array_index(islands,k);
        gtk_widget_translate_coordinates(i->widget,full,0,0,&i->x,&i->y);
        i->w=gtk_widget_get_allocated_width(i->widget); i->h=gtk_widget_get_allocated_height(i->widget);
    }
}
static void capsule(cairo_t *cr,double x,double y,double w,double h) {
    double r=MIN(h/2,w/2);
    cairo_arc(cr,x+w-r,y+r,r,-G_PI/2,0); cairo_arc(cr,x+w-r,y+h-r,r,0,G_PI/2);
    cairo_arc(cr,x+r,y+h-r,r,G_PI/2,G_PI); cairo_arc(cr,x+r,y+r,r,G_PI,3*G_PI/2);
    cairo_close_path(cr);
}
static gboolean draw_full(GtkWidget *widget,cairo_t *cr,gpointer data) {
    cairo_set_operator(cr,CAIRO_OPERATOR_SOURCE); cairo_set_source_rgba(cr,0,0,0,0); cairo_paint(cr);
    cairo_set_operator(cr,CAIRO_OPERATOR_OVER);
    if (state==NOVA_FULL || always || is_bottom_dock()) return FALSE; /* Original widgets and all native events. */
    if (!islands || (state!=NOVA_EXPANDING&&state!=NOVA_COLLAPSING)) return TRUE;
    double center=gtk_widget_get_allocated_width(full)/2.; GdkRGBA color=background();
    /* Fill the union once: overlapping necks must not accumulate dark alpha
     * or draw internal outlines through labels. All paths have equal winding. */
    for (guint k=0;k<islands->len;k++) {
        Island *i=g_ptr_array_index(islands,k);
        if (!gtk_widget_get_visible(i->widget)||i->w<=1||i->h<=1) continue;
        if (clock_label&&(clock_label==i->widget||gtk_widget_is_ancestor(clock_label,i->widget))) continue;
        double p=i->motion.x, q=CLAMP(p,0.,1.);
        if (q<.001) continue;
        double scale=MAX(p,0.), x=center+(i->x+i->w/2.-center)*p-i->w*scale/2.;
        double h=i->h*(.5+.5*q), cy=i->y+h/2;
        if (liquid&&!reduced&&q>.001&&q<.96) {
            /* A broad root in the capsule, a pinching waist, and a rounded
             * attachment inside the emerging island. Reversible in q. */
            double pinch=CLAMP((q-.38)/.58,0.,1.);
            pinch=pinch*pinch*(3-2*pinch);
            double end=x+i->w*scale/2., root_y=2+depth/2.-gtk_layer_get_margin(GTK_WINDOW(full),GTK_LAYER_SHELL_EDGE_TOP);
            double root=depth*.44*(1-pinch), tip=h*.42*(1-pinch);
            double start=center;
            if (end<start) {
                double swap=start;start=end;end=swap;
                swap=root_y;root_y=cy;cy=swap;
                swap=root;root=tip;tip=swap;
            }
            double waist=MIN(root,tip)*(.72-.68*pinch);
            double mid=start+(end-start)*.56, my=root_y+(cy-root_y)*.56;
            cairo_new_sub_path(cr); cairo_move_to(cr,start,root_y-root);
            cairo_curve_to(cr,start+(end-start)*.22,root_y-root,mid-(end-start)*.12,my-waist,mid,my-waist);
            cairo_curve_to(cr,mid+(end-start)*.12,my-waist,end-(end-start)*.18,cy-tip,end,cy-tip);
            cairo_line_to(cr,end,cy+tip);
            cairo_curve_to(cr,end-(end-start)*.18,cy+tip,mid+(end-start)*.12,my+waist,mid,my+waist);
            cairo_curve_to(cr,mid-(end-start)*.12,my+waist,start+(end-start)*.22,root_y+root,start,root_y+root);
            cairo_close_path(cr);
        }
        cairo_new_sub_path(cr); capsule(cr,x,i->y,i->w*scale,h);
    }
    fill_glass(cr,color);
    for (guint k=0;k<islands->len;k++) {
        Island *i=g_ptr_array_index(islands,k);
        if (!gtk_widget_get_visible(i->widget)||i->w<=1||i->h<=1) continue;
        if (clock_label&&(clock_label==i->widget||gtk_widget_is_ancestor(clock_label,i->widget))) continue;
        double p=i->motion.x, q=CLAMP(p,0.,1.), scale=MAX(p,0.);
        if (q<.001) continue;
        double x=center+(i->x+i->w/2.-center)*p-i->w*scale/2.;
        cairo_save(cr); cairo_translate(cr,x,i->y); cairo_scale(cr,scale,.5+.5*q);
        if (!i->snapshot) {
            int scale_factor=gtk_widget_get_scale_factor(full);
            i->snapshot=cairo_image_surface_create(CAIRO_FORMAT_ARGB32,i->w*scale_factor,i->h*scale_factor);
            cairo_surface_set_device_scale(i->snapshot,scale_factor,scale_factor);
            cairo_t *snapshot_cr=cairo_create(i->snapshot);
            clock_snapshot=TRUE;gtk_widget_draw(i->widget,snapshot_cr);clock_snapshot=FALSE; cairo_destroy(snapshot_cr);
        }
        if (cairo_surface_status(i->snapshot)==CAIRO_STATUS_SUCCESS) {
            cairo_set_source_surface(cr,i->snapshot,0,0); cairo_paint(cr);
        } else gtk_widget_draw(i->widget,cr);
        cairo_restore(cr);
    }
    /* Draw on both layer surfaces during handoff: layer ordering can differ
     * between compositors. Both use the same clock state and global position. */
    if (clock_label) {
        int lx=0,ly=0;gtk_widget_translate_coordinates(clock_label,full,0,0,&lx,&ly);
        double q=expansion_value(), top=gtk_layer_get_margin(GTK_WINDOW(full),GTK_LAYER_SHELL_EDGE_TOP);
        double cy=2+depth/2.-top;
        clock_paint(cr,center+(lx+gtk_widget_get_allocated_width(clock_label)/2.-center)*q,
            cy+(ly+gtk_widget_get_allocated_height(clock_label)/2.-cy)*q,16,visibility());
    }
    /* Unknown Waybar widget tree: keep the original bar accessible. */
    if (!islands->len && spread.x>0) return FALSE;
    return TRUE;
}
static GtkWidget *find_clock(GtkWidget *widget) {
    if (GTK_IS_LABEL(widget)) return widget;
    if (!GTK_IS_CONTAINER(widget)) return NULL;
    GList *children=gtk_container_get_children(GTK_CONTAINER(widget)); GtkWidget *result=NULL;
    for (GList *p=children;p&&!result;p=p->next) result=find_clock(p->data);
    g_list_free(children); return result;
}
static GtkWidget *named(GtkWidget *widget,const char *name) {
    if (!strcmp(gtk_widget_get_name(widget),name)) return widget;
    if (!GTK_IS_CONTAINER(widget)) return NULL;
    GList *children=gtk_container_get_children(GTK_CONTAINER(widget)); GtkWidget *result=NULL;
    for (GList *p=children;p&&!result;p=p->next) result=named(p->data,name);
    g_list_free(children); return result;
}
#include "compact.h"
static gboolean draw(GtkWidget *widget,cairo_t *cr,gpointer data) {
    cairo_set_operator(cr,CAIRO_OPERATOR_SOURCE); cairo_set_source_rgba(cr,0,0,0,0); cairo_paint(cr);
    cairo_set_operator(cr,CAIRO_OPERATOR_OVER);
    if (visibility()<=0||always||(state==NOVA_FULL && !is_bottom_dock())) return TRUE;
    cairo_push_group(cr); path(cr,gtk_widget_get_allocated_width(widget)); fill_glass(cr,background());
    cairo_pop_group_to_source(cr); double fade=CLAMP((expansion_value()-.48)/.48,0.,1.);
    cairo_paint_with_alpha(cr,clock_label?1:1-fade*fade*(3-2*fade));
    if ((state==NOVA_EXPANDING||state==NOVA_COLLAPSING)&&clock_label) {
        int lx=0,ly=0;gtk_widget_translate_coordinates(clock_label,full,0,0,&lx,&ly);
        double q=expansion_value(),cx=gtk_widget_get_allocated_width(widget)/2.,cy=2+depth/2.;
        double top=gtk_layer_get_margin(GTK_WINDOW(full),GTK_LAYER_SHELL_EDGE_TOP);
        double left=gtk_layer_get_margin(GTK_WINDOW(full),GTK_LAYER_SHELL_EDGE_LEFT);
        clock_paint(cr,cx+(left+lx+gtk_widget_get_allocated_width(clock_label)/2.-cx)*q,
            cy+(top+ly+gtk_widget_get_allocated_height(clock_label)/2.-cy)*q,16,visibility());
    }
    double emerge=CLAMP((visibility()-.66)/.34,0.,1.);
    emerge=emerge*emerge*(3-2*emerge);
    if (state!=NOVA_EXPANDING&&state!=NOVA_COLLAPSING&&state!=NOVA_FULL) {
        double cx=gtk_widget_get_allocated_width(widget)/2.,cy=2+depth/2.;
        cairo_save(cr);path(cr,gtk_widget_get_allocated_width(widget));cairo_clip(cr);
        GdkRGBA dot_c=accent;
        if (dynamic&&accent_auto&&full) gtk_style_context_lookup_color(gtk_widget_get_style_context(full),"nova_accent",&dot_c);
        double dr=MIN(1,dot_c.red+.28),dg=MIN(1,dot_c.green+.28),db=MIN(1,dot_c.blue+.28);
        cairo_pattern_t *dot=cairo_pattern_create_radial(cx-notch/2.+22,cy,1,cx-notch/2.+22,cy,9);
        cairo_pattern_add_color_stop_rgba(dot,0,dr,dg,db,emerge);
        cairo_pattern_add_color_stop_rgba(dot,.55,dot_c.red,dot_c.green,dot_c.blue,.9*emerge);
        cairo_pattern_add_color_stop_rgba(dot,1,dot_c.red,dot_c.green,dot_c.blue,0);
        cairo_set_source(cr,dot);cairo_paint(cr);cairo_pattern_destroy(dot);
        if (compact_count<=1) {
            clock_paint(cr,cx,cy+(1-emerge)*6,16,emerge);
            cairo_set_source_rgba(cr,.98,.96,1,emerge);cairo_set_line_width(cr,1.5);
            cairo_set_line_cap(cr,CAIRO_LINE_CAP_ROUND);
            cairo_move_to(cr,cx+notch/2.-27,cy-2);cairo_line_to(cr,cx+notch/2.-22,cy+3);cairo_line_to(cr,cx+notch/2.-17,cy-2);cairo_stroke(cr);
        } else if (compact_box&&state==MINI_BAR) gtk_container_propagate_draw(GTK_CONTAINER(mini),compact_box,cr);
        cairo_restore(cr);
    }
    return TRUE;
}
static cairo_region_t *input_region(int width,gboolean expanded,gboolean pinned) {
    cairo_region_t *region=cairo_region_create();
    if (pinned) return region;
    if (edge_enabled&&(!fullscreen||auto_fullscreen)) {
        cairo_rectangle_int_t edge={0,0,width,band}; cairo_region_union_rectangle(region,&edge);
    }
    if (expanded||visibility()<=0) return region;
    cairo_surface_t *surface=cairo_image_surface_create(CAIRO_FORMAT_A8,1,1);
    cairo_t *cr=cairo_create(surface); path(cr,width);
    /* Every horizontal section is convex: binary search its left edge.
     * O(height * log(width)), not a pixel-by-pixel scan on every frame. */
    for (int y=0;y<band+depth;y++) {
        int low=MAX(0,(width-notch)/2-1), high=width/2;
        while (low<high) {
            int x=(low+high)/2;
            if (cairo_in_fill(cr,x+.5,y+.5)&&cairo_in_fill(cr,width-x-.5,y+.5)) high=x;
            else low=x+1;
        }
        if (cairo_in_fill(cr,low+.5,y+.5)&&cairo_in_fill(cr,width-low-.5,y+.5)) {
            cairo_rectangle_int_t r={low,y,width-2*low,1}; cairo_region_union_rectangle(region,&r);
        }
    }
    cairo_destroy(cr); cairo_surface_destroy(surface); return region;
}
/* Nova Mini stays a floating overlay; keep the host Waybar's policy untouched. */
static void reserve_space(void) {
    if (!mini||!full) return;
    if (gtk_layer_get_exclusive_zone(GTK_WINDOW(mini))!=-1)
        gtk_layer_set_exclusive_zone(GTK_WINDOW(mini),-1);
}
static void shape_input(void) {
    if (!mini||!full) return;
    reserve_space();
    if (compact_box) gtk_widget_set_sensitive(compact_box,state==MINI_BAR);
    if (state!=NOVA_FULL&&!always) inside_full=FALSE;
    cairo_region_t *r=input_region(gtk_widget_get_allocated_width(mini),state==NOVA_FULL && !is_bottom_dock(),always);
    gtk_widget_input_shape_combine_region(mini,r); cairo_region_destroy(r);
    r=cairo_region_create();
    if (state==NOVA_FULL||always||is_bottom_dock()) {
        for (guint k=0;k<islands->len;k++) {
            Island *i=g_ptr_array_index(islands,k);
            if (!gtk_widget_get_visible(i->widget)) continue;
            /* Conservative pill mask stays inside the rounded GTK island;
             * gaps and transparent corners never become input rectangles. */
            double radius=MIN(i->h/2.,i->w/2.);
            for (int y=1;y<i->h-1;y++) {
                double dy=MAX(0,MAX(radius-y-.5,y+.5-(i->h-radius)));
                int inset=(int)ceil(radius-sqrt(MAX(0,radius*radius-dy*dy)))+1;
                if (i->w>2*inset) { cairo_rectangle_int_t rect={i->x+inset,i->y+y,i->w-2*inset,1}; cairo_region_union_rectangle(r,&rect); }
            }
        }
        if (!islands->len) { cairo_rectangle_int_t rect={0,0,gtk_widget_get_allocated_width(full),gtk_widget_get_allocated_height(full)}; cairo_region_union_rectangle(r,&rect); }
    }
    gtk_widget_input_shape_combine_region(full,r); cairo_region_destroy(r);
}
static gboolean tick(GtkWidget *widget,GdkFrameClock *clock,gpointer data) {
    gint64 cpu_start=g_get_monotonic_time();
    gint64 now=gdk_frame_clock_get_frame_time(clock);
    if (last_frame && now-last_frame<1000000/fps-1000) return G_SOURCE_CONTINUE;
    double dt=last_frame?MAX(0,(now-last_frame)/1e6):1./fps; last_frame=now; frames++; animation_us+=(guint64)llround(dt*1e6);
    gboolean a=liquid_step(&show,dt), b=liquid_step(&spread,dt);
    for (guint k=0;k<islands->len;k++) b|=liquid_spring_step(&((Island*)g_ptr_array_index(islands,k))->motion,dt);
    state=liquid_state(show.x,spread.x,a,b,target);
    panel_state();
    gtk_widget_queue_draw(mini); gtk_widget_queue_draw(full); shape_input();
    render_cost_us=.8*render_cost_us+.2*(g_get_monotonic_time()-cpu_start);
    if (adaptive&&fps>30) {
        if (render_cost_us>1000000./fps*.4) expensive_frames++; else expensive_frames=MAX(0,expensive_frames-1);
        if (expensive_frames>=8) { fps=30; glass=FALSE; }
    }
    if (!a&&!b) { clear_snapshots(); frame=0; last_frame=0; schedule_close(); return G_SOURCE_REMOVE; }
    return G_SOURCE_CONTINUE;
}
static void request_target(int next) {
    if (!mini) return;
    /* Bottom dock (Deblestia Bar) keeps the top pill compact and never morphs into the bottom bar. */
    if (is_bottom_dock() && next == 2) next = 1;
    /* Reassert the Nova Mini overlay before appearing. The host Waybar retains
     * the layer and reservation from its own configuration. */
    gtk_layer_set_layer(GTK_WINDOW(mini),GTK_LAYER_SHELL_LAYER_OVERLAY);
    cancel(&deadline); cancel(&hide_deadline); cancel(&trigger);
    if (always) next=2;
    else if (compact_always && next==0 && !fullscreen) next=1;
    if (next==target && (frame || state==NOVA_FULL || state==MINI_BAR || state==HIDDEN)) {
        reserve_space();
        schedule_close(); return;
    }
    clock_update();target=next; geometry();
    double factor=reduced||!liquid?0:1;
    liquid_target(&show,next>0, factor*(next?appearance:retraction)/1000.);
    liquid_target(&spread,next==2,factor*(next==2?expansion:collapse_ms)/1000.);
    double center=gtk_widget_get_allocated_width(full)/2.;
    for (guint k=0;k<islands->len;k++) {
        Island *i=g_ptr_array_index(islands,k); double distance=fabs(i->x+i->w/2.-center);
        double wait=MIN((distance/MAX(center,1))*6*stagger,120)/1000.;
        liquid_spring_target(&i->motion,next==2,factor*((next==2?expansion:collapse_ms)+settling)/1000.,
            factor*wait,spring?overshoot/MAX(distance+i->w/2.,1):0);
    }
    state=next==2?NOVA_EXPANDING:spread.x>0?NOVA_COLLAPSING:next?SLIME_APPEARING:SLIME_RETRACTING;
    panel_state();
    reserve_space();
    if (!frame) { last_frame=0; frame=gtk_widget_add_tick_callback(mini,tick,NULL,NULL); }
    shape_input();
}
static gboolean collapse(gpointer data) { deadline=0; if (!held()) request_target(1); return G_SOURCE_REMOVE; }
static gboolean hide_mini(gpointer data) { hide_deadline=0; if (!held()) request_target(0); return G_SOURCE_REMOVE; }
static void schedule_close(void) {
    cancel(&deadline); cancel(&hide_deadline);
    if (held()||frame) return;
    if (target==2) deadline=g_timeout_add(delay,collapse,NULL);
    else if (target==1 && !compact_always) hide_deadline=g_timeout_add(hide_delay,hide_mini,NULL);
}
static gboolean activate_edge(gpointer data) {
    trigger=0; if (inside_mini&&(!fullscreen||auto_fullscreen)) request_target(MAX(target,1));
    return G_SOURCE_REMOVE;
}
static gboolean crossing(GtkWidget *widget,GdkEventCrossing *event,gpointer data) {
    if (event->detail==GDK_NOTIFY_INFERIOR) return FALSE;
    gboolean enter=event->type==GDK_ENTER_NOTIFY;
    if (widget==full && state!=NOVA_FULL && !always) return FALSE;
    if (widget==full) inside_full=enter; else inside_mini=enter;
    if (enter) {
        cancel(&deadline); cancel(&hide_deadline);
        if (state==NOVA_COLLAPSING) request_target(2);
        else if (widget==mini&&!target&&(!fullscreen||auto_fullscreen)) {
            cancel(&trigger); trigger=g_timeout_add(trigger_delay,activate_edge,NULL);
        }
    } else { if (widget==mini) cancel(&trigger); schedule_close(); }
    return FALSE;
}
static gboolean activity(GtkWidget *widget,GdkEvent *event,gpointer data) {
    if (forwarding_compact) return FALSE;
    if (widget==mini&&state==MINI_BAR&&event->type==GDK_KEY_PRESS&&
        (event->key.keyval==GDK_KEY_Tab||event->key.keyval==GDK_KEY_ISO_Left_Tab||
         event->key.keyval==GDK_KEY_Left||event->key.keyval==GDK_KEY_Right)) {
        key_focus=TRUE;cancel(&deadline);cancel(&hide_deadline);return FALSE;
    }
    if (event->type==GDK_BUTTON_PRESS||event->type==GDK_TOUCH_BEGIN||event->type==GDK_DRAG_ENTER||event->type==GDK_DRAG_MOTION) {
        if (widget==mini && event->type==GDK_BUTTON_PRESS) {
            const char *home = g_get_home_dir();
            gchar *cmd = g_strdup_printf("sh -c '\"%s/.config/waybar/deblestia-bar-island.sh\" toggle'", home);
            g_spawn_command_line_async(cmd, NULL);
            g_free(cmd);
            if (is_bottom_dock()) {
                return TRUE;
            }
        }
        dragging=TRUE;
        request_target(2);
    }
    else if (event->type==GDK_BUTTON_RELEASE||event->type==GDK_TOUCH_END||event->type==GDK_TOUCH_CANCEL||event->type==GDK_DRAG_LEAVE||event->type==GDK_DROP_FINISHED) { dragging=FALSE; schedule_close(); }
    else if (event->type==GDK_KEY_PRESS||event->type==GDK_SCROLL) {
        if (event->type==GDK_KEY_PRESS&&event->key.keyval==GDK_KEY_Escape) { key_focus=FALSE; request_target(1); }
        else { if (event->type==GDK_KEY_PRESS) key_focus=TRUE; request_target(2); }
    } else if (event->type==GDK_FOCUS_CHANGE) { if (!event->focus_change.in) key_focus=FALSE; schedule_close(); }
    return FALSE;
}
static void resize(GtkWidget *widget,GtkAllocation *allocation,gpointer data) { clear_snapshots(); geometry(); shape_input(); }
static void restyle(GtkWidget *widget,gpointer data) { clear_snapshots(); compact_style(); if (mini) gtk_widget_queue_draw(mini); }
static void destroyed(GtkWidget *widget,gpointer data) {
    cancel(&deadline); cancel(&hide_deadline); cancel(&trigger); cancel(&setup_source);
    clock_stop();compact_destroy();
    if (mini) { if (frame) gtk_widget_remove_tick_callback(mini,frame); frame=0;
        GtkWidget *old=mini; mini=NULL; gtk_widget_destroy(old); }
    full=NULL; g_ptr_array_set_size(islands,0); g_hash_table_remove_all(popups);
    show=(LiquidMotion){0}; spread=(LiquidMotion){0}; state=HIDDEN; target=0;
    inside_full=inside_mini=dragging=key_focus=FALSE;
}
static gboolean setup(gpointer data) {
    setup_source=0; if (!full||mini) return G_SOURCE_REMOVE;
    mini=gtk_window_new(GTK_WINDOW_TOPLEVEL); gtk_widget_set_name(mini,"nova-mini");
    gtk_window_set_decorated(GTK_WINDOW(mini),FALSE); gtk_widget_set_app_paintable(mini,TRUE);
    GdkVisual *visual=gdk_screen_get_rgba_visual(gtk_widget_get_screen(mini));
    if (visual) gtk_widget_set_visual(mini,visual);
    gtk_layer_init_for_window(GTK_WINDOW(mini)); gtk_layer_set_namespace(GTK_WINDOW(mini),"nova-mini");
    gtk_layer_set_monitor(GTK_WINDOW(mini),gtk_layer_get_monitor(GTK_WINDOW(full)));
    gtk_layer_set_layer(GTK_WINDOW(mini),GTK_LAYER_SHELL_LAYER_OVERLAY);
    gtk_layer_set_keyboard_mode(GTK_WINDOW(mini),GTK_LAYER_SHELL_KEYBOARD_MODE_ON_DEMAND);
    gtk_layer_set_anchor(GTK_WINDOW(mini),GTK_LAYER_SHELL_EDGE_TOP,TRUE);
    gtk_layer_set_anchor(GTK_WINDOW(mini),GTK_LAYER_SHELL_EDGE_LEFT,TRUE);
    gtk_layer_set_anchor(GTK_WINDOW(mini),GTK_LAYER_SHELL_EDGE_RIGHT,TRUE);
    gtk_layer_set_exclusive_zone(GTK_WINDOW(mini),-1);
    gtk_widget_set_size_request(mini,-1,MAX(band+depth,gtk_widget_get_allocated_height(full)+gtk_layer_get_margin(GTK_WINDOW(full),GTK_LAYER_SHELL_EDGE_TOP)));
    gtk_widget_add_events(mini,GDK_ENTER_NOTIFY_MASK|GDK_LEAVE_NOTIFY_MASK|GDK_BUTTON_PRESS_MASK|GDK_BUTTON_RELEASE_MASK|GDK_KEY_PRESS_MASK|GDK_FOCUS_CHANGE_MASK);
    g_signal_connect(mini,"draw",G_CALLBACK(draw),NULL);
    g_signal_connect(mini,"size-allocate",G_CALLBACK(resize),NULL);
    g_signal_connect(mini,"enter-notify-event",G_CALLBACK(crossing),NULL);
    g_signal_connect(mini,"leave-notify-event",G_CALLBACK(crossing),NULL);
    g_signal_connect(mini,"event",G_CALLBACK(activity),NULL);
    GtkWidget *source=named(full,"clock");clock_label=source?find_clock(source):NULL;
    if (clock_label) g_signal_connect(clock_label,"draw",G_CALLBACK(clock_label_draw),NULL);
    clock_start();compact_build();gtk_widget_show_all(mini); geometry(); shape_input();
    if (always) request_target(2);
    else if (compact_always) request_target(1);
    return G_SOURCE_REMOVE;
}
static gboolean after_ungrab(gpointer data) { schedule_close(); return G_SOURCE_REMOVE; }
static gboolean child_event(GSignalInvocationHint *hint,guint n,const GValue *values,gpointer data) {
    GtkWidget *widget=g_value_get_object(values);
    if (!forwarding_compact&&full&&widget!=full&&gtk_widget_is_ancestor(widget,full))
        activity(widget,g_value_get_boxed(values+1),NULL);
    return TRUE;
}
static gboolean hook(GSignalInvocationHint *hint,guint n,const GValue *values,gpointer data) {
    GtkWidget *widget=g_value_get_object(values); const char *event=data;
    /* Tooltips describe compact controls; they are not child menus and must
     * never promote MINI_BAR to NOVA_FULL on hover alone. */
    if (GTK_IS_WINDOW(widget)&&(gtk_window_get_type_hint(GTK_WINDOW(widget))==GDK_WINDOW_TYPE_HINT_TOOLTIP ||
        gtk_style_context_has_class(gtk_widget_get_style_context(widget),GTK_STYLE_CLASS_TOOLTIP))) return TRUE;
    if (GTK_IS_POPOVER(widget) || (GTK_IS_WINDOW(widget)&&gtk_window_get_window_type(GTK_WINDOW(widget))==GTK_WINDOW_POPUP)) {
        if (!full) return TRUE;
        if (!strcmp(event,"map")) { g_hash_table_add(popups,widget); request_target(2); }
        else if (!strcmp(event,"unmap")) { g_hash_table_remove(popups,widget); g_idle_add(after_ungrab,NULL); }
    } else if (GTK_IS_WINDOW(widget)&&!strcmp(gtk_widget_get_name(widget),"waybar")&&!full&&!strcmp(event,"realize")) {
        full=widget; gtk_widget_set_app_paintable(full,TRUE);
        gtk_widget_add_events(full,GDK_ENTER_NOTIFY_MASK|GDK_LEAVE_NOTIFY_MASK|GDK_BUTTON_PRESS_MASK|GDK_BUTTON_RELEASE_MASK|GDK_SCROLL_MASK|GDK_FOCUS_CHANGE_MASK|GDK_KEY_PRESS_MASK);
        g_signal_connect(full,"draw",G_CALLBACK(draw_full),NULL);
        g_signal_connect(full,"enter-notify-event",G_CALLBACK(crossing),NULL);
        g_signal_connect(full,"leave-notify-event",G_CALLBACK(crossing),NULL);
        g_signal_connect(full,"event",G_CALLBACK(activity),NULL);
        g_signal_connect(full,"size-allocate",G_CALLBACK(resize),NULL);
        g_signal_connect(full,"style-updated",G_CALLBACK(restyle),NULL);
        g_signal_connect(full,"destroy",G_CALLBACK(destroyed),NULL);
        setup_source=g_idle_add(setup,NULL);
    }
    return TRUE;
}
static gboolean control(gint fd,GIOCondition condition,gpointer data) {
    char buf[256]; struct sockaddr_un sender; socklen_t length=sizeof(sender);
    ssize_t count=recvfrom(fd,buf,sizeof(buf)-1,0,(struct sockaddr*)&sender,&length);
    if (count<=0) return G_SOURCE_CONTINUE;
    buf[count]=0;
    if (!strcmp(buf,"open")) { if (!fullscreen||manual_fullscreen) request_target(2); }
    else if (!strcmp(buf,"collapse")) { always=FALSE; request_target(1); }
    else if (!strcmp(buf,"always")) { always=TRUE; request_target(2); }
    else if (!strcmp(buf,"mini")) { always=FALSE; if (full) gtk_layer_set_exclusive_zone(GTK_WINDOW(full),-1); schedule_close(); shape_input(); }
    else if (g_str_has_prefix(buf,"fullscreen ")) { fullscreen=atoi(buf+11)!=0; if (fullscreen&&!auto_fullscreen) { cancel(&trigger); always=FALSE; request_target(0); } else if (!fullscreen&&compact_always) request_target(1); shape_input(); }
    else if (!strcmp(buf,"notify")) { if (!fullscreen) request_target(MAX(1,target)); }
    else if (g_str_has_prefix(buf,"hold ")) { g_hash_table_add(holds,g_strdup(buf+5)); request_target(2); }
    else if (g_str_has_prefix(buf,"release ")) { g_hash_table_remove(holds,buf+8); schedule_close(); }
    else if (!strcmp(buf,"status")) {
        char numeric[G_ASCII_DTOSTR_BUF_SIZE]; g_ascii_formatd(numeric,sizeof(numeric),"%.4f",spread.x);
        char *reply=g_strdup_printf("{\"state\":\"%s\",\"open\":%s,\"always\":%s,\"pending\":%s,\"pointer\":%s,\"holds\":%u,\"popups\":%u,\"progress\":%s,\"ready\":%s,\"hidden\":%s,\"hiding_pending\":%s,\"animating\":%s,\"frames\":%"G_GUINT64_FORMAT",\"animation_us\":%"G_GUINT64_FORMAT",\"islands\":%u,\"compact_controls\":%u,\"fps_limit\":%d,\"fullscreen\":%s}",
            liquid_names[state],target==2?"true":"false",always?"true":"false",deadline?"true":"false",(inside_full||inside_mini)?"true":"false",
            g_hash_table_size(holds),g_hash_table_size(popups),numeric,mini?"true":"false",state==HIDDEN?"true":"false",hide_deadline?"true":"false",frame?"true":"false",frames,animation_us,islands->len,compact_count,fps,fullscreen?"true":"false");
        sendto(fd,reply,strlen(reply),0,(struct sockaddr*)&sender,length); g_free(reply);
    }
    return G_SOURCE_CONTINUE;
}
static int setting(const char *name,int fallback,int min,int max) {
    const char *v=g_getenv(name); if (!v) return fallback;
    char *end; long n=strtol(v,&end,10); return *end?fallback:CLAMP(n,min,max);
}
G_MODULE_EXPORT void gtk_module_init(gint *argc,gchar ***argv) {
    char exe[4096]; ssize_t size=readlink("/proc/self/exe",exe,sizeof(exe)-1);
    if (size<=0) return;
    exe[size]=0;
    if (!g_str_has_suffix(exe,"/waybar")) return;
    const char *socket_path=g_getenv("NOVA_MINI_SOCKET"); if (!socket_path) return;
    holds=g_hash_table_new_full(g_str_hash,g_str_equal,g_free,NULL); popups=g_hash_table_new(g_direct_hash,g_direct_equal);
    islands=g_ptr_array_new_with_free_func(free_island);
    edge_enabled=setting("NOVA_LIQUID_EDGE_ENABLED",1,0,1);
    band=setting("NOVA_LIQUID_EDGE",6,1,16); depth=setting("NOVA_LIQUID_COMPACT_HEIGHT",32,30,36);
    notch=setting("NOVA_LIQUID_COMPACT_WIDTH",190,160,210); delay=setting("NOVA_MINI_DELAY",4000,100,60000);
    hide_delay=setting("NOVA_MINI_HIDE_DELAY",2000,100,60000);
    appearance=setting("NOVA_LIQUID_APPEARANCE",380,0,2000); expansion=setting("NOVA_LIQUID_EXPANSION",450,0,2000);
    collapse_ms=setting("NOVA_LIQUID_COLLAPSE",400,0,2000); retraction=setting("NOVA_LIQUID_RETRACTION",350,0,2000);
    trigger_delay=setting("NOVA_LIQUID_TRIGGER",100,0,2000); stagger=setting("NOVA_LIQUID_STAGGER",18,0,50);
    settling=setting("NOVA_LIQUID_SETTLING",180,0,500); overshoot=setting("NOVA_LIQUID_OVERSHOOT",4,0,6);
    fps=setting("NOVA_LIQUID_FPS",60,30,144);
    adaptive=g_strcmp0(g_getenv("NOVA_LIQUID_PROFILE"),"quality")!=0;
    auto_fullscreen=setting("NOVA_LIQUID_AUTO_FULLSCREEN",0,0,1); manual_fullscreen=setting("NOVA_LIQUID_MANUAL_FULLSCREEN",1,0,1);
    liquid=setting("NOVA_LIQUID_ENABLED",1,0,1); glass=setting("NOVA_LIQUID_GLASS",1,0,1);
    dynamic=setting("NOVA_LIQUID_DYNAMIC",1,0,1); spring=setting("NOVA_LIQUID_SPRING",1,0,1); slime=setting("NOVA_LIQUID_SLIME",1,0,1);
    const char *accent_text=g_getenv("NOVA_LIQUID_ACCENT"); if (accent_text&&strcmp(accent_text,"auto")) { accent_auto=FALSE; gdk_rgba_parse(&accent,accent_text); }
    gboolean animations=TRUE; g_object_get(gtk_settings_get_default(),"gtk-enable-animations",&animations,NULL);
    reduced=setting("NOVA_LIQUID_REDUCED",!animations,0,1);
    always=setting("NOVA_MINI_ALWAYS",0,0,1);
    compact_always=setting("NOVA_MINI_COMPACT_ALWAYS",0,0,1);
    panel_socket=g_strdup(g_getenv("NOVA_PANEL_SOCKET"));
    control_fd=socket(AF_UNIX,SOCK_DGRAM|SOCK_NONBLOCK|SOCK_CLOEXEC,0);
    struct sockaddr_un addr={.sun_family=AF_UNIX};
    if (strlen(socket_path)>=sizeof(addr.sun_path)) return;
    strcpy(addr.sun_path,socket_path); unlink(socket_path);
    if (bind(control_fd,(struct sockaddr*)&addr,sizeof(addr))<0) { close(control_fd); control_fd=-1; return; }
    socket_name=g_strdup(socket_path); control_source=g_unix_fd_add(control_fd,G_IO_IN,control,NULL);
    g_type_class_ref(GTK_TYPE_WIDGET);
    g_signal_add_emission_hook(g_signal_lookup("event-after",GTK_TYPE_WIDGET),0,child_event,NULL,NULL);
    const char *signals[]={"realize","map","unmap"};
    for (guint i=0;i<G_N_ELEMENTS(signals);i++) g_signal_add_emission_hook(g_signal_lookup(signals[i],GTK_TYPE_WIDGET),0,hook,(gpointer)signals[i],NULL);
}

/* Process-scoped hook lifetime; no application child inherits active GTK objects. */
__attribute__((destructor)) static void cleanup(void) {
    if (control_source) g_source_remove(control_source);
    if (control_fd>=0) close(control_fd);
    if (panel_fd>=0) close(panel_fd);
    if (socket_name) { unlink(socket_name); g_free(socket_name); }
    g_free(panel_socket);panel_socket=NULL;
}
