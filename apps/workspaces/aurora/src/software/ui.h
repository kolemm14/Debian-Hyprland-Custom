// What Softwar3 draws. Included once by softwar3.cpp, inside its anonymous namespace.
#pragma once

bool hot(const Rect& r, int id, int arg = 0) {
    g.hits.push_back({r, id, arg});
    return g.hoverId == id && g.hoverArg == arg;
}

std::set<std::string> g_installed;            // "src:id" of what is installed
std::map<std::string, std::string> g_updates;  // "src:id" -> the new version
std::string pkgKey(const Pkg& p) { return std::to_string(static_cast<int>(p.src)) + ":" + p.id; }
bool isInstalled(const Pkg& p) { return p.installed || g_installed.count(pkgKey(p)) > 0; }
std::string updateOf(const Pkg& p) { const auto it = g_updates.find(pkgKey(p)); return it == g_updates.end() ? std::string() : it->second; }
bool isBusy(const Pkg& p) { return g.busyKeys.count(pkgKey(p)) > 0; }
void rebuildIndex() {
    g_installed.clear();
    g_updates.clear();
    for (const auto* list : {&g.flatpakInstalled, &g.pacmanInstalled, &g.aurInstalled}) for (const Pkg& p : *list) g_installed.insert(pkgKey(p));
    for (const auto* list : {&g.updFlatpak, &g.updPacman, &g.updAur}) for (const Pkg& p : *list) g_updates[pkgKey(p)] = p.newVersion;
}
bool sourceOn(Source s) { return s == Source::Flatpak ? g.useFlatpak && g.haveFlatpak : s == Source::Pacman ? g.usePacman && g.havePacman : g.useAur && !g.aurHelper.empty(); }
const char* sourceName(Source s) { return s == Source::Flatpak ? "Flatpak" : s == Source::Pacman ? "Pacman" : "AUR"; }
std::pair<const char*, const char*> sourceColors(Source s) {
    return s == Source::Flatpak ? std::pair{"tertiary_container", "on_tertiary_container"} : s == Source::Pacman ? std::pair{"secondary_container", "on_secondary_container"}
                                                                                          : std::pair{"error_container", "on_error_container"};
}

// ---- buttons ---------------------------------------------------------------------------------------------------------------------------
void discButton(cairo_t* cr, const Rect& r, int id, const char* ic, int arg = 0) {
    const bool hov = hot(r, id, arg);
    const Color bg = color("surface_container_high"), fg = color("on_surface");
    src(cr, hov ? mix(fg, bg, 0.12) : bg);
    cairo_arc(cr, r.x + r.w / 2, r.y + r.h / 2, r.w / 2, 0, 2 * M_PI);
    cairo_fill(cr);
    icon(cr, ic, r.x + (r.w - 22) / 2, r.y + (r.h - 22) / 2, 22, fg);
}
// style 0 filled, 1 tonal, 2 outlined, 3 text
void pillButton(cairo_t* cr, const Rect& r, int id, int arg, const std::string& label, int style, bool enabled = true) {
    const bool hov = enabled && hot(r, id, arg);
    const Color fg = color(style == 0 ? "on_primary" : style == 1 ? "on_secondary_container" : "primary");
    if (style == 0 || style == 1) { src(cr, color(style == 0 ? "primary" : "secondary_container"), enabled ? 1.0 : 0.5); rrect(cr, r.x, r.y, r.w, r.h, r.h / 2); cairo_fill(cr); }
    if (style == 2) { src(cr, color("outline")); cairo_set_line_width(cr, 1); rrect(cr, r.x + 0.5, r.y + 0.5, r.w - 1, r.h - 1, r.h / 2); cairo_stroke(cr); }
    if (hov) { src(cr, fg, 0.10); rrect(cr, r.x, r.y, r.w, r.h, r.h / 2); cairo_fill(cr); }
    text(cr, label, r.x, r.y + (r.h - 20) / 2, 14, true, fg, enabled ? 1.0 : 0.5, r.w, 1);
}
double pillWidth(const std::string& label) { return textWidth(label, 14, true) + 36; }

void spinner(cairo_t* cr, double cx, double cy, double r, const Color& c) {
    const double t = std::chrono::duration<double>(Clock::now() - g.start).count();
    src(cr, c);
    cairo_set_line_width(cr, 2.5);
    cairo_set_line_cap(cr, CAIRO_LINE_CAP_ROUND);
    cairo_new_path(cr);
    cairo_arc(cr, cx, cy, r, t * 5, t * 5 + 4.2);
    cairo_stroke(cr);
}

// ---- icons -----------------------------------------------------------------------------------------------------------------------------
cairo_surface_t* iconSurface(const unsigned char* px, int w, int h, int nch, int rs) {
    cairo_surface_t* img = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, w, h);
    unsigned char* dst = cairo_image_surface_get_data(img);
    const int drs = cairo_image_surface_get_stride(img);
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            const guchar* q = px + static_cast<size_t>(y) * rs + static_cast<size_t>(x) * nch;
            const unsigned a = nch == 4 ? q[3] : 255;
            *reinterpret_cast<uint32_t*>(dst + static_cast<size_t>(y) * drs + static_cast<size_t>(x) * 4) = (a << 24) | (((q[0] * a + 127) / 255) << 16) | (((q[1] * a + 127) / 255) << 8) | ((q[2] * a + 127) / 255);
        }
    cairo_surface_mark_dirty(img);
    return img;
}
#ifdef SOFTWAR3_HAVE_JXL
cairo_surface_t* loadJxlIcon(const std::string& path) {
    std::ifstream file(path, std::ios::binary | std::ios::ate);
    const auto size = file.tellg();
    if (size <= 0 || size > 1024 * 1024) return nullptr;
    std::vector<uint8_t> bytes(static_cast<size_t>(size));
    file.seekg(0);
    if (!file.read(reinterpret_cast<char*>(bytes.data()), bytes.size())) return nullptr;

    std::unique_ptr<JxlDecoder, decltype(&JxlDecoderDestroy)> decoder(JxlDecoderCreate(nullptr), JxlDecoderDestroy);
    if (!decoder) return nullptr;
    auto* d = decoder.get();
    if (JxlDecoderSubscribeEvents(d, JXL_DEC_BASIC_INFO | JXL_DEC_FULL_IMAGE) != JXL_DEC_SUCCESS
        || JxlDecoderSetUnpremultiplyAlpha(d, JXL_TRUE) != JXL_DEC_SUCCESS
        || JxlDecoderSetInput(d, bytes.data(), bytes.size()) != JXL_DEC_SUCCESS) return nullptr;
    JxlDecoderCloseInput(d);
    if (JxlDecoderProcessInput(d) != JXL_DEC_BASIC_INFO) return nullptr;
    JxlBasicInfo info{};
    if (JxlDecoderGetBasicInfo(d, &info) != JXL_DEC_SUCCESS || info.xsize == 0 || info.ysize == 0
        || info.xsize > 512 || info.ysize > 512) return nullptr;
    if (JxlDecoderProcessInput(d) != JXL_DEC_NEED_IMAGE_OUT_BUFFER) return nullptr;
    const JxlPixelFormat rgba{4, JXL_TYPE_UINT8, JXL_NATIVE_ENDIAN, 0};
    size_t bufferSize = 0;
    if (JxlDecoderImageOutBufferSize(d, &rgba, &bufferSize) != JXL_DEC_SUCCESS
        || bufferSize != static_cast<size_t>(info.xsize) * info.ysize * 4) return nullptr;
    std::vector<uint8_t> pixels(bufferSize);
    if (JxlDecoderSetImageOutBuffer(d, &rgba, pixels.data(), pixels.size()) != JXL_DEC_SUCCESS
        || JxlDecoderProcessInput(d) != JXL_DEC_FULL_IMAGE) return nullptr;
    return iconSurface(pixels.data(), info.xsize, info.ysize, 4, info.xsize * 4);
}
#endif

cairo_surface_t* loadIcon(const std::string& path) {
#ifdef SOFTWAR3_HAVE_JXL
    if (path.ends_with(".jxl")) return loadJxlIcon(path);
#endif
    if (path.ends_with(".svg")) {
        auto* svg = rsvg_handle_new_from_file(path.c_str(), nullptr);
        if (!svg) return nullptr;
        auto* image = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, 128, 128);
        auto* cr = cairo_create(image);
        const RsvgRectangle viewport{0, 0, 128, 128};
        const bool ok = rsvg_handle_render_document(svg, cr, &viewport, nullptr);
        cairo_destroy(cr);
        g_object_unref(svg);
        if (ok) return image;
        cairo_surface_destroy(image);
        return nullptr;
    }
    GdkPixbuf* pb = gdk_pixbuf_new_from_file_at_size(path.c_str(), 128, 128, nullptr);
    if (!pb) return nullptr;
    auto* icon = iconSurface(gdk_pixbuf_get_pixels(pb), gdk_pixbuf_get_width(pb), gdk_pixbuf_get_height(pb),
                             gdk_pixbuf_get_n_channels(pb), gdk_pixbuf_get_rowstride(pb));
    g_object_unref(pb);
    return icon;
}

