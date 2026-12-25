/* Compact controls share the existing mini layer surface. Original Waybar
 * widgets remain in their original parents; their signals/actions are reused. */
#ifndef NOVA_COMPACT_H
#define NOVA_COMPACT_H
static GtkWidget *compact_box;
static GtkCssProvider *compact_css;
static guint compact_count;
static gboolean forwarding_compact;
typedef struct { const char *name,*title,*fallback; int chars; } CompactSpec;
static const CompactSpec compact_specs[]={
    {"custom-debian-menu","Applications","≡",2},
    {"workspaces","Bureau actif · molette : changer de bureau","●",3},
    {"mpris#primary","Média en cours · ouvrir Nova","♫",16},
    {"custom-media-play-pause","Lecture / pause","▶",2},
    {"clock","Date et heure · ouvrir Nova","◷",5},
    {"pulseaudio","Volume · clic et molette : commandes audio","♪",6},
    {"battery","Batterie","⚡",6},
    {"network","Réseau","⌁",6},
};
static GtkWidget *active_workspace(GtkWidget *widget) {
    if (GTK_IS_BUTTON(widget)&&
        (gtk_style_context_has_class(gtk_widget_get_style_context(widget),"active") ||
         (GTK_IS_TOGGLE_BUTTON(widget)&&gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(widget))))) return widget;
    if (!GTK_IS_CONTAINER(widget)) return NULL;
    GList *children=gtk_container_get_children(GTK_CONTAINER(widget)); GtkWidget *active=NULL;
    for (GList *p=children;p&&!active;p=p->next) active=active_workspace(p->data);
    g_list_free(children); return active;
}
static void compact_refresh(GtkWidget *button) {
    GtkWidget *source=g_object_get_data(G_OBJECT(button),"nova-source");
    const CompactSpec *spec=g_object_get_data(G_OBJECT(button),"nova-spec");
    if (!source||!spec) return;
    GtkWidget *display=!strcmp(spec->name,"workspaces")?active_workspace(source):source;
    GtkWidget *label=display?find_clock(display):NULL;
    /* The compact clock is Nova's live local clock, never a copied/stale Waybar label. */
    const char *text=!strcmp(spec->name,"clock")&&clock_text[0]?clock_text:
        (label?gtk_label_get_text(GTK_LABEL(label)):spec->fallback);
    if (!text||!*text) text=spec->fallback;
    char *short_text=NULL;
    if (!strcmp(spec->name,"workspaces")) {
        /* Workspace labels may append window icons; keep only its short name. */
        const char *end=strchr(text,' ');
        if (end&&end>text) short_text=g_strndup(text,end-text);
    }
    const char *display_text=short_text?short_text:text;
    GtkWidget *copy=gtk_bin_get_child(GTK_BIN(button));
    if (strcmp(gtk_label_get_text(GTK_LABEL(copy)),display_text)) gtk_label_set_text(GTK_LABEL(copy),display_text);
    g_free(short_text);
    char *tooltip=g_strdup_printf("%s\n%s",spec->title,text);
    gtk_widget_set_tooltip_text(button,tooltip);g_free(tooltip);
    if (mini&&state==MINI_BAR) gtk_widget_queue_draw(mini);
}
static void compact_notify(GObject *source,GParamSpec *pspec,GtkWidget *button) { compact_refresh(button); }
static void compact_source_style(GtkWidget *source,GtkWidget *button) { compact_refresh(button); }
static void compact_watch(GtkWidget *source,GtkWidget *button);
static void compact_added(GtkContainer *container,GtkWidget *child,GtkWidget *button) {
    compact_watch(child,button);compact_refresh(button);
}
static void compact_watch(GtkWidget *source,GtkWidget *button) {
    if (GTK_IS_LABEL(source)) g_signal_connect_object(source,"notify::label",G_CALLBACK(compact_notify),button,0);
    if (GTK_IS_BUTTON(source)) g_signal_connect_object(source,"style-updated",G_CALLBACK(compact_source_style),button,0);
    if (GTK_IS_CONTAINER(source)) {
        g_signal_connect_object(source,"add",G_CALLBACK(compact_added),button,0);
        GList *children=gtk_container_get_children(GTK_CONTAINER(source));
        for (GList *p=children;p;p=p->next) compact_watch(p->data,button);
        g_list_free(children);
    }
}
static GtkWidget *compact_action_target(GtkWidget *button) {
    GtkWidget *source=g_object_get_data(G_OBJECT(button),"nova-source");
    const CompactSpec *spec=g_object_get_data(G_OBJECT(button),"nova-spec");
    if (!source) return NULL;
    if (spec&&!strcmp(spec->name,"workspaces")) {
        GtkWidget *active=active_workspace(source);
        if (active) return active;
    }
    return source;
}
/* Public GTK event propagation invokes the original configured handlers.
 * No shell command is copied or reconstructed, and no Waybar private ABI. */
