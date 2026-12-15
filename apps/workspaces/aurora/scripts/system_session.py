#!/usr/bin/env python3
"""end4pC session settings: default apps, audio devices, power profile. Everything is read from and applied to the system itself.

Usage:
  system_session.py --apps-get                 kind=desktop-file lines
  system_session.py --apps-list KIND           "desktop-file|Name" lines of the apps that can open that kind
  system_session.py --apps-set KIND DESKTOP
  system_session.py --chooser on|off|status    Fil3s as the Open / Save dialog of other programs (scripts/fil3s-chooser.sh)
  system_session.py --audio-get                sink=ID, source=ID, micmute=0|1
  system_session.py --audio-list sinks|sources "ID|Name" lines
  system_session.py --audio-set ID | --mic-mute 0|1
  system_session.py --power-get | --power-list | --power-set PROFILE
  system_session.py --hostname-set NAME        the host name of the computer (hostnamectl asks polkit; the shell's own agent shows the password box)
  system_session.py --time-get | --time-list | --time-zone NAME | --time-ntp 0|1   (time zone and automatic time, through timedatectl)
  system_session.py --bundle                   everything the System page lists and reads, in one process:
                                               "@@name" lines, each followed by that command's lines
KIND is one of: browser mail files video music image pdf text
"""
import glob
import os
import re
import subprocess
import sys

HOME = os.path.expanduser("~")
DATA = os.environ.get("XDG_DATA_HOME", os.path.join(HOME, ".local/share"))
APP_DIRS = [os.path.join(DATA, "applications"), "/usr/local/share/applications", "/usr/share/applications",
            "/var/lib/flatpak/exports/share/applications", os.path.join(DATA, "flatpak/exports/share/applications")]

# kind -> (the mime types it sets, the one that decides which apps are offered)
KINDS = {
    "browser": (["x-scheme-handler/http", "x-scheme-handler/https", "text/html"], "x-scheme-handler/https"),
    "mail": (["x-scheme-handler/mailto"], "x-scheme-handler/mailto"),
    "files": (["inode/directory"], "inode/directory"),
    "video": (["video/mp4", "video/x-matroska", "video/webm", "video/mpeg"], "video/mp4"),
    "music": (["audio/mpeg", "audio/flac", "audio/x-wav", "audio/ogg"], "audio/mpeg"),
    "image": (["image/png", "image/jpeg", "image/webp", "image/gif"], "image/png"),
    "pdf": (["application/pdf"], "application/pdf"),
    "text": (["text/plain"], "text/plain"),
}


def run(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=8).stdout
    except Exception:
        return ""


def desktop_entries():
    out = {}
    for d in APP_DIRS:
        for path in glob.glob(os.path.join(d, "*.desktop")):
            did = os.path.basename(path)
            if did in out:
                continue
            name, mimes, hidden = "", "", False
            try:
                with open(path, errors="ignore") as f:
                    in_entry = False
                    for line in f:
                        line = line.strip()
                        if line.startswith("["):
                            in_entry = line == "[Desktop Entry]"
                        elif in_entry and line.startswith("Name=") and not name:
                            name = line[5:]
                        elif in_entry and line.startswith("MimeType="):
                            mimes = line[9:]
                        elif in_entry and line in ("NoDisplay=true", "Hidden=true"):
                            hidden = True
            except OSError:
                continue
            if not hidden:
                out[did] = (name or did, set(m for m in mimes.split(";") if m))
    return out