// Arch AppStream stores these as <package>_<component> under the repository and size.
std::string catalogIcon(const std::string& name) {
    static const auto icons = [] {
        std::map<std::string, std::string> paths;
        for (const char* size : {"128x128", "64x64", "48x48"}) {
            for (const char* repo : {"extra", "core", "multilib"}) {
                std::error_code error;
                const std::string dir = std::string("/usr/share/swcatalog/icons/archlinux-arch-") + repo + "/" + size;
                for (fs::directory_iterator it(dir, error), end; !error && it != end; it.increment(error)) {
                    const auto& path = it->path();
                    const auto ext = path.extension();
                    if (ext == ".png" || ext == ".svg"
#ifdef SOFTWAR3_HAVE_JXL
                        || ext == ".jxl"
#endif
                    ) paths.try_emplace(path.stem().string(), path.string());
                }
            }
        }
        return paths;
    }();
    const std::string prefix = name + '_';
    const auto hit = icons.lower_bound(prefix);
    return hit != icons.end() && hit->first.starts_with(prefix) ? hit->second : "";
}

std::string iconPathFor(const Pkg& p) {
    auto exists = [](const std::string& f) { return access(f.c_str(), R_OK) == 0; };
    const std::string home = homeDir();
    if (p.src == Source::Flatpak) {
        for (const std::string& base : {std::string("/var/lib/flatpak"), home + "/.local/share/flatpak"}) {
            const std::string remote = p.origin.empty() ? "flathub" : p.origin;
            for (const char* size : {"128x128", "64x64"}) {
                const std::string f = base + "/appstream/" + remote + "/x86_64/active/icons/" + size + "/" + p.id + ".png";
                if (exists(f)) return f;
            }
            for (const char* size : {"128x128", "64x64", "256x256", "scalable"}) {
                for (const char* ext : {".png", ".svg"}) {
                    const std::string f = base + "/exports/share/icons/hicolor/" + size + "/apps/" + p.id + ext;
                    if (exists(f)) return f;
                }
            }
        }
        return icon_theme::lookup(p.id, 64, home);
    }
    std::string name = p.id;
    for (const char* suffix : {"-bin", "-git", "-nightly", "-appimage", "-beta"}) {
        const std::string s = suffix;
        if (name.size() > s.size() && name.compare(name.size() - s.size(), s.size(), s) == 0) { name.erase(name.size() - s.size()); break; }
    }
    static const std::map<std::string, std::string> desktopIcons = {
        {"obs-studio", "com.obsproject.Studio"},
        {"code", "com.visualstudio.code.oss"},
        {"brave", "com.brave.Browser"},
        {"spotify-launcher", "spotify"},
        {"vesktop", "dev.vencord.Vesktop"},
    };
    const auto alias = desktopIcons.find(name);
    const std::string desktopIcon = alias != desktopIcons.end() ? alias->second : name;
    std::string path = icon_theme::lookup(name, 64, home);
    if (path.empty() && desktopIcon != name) path = icon_theme::lookup(desktopIcon, 64, home);
    if (!path.empty()) return path;

    // The proprietary VS Code build has a different desktop icon from Code - OSS.
    static const auto papirus = icon_theme::loadTheme("Papirus", home);
    if (name == "visual-studio-code") {
        path = icon_theme::findInTheme(papirus, name, 64);
        if (!path.empty()) return path;
    }
    path = catalogIcon(p.id);
    if (path.empty() && name != p.id) path = catalogIcon(name);
    if (path.empty() && name == "visual-studio-code") path = catalogIcon("code");
    if (!path.empty()) return path;
    return icon_theme::findInTheme(papirus, desktopIcon, 64);
}
// The icon of a package (nullptr while it has none); at most a few are read from disk in one frame so scrolling stays smooth.
cairo_surface_t* iconOf(const Pkg& p) {
    const std::string key = pkgKey(p);
    const auto it = g.icons.find(key);
    if (it != g.icons.end()) return it->second;
    if (g.iconBudget <= 0) { g.dirty = true; return nullptr; }
    g.iconBudget--;
    if (g.icons.size() > 400) {  // (a long scroll: the oldest are let go)
        for (auto& kv : g.icons) if (kv.second) cairo_surface_destroy(kv.second);
        g.icons.clear();
    }
    const std::string path = iconPathFor(p);
    cairo_surface_t* s = path.empty() ? nullptr : loadIcon(path);
    g.icons[key] = s;
    return s;
}
void drawTile(cairo_t* cr, const Pkg& p, double x, double y, double size) {
    const double radius = size * 0.28;
    cairo_surface_t* ic = iconOf(p);
    if (ic) {
        src(cr, color("surface_container_highest"), 0.5);
        rrect(cr, x, y, size, size, radius);
        cairo_fill(cr);
        cairo_save(cr);
        const double w = cairo_image_surface_get_width(ic), h = cairo_image_surface_get_height(ic), inner = size * 0.78, sc = std::min(inner / w, inner / h);
        cairo_translate(cr, x + size / 2, y + size / 2);
        cairo_scale(cr, sc, sc);
        cairo_set_source_surface(cr, ic, -w / 2, -h / 2);
        cairo_pattern_set_filter(cairo_get_source(cr), CAIRO_FILTER_GOOD);
        cairo_paint(cr);
        cairo_restore(cr);
        return;
    }
    static const char* roles[][2] = {{"primary_container", "on_primary_container"}, {"secondary_container", "on_secondary_container"}, {"tertiary_container", "on_tertiary_container"}};
    size_t h = 0;
    for (unsigned char c : p.id) h = h * 31 + c;
    const auto& role = roles[h % 3];
    src(cr, color(role[0]));
    rrect(cr, x, y, size, size, radius);
    cairo_fill(cr);
    std::string initial = p.name.empty() ? "?" : p.name.substr(0, 1);
    for (char& c : initial) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    text(cr, initial, x, y + (size - textHeight(initial, size * 0.46, true)) / 2, size * 0.46, true, color(role[1]), 1, size, 1);
}

void badge(cairo_t* cr, double x, double y, const Pkg& p, double& w, double maxWidth = 0) {
    const std::string label = p.src == Source::Pacman && !p.origin.empty() ? p.origin : sourceName(p.src);
    w = textWidth(label, 11, true) + 16;
    if (maxWidth > 0) w = std::min(w, maxWidth);
    const auto [bg, fg] = sourceColors(p.src);
    src(cr, color(bg));
    rrect(cr, x, y, w, 20, 10);
    cairo_fill(cr);
    text(cr, label, x, y + 2, 11, true, color(fg), 1, w, 1);
}