static void compact_activate(GtkWidget *button,gpointer data) {
    GtkWidget *source=compact_action_target(button);
    if (!is_bottom_dock()) request_target(2);
    if (!source) return;
    forwarding_compact=TRUE;
    if (GTK_IS_BUTTON(source)) gtk_button_clicked(GTK_BUTTON(source));
    else {
        for (int release=0;release<2;release++) {
            GdkEvent *event=gdk_event_new(release?GDK_BUTTON_RELEASE:GDK_BUTTON_PRESS);
            event->button.window=g_object_ref(gtk_widget_get_window(source));
            event->button.send_event=TRUE;event->button.time=GDK_CURRENT_TIME;
            event->button.button=GPOINTER_TO_UINT(data)?GPOINTER_TO_UINT(data):1;
            event->button.x=gtk_widget_get_allocated_width(source)/2.;
            event->button.y=gtk_widget_get_allocated_height(source)/2.;
            GdkSeat *seat=gdk_display_get_default_seat(gtk_widget_get_display(source));
            gdk_event_set_device(event,gdk_seat_get_pointer(seat));
            gtk_propagate_event(source,event);gdk_event_free(event);
        }
    }
    forwarding_compact=FALSE;
}
static gboolean compact_secondary(GtkWidget *button,GdkEventButton *event,gpointer data) {
    if (event->button==1) return FALSE;
    if (event->type==GDK_BUTTON_RELEASE) compact_activate(button,GUINT_TO_POINTER(event->button));
    return TRUE;
}
static gboolean compact_scroll(GtkWidget *button,GdkEventScroll *event,gpointer data) {
    GtkWidget *source=g_object_get_data(G_OBJECT(button),"nova-source");
    if (!source) return FALSE;
    GdkEvent *copy=gdk_event_copy((GdkEvent*)event);
    g_clear_object(&copy->scroll.window);copy->scroll.window=g_object_ref(gtk_widget_get_window(source));
    copy->scroll.x=gtk_widget_get_allocated_width(source)/2.;copy->scroll.y=gtk_widget_get_allocated_height(source)/2.;
    forwarding_compact=TRUE;gtk_propagate_event(source,copy);forwarding_compact=FALSE;gdk_event_free(copy);
    compact_refresh(button);schedule_close();return TRUE;
}
static void compact_style(void) {
    if (!compact_css) return;
    GdkRGBA color={.96,.95,.99,1};
    if (dynamic&&full) gtk_style_context_lookup_color(gtk_widget_get_style_context(full),"nova_text",&color);
    color.red=MAX(.92,color.red);color.green=MAX(.92,color.green);color.blue=MAX(.92,color.blue);color.alpha=1;
    char *rgba=gdk_rgba_to_string(&color);
    char *css=g_strdup_printf(
        ".nova-compact { padding: 0; margin: 0; }"
        ".nova-compact button { min-height: 0; min-width: 0; padding: 0 4px; margin: 0;"
        " border: 0; border-radius: 8px; background: transparent; box-shadow: none; }"
        ".nova-compact button:hover, .nova-compact button:focus { background: rgba(255,255,255,0.12); }"
        ".nova-compact label { min-height: 0; min-width: 0; padding: 0; margin: 0; font-size: 12px; color: %s; }",rgba);
    gtk_css_provider_load_from_data(compact_css,css,-1,NULL);g_free(css);g_free(rgba);
}
static void compact_build(void) {
    compact_box=gtk_box_new(GTK_ORIENTATION_HORIZONTAL,2);compact_count=0;
    gtk_style_context_add_class(gtk_widget_get_style_context(compact_box),"nova-compact");
    gtk_widget_set_halign(compact_box,GTK_ALIGN_CENTER);gtk_widget_set_valign(compact_box,GTK_ALIGN_START);
    gtk_widget_set_margin_top(compact_box,0);
    gtk_widget_set_margin_bottom(compact_box,MAX(0,band-4));
    gtk_widget_set_size_request(compact_box,MAX(60,notch-32),band+depth-2);
    gtk_container_add(GTK_CONTAINER(mini),compact_box);
    compact_css=gtk_css_provider_new();compact_style();
    gtk_style_context_add_provider_for_screen(gtk_widget_get_screen(mini),GTK_STYLE_PROVIDER(compact_css),GTK_STYLE_PROVIDER_PRIORITY_APPLICATION+1);
    const char *selected=g_getenv("NOVA_LIQUID_COMPACT_MODULES");
    gchar **names=g_strsplit(selected?selected:"clock,mpris#primary,custom-media-play-pause",",",-1);
    for (guint n=0;names[n]&&compact_count<3;n++) for (guint k=0;k<G_N_ELEMENTS(compact_specs);k++) {
        const CompactSpec *spec=&compact_specs[k];if (strcmp(names[n],spec->name)) continue;
        GtkWidget *source=named(full,spec->name);if (!source) continue;
        GtkWidget *button=gtk_button_new();GtkWidget *label=gtk_label_new(spec->fallback);
        gtk_label_set_ellipsize(GTK_LABEL(label),PANGO_ELLIPSIZE_END);
        gtk_label_set_max_width_chars(GTK_LABEL(label),spec->chars);
        if (!strcmp(spec->name,"mpris#primary")) gtk_label_set_width_chars(GTK_LABEL(label),-1);
        else gtk_label_set_width_chars(GTK_LABEL(label),spec->chars);
        if (!strcmp(spec->name,"mpris#primary")) gtk_widget_set_size_request(button,78,-1);
        gtk_container_add(GTK_CONTAINER(button),label);
        if (!strcmp(spec->name,"clock")) g_signal_connect(label,"draw",G_CALLBACK(clock_label_draw),NULL);
        g_object_set_data_full(G_OBJECT(button),"nova-source",g_object_ref(source),g_object_unref);
        g_object_set_data(G_OBJECT(button),"nova-spec",(gpointer)spec);
        atk_object_set_name(gtk_widget_get_accessible(button),spec->title);
        gtk_widget_add_events(button,GDK_SCROLL_MASK|GDK_SMOOTH_SCROLL_MASK);
        g_signal_connect(button,"clicked",G_CALLBACK(compact_activate),NULL);
        g_signal_connect(button,"button-press-event",G_CALLBACK(compact_secondary),NULL);
        g_signal_connect(button,"button-release-event",G_CALLBACK(compact_secondary),NULL);
        g_signal_connect(button,"scroll-event",G_CALLBACK(compact_scroll),NULL);
        gtk_box_pack_start(GTK_BOX(compact_box),button,TRUE,TRUE,0);
        compact_watch(source,button);compact_refresh(button);compact_count++;
    }
    g_strfreev(names);
    GtkWidget *expand=gtk_button_new_with_label("⌄");
    gtk_widget_set_tooltip_text(expand,"Ouvrir Nova 2");atk_object_set_name(gtk_widget_get_accessible(expand),"Ouvrir Nova 2");
    g_signal_connect(expand,"clicked",G_CALLBACK(compact_activate),NULL);
    gtk_box_pack_end(GTK_BOX(compact_box),expand,FALSE,FALSE,0);
    gtk_widget_set_sensitive(compact_box,FALSE);
}
static void compact_destroy(void) {
    if (compact_css) {
        if (mini) gtk_style_context_remove_provider_for_screen(gtk_widget_get_screen(mini),GTK_STYLE_PROVIDER(compact_css));
        g_clear_object(&compact_css);
    }
    compact_box=NULL;compact_count=0;
}
#endif