def default_for(mime):
    """The default app of a mime type, read from the files xdg-mime writes (running xdg-mime itself costs 50 ms each)."""
    cfg = os.environ.get("XDG_CONFIG_HOME", os.path.join(HOME, ".config"))
    for path in (os.path.join(cfg, "mimeapps.list"), "/etc/xdg/mimeapps.list", "/usr/share/applications/mimeapps.list"):
        try:
            sect = ""
            with open(path, errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("["):
                        sect = line
                    elif sect == "[Default Applications]" and line.startswith(mime + "="):
                        for did in line.split("=", 1)[1].split(";"):
                            if did:
                                return did
        except OSError:
            pass
    for d in APP_DIRS:
        try:
            with open(os.path.join(d, "mimeinfo.cache"), errors="ignore") as f:
                for line in f:
                    if line.startswith(mime + "="):
                        return line.split("=", 1)[1].split(";")[0]
        except OSError:
            pass
    return ""


# ---- the file manager that "Show in folder" uses
# xdg-mime only decides what opens a folder. Firefox's "Open containing folder" (and other apps' "Show in folder") ask the session bus for
# org.freedesktop.FileManager1, and every file manager installed brings a service file for that name: the bus starts the one it finds first
# (Nautilus, when both Nautilus and Dolphin are installed), whatever the default app is. A service file of the user's own wins over the system's,
# so the default file manager gets a copy of its own service file there.
FM_NAME = "org.freedesktop.FileManager1"
SERVICE_DIRS = ["/usr/local/share/dbus-1/services", "/usr/share/dbus-1/services"]


def service_files():
    """(path, Exec program, text) of the system's service files for the FileManager1 name."""
    out = []
    for d in SERVICE_DIRS:
        for path in glob.glob(os.path.join(d, "*.service")):
            try:
                with open(path, errors="ignore") as f:
                    text = f.read()
            except OSError:
                continue
            if not re.search(r"^Name=" + re.escape(FM_NAME) + r"\s*$", text, re.M):
                continue
            m = re.search(r"^Exec=(\S+)", text, re.M)
            if m:
                out.append((path, os.path.basename(m.group(1)), text))
    return out


def exec_program(desktop):
    """The program of the Exec line of a desktop file ("dolphin" for `dolphin %u`)."""
    for d in APP_DIRS:
        try:
            with open(os.path.join(d, desktop), errors="ignore") as f:
                in_entry = False
                for line in f:
                    line = line.strip()
                    if line.startswith("["):
                        in_entry = line == "[Desktop Entry]"
                    elif in_entry and line.startswith("Exec="):
                        for tok in line[5:].split():
                            if tok != "env" and "=" not in tok and not tok.startswith("-"):
                                return os.path.basename(tok)
                        return ""
        except OSError:
            continue
    return ""


def reload_bus():
    """The session bus rereads its service files (it does not watch a folder that did not exist when it started)."""
    run("busctl", "--user", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ReloadConfig")


def files_sync():
    """Makes the default file manager the one the bus starts for FileManager1. Idempotent; without a matching service file the override goes."""
    mine = os.path.join(DATA, "dbus-1", "services", FM_NAME + ".service")
    if default_for("inode/directory") == CHOOSER_DESKTOP and os.access(CHOOSER_BIN, os.X_OK):
        return  # (Fil3s answers FileManager1 through its chooser service: chooser_sync writes that file)
    prog = exec_program(default_for("inode/directory"))
    text = next((t for _, p, t in service_files() if prog and p == prog), None)
    if text is None:
        if os.path.exists(mine):
            os.remove(mine)
            reload_bus()
        return
    try:
        with open(mine, errors="ignore") as f:
            if f.read() == text:
                return
    except OSError:
        pass
    os.makedirs(os.path.dirname(mine), exist_ok=True)
    with open(mine, "w") as f:
        f.write(text)
    reload_bus()


# ---- the file chooser of other programs
# Firefox, Geany and every GTK / Qt program ask xdg-desktop-portal for their Open and Save dialogs. When Fil3s is the default file manager it
# answers them too (build/end4pC-portal-filechooser opens it in --pick mode); with any other file manager the dialogs are the system's again.
CHOOSER_NAME = "end4pc"
CHOOSER_KEY = "org.freedesktop.impl.portal.FileChooser"
CHOOSER_DESKTOP = "end4pC-fil3s.desktop"
CHOOSER_BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "end4pC-portal-filechooser")
CONFIG = os.environ.get("XDG_CONFIG_HOME", os.path.join(HOME, ".config"))


def portals_conf():
    """The portals.conf that applies to this desktop: the one named after it when it exists (that is the one the portal reads), else the general one."""
    folder = os.path.join(CONFIG, "xdg-desktop-portal")
    for desktop in os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":"):
        path = os.path.join(folder, f"{desktop}-portals.conf")
        if desktop and os.path.exists(path):
            return path
    return os.path.join(folder, "portals.conf")


