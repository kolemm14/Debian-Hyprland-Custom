// end4pC-portal-filechooser: what other programs get from the default file manager when it is Fil3s: the Open / Save dialogs and "Show in folder".
// xdg-desktop-portal asks this service (org.freedesktop.impl.portal.FileChooser) every time Firefox, Geany or any GTK / Qt program wants to open or
// save a file; it starts `end4pC-fil3s --pick` and answers with what was chosen. The same service also answers org.freedesktop.FileManager1
// (Firefox's "Show in folder" and the like) by opening Fil3s on that folder. scripts/system_session.py installs and removes it.
#define _GNU_SOURCE
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

#include <systemd/sd-bus.h>

#define BUS_NAME "org.freedesktop.impl.portal.desktop.end4pc"
#define OBJECT "/org/freedesktop/portal/desktop"
#define INTERFACE "org.freedesktop.impl.portal.FileChooser"
#define FM_BUS_NAME "org.freedesktop.FileManager1"
#define FM_OBJECT "/org/freedesktop/FileManager1"
#define FM_INTERFACE "org.freedesktop.FileManager1"
#define IDLE_EXIT_USEC (60ull * 1000000ull)  // with nothing to do the service leaves; the bus starts it again at the next request
#define MAX_ARGS 16

enum { RESPONSE_OK = 0, RESPONSE_CANCELLED = 1, RESPONSE_FAILED = 2 };

typedef struct {
    int multiple, directory;
    char* name;    // the name suggested when saving
    char* folder;  // the folder to start in
    char* file;    // a full path suggested when saving
    char* filter;  // the glob patterns of the filter in use, joined with ';'
} Options;

static void options_free(Options* o) {
    free(o->name);
    free(o->folder);
    free(o->file);
    free(o->filter);
}

// The bytes of a path come as an array of bytes ending in 0.
static char* read_path(sd_bus_message* m) {
    const void* data = NULL;
    size_t size = 0;
    if (sd_bus_message_read_array(m, 'y', &data, &size) < 0 || size == 0) return NULL;
    return strndup(data, size);
}

// A filter is (name, [(kind, pattern)]): kind 0 is a glob, 1 a mime type (those are left out: a chooser that only knows names cannot match them).
static int read_filter(sd_bus_message* m, char** out) {
    int r = sd_bus_message_enter_container(m, SD_BUS_TYPE_STRUCT, "sa(us)");
    if (r < 0) return r;
    const char* label;
    r = sd_bus_message_read(m, "s", &label);
    if (r < 0) return r;
    r = sd_bus_message_enter_container(m, SD_BUS_TYPE_ARRAY, "(us)");
    if (r < 0) return r;
    char* joined = NULL;
    uint32_t kind;
    const char* pattern;
    while ((r = sd_bus_message_read(m, "(us)", &kind, &pattern)) > 0) {
        if (kind != 0) continue;
        char* next = NULL;
        if (asprintf(&next, "%s%s%s", joined ? joined : "", joined ? ";" : "", pattern) < 0) { free(joined); return -ENOMEM; }
        free(joined);
        joined = next;
    }
    sd_bus_message_exit_container(m);
    sd_bus_message_exit_container(m);
    free(*out);
    *out = joined;
    return r < 0 ? r : 0;
}

static int read_options(sd_bus_message* m, Options* o) {
    int r = sd_bus_message_enter_container(m, SD_BUS_TYPE_ARRAY, "{sv}");
    if (r < 0) return r;
    while ((r = sd_bus_message_enter_container(m, SD_BUS_TYPE_DICT_ENTRY, "sv")) > 0) {
        const char* key;
        const char* inner;
        char type;
        if (sd_bus_message_read(m, "s", &key) < 0 || sd_bus_message_peek_type(m, &type, &inner) < 0 ||
            sd_bus_message_enter_container(m, SD_BUS_TYPE_VARIANT, inner) < 0)
            return -EBADMSG;
        if (!strcmp(key, "multiple") && !strcmp(inner, "b")) sd_bus_message_read(m, "b", &o->multiple);
        else if (!strcmp(key, "directory") && !strcmp(inner, "b")) sd_bus_message_read(m, "b", &o->directory);
        else if (!strcmp(key, "current_name") && !strcmp(inner, "s")) {
            const char* value;
            if (sd_bus_message_read(m, "s", &value) >= 0) { free(o->name); o->name = strdup(value); }
        } else if (!strcmp(key, "current_folder") && !strcmp(inner, "ay")) { free(o->folder); o->folder = read_path(m); }
        else if (!strcmp(key, "current_file") && !strcmp(inner, "ay")) { free(o->file); o->file = read_path(m); }
        else if (!strcmp(key, "current_filter") && !strcmp(inner, "(sa(us))")) read_filter(m, &o->filter);
        else sd_bus_message_skip(m, inner);
        sd_bus_message_exit_container(m);
        sd_bus_message_exit_container(m);
    }
    sd_bus_message_exit_container(m);
    return r < 0 ? r : 0;
}

