"""Runtime dependency checks and explicit package-manager installation advice."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import platform
import shutil
import subprocess
from typing import Callable


@dataclass(frozen=True)
class Dependency:
    command: str
    package: str
    required: bool
    reason: str
    source: str = "official"  # official, copr, aur, manual


# Diagnostic tools are NOT runtime requirements and must never be added to
# required dependencies. They are reported separately with distro-accurate names.
DIAGNOSTIC_PACKAGES: dict[str, dict[str, str]] = {
    "debian": {"wmctrl": "wmctrl", "xprop": "x11-utils"},
    "fedora": {"wmctrl": "wmctrl", "xprop": "xprop"},
    "arch": {"wmctrl": "wmctrl", "xprop": "xorg-xprop"},
}

PACKAGE_MAP: dict[str, dict[str, tuple[str, str]]] = {
    "debian": {
        "ffmpeg": ("ffmpeg", "official"),
        "systemd": ("systemd", "official"),
        "ffmpegthumbnailer": ("ffmpegthumbnailer", "official"),
        "mpv": ("mpv", "official"),
        "mpvpaper": ("mpvpaper", "official"),
        "hyprland": ("hyprland", "official"),
        "gtklayershell": ("gir1.2-gtklayershell-0.1", "official"),
        "pygobject_cairo": ("python3-gi-cairo", "official"),
        "webkit": ("gir1.2-webkit-6.0", "official"),
    },
    "fedora": {
        "ffmpeg": ("ffmpeg-free", "official"),
        "systemd": ("systemd", "official"),
        "ffmpegthumbnailer": ("ffmpegthumbnailer", "official"),
        "mpv": ("mpv", "official"),
        "mpvpaper": ("mpvpaper", "copr"),
        "hyprland": ("hyprland", "official"),
        "gtklayershell": ("gtk-layer-shell", "official"),
        "pygobject_cairo": ("python3-gobject", "official"),
        "webkit": ("webkitgtk6.0", "official"),
    },
    "arch": {
        "ffmpeg": ("ffmpeg", "official"),
        "systemd": ("systemd", "official"),
        "ffmpegthumbnailer": ("ffmpegthumbnailer", "official"),
        "mpv": ("mpv", "official"),
        "mpvpaper": ("mpvpaper", "aur"),
        "hyprland": ("hyprland", "official"),
        "gtklayershell": ("gtk-layer-shell", "official"),
        "pygobject_cairo": ("python-gobject", "official"),
        "webkit": ("webkitgtk-6.0", "official"),
    },
}

DEBIAN_IDS = {"debian", "ubuntu", "linuxmint", "pop", "kali", "zorin", "elementary", "raspbian", "neon"}
FEDORA_IDS = {"fedora", "rhel", "centos", "nobara", "bazzite", "almalinux", "rocky", "ol"}
ARCH_IDS = {"arch", "manjaro", "endeavouros", "cachyos", "garuda", "arcolinux", "artix"}


def read_os_release(os_release: Path = Path("/etc/os-release")) -> dict[str, str]:
    """Parse /etc/os-release into id, id_like, version_id, pretty_name, and family."""
    values: dict[str, str] = {}
    try:
        for line in os_release.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, raw = line.partition("=")
            values[key.strip()] = raw.strip().strip('"\'')
    except OSError:
        return {"id": "", "id_like": "", "version_id": "", "pretty_name": "", "family": ""}
    os_id = values.get("ID", "").casefold()
    id_like = values.get("ID_LIKE", "").casefold()
    tokens = [os_id, *id_like.split()]
    family = ""
    for token in tokens:
        if token in DEBIAN_IDS:
            family = "debian"
            break
        if token in FEDORA_IDS:
            family = "fedora"
            break
        if token in ARCH_IDS:
            family = "arch"
            break
    return {
        "id": os_id,
        "id_like": id_like,
        "version_id": values.get("VERSION_ID", ""),
        "pretty_name": values.get("PRETTY_NAME", ""),
        "family": family,
    }


def _resolve_package(family: str, key: str) -> tuple[str, str]:
    table = PACKAGE_MAP.get(family) or PACKAGE_MAP["debian"]
    return table.get(key, (key, "official"))


def _desktop(environ: dict[str, str]) -> tuple[str, str]:
    desktops = (environ.get("XDG_CURRENT_DESKTOP", "") + ":" +
                environ.get("XDG_SESSION_DESKTOP", "") + ":" +
                environ.get("DESKTOP_SESSION", "")).casefold()
    session = environ.get("XDG_SESSION_TYPE", "").casefold()
    if not session:
        if environ.get("WAYLAND_DISPLAY"):
            session = "wayland"
        elif environ.get("DISPLAY"):
            session = "x11"
    if "hyprland" in desktops or environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return "hyprland", session or "wayland"
    if "plasma" in desktops or "kde" in desktops:
        return "plasma", session
    if "gnome" in desktops:
        return "gnome", session
    if "xfce" in desktops:
        return "xfce", session
    for wlroots in ("sway", "niri", "wayfire", "river", "labwc", "hikari"):
        if wlroots in desktops:
            return wlroots, session or "wayland"
    if environ.get("SWAYSOCK"):
        return "sway", session or "wayland"
    if environ.get("NIRI_SOCKET"):
        return "niri", session or "wayland"
    return "other", session


def inspect_webkit_availability() -> dict:
    """Check WebKitGTK 6.0 availability via Python GI and classify any failure."""
    try:
        import gi
    except ImportError as error:
        return {
            "available": False,
            "status": "load_error",
            "detail": "PyGObject (gi) est absent ou impossible à importer.",
            "error": str(error),
        }
    try:
        gi.require_version("WebKit", "6.0")
    except ValueError as error:
        message = str(error)
        lowered = message.casefold()
        if "already loaded" in lowered or "version" in lowered and "not available" not in lowered:
            return {
                "available": False,
                "status": "incompatible",
                "detail": "Une version incompatible de WebKit est déjà chargée (WebKit 6.0 requis).",
                "error": message,
            }
        return {
            "available": False,
            "status": "missing",
            "detail": "WebKitGTK 6.0 est absent : le navigateur intégré est désactivé.",
            "error": message,
        }
    try:
        from gi.repository import WebKit
    except Exception as error:
        return {
            "available": False,
            "status": "load_error",
            "detail": "WebKitGTK 6.0 est présent mais impossible à charger.",
            "error": str(error),
        }
    if not hasattr(WebKit, "WebView"):
        return {
            "available": False,
            "status": "incompatible",
            "detail": "Le module WebKit chargé est incompatible (WebView absent).",
            "error": "WebKit.WebView missing",
        }
    return {
        "available": True,
        "status": "available",
        "detail": "WebKitGTK 6.0 disponible (navigateur intégré actif).",
        "error": None,
    }


def inspect_dependencies(*, environ: dict[str, str] | None = None,
                         which: Callable[[str], str | None] = shutil.which,
                         os_release: Path = Path("/etc/os-release"),
                         webkit_probe: Callable[[], dict] | None = None) -> dict:
    """Return missing runtime capabilities without running any installer."""
    env = os.environ if environ is None else environ
    desktop, session = _desktop(env)
    release_info = read_os_release(os_release)
    family = release_info["family"]

    def dep(command: str, key: str, required: bool, reason: str) -> Dependency:
        package, source = _resolve_package(family, key)
        if family == "fedora" and key == "ffmpeg":
            reason = f"{reason} (ffmpeg-free officiel ; RPM Fusion ffmpeg pour codecs propriétaires)"
        elif family == "fedora" and source == "copr":
            reason = f"{reason} (non inclus dans les dépôts Fedora de base — COPR ou compilation)"
        elif family == "arch" and source == "aur":
            reason = f"{reason} (paquet AUR — non inclus dans les dépôts officiels pacman)"
        return Dependency(command, package, required, reason, source)

    required = [
        dep("ffmpeg", "ffmpeg", True, "conversion et optimisation des médias"),
        dep("ffprobe", "ffmpeg", True, "analyse des médias"),
        dep("systemctl", "systemd", True, "contrôle du service utilisateur"),
        dep("systemd-run", "systemd", True, "lancement isolé des moteurs"),
    ]
    optional = [dep("ffmpegthumbnailer", "ffmpegthumbnailer", False,
                    "miniatures vidéo")]
    if desktop == "hyprland":
        required.extend((
            dep("mpvpaper", "mpvpaper", True, "fonds d’écran animés Hyprland"),
            dep("hyprctl", "hyprland", True, "détection et suivi des écrans"),
        ))
    elif desktop == "gnome" or (session == "x11" and desktop in {"plasma", "xfce", "other"}):
        required.append(dep("mpv", "mpv", True,
                            "lecture des fonds animés GNOME ou X11 par écran"))
    available = [item for item in required + optional if which(item.command)]
    missing_required = [item for item in required if not which(item.command)]
    missing_optional = [item for item in optional if not which(item.command)]

    webkit_pkg, webkit_source = _resolve_package(family, "webkit")
    webkit_raw = (webkit_probe or inspect_webkit_availability)()
    webkit_info = {
        "available": bool(webkit_raw.get("available")),
        "status": str(webkit_raw.get("status") or ("available" if webkit_raw.get("available") else "missing")),
        "package": webkit_pkg,
        "source": webkit_source,
        "detail": str(webkit_raw.get("detail") or ""),
        "error": webkit_raw.get("error"),
    }
    if webkit_info["available"]:
        available.append(Dependency("webkitgtk-6.0", webkit_pkg, False, "navigateur intégré", webkit_source))
    else:
        missing_optional.append(
            Dependency(
                "webkitgtk-6.0",
                webkit_pkg,
                False,
                f"navigateur intégré ({webkit_info['detail'] or webkit_info['status']})",
                webkit_source,
            )
        )

    manager = None
    manager_path = None
    if family == "debian" and which("apt-get"):
        manager, manager_path = "apt-get", which("apt-get")
    elif family == "fedora":
        dnf_path = which("dnf") or which("dnf5")
        if dnf_path:
            manager, manager_path = Path(dnf_path).name, dnf_path
    elif family == "arch" and which("pacman"):
        manager, manager_path = "pacman", which("pacman")
    polkit_available = bool(which("pkexec"))

    diag_map = DIAGNOSTIC_PACKAGES.get(family, {})
    diagnostic_tools = {
        cmd: {
            "available": bool(which(cmd)),
            "package": diag_map.get(cmd),
            "required": False,
        }
        for cmd in ("wmctrl", "xprop")
    }
    external_packages = [
        item.__dict__ for item in missing_required + missing_optional
        if item.source != "official"
    ]

    return {
        "desktop": desktop,
        "session": session,
        "distro_id": release_info["id"],
        "distro_family": family,
        "distro_version": release_info["version_id"],
        "distro_name": release_info["pretty_name"],
        "architecture": platform.machine(),
        "available": [item.command for item in available],
        "missing_required": [item.__dict__ for item in missing_required],
        "missing_optional": [item.__dict__ for item in missing_optional],
        "webkit": webkit_info,
        "external_packages": external_packages,
        "diagnostic_tools": diagnostic_tools,
        "package_manager": manager,
        "package_manager_path": manager_path,
        "installable": manager is not None and polkit_available,
        "recommended_install_command": manager,
    }


def install_command(diagnostics: dict, *, include_optional: bool = False) -> list[str]:
    """Build an argv-only, user-authorized package installation command."""
    manager = diagnostics.get("package_manager")
    executable = diagnostics.get("package_manager_path")
    if not diagnostics.get("installable") or not manager or not executable:
        raise ValueError("Aucun gestionnaire de paquets pris en charge avec Polkit n’est disponible.")
    dependencies = list(diagnostics.get("missing_required", ()))
    if include_optional:
        dependencies.extend(diagnostics.get("missing_optional", ()))
    # Exclude non-official packages (e.g. COPR / AUR) so we never feed
    # unavailable package names to apt-get, dnf, dnf5, or pacman.
    packages = list(dict.fromkeys(
        item["package"] for item in dependencies
        if item.get("source", "official") == "official"
    ))
    if not packages:
        return []
    pkexec = shutil.which("pkexec")
    if not pkexec:
        raise ValueError("pkexec (Polkit) est absent; aucune élévation silencieuse n’est autorisée.")
    if manager == "apt-get":
        args = [executable, "install", "--no-install-recommends", "-y", "--", *packages]
    elif manager in {"dnf", "dnf5"}:
        args = [executable, "install", "-y", "--", *packages]
    elif manager == "pacman":
        args = [executable, "-S", "--needed", "--noconfirm", "--", *packages]
    else:
        raise ValueError("Gestionnaire de paquets non pris en charge.")
    return [pkexec, *args]


def run_install(command: list[str], *, runner: Callable = subprocess.run) -> str:
    """Run only a previously confirmed package-manager command."""
    if not command or Path(command[0]).name != "pkexec":
        raise ValueError("L’installation doit passer par la confirmation Polkit.")
    result = runner(command, capture_output=True, text=True, timeout=900, check=False)
    if result.returncode:
        detail = (result.stderr or result.stdout or "installation refusée ou échouée").strip()
        raise RuntimeError(detail[-2000:])
    return result.stdout.strip()