def portals_prefer(path, enabled):
    """Puts the chooser first in the FileChooser line of the [preferred] section (what was there stays after it as the second choice), or takes it out. True when the file changed."""
    try:
        with open(path) as f:
            lines = f.read().splitlines()
    except OSError:
        lines = []
    index = next((i for i, l in enumerate(lines) if l.split("=")[0].strip() == CHOOSER_KEY), None)
    others = []
    if index is not None:
        others = [v for v in lines[index].split("=", 1)[1].strip().split(";") if v and v != CHOOSER_NAME]
    value = ";".join(([CHOOSER_NAME] if enabled else []) + others)
    line = f"{CHOOSER_KEY} = {value}" if value else None
    if index is not None:
        if lines[index] == line:
            return False
        if line is None:
            del lines[index]
        else:
            lines[index] = line
    elif line is not None:
        head = next((i for i, l in enumerate(lines) if l.strip() == "[preferred]"), None)
        if head is None:
            lines = ["[preferred]"] + lines
            head = 0
        lines.insert(head + 1, line)
    else:
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")
    return True


def write_if_changed(path, text):
    try:
        with open(path) as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    return True


FIREFOX_PREF = 'user_pref("widget.use-xdg-desktop-portal.file-picker", 1);'
FIREFOX_ROOTS = [os.path.join(CONFIG, "mozilla", "firefox"), os.path.join(HOME, ".mozilla", "firefox")]


def firefox_portal(enabled):
    """Firefox draws its own dialog unless told to use the portal: the setting goes into the user.js of each profile (and out again). True when a file changed."""
    changed = False
    for root in FIREFOX_ROOTS:
        for prefs in glob.glob(os.path.join(root, "*", "prefs.js")):
            path = os.path.join(os.path.dirname(prefs), "user.js")
            try:
                with open(path) as f:
                    lines = f.read().splitlines()
            except OSError:
                lines = []
            kept = [l for l in lines if l.strip() != FIREFOX_PREF]
            if enabled:
                kept.append(FIREFOX_PREF)
            if kept == lines:
                continue
            if kept:
                with open(path, "w") as f:
                    f.write("\n".join(kept) + "\n")
            else:
                os.remove(path)
            changed = True
    return changed


def chooser_sync(enabled=None):
    """Installs or removes the chooser service: to match the default file manager, or as told (True / False). Idempotent; the portal is restarted only when something changed."""
    if enabled is None:
        enabled = default_for("inode/directory") == CHOOSER_DESKTOP
    enabled = enabled and os.access(CHOOSER_BIN, os.X_OK)
    bus_name = f"org.freedesktop.impl.portal.desktop.{CHOOSER_NAME}"
    service = os.path.join(DATA, "dbus-1", "services", bus_name + ".service")
    manager = os.path.join(DATA, "dbus-1", "services", FM_NAME + ".service")  # ("Show in folder" of Firefox and others: the same service answers it)
    portal = os.path.join(DATA, "xdg-desktop-portal", "portals", CHOOSER_NAME + ".portal")
    changed = portals_prefer(portals_conf(), enabled)
    firefox_portal(enabled)  # (it is read when Firefox starts: it needs no portal restart)
    if enabled:
        changed |= write_if_changed(service, f"[D-BUS Service]\nName={bus_name}\nExec={CHOOSER_BIN}\n")
        changed |= write_if_changed(manager, f"[D-BUS Service]\nName={FM_NAME}\nExec={CHOOSER_BIN}\n")
        changed |= write_if_changed(portal, f"[portal]\nDBusName={bus_name}\nInterfaces={CHOOSER_KEY}\n")
    else:
        for path in (service, portal):
            if os.path.exists(path):
                os.remove(path)
                changed = True
        try:
            with open(manager) as f:
                ours = CHOOSER_BIN in f.read()
        except OSError:
            ours = False
        if ours:  # (the file manager that is the default now brings its own copy: files_sync)
            os.remove(manager)
            changed = True
            files_sync()
    if changed:
        reload_bus()
        run("systemctl", "--user", "restart", "xdg-desktop-portal")