// Fil3s sits beside this program.
static char* fil3s_path(void) {
    char self[PATH_MAX];
    const ssize_t n = readlink("/proc/self/exe", self, sizeof self - 1);
    if (n <= 0) return NULL;
    self[n] = 0;
    char* slash = strrchr(self, '/');
    if (!slash) return NULL;
    *slash = 0;
    char* path = NULL;
    return asprintf(&path, "%s/end4pC-fil3s", self) < 0 ? NULL : path;
}

// Runs Fil3s as a chooser and returns what it printed (NULL if it was closed without a choice).
static char* run_chooser(const Options* o, int save, const char* title) {
    char* program = fil3s_path();
    if (!program) return NULL;
    char* folder = NULL;
    if (o->file) {
        folder = strdup(o->file);
        char* slash = strrchr(folder, '/');
        if (slash && slash != folder) *slash = 0;
    } else if (o->folder) folder = strdup(o->folder);
    const char* name = o->name;
    if (!name && o->file && strrchr(o->file, '/')) name = strrchr(o->file, '/') + 1;

    const char* argv[MAX_ARGS];
    int n = 0;
    argv[n++] = program;
    argv[n++] = "--pick";
    if (o->directory) argv[n++] = "--dir";
    if (o->multiple) argv[n++] = "--multiple";
    if (save) { argv[n++] = "--save"; argv[n++] = name ? name : ""; }
    if (title && *title) { argv[n++] = "--title"; argv[n++] = title; }
    if (o->filter && *o->filter) { argv[n++] = "--filter"; argv[n++] = o->filter; }
    if (folder) { argv[n++] = "--"; argv[n++] = folder; }
    argv[n] = NULL;

    int fds[2];
    char* out = NULL;
    if (pipe(fds) == 0) {
        const pid_t pid = fork();
        if (pid == 0) {
            dup2(fds[1], STDOUT_FILENO);
            close(fds[0]);
            close(fds[1]);
            execv(program, (char* const*)argv);
            _exit(127);
        }
        close(fds[1]);
        if (pid > 0) {
            size_t size = 0;
            char chunk[4096];
            ssize_t got;
            while ((got = read(fds[0], chunk, sizeof chunk)) > 0 || (got < 0 && errno == EINTR)) {
                if (got <= 0) continue;
                out = realloc(out, size + (size_t)got + 1);
                memcpy(out + size, chunk, (size_t)got);
                size += (size_t)got;
                out[size] = 0;
            }
            int status = 0;
            waitpid(pid, &status, 0);
            if (!WIFEXITED(status) || WEXITSTATUS(status) != 0) { free(out); out = NULL; }
        }
        close(fds[0]);
    }
    free(folder);
    free(program);
    return out;
}

// A path as a file: URI (everything but letters, digits and a few marks is written as %XX).
static char* path_to_uri(const char* path) {
    const size_t length = strlen(path);
    char* uri = malloc(7 + 3 * length + 1);
    if (!uri) return NULL;
    char* p = stpcpy(uri, "file://");
    for (const unsigned char* c = (const unsigned char*)path; *c; ++c) {
        if ((*c >= 'a' && *c <= 'z') || (*c >= 'A' && *c <= 'Z') || (*c >= '0' && *c <= '9') || strchr("/-._~", *c)) *p++ = (char)*c;
        else p += sprintf(p, "%%%02X", *c);
    }
    *p = 0;
    return uri;
}

static int reply(sd_bus_message* m, unsigned response, char* chosen) {
    sd_bus_message* r = NULL;
    int rc = sd_bus_message_new_method_return(m, &r);
    if (rc < 0) return rc;
    sd_bus_message_append(r, "u", response);
    sd_bus_message_open_container(r, SD_BUS_TYPE_ARRAY, "{sv}");
    if (response == RESPONSE_OK && chosen) {
        sd_bus_message_open_container(r, SD_BUS_TYPE_DICT_ENTRY, "sv");
        sd_bus_message_append(r, "s", "uris");
        sd_bus_message_open_container(r, SD_BUS_TYPE_VARIANT, "as");
        sd_bus_message_open_container(r, SD_BUS_TYPE_ARRAY, "s");
        for (char* line = strtok(chosen, "\n"); line; line = strtok(NULL, "\n")) {
            char* uri = path_to_uri(line);
            if (uri) sd_bus_message_append(r, "s", uri);
            free(uri);
        }
        sd_bus_message_close_container(r);
        sd_bus_message_close_container(r);
        sd_bus_message_close_container(r);
    }
    sd_bus_message_close_container(r);
    rc = sd_bus_send(NULL, r, NULL);
    sd_bus_message_unref(r);
    return rc;
}