// ---- what is listed --------------------------------------------------------------------------------------------------------------------
struct Category { const char* name; std::vector<const char*> flatpak, pacman, aur; };
const std::vector<Category>& categories() {
    static const std::vector<Category> c = {
        {"Popular",
         {"org.mozilla.firefox", "com.spotify.Client", "org.videolan.VLC", "org.gimp.GIMP", "org.libreoffice.LibreOffice", "com.discordapp.Discord", "org.telegram.desktop", "com.valvesoftware.Steam",
          "org.blender.Blender", "org.kde.krita", "md.obsidian.Obsidian", "com.obsproject.Studio", "org.audacityteam.Audacity", "org.inkscape.Inkscape", "io.mpv.Mpv", "org.signal.Signal",
          "com.github.tchx84.Flatseal", "org.chromium.Chromium", "com.brave.Browser", "com.visualstudio.code"},
         {"firefox", "vlc", "gimp", "libreoffice-fresh", "discord", "telegram-desktop", "steam", "blender", "krita", "obsidian", "obs-studio", "audacity", "inkscape", "mpv", "chromium", "code"},
         {"spotify", "brave-bin", "visual-studio-code-bin", "vesktop"}},
        {"Internet",
         {"org.mozilla.firefox", "org.chromium.Chromium", "com.brave.Browser", "org.mozilla.Thunderbird", "org.telegram.desktop", "com.discordapp.Discord", "org.signal.Signal", "im.riot.Riot",
          "org.qbittorrent.qBittorrent", "com.github.eneshecan.WhatsAppForLinux"},
         {"firefox", "chromium", "thunderbird", "telegram-desktop", "discord", "signal-desktop", "qbittorrent"},
         {"brave-bin", "signal-desktop-beta-bin", "vesktop", "whatsapp-for-linux"}},
        {"Multimedia",
         {"org.videolan.VLC", "io.mpv.Mpv", "com.spotify.Client", "org.audacityteam.Audacity", "com.obsproject.Studio", "org.kde.kdenlive", "fr.handbrake.ghb", "org.shotcut.Shotcut", "org.gnome.Podcasts"},
         {"vlc", "mpv", "spotify-launcher", "audacity", "obs-studio", "kdenlive", "handbrake", "shotcut", "gnome-podcasts"},
         {"spotify", "tidal-hifi-bin"}},
        {"Graphics",
         {"org.gimp.GIMP", "org.kde.krita", "org.inkscape.Inkscape", "org.blender.Blender", "org.darktable.Darktable", "org.kde.digikam", "com.github.PintaProject.Pinta"},
         {"gimp", "krita", "inkscape", "blender", "darktable", "digikam", "pinta"},
         {"photogimp", "davinci-resolve"}},
        {"Games",
         {"com.valvesoftware.Steam", "net.lutris.Lutris", "com.heroicgameslauncher.hgl", "org.prismlauncher.PrismLauncher", "org.libretro.RetroArch", "net.pcsx2.PCSX2", "org.DolphinEmu.dolphin-emu"},
         {"steam", "lutris", "prismlauncher", "retroarch", "pcsx2", "dolphin-emu", "bottles"},
         {"heroic-games-launcher-bin", "rare"}},
        {"Office",
         {"org.libreoffice.LibreOffice", "md.obsidian.Obsidian", "com.visualstudio.code", "com.bitwarden.desktop", "org.onlyoffice.desktopeditors", "com.github.tchx84.Flatseal", "org.gnome.Calculator"},
         {"libreoffice-fresh", "obsidian", "code", "gnome-calculator"},
         {"visual-studio-code-bin", "onlyoffice-bin", "bitwarden-bin"}},
        {"Audio",
         {"org.audacityteam.Audacity", "org.ardour.Ardour", "com.spotify.Client", "org.gnome.Podcasts"},
         {"audacity", "ardour", "easyeffects", "pavucontrol", "pipewire", "helvum", "spotify-launcher"},
         {"spotify", "reaper", "tidal-hifi-bin"}},
        {"Browsers",
         {"org.mozilla.firefox", "org.chromium.Chromium", "com.brave.Browser", "com.vivaldi.Vivaldi"},
         {"firefox", "chromium", "vivaldi", "falkon"},
         {"brave-bin", "zen-browser-bin", "google-chrome"}},
        {"Communication",
         {"com.discordapp.Discord", "org.telegram.desktop", "org.signal.Signal", "im.riot.Riot", "com.slack.Slack"},
         {"discord", "telegram-desktop", "signal-desktop", "element-desktop", "mumble"},
         {"vesktop", "vesktop-bin", "slack-desktop", "zoom"}},
        {"Development",
         {"com.visualstudio.code", "org.gnome.Builder", "org.kde.kdevelop", "re.sonny.Workbench"},
         {"code", "neovim", "git", "geany", "qtcreator", "kdevelop", "gnome-builder", "podman", "docker"},
         {"visual-studio-code-bin", "postman-bin", "vscodium-bin"}},
        {"Hardware Tools",
         {"io.github.ilya_zlobintsev.LACT", "org.gnome.Firmware"},
         {"fwupd", "hwinfo", "inxi", "lact", "nvtop", "lm_sensors", "solaar", "openrgb"},
         {"corectrl", "coolercontrol", "input-remapper-git"}},
        {"Mail",
         {"org.mozilla.Thunderbird", "org.gnome.Evolution", "org.gnome.Geary"},
         {"thunderbird", "evolution", "geary", "kmail", "claws-mail"},
         {"mailspring-bin", "proton-mail-bin"}},
        {"Security",
         {"org.keepassxc.KeePassXC", "com.bitwarden.desktop", "org.cryptomator.Cryptomator"},
         {"keepassxc", "cryptomator", "firejail", "ufw", "clamav", "wireshark-qt", "age"},
         {"bitwarden-bin", "proton-vpn-gtk-app"}},
        {"System",
         {"org.gnome.DiskUtility", "org.kde.filelight", "io.missioncenter.MissionCenter"},
         {"btop", "fastfetch", "gparted", "gnome-disk-utility", "filelight", "timeshift", "baobab"},
         {"mission-center-git", "ventoy-bin"}},
        {"Video",
         {"org.videolan.VLC", "io.mpv.Mpv", "org.kde.kdenlive", "com.obsproject.Studio", "fr.handbrake.ghb"},
         {"vlc", "mpv", "kdenlive", "obs-studio", "handbrake", "shotcut", "ffmpeg", "subtitlecomposer"},
         {"davinci-resolve", "freetube-bin"}},
    };
    return c;
}
const std::vector<const char*>& categoryIds(const Category& category, Source source) {
    if (source == Source::Flatpak) return category.flatpak;
    return source == Source::Pacman ? category.pacman : category.aur;
}
bool discoverSourceSelected(Source source) {
    return sourceOn(source) && (g.filter == 0 || g.filter == static_cast<int>(source) + 1);
}
std::vector<const Pkg*> discoverItems(size_t category) {
    std::vector<const Pkg*> out;
    for (const auto* catalog : {&g.catalog, &g.pacmanCatalog, &g.aurCatalog}) {
        if (catalog->empty()) continue;
        const Source source = catalog->front().src;
        if (!discoverSourceSelected(source)) continue;
        for (const char* id : categoryIds(categories()[category], source)) {
            const auto it = std::find_if(catalog->begin(), catalog->end(), [id](const Pkg& p) { return p.id == id; });
            if (it != catalog->end()) out.push_back(&*it);
        }
    }
    return out;
}
bool loadingDiscover() {
    return (discoverSourceSelected(Source::Flatpak) && g.loadingFlatpak)
        || (discoverSourceSelected(Source::Pacman) && g.loadingPacmanCatalog)
        || (discoverSourceSelected(Source::Aur) && g.loadingAurCatalog);
}
// What the search finds, best first, from the sources that are on.
std::vector<Pkg> searchItems() {
    std::vector<std::pair<int, Pkg>> scored;
    auto add = [&](const Pkg& p, int bonus) {
        const int s = sw::matchScore(p, g.query);
        if (s > 0) scored.push_back({s + bonus, p});
    };
    if (sourceOn(Source::Flatpak) && (g.filter == 0 || g.filter == 1)) {
        std::set<std::string> seen;
        for (const Pkg& p : g.flatpakInstalled) if (seen.insert(p.id).second) add(p, 5);
        for (const Pkg& p : g.catalog) if (seen.insert(p.id).second) add(p, 0);
    }
    if (sourceOn(Source::Pacman) && (g.filter == 0 || g.filter == 2)) for (const Pkg& p : g.searchPacman) { Pkg q = p; q.summary = p.summary; scored.push_back({std::max(1, sw::matchScore(q, g.query)), q}); }
    if (sourceOn(Source::Aur) && (g.filter == 0 || g.filter == 3)) for (const Pkg& p : g.searchAur) scored.push_back({std::max(1, sw::matchScore(p, g.query)) - 5, p});
    std::stable_sort(scored.begin(), scored.end(), [](const auto& a, const auto& b) { return a.first > b.first; });
    std::vector<Pkg> out;
    for (auto& kv : scored) { if (out.size() >= 90) break; out.push_back(kv.second); }
    return out;
}
std::vector<Pkg> installedItems() {
    std::vector<Pkg> out;
    auto take = [&](const std::vector<Pkg>& list, int f) {
        if (!discoverSourceSelected(static_cast<Source>(f - 1))) return;
        for (const Pkg& p : list) if (g.query.empty() || sw::matchScore(p, g.query) > 0) out.push_back(p);
    };
    take(g.flatpakInstalled, 1);
    take(g.pacmanInstalled, 2);
    take(g.aurInstalled, 3);
    std::sort(out.begin(), out.end(), [](const Pkg& a, const Pkg& b) { return sw::lower(a.name) < sw::lower(b.name); });
    return out;
}
std::vector<Pkg> updateItems() {
    std::vector<Pkg> out;
    auto take = [&](const std::vector<Pkg>& list, int f) {
        if (!discoverSourceSelected(static_cast<Source>(f - 1))) return;
        for (const Pkg& p : list) out.push_back(p);
    };
    take(g.updFlatpak, 1);
    take(g.updPacman, 2);
    take(g.updAur, 3);
    return out;
}
int updateCount() {
    return static_cast<int>((sourceOn(Source::Flatpak) ? g.updFlatpak.size() : 0)
        + (sourceOn(Source::Pacman) ? g.updPacman.size() : 0)
        + (sourceOn(Source::Aur) ? g.updAur.size() : 0));
}

