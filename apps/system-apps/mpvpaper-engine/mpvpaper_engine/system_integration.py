"""Modular Linux system integrations for Lockscreen and Screensaver.

Separates adapters for Hyprland, GNOME, KDE, and provides clean failure
for unsupported desktop environments without assuming a single implementation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any, Callable


GNOME_EXTENSION_UUID = "mpvpaper-engine-bg@kebemouhamet08.github.io"
PLASMA_WALLPAPER_PLUGIN_ID = "io.github.kebemouhamet08.mpvpaper"
WLROOTS_DESKTOPS = ("sway", "niri", "wayfire", "river", "labwc", "hikari")


class SystemIntegrationError(RuntimeError):
    pass


class UnsupportedEnvironmentError(SystemIntegrationError):
    pass


def gnome_extension_dir(home: Path | None = None) -> Path:
    base = Path(home) if home is not None else Path.home()
    return base / ".local" / "share" / "gnome-shell" / "extensions" / GNOME_EXTENSION_UUID


def is_gnome_extension_installed(home: Path | None = None) -> bool:
    candidates = [
        gnome_extension_dir(home) / "extension.js",
        Path("/usr/share/gnome-shell/extensions") / GNOME_EXTENSION_UUID / "extension.js",
    ]
    return any(path.is_file() for path in candidates)


def is_gnome_extension_enabled(
    runner: Callable = subprocess.run,
    which: Callable[[str], str | None] | None = None,
) -> bool:
    _which = which if which is not None else shutil.which
    gnome_extensions = _which("gnome-extensions")
    if gnome_extensions:
        try:
            res = runner(
                [gnome_extensions, "info", GNOME_EXTENSION_UUID],
                capture_output=True, text=True, timeout=3, check=False,
            )
            if res.returncode != 0:
                return False
            for line in res.stdout.splitlines():
                lower = line.strip().lower()
                if lower.startswith(("state:", "état:", "enabled:")):
                    return "enabled" in lower or "active" in lower or "yes" in lower or "oui" in lower
            return False
        except (OSError, subprocess.TimeoutExpired):
            return False
    gsettings = _which("gsettings")
    if gsettings:
        try:
            disabled_res = runner(
                [gsettings, "get", "org.gnome.shell", "disable-user-extensions"],
                capture_output=True, text=True, timeout=3, check=False,
            )
            if disabled_res.returncode == 0 and disabled_res.stdout.strip().lower() == "true":
                return False
            res = runner(
                [gsettings, "get", "org.gnome.shell", "enabled-extensions"],
                capture_output=True, text=True, timeout=3, check=False,
            )
            if res.returncode == 0 and GNOME_EXTENSION_UUID in res.stdout:
                return True
        except (OSError, subprocess.TimeoutExpired):
            pass
    return False


def plasma_plugin_dir(home: Path | None = None) -> Path:
    base = Path(home) if home is not None else Path.home()
    return base / ".local" / "share" / "plasma" / "wallpapers" / PLASMA_WALLPAPER_PLUGIN_ID


def is_plasma_plugin_installed(home: Path | None = None) -> bool:
    candidates = [
        plasma_plugin_dir(home) / "metadata.json",
        Path("/usr/share/plasma/wallpapers") / PLASMA_WALLPAPER_PLUGIN_ID / "metadata.json",
    ]
    return any(path.is_file() for path in candidates)


def install_desktop_integrations(
    source_root: Path | None = None,
    *,
    home: Path | None = None,
    runner: Callable = subprocess.run,
    which: Callable[[str], str | None] | None = None,
) -> dict[str, Any]:
    """Install bundled GNOME Shell extension and KDE Plasma 6 wallpaper plugin."""
    root = Path(source_root) if source_root is not None else Path(__file__).resolve().parents[1] / "integrations"
    _which = which if which is not None else shutil.which
    summary: dict[str, Any] = {"gnome_extension": False, "gnome_enabled": False, "plasma_plugin": False}

    gnome_src = root / "gnome-shell" / GNOME_EXTENSION_UUID
    if gnome_src.is_dir():
        dest = gnome_extension_dir(home)
        shutil.copytree(gnome_src, dest, dirs_exist_ok=True)
        summary["gnome_extension"] = True
        gnome_extensions = _which("gnome-extensions")
        if gnome_extensions:
            try:
                res = runner(
                    [gnome_extensions, "enable", GNOME_EXTENSION_UUID],
                    capture_output=True, text=True, timeout=5, check=False,
                )
                summary["gnome_enabled"] = res.returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                pass

    plasma_src = root / "plasma" / PLASMA_WALLPAPER_PLUGIN_ID
    if plasma_src.is_dir():
        dest = plasma_plugin_dir(home)
        shutil.copytree(plasma_src, dest, dirs_exist_ok=True)
        summary["plasma_plugin"] = True
    return summary


@dataclass(frozen=True)
class DesktopEnvironmentInfo:
    desktop: str
    session_type: str  # wayland, x11, unknown
    lock_supported: bool
    screensaver_supported: bool
    detected_lock_tool: str | None
    detected_idle_tool: str | None
    details: str
    compositor: str = "unknown"
    video_backend: str = "unsupported"  # mpvpaper, plasma_plugin, gnome_wayland, x11_mpv, unsupported
    supports_layer_shell: bool = False
    supports_video_wallpaper: bool = False
    extension_installed: bool = False
    extension_enabled: bool = False
    plasma_plugin_installed: bool = False


def _infer_session_type(env: dict[str, str]) -> str:
    raw = env.get("XDG_SESSION_TYPE", "").strip().lower()
    if raw in {"wayland", "x11"}:
        return raw
    if env.get("WAYLAND_DISPLAY"):
        return "wayland"
    if env.get("DISPLAY"):
        return "x11"
    return raw or "unknown"


def detect_environment(
    environ: dict[str, str] | None = None,
    which: Callable[[str], str | None] | None = None,
    runner: Callable = subprocess.run,
    home: Path | None = None,
) -> DesktopEnvironmentInfo:
    env = environ if environ is not None else os.environ
    _which = which if which is not None else shutil.which

    xdg_desktop = env.get("XDG_CURRENT_DESKTOP", "").strip().lower()
    desktops = [d.strip() for d in xdg_desktop.split(":") if d.strip()]
    session_type = _infer_session_type(env)

    hyprlock = _which("hyprlock")
    hypridle = _which("hypridle")
    gsettings = _which("gsettings")
    kwriteconfig = _which("kwriteconfig6") or _which("kwriteconfig5")
    swaylock = _which("swaylock")
    loginctl = _which("loginctl")
    mpvpaper = _which("mpvpaper")
    mpv = _which("mpv")
    qdbus = _which("qdbus6") or _which("qdbus")

    is_hyprland = any("hyprland" in d for d in desktops) or bool(env.get("HYPRLAND_INSTANCE_SIGNATURE"))
    matched_wlroots = next((w for w in WLROOTS_DESKTOPS if any(w in d for d in desktops)), None)
    if matched_wlroots is None and env.get("SWAYSOCK"):
        matched_wlroots = "sway"
    elif matched_wlroots is None and env.get("NIRI_SOCKET"):
        matched_wlroots = "niri"
    is_gnome = any("gnome" in d for d in desktops)
    is_kde = any("kde" in d or "plasma" in d for d in desktops)

    if is_hyprland:
        lock_tool = hyprlock or swaylock or loginctl
        idle_tool = hypridle
        return DesktopEnvironmentInfo(
            desktop="Hyprland",
            session_type="wayland",
            lock_supported=bool(lock_tool),
            screensaver_supported=bool(idle_tool),
            detected_lock_tool="hyprlock" if hyprlock else ("swaylock" if swaylock else ("loginctl" if loginctl else None)),
            detected_idle_tool="hypridle" if hypridle else None,
            details="Hyprland Wayland Compositor (hyprlock / hypridle)",
            compositor="hyprland",
            video_backend="mpvpaper" if mpvpaper else "unsupported",
            supports_layer_shell=True,
            supports_video_wallpaper=bool(mpvpaper),
        )

    if matched_wlroots:
        lock_tool = swaylock or loginctl
        return DesktopEnvironmentInfo(
            desktop=matched_wlroots.capitalize(),
            session_type="wayland",
            lock_supported=bool(lock_tool),
            screensaver_supported=bool(_which("swayidle")),
            detected_lock_tool="swaylock" if swaylock else ("loginctl" if loginctl else None),
            detected_idle_tool="swayidle" if _which("swayidle") else None,
            details=f"{matched_wlroots.capitalize()} wlroots compositor (wlr-layer-shell)",
            compositor=matched_wlroots,
            video_backend="mpvpaper" if mpvpaper else "unsupported",
            supports_layer_shell=True,
            supports_video_wallpaper=bool(mpvpaper),
        )

    if is_gnome:
        ext_installed = is_gnome_extension_installed(home)
        ext_enabled = is_gnome_extension_enabled(runner=runner, which=_which) if ext_installed else False
        if session_type == "x11":
            backend = "x11_mpv" if mpv else "unsupported"
            supports_video = bool(mpv)
        else:
            backend = "gnome_wayland"
            supports_video = True
        return DesktopEnvironmentInfo(
            desktop="GNOME",
            session_type=session_type,
            lock_supported=bool(gsettings),
            screensaver_supported=bool(gsettings),
            detected_lock_tool="gsettings (org.gnome.desktop.screensaver)" if gsettings else None,
            detected_idle_tool="gsettings (org.gnome.desktop.session idle-delay)" if gsettings else None,
            details="GNOME Desktop Environment",
            compositor="mutter",
            video_backend=backend,
            supports_layer_shell=False,
            supports_video_wallpaper=supports_video,
            extension_installed=ext_installed,
            extension_enabled=ext_enabled,
        )

    if is_kde:
        plugin_installed = is_plasma_plugin_installed(home)
        layer_shell = session_type == "wayland"
        if plugin_installed and qdbus:
            backend = "plasma_plugin"
            supports_video = True
        elif layer_shell and mpvpaper:
            backend = "mpvpaper"
            supports_video = True
        elif session_type == "x11" and mpv:
            backend = "x11_mpv"
            supports_video = True
        else:
            backend = "unsupported"
            supports_video = False
        return DesktopEnvironmentInfo(
            desktop="KDE Plasma",
            session_type=session_type,
            lock_supported=bool(kwriteconfig or loginctl),
            screensaver_supported=bool(kwriteconfig),
            detected_lock_tool="kscreenlocker" if kwriteconfig else ("loginctl" if loginctl else None),
            detected_idle_tool="kscreenlocker_greet" if kwriteconfig else None,
            details="KDE Plasma Desktop",
            compositor="kwin",
            video_backend=backend,
            supports_layer_shell=layer_shell,
            supports_video_wallpaper=supports_video,
            plasma_plugin_installed=plugin_installed,
        )

    # Fallback / other
    generic_lock = swaylock or hyprlock or loginctl
    if session_type == "x11" and mpv:
        backend = "x11_mpv"
        compositor = "x11"
        supports_video = True
    else:
        backend = "unsupported"
        compositor = "unknown"
        supports_video = False
    return DesktopEnvironmentInfo(
        desktop=xdg_desktop or "Generic Linux",
        session_type=session_type,
        lock_supported=bool(generic_lock),
        screensaver_supported=False,
        detected_lock_tool="swaylock" if swaylock else ("loginctl" if loginctl else None),
        detected_idle_tool=None,
        details="Environnement Linux générique ou non documenté",
        compositor=compositor,
        video_backend=backend,
        supports_layer_shell=False,
        supports_video_wallpaper=supports_video,
    )


class BaseSystemAdapter:
    def __init__(self, runner: Callable = subprocess.run):
        self.runner = runner

    def get_capabilities(self) -> dict[str, Any]:
        raise NotImplementedError

    def apply_lockscreen(self, wallpaper_path: str, preview_only: bool = False) -> dict[str, Any]:
        raise NotImplementedError

    def apply_screensaver(self, wallpaper_path: str | None, idle_delay_seconds: int = 300, preview_only: bool = False) -> dict[str, Any]:
        raise NotImplementedError


class HyprlandAdapter(BaseSystemAdapter):
    """Hyprland integration using hyprlock and hypridle configuration."""

    def __init__(self, runner: Callable = subprocess.run, config_dir: Path | None = None):
        super().__init__(runner)
        self.config_dir = config_dir or (Path.home() / ".config" / "hypr")

    def get_capabilities(self) -> dict[str, Any]:
        return {
            "desktop": "Hyprland",
            "lockscreen": {
                "supported": True,
                "tool": "hyprlock",
                "custom_wallpaper": True,
                "preview_supported": True,
            },
            "screensaver": {
                "supported": True,
                "tool": "hypridle",
                "idle_delay_adjustable": True,
                "preview_supported": True,
            },
        }

    @staticmethod
    def _render_hyprlock_config(target: Path) -> str:
        return f"""# Généré par MPVpaper Hub pour hyprlock
