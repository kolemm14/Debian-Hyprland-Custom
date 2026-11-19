/* One local wall clock, shared by compact, morph and native label rendering. */
#ifndef NOVA_CLOCK_H
#define NOVA_CLOCK_H
#include <sys/timerfd.h>
#include <time.h>
static char clock_text[6], clock_old[6];
static gint64 clock_changed;
static int clock_fd=-1;
static guint clock_source,clock_frame,clock_fallback;
static GtkWidget *clock_label;
static gboolean clock_snapshot;
static double clock_progress(gint64 now) {
    return reduced?1:CLAMP((now-clock_changed)/220000.,0.,1.);
}
static void clock_paint(cairo_t *cr,double cx,double cy,double size,double alpha) {
    if (!clock_text[0]) return;
    PangoLayout *layout=pango_cairo_create_layout(cr);
    PangoFontDescription *font=pango_font_description_from_string("Sans Semi-Bold");
    pango_font_description_set_absolute_size(font,size*PANGO_SCALE);
    pango_layout_set_font_description(layout,font);
    pango_layout_set_text(layout,"0",1);int w,h;pango_layout_get_pixel_size(layout,&w,&h);
    double t=clock_progress(g_get_monotonic_time());
    /* Small underdamped arrival, with exact rest at 220 ms. */
    double arrival=t>=1?0:exp(-6*t)*(cos(9*t)+.667*sin(9*t));
    cairo_save(cr);cairo_rectangle(cr,cx-3*w,cy-h/2.-2,6*w,h+4);cairo_clip(cr);
    for(int n=0;n<5;n++) {
        gboolean changing=n!=2&&clock_old[n]!=clock_text[n]&&t<1;
        for(int pass=0;pass<(changing?2:1);pass++) {
            char c[2]={pass?clock_old[n]:clock_text[n],0};
            pango_layout_set_text(layout,c,1);
            double offset=changing?(pass?-8*t:8*arrival):0;
            cairo_set_source_rgba(cr,.97,.96,1,alpha*(changing?(pass?1-t:MIN(1,t*4)):1));
            cairo_move_to(cr,cx+(n-2.5)*w,cy-h/2.+offset);pango_cairo_show_layout(cr,layout);
        }
    }
    cairo_restore(cr);pango_font_description_free(font);g_object_unref(layout);
}
static gboolean clock_label_draw(GtkWidget *widget,cairo_t *cr,gpointer data) {
    if (widget==clock_label) {
        GtkStyleContext *style=gtk_widget_get_style_context(widget);
        gtk_render_background(style,cr,0,0,gtk_widget_get_allocated_width(widget),gtk_widget_get_allocated_height(widget));
        gtk_render_frame(style,cr,0,0,gtk_widget_get_allocated_width(widget),gtk_widget_get_allocated_height(widget));
    }
    if (!clock_snapshot) clock_paint(cr,gtk_widget_get_allocated_width(widget)/2.,gtk_widget_get_allocated_height(widget)/2.,16,1);
    return TRUE;
}
static gboolean clock_tick(GtkWidget *widget,GdkFrameClock *fc,gpointer data) {
    if (mini&&state!=HIDDEN) gtk_widget_queue_draw(mini);
    if (full&&(state==NOVA_FULL||state==NOVA_EXPANDING||state==NOVA_COLLAPSING||always)) gtk_widget_queue_draw(full);
    if (clock_progress(g_get_monotonic_time())>=1||state==HIDDEN) { clock_frame=0;return G_SOURCE_REMOVE; }
    return G_SOURCE_CONTINUE;
}
static void clock_update(void) {
    tzset();time_t now=time(NULL);struct tm local;localtime_r(&now,&local);
    char text[6];strftime(text,sizeof(text),"%H:%M",&local);
    if (strcmp(text,clock_text)) {
        memcpy(clock_old,clock_text,6);memcpy(clock_text,text,6);
        clock_changed=clock_old[0]?g_get_monotonic_time():0;
        if (!clock_old[0]) memcpy(clock_old,clock_text,6);
        if (mini&&!clock_frame&&state!=HIDDEN) clock_frame=gtk_widget_add_tick_callback(mini,clock_tick,NULL,NULL);
        if (clock_label) { atk_object_set_name(gtk_widget_get_accessible(clock_label),clock_text);gtk_widget_queue_draw(clock_label); }
    }
    if (clock_fd>=0) {
        struct itimerspec alarm={0};alarm.it_value.tv_sec=(now/60+1)*60;
        timerfd_settime(clock_fd,TFD_TIMER_ABSTIME|TFD_TIMER_CANCEL_ON_SET,&alarm,NULL);
    }
}
static gboolean clock_ready(gint fd,GIOCondition condition,gpointer data) {
    uint64_t count;ssize_t result=read(fd,&count,sizeof(count));(void)result;
    /* ECANCELED means a wall-clock correction; expiry also catches resume. */
    clock_update();return G_SOURCE_CONTINUE;
}
static gboolean clock_poll(gpointer data) { clock_update();return G_SOURCE_CONTINUE; }
static void clock_start(void) {
    clock_fd=timerfd_create(CLOCK_REALTIME,TFD_NONBLOCK|TFD_CLOEXEC);
    if (clock_fd>=0) clock_source=g_unix_fd_add(clock_fd,G_IO_IN,clock_ready,NULL);
    else clock_fallback=g_timeout_add_seconds(1,clock_poll,NULL);
    clock_update();
}
static void clock_stop(void) {
    cancel(&clock_source);cancel(&clock_fallback);
    if (clock_frame&&mini) gtk_widget_remove_tick_callback(mini,clock_frame);
    clock_frame=0;if(clock_fd>=0) close(clock_fd);clock_fd=-1;clock_label=NULL;
}
#endif