def chooser_command(action):
    """--chooser on | off | status: the same thing the Default Apps setting does, by hand (scripts/fil3s-chooser.sh)."""
    if action == "status":
        installed = os.path.exists(os.path.join(DATA, "xdg-desktop-portal", "portals", CHOOSER_NAME + ".portal"))
        print("on" if installed else "off")
    elif action in ("on", "off"):
        if action == "on" and not os.access(CHOOSER_BIN, os.X_OK):
            sys.exit("build/end4pC-portal-filechooser is missing: build the shell first (ninja -C build)")
        chooser_sync(action == "on")


def apps_get():
    files_sync()  # (what was chosen before this existed gets its service file the first time the page is read)
    chooser_sync()
    for kind, (_, key) in KINDS.items():
        print(f"{kind}={default_for(key)}")


def apps_list(kind):
    if kind not in KINDS:
        return
    key = KINDS[kind][1]
    rows = [(name.lower(), did, name) for did, (name, mimes) in desktop_entries().items() if key in mimes]
    for _, did, name in sorted(rows):
        print(f"{did}|{name}")


def apps_set(kind, desktop):
    if kind not in KINDS or not desktop.endswith(".desktop"):
        return
    for mime in KINDS[kind][0]:
        run("xdg-mime", "default", desktop, mime)
    if kind == "files":
        files_sync()
        chooser_sync()


# ---- audio
def wpctl_list(section):
    """Lines of `wpctl status` under Sinks: / Sources: -> (id, name, is_default)."""
    out, inside = [], False
    for line in run("wpctl", "status").splitlines():
        if re.search(r"[├└]─ (Sinks|Sources|Filters|Streams|Devices|Sink endpoints|Source endpoints):", line):
            inside = f"─ {section}:" in line
            continue
        if re.match(r"^\S", line) and not line.startswith(" "):
            inside = False
        if inside:
            m = re.search(r"(\*)?\s*(\d+)\.\s+(.*?)\s+\[vol:", line)
            if m:
                out.append((m.group(2), m.group(3).strip(), bool(m.group(1))))
    return out


def audio_get():
    for key, section in (("sink", "Sinks"), ("source", "Sources")):
        items = wpctl_list(section)
        cur = next((i for i, _, d in items if d), "")
        if not cur and items:  # No default marked in the listing: look up the default node directly
            m = re.match(r"id (\d+)", run("wpctl", "inspect", "@DEFAULT_AUDIO_SINK@" if key == "sink" else "@DEFAULT_AUDIO_SOURCE@"))
            if m and any(i == m.group(1) for i, _, _ in items):
                cur = m.group(1)
        print(f"{key}={cur}")
    muted = "[MUTED]" in run("wpctl", "get-volume", "@DEFAULT_AUDIO_SOURCE@")
    print(f"micmute={1 if muted else 0}")


def audio_list(which):
    for i, name, _ in wpctl_list("Sinks" if which == "sinks" else "Sources"):
        print(f"{i}|{name}")


# ---- power profile (via power-profiles-daemon on the system bus; powerprofilesctl takes 250 ms to start)
PP = ["busctl", "--system"]
PP_OBJ = ["net.hadess.PowerProfiles", "/net/hadess/PowerProfiles", "net.hadess.PowerProfiles"]


def power_get():
    m = re.search(r'"([\w-]+)"', run(*PP, "get-property", *PP_OBJ, "ActiveProfile"))
    print(m.group(1) if m else "")


def power_list():
    for name in re.findall(r'"Profile" s "([\w-]+)"', run(*PP, "get-property", *PP_OBJ, "Profiles")):
        print(name)