background {{
    monitor =
    path = {target.resolve()}
    blur_passes = 1
    blur_size = 5
}}

input-field {{
    monitor =
    size = 200, 50
    outline_thickness = 3
    dots_size = 0.33
    fade_on_empty = false
}}
"""

    def _ensure_source_entry(self, entry_name: str, included_file: Path) -> None:
        entry_file = self.config_dir / entry_name
        if not entry_file.exists():
            entry_file.write_text(f"source = {included_file}\n", encoding="utf-8")

    def apply_lockscreen(self, wallpaper_path: str, preview_only: bool = False) -> dict[str, Any]:
        target = Path(wallpaper_path)
        if not target.exists():
            raise FileNotFoundError(f"Fichier de fond introuvable : {wallpaper_path}")

        rendered_config = self._render_hyprlock_config(target)
        if preview_only:
            return {
                "ok": True,
                "preview_only": True,
                "adapter": "Hyprland",
                "target_wallpaper": str(target.resolve()),
                "generated_config": rendered_config,
            }

        target_file = self.config_dir / "hyprlock-mpvpaper.conf"
        target_file.parent.mkdir(parents=True, exist_ok=True)
        target_file.write_text(rendered_config, encoding="utf-8")
        self._ensure_source_entry("hyprlock.conf", target_file)

        return {
            "ok": True,
            "preview_only": False,
            "adapter": "Hyprland",
            "configured_file": str(target_file),
            "target_wallpaper": str(target.resolve()),
        }

    def apply_screensaver(self, wallpaper_path: str | None, idle_delay_seconds: int = 300, preview_only: bool = False) -> dict[str, Any]:
        if idle_delay_seconds <= 0:
            raise ValueError("Le délai d'inactivité doit être positif.")

        screensaver_lock_file = self.config_dir / "hyprlock-screensaver-mpvpaper.conf"
        lock_cmd = (
            f"pidof hyprlock || hyprlock -c {screensaver_lock_file}"
            if wallpaper_path
            else "pidof hyprlock || hyprlock"
        )
        rendered_config = f"""# Configuration hypridle générée par MPVpaper Hub