// ---- cards -----------------------------------------------------------------------------------------------------------------------------
std::string installedVersion(const Pkg& p) {
    if (p.src == Source::Aur) {
        const auto it = std::find_if(g.aurInstalled.begin(), g.aurInstalled.end(), [&](const Pkg& local) { return local.id == p.id; });
        if (it != g.aurInstalled.end()) return it->version;
    }
    return p.version;
}
void installedBadge(cairo_t* cr, double x, double y, const std::string& label, double width) {
    src(cr, color("secondary_container"));
    rrect(cr, x, y, width, 22, 11);
    cairo_fill(cr);
    src(cr, color("on_secondary_container"));
    cairo_save(cr);
    cairo_set_line_width(cr, 1.5);
    cairo_set_line_cap(cr, CAIRO_LINE_CAP_ROUND);
    cairo_set_line_join(cr, CAIRO_LINE_JOIN_ROUND);
    cairo_move_to(cr, x + 9, y + 11);
    cairo_line_to(cr, x + 12, y + 14);
    cairo_line_to(cr, x + 17, y + 8);
    cairo_stroke(cr);
    cairo_restore(cr);
    text(cr, label, x + 23, y + 3, 11, true, color("on_secondary_container"));
}

void drawCard(cairo_t* cr, const Rect& r, const Pkg& p, int index) {
    const bool hov = hot(r, Card, index);
    src(cr, color("surface_container_high"));
    rrect(cr, r.x, r.y, r.w, r.h, 24);
    cairo_fill(cr);
    if (hov) { src(cr, color("on_surface"), 0.06); rrect(cr, r.x, r.y, r.w, r.h, 24); cairo_fill(cr); }
    drawTile(cr, p, r.x + 14, r.y + 14, 72);
    const double tx = r.x + 102, width = r.w - 118;
    double nameWidth = width;
    if (isInstalled(p)) {
        const std::string label = i18n::tr("Installed");
        const double statusWidth = textWidth(label, 11, true) + 35;
        installedBadge(cr, tx + width - statusWidth, r.y + 14, label, statusWidth);
        nameWidth -= statusWidth + 10;
    }
    text(cr, p.name, tx, r.y + 14, 16, true, color("on_surface"), 1, nameWidth);
    double sourceWidth = 0;
    badge(cr, tx, r.y + 39, p, sourceWidth, width);
    double summaryY = r.y + 68;
    if (g.tab == Tab::Updates) {
        const std::string update = updateOf(p);
        const std::string version = update.empty() ? p.version : installedVersion(p) + " → " + update;
        if (!version.empty()) {
            text(cr, version, tx, summaryY, 12, false, color("on_surface_variant"), 1, width);
            summaryY += 19;
        }
    }
    text(cr, p.summary, tx, summaryY, 13, false, color("on_surface_variant"), 1, width, 0, true, 2);
}

// Cards in columns, only those that are in view are drawn. Returns the height of the whole.
double drawGrid(cairo_t* cr, const Rect& area, double top, const std::vector<Pkg>& items) {
    const double gap = 12, minW = 340;
    const int cols = std::max(1, static_cast<int>((area.w + gap) / (minW + gap)));
    const double cw = (area.w - (cols - 1) * gap) / cols, ch = g.tab == Tab::Updates ? 137 : 118;
    const int rows = (static_cast<int>(items.size()) + cols - 1) / cols;
    for (size_t i = 0; i < items.size(); i++) {
        const int row = static_cast<int>(i) / cols, col = static_cast<int>(i) % cols;
        const Rect r{area.x + col * (cw + gap), top + row * (ch + gap), cw, ch};
        if (r.y + r.h < area.y || r.y > area.y + area.h) continue;
        g.shown.push_back(items[i]);
        drawCard(cr, r, items[i], static_cast<int>(g.shown.size()) - 1);
    }
    return rows * (ch + gap);
}

// ---- the hero --------------------------------------------------------------------------------------------------------------------------
const Pkg* featured() {
    const auto list = discoverItems(0);
    if (list.empty()) return nullptr;
    const long day = static_cast<long>(std::time(nullptr) / 86400);
    return list[static_cast<size_t>(day) % list.size()];
}
double drawHero(cairo_t* cr, const Rect& area, double top) {
    const double h = 244;
    const Rect r{area.x, top, area.w, h};
    src(cr, color("primary_container"));
    rrect(cr, r.x, r.y, r.w, r.h, kRadius);
    cairo_fill(cr);
    // a big soft Material shape that comes out of the right side of the card (the card cuts it), with the icon in its middle
    const double shapeSize = 360, scx = r.x + r.w - 150, scy = r.y + h / 2;
    cairo_save(cr);
    rrect(cr, r.x, r.y, r.w, r.h, kRadius);
    cairo_clip(cr);
    shapePath(cr, "Cookie12Sided", scx - shapeSize / 2, scy - shapeSize / 2, shapeSize);
    src(cr, color("on_primary_container"), 0.11);
    cairo_fill(cr);
    cairo_restore(cr);
    const Pkg* f = featured();
    const Color ink = color("on_primary_container");
    if (f) {
        hot(r, HeroCard);
        drawTile(cr, *f, scx - 80, scy - 80, 160);  // (in the middle of the shape)
        const std::string featuredLabel = i18n::tr("Featured today");
        text(cr, featuredLabel, r.x + 36, r.y + 28, 14, true, ink, 0.75);
        const double badgeX = r.x + 46 + textWidth(featuredLabel, 14, true);
        double sourceWidth = 0;
        badge(cr, badgeX, r.y + 27, *f, sourceWidth);
        if (isInstalled(*f)) {
            const std::string label = i18n::tr("Installed");
            installedBadge(cr, r.x + 36, r.y + h - 50, label, textWidth(label, 11, true) + 35);
        }
        text(cr, f->name, r.x + 36, r.y + 54, 36, true, ink, 1, r.w - 400);
        text(cr, f->summary, r.x + 36, r.y + 106, 16, false, ink, 0.85, r.w - 400, 0, true, 2);
    } else {
        text(cr, loadingDiscover() ? i18n::tr("Loading apps…") : i18n::tr("Find apps for your desktop"), r.x + 32, r.y + 50, 30, true, ink, 1, r.w - 64);
        text(cr, i18n::tr("Search above: apps from Flathub, packages from the Arch repositories and, if you switch it on in Settings, the AUR."), r.x + 32, r.y + 98, 15, false, ink, 0.85, r.w - 160, 0, true, 3);
    }
    return h + 18;
}

// ---- the chips -------------------------------------------------------------------------------------------------------------------------
double chip(cairo_t* cr, double x, double y, const std::string& label, bool on, int id, int arg, const std::string& badgeText = "") {
    const double w = textWidth(label, 14, true) + 32 + (badgeText.empty() ? 0 : textWidth(badgeText, 12, true) + 14);
    const Rect r{x, y, w, 36};
    const bool hov = hot(r, id, arg);
    if (on) { src(cr, color("secondary_container")); rrect(cr, r.x, r.y, r.w, r.h, 18); cairo_fill(cr); }
    else { src(cr, color("outline_variant")); cairo_set_line_width(cr, 1); rrect(cr, r.x + 0.5, r.y + 0.5, r.w - 1, r.h - 1, 18); cairo_stroke(cr); }
    if (hov) { src(cr, color("on_surface"), 0.08); rrect(cr, r.x, r.y, r.w, r.h, 18); cairo_fill(cr); }
    const Color fg = color(on ? "on_secondary_container" : "on_surface_variant");
    text(cr, label, r.x + 16, r.y + 8, 14, true, fg);
    if (!badgeText.empty()) {
        const double bx = r.x + 16 + textWidth(label, 14, true) + 8, bw = textWidth(badgeText, 12, true) + 10;
        src(cr, color("primary"));
        rrect(cr, bx, r.y + 8, bw, 20, 10);
        cairo_fill(cr);
        text(cr, badgeText, bx, r.y + 10, 12, true, color("on_primary"), 1, bw, 1);
    }
    return w + 8;
}

// ---- the tabs --------------------------------------------------------------------------------------------------------------------------
void drawTabs(cairo_t* cr, int W) {
    double x = kPad;
    const char* names[] = {"Discover", "Installed", "Updates", "Settings"};
    for (int i = 0; i < 3; i++) {  // (the settings are the gear of the header)
        const int n = i == 2 ? updateCount() : 0;
        x += chip(cr, x, kTabsY, i18n::tr(names[i]), static_cast<int>(g.tab) == i, TabBtn, i, n > 0 ? std::to_string(n) : "");
    }
    // the source filter, at the right: for the lists and the search
    if (g.tab != Tab::Settings) {
        std::vector<std::pair<std::string, int>> f = {{i18n::tr("All"), 0}};
        if (sourceOn(Source::Flatpak)) f.push_back({"Flatpak", 1});
        if (sourceOn(Source::Pacman)) f.push_back({"Pacman", 2});
        if (sourceOn(Source::Aur)) f.push_back({"AUR", 3});
        if (f.size() > 2) {
            double total = 0;
            for (auto& kv : f) total += textWidth(kv.first, 14, true) + 32 + 8;
            double fx = W - kPad - total + 8;
            for (auto& kv : f) fx += chip(cr, fx, kTabsY, kv.first, g.filter == kv.second, FilterBtn, kv.second);
        }
    }
}

