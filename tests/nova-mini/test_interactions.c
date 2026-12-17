/* GTK integration in an isolated Wayland compositor; no global pointer access. */
#include "../../config/waybar/nova-mini/module.c"
#include <assert.h>
static void pump(int ms) {
    gint64 end=g_get_monotonic_time()+ms*1000;
    do { while(g_main_context_iteration(NULL,FALSE)); g_usleep(1000); } while(g_get_monotonic_time()<end);
}
static void reach(LiquidState wanted) {
    for(int n=0;n<250&&state!=wanted;n++) pump(10);
    if (state!=wanted) fprintf(stderr,"expected %s, got %s, target=%d inside=%d/%d holds=%u popups=%u frame=%u trigger=%u\n", liquid_names[wanted],liquid_names[state],target,inside_full,inside_mini,g_hash_table_size(holds),g_hash_table_size(popups),frame,trigger);
    assert(state==wanted);
}
static int native_clicks,native_scrolls;
static gboolean native_press(GtkWidget *widget,GdkEventButton *event,gpointer data) {
    native_clicks++;return TRUE;
}
static gboolean native_scroll(GtkWidget *widget,GdkEventScroll *event,gpointer data) {
    native_scrolls++;return TRUE;
}
static GtkWidget *compact_for(GtkWidget *source) {
    GList *children=gtk_container_get_children(GTK_CONTAINER(compact_box));GtkWidget *result=NULL;
    for (GList *p=children;p;p=p->next)
        if (g_object_get_data(G_OBJECT(p->data),"nova-source")==source) result=p->data;
    g_list_free(children);return result;
}
int main(int argc,char **argv) {
    gtk_init(&argc,&argv);
    holds=g_hash_table_new_full(g_str_hash,g_str_equal,g_free,NULL);
    popups=g_hash_table_new(g_direct_hash,g_direct_equal);islands=g_ptr_array_new_with_free_func(free_island);
    g_setenv("NOVA_LIQUID_COMPACT_MODULES","custom-debian-menu,clock,pulseaudio",TRUE);
    full=gtk_window_new(GTK_WINDOW_TOPLEVEL);gtk_layer_init_for_window(GTK_WINDOW(full));
    const char *test_x=g_getenv("NOVA_TEST_MONITOR_X");
    if (test_x) gtk_layer_set_monitor(GTK_WINDOW(full),gdk_display_get_monitor_at_point(gdk_display_get_default(),atoi(test_x)+1,1));
    gtk_layer_set_anchor(GTK_WINDOW(full),GTK_LAYER_SHELL_EDGE_TOP,TRUE);
    GtkWidget *box=gtk_box_new(GTK_ORIENTATION_HORIZONTAL,0);
    gtk_style_context_add_class(gtk_widget_get_style_context(box),"modules-left");
    GtkWidget *launcher=gtk_event_box_new(), *launch_label=gtk_label_new("≡");
    gtk_widget_set_name(launch_label,"custom-debian-menu");gtk_container_add(GTK_CONTAINER(launcher),launch_label);
    gtk_widget_add_events(launcher,GDK_BUTTON_PRESS_MASK);g_signal_connect(launcher,"button-press-event",G_CALLBACK(native_press),NULL);
    gtk_box_pack_start(GTK_BOX(box),launcher,FALSE,FALSE,0);
    GtkWidget *audio=gtk_event_box_new(), *audio_label=gtk_label_new("42%");
    gtk_widget_set_name(audio_label,"pulseaudio");gtk_container_add(GTK_CONTAINER(audio),audio_label);
    gtk_widget_add_events(audio,GDK_SCROLL_MASK);g_signal_connect(audio,"scroll-event",G_CALLBACK(native_scroll),NULL);
    gtk_box_pack_start(GTK_BOX(box),audio,FALSE,FALSE,0);
    GtkWidget *clock_label=gtk_label_new("Ven 09 octobre · 12:00");gtk_widget_set_name(clock_label,"clock");
    gtk_box_pack_start(GTK_BOX(box),clock_label,FALSE,FALSE,0);
    GtkWidget *workspaces=gtk_box_new(GTK_ORIENTATION_HORIZONTAL,0), *workspace=gtk_button_new_with_label("2");
    gtk_widget_set_name(workspaces,"workspaces");gtk_style_context_add_class(gtk_widget_get_style_context(workspace),"active");
    gtk_container_add(GTK_CONTAINER(workspaces),workspace);gtk_box_pack_start(GTK_BOX(box),workspaces,FALSE,FALSE,0);
    gtk_container_add(GTK_CONTAINER(full),box);gtk_widget_show_all(full);setup(NULL);pump(100);
    trigger_delay=10;delay=100;hide_delay=100;
    GdkEventCrossing cross={.type=GDK_ENTER_NOTIFY,.detail=GDK_NOTIFY_NONLINEAR};
    crossing(mini,&cross,NULL);reach(MINI_BAR);assert(!deadline&&!hide_deadline);
    assert(compact_count==3 && gtk_widget_get_sensitive(compact_box));
    assert(!strcmp(gtk_label_get_text(GTK_LABEL(gtk_bin_get_child(GTK_BIN(compact_for(clock_label))))),"12:00"));
    GtkWidget *audio_control=compact_for(audio_label);assert(audio_control);
    gtk_label_set_text(GTK_LABEL(audio_label),"57%");pump(10);
    assert(!strcmp(gtk_label_get_text(GTK_LABEL(gtk_bin_get_child(GTK_BIN(audio_control)))),"57%"));
    GdkEvent *scroll=gdk_event_new(GDK_SCROLL);scroll->scroll.window=g_object_ref(gtk_widget_get_window(mini));scroll->scroll.direction=GDK_SCROLL_UP;
    compact_scroll(audio_control,&scroll->scroll,NULL);gdk_event_free(scroll);
    assert(native_scrolls==1 && target==1);
    GdkEvent tab={.type=GDK_KEY_PRESS};tab.key.keyval=GDK_KEY_Tab;activity(mini,&tab,NULL);
    assert(state==MINI_BAR&&target==1&&key_focus);key_focus=FALSE;
    GtkWidget *tooltip=gtk_window_new(GTK_WINDOW_POPUP);
    gtk_window_set_type_hint(GTK_WINDOW(tooltip),GDK_WINDOW_TYPE_HINT_TOOLTIP);
    GValue value=G_VALUE_INIT;g_value_init(&value,GTK_TYPE_WIDGET);g_value_set_object(&value,tooltip);
    hook(NULL,1,&value,"map");assert(state==MINI_BAR&&g_hash_table_size(popups)==0);
    hook(NULL,1,&value,"unmap");g_value_unset(&value);gtk_widget_destroy(tooltip);
    GtkWidget *native_parent=gtk_widget_get_parent(launch_label);
    gtk_button_clicked(GTK_BUTTON(compact_for(launch_label)));
    assert(native_clicks==1 && target==2 && gtk_widget_get_parent(launch_label)==native_parent);
    reach(NOVA_FULL);request_target(1);reach(MINI_BAR);
    GdkEvent press={.type=GDK_BUTTON_PRESS};activity(mini,&press,NULL);reach(NOVA_FULL);
    cross.type=GDK_LEAVE_NOTIFY;crossing(mini,&cross,NULL);pump(150);
    assert(state==NOVA_FULL&&dragging&&!deadline);
    GdkEvent release={.type=GDK_BUTTON_RELEASE};activity(mini,&release,NULL);assert(deadline);
    g_hash_table_add(holds,g_strdup("menu"));schedule_close();assert(!deadline);pump(150);assert(state==NOVA_FULL);
    g_hash_table_remove_all(holds);schedule_close();reach(NOVA_COLLAPSING);
    double position=spread.x,velocity=spread.v;request_target(2);
    assert(spread.x==position&&spread.v==velocity);reach(NOVA_FULL);
    GdkEvent key={.type=GDK_KEY_PRESS};key.key.keyval=GDK_KEY_Tab;activity(full,&key,NULL);
    pump(150);assert(state==NOVA_FULL&&key_focus&&!deadline);
    GdkEvent focus={.type=GDK_FOCUS_CHANGE};focus.focus_change.in=FALSE;activity(full,&focus,NULL);
    reach(SLIME_RETRACTING);position=show.x;velocity=show.v;
    cross.type=GDK_ENTER_NOTIFY;crossing(mini,&cross,NULL);pump(15);
    assert(target==1);reach(MINI_BAR);
    cross.type=GDK_LEAVE_NOTIFY;crossing(mini,&cross,NULL);reach(HIDDEN);
    guint64 stopped=frames;pump(150);assert(frames==stopped&&!frame&&!deadline&&!hide_deadline);
    reduced=TRUE;request_target(2);reach(NOVA_FULL);assert(spread.x==1);
    GtkWidget *owned_full=full;destroyed(full,NULL);gtk_widget_destroy(owned_full);assert(!mini&&!frame&&!deadline&&!hide_deadline&&!trigger);
    g_ptr_array_free(islands,TRUE);g_hash_table_destroy(holds);g_hash_table_destroy(popups);
    puts("PASS compact native actions, live values, scroll, original identity, GTK hover, click, drag, menu lock, keyboard, inactivity, reversals, reduced motion, cleanup");
}