general {{
    lock_cmd = {lock_cmd}
    before_sleep_cmd = loginctl lock-session
}}

listener {{
    timeout = {idle_delay_seconds}
    on-timeout = hyprctl dispatch dpms off
    on-resume = hyprctl dispatch dpms on
}}
"""
        if preview_only:
            return {
                "ok": True,
                "preview_only": True,
                "adapter": "Hyprland",
                "idle_delay_seconds": idle_delay_seconds,
                "wallpaper": wallpaper_path,
                "generated_config": rendered_config,
            }

        target_file = self.config_dir / "hypridle-mpvpaper.conf"
        target_file.parent.mkdir(parents=True, exist_ok=True)
        if wallpaper_path:
            wall_target = Path(wallpaper_path)
            if not wall_target.exists():
                raise FileNotFoundError(f"Fichier de fond introuvable : {wallpaper_path}")
            screensaver_lock_file.write_text(
                self._render_hyprlock_config(wall_target), encoding="utf-8"
            )
        target_file.write_text(rendered_config, encoding="utf-8")
        self._ensure_source_entry("hypridle.conf", target_file)

        return {
            "ok": True,
            "preview_only": False,
            "adapter": "Hyprland",
            "configured_file": str(target_file),
            "idle_delay_seconds": idle_delay_seconds,
            "target_wallpaper": str(Path(wallpaper_path).resolve()) if wallpaper_path else None,
        }


class GnomeAdapter(BaseSystemAdapter):
    """GNOME integration using gsettings."""

    def get_capabilities(self) -> dict[str, Any]:
        return {
            "desktop": "GNOME",
            "lockscreen": {
                "supported": True,
                "tool": "gsettings org.gnome.desktop.screensaver",
                "custom_wallpaper": True,
                "preview_supported": True,
            },
            "screensaver": {
                "supported": True,
                "tool": "gsettings org.gnome.desktop.session",
                "idle_delay_adjustable": True,
                "preview_supported": True,
            },
        }

    def apply_lockscreen(self, wallpaper_path: str, preview_only: bool = False) -> dict[str, Any]:
        target = Path(wallpaper_path)
        if not target.exists():
            raise FileNotFoundError(f"Fichier de fond introuvable : {wallpaper_path}")

        uri = target.resolve().as_uri()
        cmd = ["gsettings", "set", "org.gnome.desktop.screensaver", "picture-uri", uri]

        if preview_only:
            return {"ok": True, "preview_only": True, "adapter": "GNOME", "command": cmd, "uri": uri}

        res = self.runner(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise SystemIntegrationError(f"Échec gsettings lockscreen : {res.stderr.strip()}")

        return {"ok": True, "preview_only": False, "adapter": "GNOME", "uri": uri}

    def apply_screensaver(self, wallpaper_path: str | None, idle_delay_seconds: int = 300, preview_only: bool = False) -> dict[str, Any]:
        if idle_delay_seconds <= 0:
            raise ValueError("Le délai d'inactivité doit être positif.")

        cmd = ["gsettings", "set", "org.gnome.desktop.session", "idle-delay", str(idle_delay_seconds)]

        if preview_only:
            return {"ok": True, "preview_only": True, "adapter": "GNOME", "command": cmd, "idle_delay": idle_delay_seconds}

        res = self.runner(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise SystemIntegrationError(f"Échec gsettings idle-delay : {res.stderr.strip()}")

        return {"ok": True, "preview_only": False, "adapter": "GNOME", "idle_delay": idle_delay_seconds}

    def apply_desktop(self, wallpaper_path: str, preview_only: bool = False) -> dict[str, Any]:
        target = Path(wallpaper_path)
        if not target.exists():
            raise FileNotFoundError(f"Fichier de fond introuvable : {wallpaper_path}")
        uri = target.resolve().as_uri()
        cmds = [
            ["gsettings", "set", "org.gnome.desktop.background", "picture-uri", uri],
            ["gsettings", "set", "org.gnome.desktop.background", "picture-uri-dark", uri],
        ]
        if preview_only:
            return {"ok": True, "preview_only": True, "adapter": "GNOME", "commands": cmds, "uri": uri}
        for cmd in cmds:
            res = self.runner(cmd, capture_output=True, text=True, check=False)
            if res.returncode != 0:
                raise SystemIntegrationError(f"Échec gsettings background : {res.stderr.strip()}")
        return {"ok": True, "preview_only": False, "adapter": "GNOME", "uri": uri}


class KdeAdapter(BaseSystemAdapter):
    """KDE Plasma integration."""

    def get_capabilities(self) -> dict[str, Any]:
        return {
            "desktop": "KDE Plasma",
            "lockscreen": {
                "supported": True,
                "tool": "kscreenlockerrc",
                "custom_wallpaper": True,
                "preview_supported": True,
            },
            "screensaver": {
                "supported": True,
                "tool": "kscreenlockerrc Timeout",
                "idle_delay_adjustable": True,
                "preview_supported": True,
            },
        }

    def apply_lockscreen(self, wallpaper_path: str, preview_only: bool = False) -> dict[str, Any]:
        target = Path(wallpaper_path)
        if not target.exists():
            raise FileNotFoundError(f"Fichier de fond introuvable : {wallpaper_path}")

        bin_name = "kwriteconfig6" if shutil.which("kwriteconfig6") else "kwriteconfig5"
        cmd = [bin_name, "--file", "kscreenlockerrc", "--group", "Greeter", "--group", "Wallpaper", "--group", "org.kde.image", "--group", "General", "--key", "Image", str(target.resolve())]

        if preview_only:
            return {"ok": True, "preview_only": True, "adapter": "KDE Plasma", "command": cmd}

        res = self.runner(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise SystemIntegrationError(f"Échec configuration KDE lockscreen : {res.stderr.strip()}")

        return {"ok": True, "preview_only": False, "adapter": "KDE Plasma", "path": str(target.resolve())}

    def apply_screensaver(self, wallpaper_path: str | None, idle_delay_seconds: int = 300, preview_only: bool = False) -> dict[str, Any]:
        minutes = max(1, idle_delay_seconds // 60)
        bin_name = "kwriteconfig6" if shutil.which("kwriteconfig6") else "kwriteconfig5"
        cmd = [bin_name, "--file", "kscreenlockerrc", "--group", "Daemon", "--key", "Timeout", str(minutes)]

        if preview_only:
            return {"ok": True, "preview_only": True, "adapter": "KDE Plasma", "command": cmd, "minutes": minutes}

        res = self.runner(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise SystemIntegrationError(f"Échec configuration KDE screensaver : {res.stderr.strip()}")

        return {"ok": True, "preview_only": False, "adapter": "KDE Plasma", "minutes": minutes}

    def apply_desktop(self, wallpaper_path: str, preview_only: bool = False) -> dict[str, Any]:
        target = Path(wallpaper_path)
        if not target.exists():
            raise FileNotFoundError(f"Fichier de fond introuvable : {wallpaper_path}")
        resolved = str(target.resolve())
        if shutil.which("plasma-apply-wallpaperimage"):
            cmd = ["plasma-apply-wallpaperimage", resolved]
        else:
            qdbus = shutil.which("qdbus6") or shutil.which("qdbus") or "qdbus"
            script = (
                "var allDesktops = desktops();"
                "for (i=0;i<allDesktops.length;i++) {"
                "d = allDesktops[i];"
                "d.wallpaperPlugin = 'org.kde.image';"
                "d.currentConfigGroup = Array('Wallpaper', 'org.kde.image', 'General');"
                f"d.writeConfig('Image', 'file://{resolved}');"
                "}"
            )
            cmd = [qdbus, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", script]
        if preview_only:
            return {"ok": True, "preview_only": True, "adapter": "KDE Plasma", "command": cmd, "path": resolved}
        res = self.runner(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise SystemIntegrationError(f"Échec configuration KDE bureau : {res.stderr.strip()}")
        return {"ok": True, "preview_only": False, "adapter": "KDE Plasma", "path": resolved}


class UnsupportedAdapter(BaseSystemAdapter):
    """Fallback adapter that cleanly reports unsupported status."""

    def __init__(self, desktop_name: str):
        super().__init__()
        self.desktop_name = desktop_name

    def get_capabilities(self) -> dict[str, Any]:
        return {
            "desktop": self.desktop_name,
            "lockscreen": {
                "supported": False,
                "reason": f"Gestionnaire de verrouillage non géré pour l'environnement '{self.desktop_name}'.",
                "preview_supported": False,
            },
            "screensaver": {
                "supported": False,
                "reason": f"Gestionnaire d'inactivité non géré pour l'environnement '{self.desktop_name}'.",
                "preview_supported": False,
            },
        }

    def apply_lockscreen(self, wallpaper_path: str, preview_only: bool = False) -> dict[str, Any]:
        raise UnsupportedEnvironmentError(
            f"L'environnement de bureau '{self.desktop_name}' ne permet pas la configuration automatisée du verrouillage."
        )

    def apply_screensaver(self, wallpaper_path: str | None, idle_delay_seconds: int = 300, preview_only: bool = False) -> dict[str, Any]:
        raise UnsupportedEnvironmentError(
            f"L'environnement de bureau '{self.desktop_name}' ne permet pas la configuration automatisée de l'écran de veille."
        )


def get_adapter(environ: dict[str, str] | None = None, runner: Callable = subprocess.run) -> BaseSystemAdapter:
    info = detect_environment(environ)
    if info.desktop == "Hyprland":
        return HyprlandAdapter(runner=runner)
    if info.desktop == "GNOME":
        return GnomeAdapter(runner=runner)
    if info.desktop == "KDE Plasma":
        return KdeAdapter(runner=runner)
    return UnsupportedAdapter(desktop_name=info.desktop)