// ---- the search box --------------------------------------------------------------------------------------------------------------------
void drawSearch(cairo_t* cr, const Rect& r) {
    const bool hov = hot(r, SearchBox);
    src(cr, color("surface_container_highest"));
    rrect(cr, r.x, r.y, r.w, r.h, r.h / 2);
    cairo_fill(cr);
    if (hov) { src(cr, color("on_surface"), 0.05); rrect(cr, r.x, r.y, r.w, r.h, r.h / 2); cairo_fill(cr); }
    src(cr, color("primary"));
    cairo_set_line_width(cr, 1.5);
    rrect(cr, r.x + 0.75, r.y + 0.75, r.w - 1.5, r.h - 1.5, r.h / 2);
    cairo_stroke(cr);
    icon(cr, "magnifer", r.x + 14, r.y + (r.h - 22) / 2, 22, color("on_surface_variant"));
    const double tx = r.x + 46, tw = r.w - 46 - (g.query.empty() ? 16 : 48);
    if (g.query.empty()) text(cr, i18n::tr("Search apps and packages"), tx, r.y + (r.h - 20) / 2, 15, false, color("on_surface_variant"), 0.8, tw);
    else {
        text(cr, g.query, tx, r.y + (r.h - 20) / 2, 15, false, color("on_surface"), 1, tw);
        const Rect c{r.x + r.w - 40, r.y + 6, 32, 32};
        const bool ch = hot(c, SearchClear);
        if (ch) { src(cr, color("on_surface"), 0.1); cairo_arc(cr, c.x + 16, c.y + 16, 16, 0, 2 * M_PI); cairo_fill(cr); }
        icon(cr, "close-circle", c.x + 6, c.y + 6, 20, color("on_surface_variant"));
    }
    const bool caretOn = std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now() - g.start).count() / 530 % 2 == 0;
    if (caretOn && !g.detailOpen && !g.helpOpen && !g.pkgbuildOpen) {
        const double cx = tx + textWidth(g.query.substr(0, std::min(g.cursor, g.query.size())), 15, false);
        src(cr, color("on_surface"));
        cairo_rectangle(cr, std::min(cx, tx + tw), r.y + 11, 1.5, r.h - 22);
        cairo_fill(cr);
    }
}

// ---- the settings tab ------------------------------------------------------------------------------------------------------------------
void toggleRow(cairo_t* cr, const Rect& r, int arg, const std::string& title, const std::string& desc, bool on, bool enabled) {
    src(cr, color("surface_container_high"));
    rrect(cr, r.x, r.y, r.w, r.h, 24);
    cairo_fill(cr);
    text(cr, title, r.x + 24, r.y + 18, 17, true, color("on_surface"), enabled ? 1.0 : 0.55);
    text(cr, desc, r.x + 24, r.y + 46, 13, false, color("on_surface_variant"), enabled ? 1.0 : 0.55, r.w - 120, 0, true, 2);
    // the switch (52 x 32)
    const Rect s{r.x + r.w - 24 - 52, r.y + (r.h - 32) / 2, 52, 32};
    const bool hov = enabled && hot(r, ToggleBtn, arg);
    src(cr, color(on ? "primary" : "surface_container_highest"), enabled ? 1.0 : 0.5);
    rrect(cr, s.x, s.y, s.w, s.h, 16);
    cairo_fill(cr);
    if (!on) { src(cr, color("outline"), enabled ? 1.0 : 0.5); cairo_set_line_width(cr, 2); rrect(cr, s.x + 1, s.y + 1, s.w - 2, s.h - 2, 15); cairo_stroke(cr); }
    src(cr, color(on ? "on_primary" : "outline"), enabled ? 1.0 : 0.5);
    cairo_arc(cr, on ? s.x + s.w - 16 : s.x + 16, s.y + 16, on ? 12 : (hov ? 10 : 8), 0, 2 * M_PI);
    cairo_fill(cr);
}
double drawSettings(cairo_t* cr, const Rect& area, double top) {
    double y = top;
    const double h = 88;
    toggleRow(cr, {area.x, y, area.w, h}, 0, "Flatpak", g.haveFlatpak ? i18n::tr("Apps from Flathub: they are installed in their own sandbox and updated from here.") : i18n::tr("Flatpak is not installed on this system."), g.useFlatpak && g.haveFlatpak, g.haveFlatpak);
    y += h + 12;
    toggleRow(cr, {area.x, y, area.w, h}, 1, "Pacman", g.havePacman ? i18n::tr("Packages of the Arch repositories. Installing and removing asks for your password.") : i18n::tr("Pacman was not found: this is not an Arch system."), g.usePacman && g.havePacman, g.havePacman);
    y += h + 12;
    toggleRow(cr, {area.x, y, area.w, h}, 2, "AUR", !g.aurHelper.empty() ? i18n::tr("Packages that anyone can publish. You read the PKGBUILD before installing, and your helper runs the install in Softwar3.") : i18n::tr("Needs yay or paru. Install one of them to use the AUR."), g.useAur && !g.aurHelper.empty(), !g.aurHelper.empty());
    y += h + 12;
    const Rect helperRow{area.x, y, area.w, 112};
    src(cr, color("surface_container_high"));
    rrect(cr, helperRow.x, helperRow.y, helperRow.w, helperRow.h, 24);
    cairo_fill(cr);
    text(cr, i18n::tr("AUR helper"), area.x + 24, y + 16, 17, true, color("on_surface"));
    const std::string active = g.aurHelper.empty() ? i18n::tr("Install yay or paru to enable AUR packages.")
        : std::string(i18n::tr("Active helper")) + " · " + g.aurHelper;
    text(cr, active, area.x + 24, y + 40, 13, false, color("on_surface_variant"));
    double x = area.x + 24;
    const std::string labels[] = {i18n::tr("Automatic"), "yay", "paru"};
    const char* preferences[] = {"auto", "yay", "paru"};
    const bool available[] = {true, g.haveYay, g.haveParu};
    for (int i = 0; i < 3; ++i) {
        const double w = std::max(68.0, pillWidth(labels[i]));
        pillButton(cr, {x, y + 65, w, 34}, AurHelperBtn, i, labels[i],
                   g.aurHelperPreference == preferences[i] ? 0 : 2, available[i]);
        x += w + 8;
    }
    y += helperRow.h + 12;
    toggleRow(cr, {area.x, y, area.w, h}, 3, i18n::tr("Featured today"),
              i18n::tr("Show a featured package above the Discover categories."), g.showFeatured, true);
    return y + h - top;
}

// ---- dialogs ---------------------------------------------------------------------------------------------------------------------------
Rect dialogBox(cairo_t* cr, int W, int H, double w, double h) {
    cairo_set_source_rgba(cr, 0, 0, 0, 0.36);
    cairo_rectangle(cr, 0, 0, W, H);
    cairo_fill(cr);
    hot({0, 0, double(W), double(H)}, Scrim);
    w = std::min(w, W - 40.0);
    h = std::min(h, H - 40.0);
    const Rect r{(W - w) / 2, (H - h) / 2, w, h};
    src(cr, color("surface_container_high"));
    rrect(cr, r.x, r.y, r.w, r.h, 28);
    cairo_fill(cr);
    hot(r, Scrim, 1);
    return r;
}

bool aurActionAvailable(const Pkg& p, AurAction action) {
    if (!sourceOn(Source::Aur) || isBusy(p)) return false;
    if (action == AurAction::Install) return !isInstalled(p);
    return isInstalled(p) && (action != AurAction::Update || !updateOf(p).empty());
}

