class MarkdownPortal {
public:
    enum class Result { Idle, Waiting, Selected, Cancelled, Unavailable };

    ~MarkdownPortal() {
        if (state->result == Result::Waiting && bus && !request.empty())
            g_dbus_connection_call(bus, kService, request.c_str(), "org.freedesktop.portal.Request",
                "Close", nullptr, nullptr, G_DBUS_CALL_FLAGS_NONE, 1000, nullptr, nullptr, nullptr);
        if (cancel) {
            g_cancellable_cancel(cancel);
            g_object_unref(cancel);
        }
        disconnect();
    }

    bool start(const char* title) {
        disconnect();
        if (cancel) g_object_unref(cancel);
        cancel = nullptr;
        state = std::make_shared<State>();
        bus = g_bus_get_sync(G_BUS_TYPE_SESSION, nullptr, nullptr);
        if (!bus) return false;
        const char* unique = g_dbus_connection_get_unique_name(bus);
        if (!unique || unique[0] != ':') { disconnect(); return false; }
        std::string sender = unique + 1;
        std::replace(sender.begin(), sender.end(), '.', '_');
        const std::string token = "end4pc_notes_" + std::to_string(g_random_int());
        request = "/org/freedesktop/portal/desktop/request/" + sender + "/" + token;

        GVariantBuilder patterns;
        g_variant_builder_init(&patterns, G_VARIANT_TYPE("a(us)"));
        for (const char* pattern : {"*.md", "*.MD", "*.markdown", "*.MARKDOWN"})
            g_variant_builder_add(&patterns, "(us)", 0u, pattern);
        GVariantBuilder filters;
        g_variant_builder_init(&filters, G_VARIANT_TYPE("a(sa(us))"));
        g_variant_builder_add(&filters, "(s@a(us))", i18n::tr("Markdown files"), g_variant_builder_end(&patterns));
        GVariantBuilder options;
        g_variant_builder_init(&options, G_VARIANT_TYPE_VARDICT);
        g_variant_builder_add(&options, "{sv}", "handle_token", g_variant_new_string(token.c_str()));
        g_variant_builder_add(&options, "{sv}", "filters", g_variant_builder_end(&filters));

        state->result = Result::Waiting;
        subscription = g_dbus_connection_signal_subscribe(bus, kService, "org.freedesktop.portal.Request",
            "Response", request.c_str(), nullptr, G_DBUS_SIGNAL_FLAGS_NONE, response,
            new std::shared_ptr<State>(state), [](gpointer data) { delete static_cast<std::shared_ptr<State>*>(data); });
        cancel = g_cancellable_new();
        g_dbus_connection_call(bus, kService, "/org/freedesktop/portal/desktop", "org.freedesktop.portal.FileChooser",
            "OpenFile", g_variant_new("(ss@a{sv})", "", title, g_variant_builder_end(&options)), G_VARIANT_TYPE("(o)"),
            G_DBUS_CALL_FLAGS_NONE, 5000, cancel, opened, new std::shared_ptr<State>(state));
        return true;
    }

    Result poll(std::string& path) {
        if (state->result == Result::Waiting)
            while (g_main_context_iteration(nullptr, false)) {}
        const auto result = state->result;
        if (result != Result::Waiting && result != Result::Idle) {
            path = std::move(state->path);
            state->result = Result::Idle;
            disconnect();
        }
        return result;
    }

    bool waiting() const { return state->result == Result::Waiting; }

private:
    static constexpr const char* kService = "org.freedesktop.portal.Desktop";
    struct State { Result result = Result::Idle; std::string path; };
    std::shared_ptr<State> state = std::make_shared<State>();
    GDBusConnection* bus = nullptr;
    GCancellable* cancel = nullptr;
    guint subscription = 0;
    std::string request;

    void disconnect() {
        if (!bus) return;
        if (subscription) g_dbus_connection_signal_unsubscribe(bus, subscription);
        subscription = 0;
        g_clear_object(&bus);
    }

    static void opened(GObject* source, GAsyncResult* result, gpointer data) {
        std::unique_ptr<std::shared_ptr<State>> owner(static_cast<std::shared_ptr<State>*>(data));
        State& s = **owner;
        GVariant* reply = g_dbus_connection_call_finish(G_DBUS_CONNECTION(source), result, nullptr);
        if (!reply && s.result == Result::Waiting) s.result = Result::Unavailable;
        if (reply) g_variant_unref(reply);
    }

    static void response(GDBusConnection*, const gchar*, const gchar*, const gchar*, const gchar*, GVariant* params, gpointer data) {
        State& s = **static_cast<std::shared_ptr<State>*>(data);
        if (s.result != Result::Waiting) return;
        guint32 code = 0;
        GVariant* results = nullptr;
        g_variant_get(params, "(u@a{sv})", &code, &results);
        s.result = Result::Cancelled;
        if (code == 0) {
            GVariant* uris = g_variant_lookup_value(results, "uris", G_VARIANT_TYPE_STRING_ARRAY);
            if (uris && g_variant_n_children(uris) == 1) {
                const char* uri = nullptr;
                g_variant_get_child(uris, 0, "&s", &uri);
                gchar* path = g_filename_from_uri(uri, nullptr, nullptr);
                if (path) s.path = path;
                g_free(path);
            }
            if (uris) g_variant_unref(uris);
            s.result = Result::Selected;
        }
        g_variant_unref(results);
    }
};