// Both methods are (handle, app id, parent window, title, options) -> (response, results).
static int handle(sd_bus_message* m, int save) {
    const char *handle_path, *app, *parent, *title;
    if (sd_bus_message_read(m, "osss", &handle_path, &app, &parent, &title) < 0) return reply(m, RESPONSE_FAILED, NULL);
    Options options = {0};
    if (read_options(m, &options) < 0) { options_free(&options); return reply(m, RESPONSE_FAILED, NULL); }
    char* chosen = run_chooser(&options, save, title);
    const int rc = reply(m, chosen ? RESPONSE_OK : RESPONSE_CANCELLED, chosen);
    free(chosen);
    options_free(&options);
    return rc;
}

static int open_file(sd_bus_message* m, void* userdata, sd_bus_error* error) { (void)userdata; (void)error; return handle(m, 0); }
static int save_file(sd_bus_message* m, void* userdata, sd_bus_error* error) { (void)userdata; (void)error; return handle(m, 1); }

static const sd_bus_vtable vtable[] = {
    SD_BUS_VTABLE_START(0),
    SD_BUS_METHOD("OpenFile", "osssa{sv}", "ua{sv}", open_file, SD_BUS_VTABLE_UNPRIVILEGED),
    SD_BUS_METHOD("SaveFile", "osssa{sv}", "ua{sv}", save_file, SD_BUS_VTABLE_UNPRIVILEGED),
    SD_BUS_VTABLE_END,
};

// A file: URI back to a path (%XX decoded); NULL for anything that is not a local file.
static char* uri_to_path(const char* uri) {
    if (strncmp(uri, "file://", 7) != 0) return NULL;
    uri += 7;
    if (*uri != '/') { const char* slash = strchr(uri, '/'); if (!slash) return NULL; uri = slash; }  // (a host name before the path)
    char* path = malloc(strlen(uri) + 1);
    if (!path) return NULL;
    char* p = path;
    for (; *uri; ++uri) {
        unsigned value;
        if (uri[0] == '%' && uri[1] && uri[2] && sscanf(uri + 1, "%2x", &value) == 1) { *p++ = (char)value; uri += 2; }
        else *p++ = *uri;
    }
    *p = 0;
    return path;
}

// Opens Fil3s on a path and lets go of it (twice forked, so it is nobody's child and leaves no zombie).
static void show_path(const char* path) {
    char* program = fil3s_path();
    if (!program) return;
    if (fork() == 0) {
        if (fork() == 0) {
            setsid();
            execl(program, program, "--", path, (char*)NULL);
            _exit(127);
        }
        _exit(0);
    }
    wait(NULL);
    free(program);
}

// ShowFolders, ShowItems and ShowItemProperties are (uris, startup id): the first address is shown (a file is shown inside its folder, selected).
static int show_uris(sd_bus_message* m, void* userdata, sd_bus_error* error) {
    (void)userdata; (void)error;
    char** uris = NULL;
    if (sd_bus_message_read_strv(m, &uris) >= 0 && uris && uris[0]) {
        char* path = uri_to_path(uris[0]);
        if (path) show_path(path);
        free(path);
    }
    if (uris) { for (char** u = uris; *u; ++u) free(*u); free(uris); }
    return sd_bus_reply_method_return(m, NULL);
}

static const sd_bus_vtable manager_vtable[] = {
    SD_BUS_VTABLE_START(0),
    SD_BUS_METHOD("ShowFolders", "ass", "", show_uris, SD_BUS_VTABLE_UNPRIVILEGED),
    SD_BUS_METHOD("ShowItems", "ass", "", show_uris, SD_BUS_VTABLE_UNPRIVILEGED),
    SD_BUS_METHOD("ShowItemProperties", "ass", "", show_uris, SD_BUS_VTABLE_UNPRIVILEGED),
    SD_BUS_VTABLE_END,
};

int main(void) {
    sd_bus* bus = NULL;
    if (sd_bus_open_user(&bus) < 0) return 1;
    if (sd_bus_add_object_vtable(bus, NULL, OBJECT, INTERFACE, vtable, NULL) < 0 ||
        sd_bus_add_object_vtable(bus, NULL, FM_OBJECT, FM_INTERFACE, manager_vtable, NULL) < 0 ||
        sd_bus_request_name(bus, BUS_NAME, 0) < 0 || sd_bus_request_name(bus, FM_BUS_NAME, 0) < 0) {
        sd_bus_unref(bus);
        return 1;
    }
    for (;;) {
        const int r = sd_bus_process(bus, NULL);
        if (r < 0) break;
        if (r > 0) continue;
        if (sd_bus_wait(bus, IDLE_EXIT_USEC) == 0) break;
    }
    sd_bus_unref(bus);
    return 0;
}