void drawDetail(cairo_t* cr, int W, int H) {
    const Pkg& p = g.detail;
    const Rect r = dialogBox(cr, W, H, 620, 520);
    drawTile(cr, p, r.x + 28, r.y + 28, 92);
    text(cr, p.name, r.x + 140, r.y + 30, 26, true, color("on_surface"), 1, r.w - 140 - 70);
    double bw = 0;
    badge(cr, r.x + 140, r.y + 68, p, bw);
    std::string ver = installedVersion(p);
    const std::string up = updateOf(p);
    if (!up.empty()) ver += " → " + up;
    if (!ver.empty()) text(cr, ver, r.x + 140 + bw + 10, r.y + 70, 13, false, color("on_surface_variant"), 1, r.w - 140 - bw - 40);
    discButton(cr, {r.x + r.w - 28 - 40, r.y + 24, 40, 40}, DialogClose, "close-circle");
    const double sh = text(cr, p.summary, r.x + 140, r.y + 98, 15, false, color("on_surface_variant"), 1, r.w - 140 - 28, 0, true, 3);
    (void)sh;
    // the facts
    double y = r.y + 164;
    if (g.detailLoading) { spinner(cr, r.x + 40, y + 12, 9, color("primary")); text(cr, i18n::tr("Loading details…"), r.x + 60, y + 3, 14, false, color("on_surface_variant")); }
    int shownRows = 0;
    std::vector<std::pair<std::string, std::string>> facts = g.detailInfo;
    for (const auto& kv : facts) {
        if (shownRows >= 7 || y > r.y + r.h - 110) break;
        text(cr, kv.first, r.x + 28, y, 13, true, color("on_surface_variant"), 1, 150);
        text(cr, kv.second, r.x + 190, y, 13, false, color("on_surface"), 1, r.w - 190 - 28);
        y += 26;
        shownRows++;
    }
    // the buttons
    const double by = r.y + r.h - 28 - 44;
    double rx = r.x + r.w - 28;
    const bool installed = isInstalled(p), busy = isBusy(p);
    auto place = [&](const std::string& label, int id, int style, bool enabled = true) { const double w = std::max(100.0, pillWidth(label)); pillButton(cr, {rx - w, by, w, 44}, id, 0, label, style, enabled); rx -= w + 10; };
    if (p.src == Source::Flatpak) {
        if (!installed) place(busy ? std::string("…") : i18n::tr("Install"), DialogMain, 0, !busy);
        else {
            if (!up.empty()) place(i18n::tr("Update"), DialogMain, 0, !busy);
            place(i18n::tr("Open"), DialogThird, up.empty() ? 0 : 1, !busy);
            place(i18n::tr("Remove"), DialogSecond, 2, !busy);
        }
    } else {
        if (!installed) place(busy ? std::string("…") : i18n::tr("Install"), DialogMain, 0, !busy);
        else place(i18n::tr("Remove"), DialogSecond, 2, !busy);
    }
}

AurAction selectedAurAction(const Pkg& p) {
    if (!isInstalled(p)) return AurAction::Install;
    return updateOf(p).empty() ? AurAction::Rebuild : AurAction::Update;
}

std::string numberedPkgbuild(const std::string& script) {
    const auto lines = sw::lines(script);
    const size_t digits = std::to_string(lines.size()).size();
    std::string code;
    for (size_t i = 0; i < lines.size(); ++i) {
        const std::string number = std::to_string(i + 1);
        code.append(digits - number.size(), ' ');
        code += number + "  ";
        for (char ch : lines[i]) {
            if (ch == '\t') code += "    ";
            else code += ch;
        }
        if (i + 1 < lines.size()) code += '\n';
    }
    return code;
}

void drawPkgbuildCode(cairo_t* cr, const Rect& box) {
    src(cr, color("surface_container_lowest"));
    rrect(cr, box.x, box.y, box.w, box.h, 16);
    cairo_fill(cr);
    g.pkgbuildViewport = box.h;
    g.pkgbuildScrollMax = 0;
    if (g.pkgbuildLoading) {
        spinner(cr, box.x + 24, box.y + 25, 8, color("primary"));
        text(cr, i18n::tr("Loading PKGBUILD…"), box.x + 44, box.y + 15, 14, false, color("on_surface_variant"));
        return;
    }
    if (g.pkgbuild.empty()) {
        text(cr, i18n::tr("The PKGBUILD could not be fetched"), box.x + 16, box.y + 14, 14, false, color("on_surface_variant"));
        const std::string retry = i18n::tr("Try again");
        pillButton(cr, {box.x + 16, box.y + 44, pillWidth(retry), 34}, AurRetry, 0, retry, 1);
        return;
    }

    // Cache the wrapped layout across scroll frames. The request serial changes whenever a different script is fetched.
    static PangoLayout* layout = nullptr;
    static uint64_t layoutSerial = 0;
    static int layoutWidth = 0;
    const int width = static_cast<int>(box.w - 32);
    if (!layout || layoutSerial != g.pkgbuildSerial || layoutWidth != width) {
        if (layout) g_object_unref(layout);
        layout = pango_cairo_create_layout(cr);
        layoutWidth = width;
        layoutSerial = g.pkgbuildSerial;
        PangoFontDescription* font = pango_font_description_from_string("Monospace");
        pango_font_description_set_absolute_size(font, 13 * PANGO_SCALE);
        pango_layout_set_font_description(layout, font);
        pango_font_description_free(font);
        pango_layout_set_width(layout, width * PANGO_SCALE);
        pango_layout_set_wrap(layout, PANGO_WRAP_CHAR);
        pango_layout_set_spacing(layout, 3 * PANGO_SCALE);
        const std::string code = numberedPkgbuild(g.pkgbuild);
        pango_layout_set_text(layout, code.c_str(), static_cast<int>(code.size()));
    }
    int height = 0;
    pango_layout_get_pixel_size(layout, nullptr, &height);
    g.pkgbuildScrollMax = std::max(0.0, height + 24 - box.h);
    g.pkgbuildScroll = std::clamp(g.pkgbuildScroll, 0.0, g.pkgbuildScrollMax);
    cairo_save(cr);
    rrect(cr, box.x, box.y, box.w, box.h, 16);
    cairo_clip(cr);
    src(cr, color("on_surface"));
    cairo_move_to(cr, box.x + 14, box.y + 12 - g.pkgbuildScroll);
    pango_cairo_show_layout(cr, layout);
    cairo_restore(cr);
    if (g.pkgbuildScrollMax > 0) {
        const double height = box.h - 12;
        const double thumb = std::max(24.0, height * box.h / (box.h + g.pkgbuildScrollMax));
        const double y = box.y + 6 + (height - thumb) * g.pkgbuildScroll / g.pkgbuildScrollMax;
        src(cr, color("outline_variant"));
        rrect(cr, box.x + box.w - 7, y, 4, thumb, 2);
        cairo_fill(cr);
    }
}

bool hasPackageWebsite(const Pkg& p) {
    return p.url.starts_with("https://") || p.url.starts_with("http://");
}

double drawPackageHeader(cairo_t* cr, int W, const Pkg& p) {
    const double x = 2 * kPad, width = W - 2 * x;
    const std::string back = i18n::tr("Back");
    const double backWidth = pillWidth(back);
    pillButton(cr, {x, 72, backWidth, 34}, DialogClose, 0, back, 1);
    double linkX = x + backWidth + 8;
    if (hasPackageWebsite(p)) {
        const std::string website = i18n::tr("Website");
        const double websiteWidth = pillWidth(website);
        pillButton(cr, {linkX, 72, websiteWidth, 34}, PackageWebsite, 0, website, 2);
        linkX += websiteWidth + 8;
    }
    if (p.src == Source::Aur && sw::validPackageName(p.id)) {
        const std::string aurPage = i18n::tr("AUR page");
        pillButton(cr, {linkX, 72, pillWidth(aurPage), 34}, AurPageLink, 0, aurPage, 2);
    }
    drawTile(cr, p, x, 120, 72);
    const bool installed = isInstalled(p);
    const double tx = x + 88, headerWidth = width - 88;
    const std::string action = installed ? i18n::tr("Remove") : p.src == Source::Pacman ? i18n::tr("Install") : "";
    const double actionWidth = action.empty() ? 0 : pillWidth(action);
    if (!action.empty())
        pillButton(cr, {W - x - actionWidth, 139, actionWidth, 34}, installed ? DialogSecond : DialogMain, 0,
                   action, installed ? 2 : 0, !g.detailLoading && !isBusy(p));

    text(cr, p.name, tx, 119, 26, true, color("on_surface"), 1, headerWidth - actionWidth);
    double badgeWidth = 0;
    badge(cr, tx, 157, p, badgeWidth);
    if (installed) text(cr, i18n::tr("Installed"), tx + badgeWidth + 8, 159, 13, false, color("on_surface_variant"), 1,
                        headerWidth - badgeWidth - actionWidth - 16);
    const double summaryHeight = text(cr, p.summary, tx, 181, 14, false, color("on_surface_variant"), 1, headerWidth, 0,
                                      p.src == Source::Pacman, p.src == Source::Pacman ? 3 : 1);
    return std::max(211.0, 193 + summaryHeight);
}