def power_set(name):
    run(*PP, "set-property", *PP_OBJ, "ActiveProfile", "s", name)


# ---- time zone and automatic time (timedatectl asks polkit; the shell's own agent shows the password box)
def time_get():
    for line in run("timedatectl", "show", "-p", "Timezone", "-p", "NTP").splitlines():
        key, _, value = line.partition("=")
        if key == "Timezone" and value:
            print("timezone=" + value)
        elif key == "NTP":
            print("ntp=" + ("1" if value == "yes" else "0"))


def time_list():
    for name in run("timedatectl", "list-timezones").split():
        print(name + "|" + name.replace("_", " "))


def run_wait(*cmd):
    """For the changes that ask for the password: the box of the polkit agent stays open for as long as the person takes."""
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except Exception:
        pass


def time_zone(name):
    run_wait("timedatectl", "set-timezone", name)


def time_ntp(on):
    run_wait("timedatectl", "set-ntp", "true" if on == "1" else "false")


def hostname_set(name):
    run_wait("hostnamectl", "set-hostname", name)


def bundle():
    """One run for the whole page (nineteen separate Python starts made opening Settings visibly slower)."""
    import contextlib
    import io
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import system_appearance as ap

    def section(name, fn, *args):
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                fn(*args)
        except Exception:
            pass
        print(f"@@{name}")
        print(buf.getvalue(), end="")

    section("get-appearance", ap.get)
    section("get-apps", apps_get)
    section("get-audio", audio_get)
    section("get-power", power_get)
    section("get-time", time_get)
    section("sys:cursor", lambda: print("\n".join(ap.themes("cursors"))))
    section("sys:icons", lambda: print("\n".join(ap.themes("icons"))))
    section("sys:font", lambda: print("\n".join(ap.fonts(False))))
    section("sys:mono", lambda: print("\n".join(ap.fonts(True))))
    for kind in KINDS:
        section("sys:app:" + kind, apps_list, kind)
    section("sys:sink", audio_list, "sinks")
    section("sys:source", audio_list, "sources")
    section("sys:power", power_list)
    section("sys:timezone", time_list)


def main(a):
    if a[:1] == ["--bundle"]:
        bundle()
    elif a[:1] == ["--apps-get"]:
        apps_get()
    elif a[:1] == ["--apps-list"] and len(a) > 1:
        apps_list(a[1])
    elif a[:1] == ["--apps-set"] and len(a) > 2:
        apps_set(a[1], a[2])
    elif a[:1] == ["--chooser"] and len(a) > 1:
        chooser_command(a[1])
    elif a[:1] == ["--audio-get"]:
        audio_get()
    elif a[:1] == ["--audio-list"] and len(a) > 1:
        audio_list(a[1])
    elif a[:1] == ["--audio-set"] and len(a) > 1 and a[1].isdigit():
        run("wpctl", "set-default", a[1])
    elif a[:1] == ["--mic-mute"] and len(a) > 1:
        run("wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "1" if a[1] == "1" else "0")
    elif a[:1] == ["--power-get"]:
        power_get()
    elif a[:1] == ["--power-list"]:
        power_list()
    elif a[:1] == ["--power-set"] and len(a) > 1 and re.fullmatch(r"[\w-]+", a[1]):
        power_set(a[1])
    elif a[:1] == ["--time-get"]:
        time_get()
    elif a[:1] == ["--time-list"]:
        time_list()
    elif a[:1] == ["--time-zone"] and len(a) > 1 and re.fullmatch(r"[A-Za-z0-9_+/-]+", a[1]):
        time_zone(a[1])
    elif a[:1] == ["--time-ntp"] and len(a) > 1 and a[1] in ("0", "1"):
        time_ntp(a[1])
    elif a[:1] == ["--hostname-set"] and len(a) > 1 and len(a[1]) <= 64 and re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?", a[1]) and ".." not in a[1] and ".-" not in a[1] and "-." not in a[1]:
        hostname_set(a[1])
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