double drawPackageFacts(cairo_t* cr, int W, double y, const Pkg& p) {
    const double x = 2 * kPad, width = W - 2 * x;
    std::vector<std::pair<const char*, std::string>> facts;
    auto add = [&](const char* label, const std::string& value) {
        if (!value.empty()) facts.emplace_back(label, value);
    };
    add("Package", p.id);
    const std::string update = updateOf(p);
    add("Version", update.empty() ? p.version : update);
    add("Installed version", g.detailInstalledVersion);
    add("Repository", p.src == Source::Aur ? "AUR" : p.origin);
    add("Download size", p.downloadSize);
    std::string installedSize = p.installedSize;
    if (p.src == Source::Aur && isInstalled(p)) {
        const auto local = std::find_if(g.aurInstalled.begin(), g.aurInstalled.end(), [&](const Pkg& item) { return item.id == p.id; });
        if (local != g.aurInstalled.end()) installedSize = local->installedSize;
    }
    add("Installed size", installedSize);
    add("License", p.license);
    add("Maintainer", p.maintainer);
    const int cols = std::max(1, static_cast<int>(width / 141));
    const double cell = width / cols;
    const double h = 44 * ((facts.size() + cols - 1) / cols) + 10;
    src(cr, color("surface_container_high"));
    rrect(cr, x, y, width, h, 16);
    cairo_fill(cr);
    for (size_t i = 0; i < facts.size(); ++i) {
        const double tx = x + 13 + (i % cols) * cell;
        const double ty = y + 10 + (i / cols) * 44;
        text(cr, i18n::tr(facts[i].first), tx, ty, 12, false, color("on_surface_variant"), 1, cell - 22);
        text(cr, facts[i].second, tx, ty + 18, 14, true, color("on_surface"), 1, cell - 22);
    }
    return y + h + 12;
}

double drawDependencies(cairo_t* cr, int W, double y, const char* label, const std::vector<std::string>& dependencies, bool wrap) {
    if (dependencies.empty()) return y;
    const double x = 2 * kPad, width = W - 2 * x;
    std::string deps;
    for (const std::string& dep : dependencies) {
        if (!deps.empty()) deps += ", ";
        deps += dep;
    }
    const double height = text(cr, std::string(i18n::tr(label)) + " · " + deps, x, y, 13, false,
                               color("on_surface_variant"), 1, width, 0, wrap, wrap ? 6 : 1);
    return y + std::max(20.0, height + 4);
}

void drawPackagePage(cairo_t* cr, int W, int H) {
    const Pkg& p = g.detail;
    const double x = 2 * kPad, width = W - 2 * x;
    double y = drawPackageFacts(cr, W, drawPackageHeader(cr, W, p), p);
    if (p.src == Source::Pacman) {
        if (g.detailLoading) text(cr, i18n::tr("Loading details…"), x, y, 14, false, color("on_surface_variant"));
        else drawDependencies(cr, W, y, "Depends on", p.depends, true);
        return;
    }
    if (H >= 640) {
        y = drawDependencies(cr, W, y, "Depends on", p.depends, false);
        y = drawDependencies(cr, W, y, "Build dependencies", p.makeDepends, false);
    }
    if (p.outOfDate || (!p.packageBase.empty() && p.maintainer.empty())) {
        const char* warning = p.outOfDate ? i18n::tr("Flagged out of date") : i18n::tr("Orphaned: nobody maintains it");
        text(cr, warning, x, y, 13, false, color("error"), 1, width);
        y += 19;
    }
    const bool loaded = !g.pkgbuildLoading && !g.pkgbuild.empty();
    const std::string copy = i18n::tr("Copy");
    const std::string copied = i18n::tr("Copied");
    const std::string failed = i18n::tr("Copy failed");
    const double copyWidth = std::max({pillWidth(copy), pillWidth(copied), pillWidth(failed)});
    const auto& copyLabel = g.pkgbuildCopy == PkgbuildCopy::Copied ? copied : g.pkgbuildCopy == PkgbuildCopy::Failed ? failed : copy;
    pillButton(cr, {W - x - copyWidth, y + 5, copyWidth, 34}, AurCopy, 0, copyLabel, 1,
               loaded && g.pkgbuildCopy != PkgbuildCopy::Pending);
    text(cr, "PKGBUILD", x, y, 17, true, color("on_surface"));
    text(cr, i18n::tr("This script runs when the package is built. Read it before continuing."), x, y + 26, 13, false,
         color("on_surface_variant"), 1, width - copyWidth - 12);

    const double footer = H - 72;
    const Rect code{x, y + 46, width, std::max(48.0, footer - y - 56)};
    drawPkgbuildCode(cr, code);
    const std::string confirm = i18n::tr("I have read the PKGBUILD and trust it");
    const Rect checkbox{x, footer, 22, 22};
    const bool hover = loaded && hot({x, footer - 4, 33 + textWidth(confirm, 14, false), 30}, AurConfirm);
    src(cr, color(g.pkgbuildConfirmed ? "primary" : hover ? "on_surface_variant" : "outline"), loaded ? 1 : 0.5);
    rrect(cr, checkbox.x, checkbox.y, checkbox.w, checkbox.h, 5);
    if (g.pkgbuildConfirmed) {
        cairo_fill(cr);
        src(cr, color("on_primary"));
        cairo_save(cr);
        cairo_set_line_width(cr, 2);
        cairo_set_line_cap(cr, CAIRO_LINE_CAP_ROUND);
        cairo_set_line_join(cr, CAIRO_LINE_JOIN_ROUND);
        cairo_move_to(cr, x + 6, footer + 11);
        cairo_line_to(cr, x + 10, footer + 15);
        cairo_line_to(cr, x + 16, footer + 7);
        cairo_stroke(cr);
        cairo_restore(cr);
    } else {
        cairo_set_line_width(cr, 1);
        cairo_stroke(cr);
    }
    text(cr, confirm, x + 32, footer + 2, 14, false, color("on_surface"), loaded ? 1 : 0.55);
    const AurAction action = selectedAurAction(p);
    const std::string label = action == AurAction::Rebuild ? i18n::tr("Rebuild and reinstall")
        : action == AurAction::Update ? i18n::tr("Update") : i18n::tr("Install");
    pillButton(cr, {x, footer + 30, pillWidth(label), 34}, DialogMain, 0, label, 0,
               loaded && g.pkgbuildConfirmed && aurActionAvailable(p, action));


}

void drawHelp(cairo_t* cr, int W, int H) {
    const Rect r = dialogBox(cr, W, H, 640, 560);
    text(cr, i18n::tr("How Softwar3 works"), r.x + 28, r.y + 26, 24, true, color("on_surface"));
    discButton(cr, {r.x + r.w - 28 - 40, r.y + 22, 40, 40}, DialogClose, "close-circle");
    const char* tips[][2] = {
        {"Search", "Type anywhere: the search finds apps and packages in every source that is on."},
        {"Discover", "A featured app every day and groups of popular apps from enabled sources."},
        {"Installed", "What you have, with the source of each one. Open one to see its details or remove it."},
        {"Updates", "Track package updates and run system and AUR updates here."},
        {"Flatpak", "Apps in their own sandbox. Open starts the app; Remove takes it away."},
        {"Pacman", "Packages of the Arch repositories. Installing and removing asks for your password."},
        {"AUR", "Packages that anyone can publish. Switch it on in Settings; you read the PKGBUILD first."},
        {"Settings", "Choose the sources: Flatpak, Pacman and AUR."},
    };
    double y = r.y + 78;
    for (const auto& t : tips) {
        text(cr, i18n::tr(t[0]), r.x + 28, y, 14, true, color("primary"), 1, 110);
        const double h = text(cr, i18n::tr(t[1]), r.x + 150, y, 14, false, color("on_surface"), 1, r.w - 150 - 28, 0, true, 3);
        y += std::max(30.0, h + 12);
    }
}

// ---- the window ------------------------------------------------------------------------------------------------------------------------
void drawStatus(cairo_t* cr, int W, int H) {
    std::string line;
    bool busy = false;
    if (g.jobRunning) { line = g.jobName + (g.jobText.empty() ? "" : " — " + g.jobText); busy = true; }
    else if (!g.toast.empty() && std::chrono::duration<double>(Clock::now() - g.toastAt).count() < 5) line = g.toast;
    else g.toast.clear();
    if (line.empty()) return;
    const double w = std::min(W - 48.0, std::max(280.0, textWidth(line, 14, false) + 80)), h = 48, x = (W - w) / 2, y = H - kPad - h;
    src(cr, color("inverse_surface"), 0.96);
    rrect(cr, x, y, w, h, 24);
    cairo_fill(cr);
    if (busy) spinner(cr, x + 26, y + h / 2, 8, color("inverse_primary"));
    text(cr, line, x + (busy ? 48 : 24), y + 14, 14, false, color("inverse_on_surface"), 1, w - (busy ? 72 : 48));
}

#include "txn_view.h"

void drawContent(cairo_t* cr, int W, int H) {
    const Rect area{kPad, kContentY, W - 2 * kPad, H - kContentY - kPad};
    hot(area, Content);
    const size_t firstHit = g.hits.size();  // (what is drawn below can be scrolled partly out of the area: only the part that is seen takes clicks)
    cairo_save(cr);
    cairo_rectangle(cr, area.x - 4, area.y, area.w + 8, area.h);
    cairo_clip(cr);
    g.shown.clear();
    g.iconBudget = 8;
    const double base = area.y - g.band.off();
    double y = base, total = 0;
    auto empty = [&](const std::string& msg) { text(cr, msg, area.x, base + 50, 16, false, color("on_surface_variant"), 1, area.w, 1); total = 120; };
    if (g.tab == Tab::Settings) total = drawSettings(cr, area, y);
    else if (g.tab == Tab::Discover && g.query.empty()) {
        if (g.showFeatured) y += drawHero(cr, area, y);
        double cx = area.x;
        for (size_t i = 0; i < categories().size(); ++i) {
            const std::string label = i18n::tr(categories()[i].name);
            const double chipWidth = textWidth(label, 14, true) + 32;
            if (cx > area.x && cx + chipWidth > area.x + area.w) {
                cx = area.x;
                y += 44;
            }
            if (y >= area.y && y + 36 <= area.y + area.h)
                chip(cr, cx, y, label, static_cast<int>(i) == g.category, CatBtn, static_cast<int>(i));
            cx += chipWidth + 8;
        }
        y += 52;
        const auto items = discoverItems(static_cast<size_t>(g.category));
        std::vector<Pkg> copy;
        for (const Pkg* p : items) copy.push_back(*p);
        if (copy.empty()) {
            text(cr, loadingDiscover() ? i18n::tr("Loading apps…") : i18n::tr("No apps to show yet. Use the search."), area.x, y + 20, 15, false, color("on_surface_variant"), 1, area.w, 1);
            total = y - base + 80;
        } else total = y - base + drawGrid(cr, area, y, copy);
    } else {
        std::vector<Pkg> items = g.tab == Tab::Discover ? searchItems() : g.tab == Tab::Installed ? installedItems() : updateItems();
        if (g.tab == Tab::Updates) {
            const int n = updateCount();
            const std::string head = n == 0 ? (g.loadingFlatpak || g.loadingPacman ? i18n::tr("Looking for updates…") : i18n::tr("Everything is up to date")) : std::to_string(n) + " " + i18n::tr("updates");
            text(cr, head, area.x + 6, y + 8, 18, true, color("on_surface"), 1, area.w - 360);
            double right = area.x + area.w;
            auto updateButton = [&](const char* label, int id, int style, bool enabled) {
                const std::string title = i18n::tr(label);
                const double w = pillWidth(title);
                pillButton(cr, {right - w, y, w, 40}, id, 0, title, style, enabled);
                right -= w + 8;
            };
            const bool native = sourceOn(Source::Pacman) || sourceOn(Source::Flatpak);
            if (native) updateButton("Update system", UpdateAll, 0, !g.jobRunning);
            if (sourceOn(Source::Aur)) updateButton("Update with AUR", UpdateWithAur, native ? 1 : 0, !g.jobRunning);
            updateButton("Check again", Refresh, 1, !g.jobRunning);
            y += 56;
        }
        if (items.empty()) {
            const bool searching = g.tab == Tab::Discover && (g.searchingPacman || g.searchingAur || g.queryPending);
            if (searching) { spinner(cr, area.x + area.w / 2, y + 60, 12, color("primary")); total = y - base + 120; }
            else if (g.tab != Tab::Updates) empty(g.tab == Tab::Discover ? i18n::tr("Nothing found") : i18n::tr("Nothing installed from these sources"));
            else total = y - base;
        } else total = y - base + drawGrid(cr, area, y, items);
    }
    cairo_restore(cr);
    for (size_t i = g.hits.size(); i-- > firstHit;) {
        Rect& r = g.hits[i].r;
        const double x0 = std::max(r.x, area.x), y0 = std::max(r.y, area.y), x1 = std::min(r.x + r.w, area.x + area.w), y1 = std::min(r.y + r.h, area.y + area.h);
        if (x1 <= x0 || y1 <= y0) g.hits.erase(g.hits.begin() + static_cast<long>(i));
        else r = {x0, y0, x1 - x0, y1 - y0};
    }
    g.contentMax = std::max(0.0, total - area.h + 8);
    g.band.max = g.contentMax;
    if (g.band.pos > g.contentMax) g.band.pos = g.contentMax;
    // the scroll mark
    if (g.contentMax > 0 && g.band.thumbAlpha() > 0) {
        const double th = std::max(40.0, area.h * area.h / (area.h + g.contentMax)), ty = area.y + (area.h - th) * (g.band.off() / g.contentMax);
        src(cr, color("on_surface_variant"), 0.35 * g.band.thumbAlpha());
        rrect(cr, area.x + area.w + 4, ty, 4, th, 2);
        cairo_fill(cr);
    }
}

// Where the pages change: the content under the tabs.
Rect contentRegion(int W, int H) { return {kPad - 4, kContentY, W - 2 * kPad + 8, H - kContentY - kPad}; }

// Keep the currently visible content when a new tab interrupts a slide.
void goToTab(Tab to) {
    if (to == g.tab) {
        g.slide.reset();
        g.band.reset();
        g.filter = 0;
        return;
    }
    const Rect area = contentRegion(g.width, g.height);
    const size_t keep = g.hits.size();
    cairo_surface_t* outgoing = g.slide.active && !g.slide.incoming
        ? cairo_surface_reference(g.slide.old)
        : snapshotRegion(area, g.scale.factor(), [&](cairo_t* c) {
            if (g.slide.incoming) drawSlide(c, area, g.slide, g.hits, [] {});
            else drawContent(c, g.width, g.height);
        });
    g.hits.resize(keep);
    g.slide.begin(outgoing, to > g.tab ? 1 : -1);
    g.tab = to;
    g.band.reset();
    g.filter = 0;
}

void drawTabPage(cairo_t* cr, int width, int height) {
    const Rect area = contentRegion(width, height);
    if (g.slide.active && !g.slide.incoming) {
        const size_t keep = g.hits.size();
        g.slide.incoming = snapshotRegion(area, g.scale.factor(), [&](cairo_t* c) { drawContent(c, width, height); });
        g.hits.resize(keep);
        if (g.slide.incoming) g.slide.start = Clock::now();
        else g.slide.reset();
    }
    if (g.slide.running()) drawSlide(cr, area, g.slide, g.hits, [] {});
    else drawContent(cr, width, height);
}

void drawWindow(cairo_t* cr, int W, int H) {
    g.hits.clear();
    cairo_rectangle(cr, 0, 0, W, H);
    src(cr, color("background"));
    cairo_fill(cr);
    // the header: the mark and the name at the left, the search in the middle, help and close at the right
    const double y = kPad, h = kHead;
    shapePath(cr, "Cookie12Sided", kPad, y, h);
    src(cr, color("primary_container"));
    cairo_fill(cr);
    icon(cr, "bag-smile", kPad + 10, y + 10, 24, color("on_primary_container"));
    text(cr, "Softwar3", kPad + h + 10, y + (h - textHeight("Softwar3", 20, true)) / 2, 20, true, color("on_surface"));
    discButton(cr, {W - kPad - h, y, h, h}, BtnClose, "close-circle");
    discButton(cr, {W - kPad - 2 * h - 6, y, h, h}, BtnHelp, "question-circle");
    {  // the settings: a gear that is lit while its page is open
        const Rect b{W - kPad - 3 * h - 12, y, h, h};
        const bool hov = hot(b, BtnSettings), on = g.tab == Tab::Settings;
        const Color bg = color(on ? "secondary_container" : "surface_container_high"), fg = color(on ? "on_secondary_container" : "on_surface");
        src(cr, hov ? mix(fg, bg, 0.12) : bg);
        cairo_arc(cr, b.x + b.w / 2, b.y + b.h / 2, b.w / 2, 0, 2 * M_PI);
        cairo_fill(cr);
        icon(cr, "settings", b.x + (b.w - 22) / 2, b.y + (b.h - 22) / 2, 22, fg);
    }
    if (g.pkgbuildOpen || (g.detailOpen && g.detail.src == Source::Pacman)) {
        drawPackagePage(cr, W, H);
        if (g.helpOpen) drawHelp(cr, W, H);
        if (g.transactionOpen) drawTransaction(cr, W, H);
        return;
    }
    const double sw = std::min(520.0, W - 2 * 240.0);
    drawSearch(cr, {(W - sw) / 2, y, sw, h});
    drawTabs(cr, W);
    drawTabPage(cr, W, H);
    if (!g.transactionOpen) drawStatus(cr, W, H);
    if (g.detailOpen) drawDetail(cr, W, H);
    if (g.helpOpen) drawHelp(cr, W, H);
    if (g.transactionOpen) drawTransaction(cr, W, H);
}
