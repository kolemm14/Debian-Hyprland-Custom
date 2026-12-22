"""Desktop integration detection and adapters for the engine's release targets."""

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


def _parse_gnome_extension_info(stdout: str) -> bool:
    """Parse `gnome-extensions info` without substring false positives."""
    positive = {"enabled", "active", "yes", "oui", "true", "activé", "activée", "actif"}
    negative = {"disabled", "inactive", "no", "non", "false", "désactivé", "désactivée", "inactif", "error", "out_of_date"}
    state_seen = None
    for line in stdout.splitlines():
        lower = line.strip().lower()
        if not lower.startswith(("state:", "état:", "enabled:")):
            continue
        _, _, raw_value = lower.partition(":")
        value = raw_value.strip().strip(".,;").split()[0] if raw_value.strip() else ""
        if value in negative:
            return False
        if value in positive:
            state_seen = True
    return bool(state_seen)


def is_gnome_extension_enabled(
    runner: Callable = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    uuid: str = GNOME_EXTENSION_UUID,
) -> bool:
    _which = which if which is not None else shutil.which
    gnome_extensions = _which("gnome-extensions")
    if gnome_extensions:
        try:
            res = runner(
                [gnome_extensions, "info", uuid],
                capture_output=True, text=True, timeout=3, check=False,
            )
            if res.returncode != 0:
                return False
            return _parse_gnome_extension_info(res.stdout)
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
            if res.returncode == 0 and uuid in res.stdout:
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
    enable: bool = False,
) -> dict[str, Any]:
    """Install Engine's GNOME Shell bridge without overwriting user files."""
    import json
    import tempfile

    source_base = (Path(source_root) if source_root is not None else
                   Path(__file__).resolve().parents[1] / "integrations")
    source = source_base / "gnome-shell" / GNOME_EXTENSION_UUID
    metadata = source / "metadata.json"
    if not metadata.is_file() or not (source / "extension.js").is_file():
        raise UnsupportedEnvironmentError(f"Intégration GNOME Engine introuvable : {source}")
    try:
        source_metadata = json.loads(metadata.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise UnsupportedEnvironmentError(f"Métadonnées GNOME Engine invalides : {error}") from error
    if source_metadata.get("uuid") != GNOME_EXTENSION_UUID:
        raise UnsupportedEnvironmentError("UUID de l’extension GNOME Engine inattendu")

    target = gnome_extension_dir(home)
    installed = target.is_dir()
    if installed:
        try:
            target_metadata = json.loads((target / "metadata.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise UnsupportedEnvironmentError(
                f"Le dossier d’extension existant n’est pas modifiable automatiquement : {error}"
            ) from error
        if target_metadata.get("uuid") != GNOME_EXTENSION_UUID:
            raise UnsupportedEnvironmentError("Le dossier cible appartient à une extension différente")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="mpvpaper-gnome-", dir=target.parent) as staging:
            staged_extension = Path(staging) / GNOME_EXTENSION_UUID
            shutil.copytree(source, staged_extension)
            os.replace(staged_extension, target)

    enabled = is_gnome_extension_enabled(runner=runner, which=which) if installed else False
    if enable and not enabled:
        _which = which if which is not None else shutil.which
        executable = _which("gnome-extensions")
        if not executable:
            raise UnsupportedEnvironmentError(
                "gnome-extensions est absent; l’intégration est copiée mais doit être activée depuis GNOME Extensions."
            )
        try:
            result = runner([executable, "enable", GNOME_EXTENSION_UUID],
                            capture_output=True, text=True, timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise UnsupportedEnvironmentError(f"Activation de l’extension impossible : {error}") from error
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "échec de gnome-extensions").strip()
            raise UnsupportedEnvironmentError(f"Activation de l’extension impossible : {detail}")
        enabled = is_gnome_extension_enabled(runner=runner, which=which)
    return {"installed": True, "enabled": enabled, "path": str(target),
            "requires_shell_reload": not enabled}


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
    video_backend: str = "unsupported"  # mpvpaper, walpe, plasma_plugin, gnome_wayland, x11_mpv, unsupported
    supports_layer_shell: bool = False
    supports_video_wallpaper: bool = False
    extension_installed: bool = False
    extension_enabled: bool = False
    plasma_plugin_installed: bool = False
    walpe_installed: bool = False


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
    walpe_available = bool(_which("walpe-ctl") and _which("walpe-daemon"))
    qdbus = _which("qdbus6") or _which("qdbus")

    is_hyprland = any("hyprland" in d for d in desktops) or bool(env.get("HYPRLAND_INSTANCE_SIGNATURE"))
    matched_wlroots = next((w for w in WLROOTS_DESKTOPS if any(w in d for d in desktops)), None)
    if matched_wlroots is None and env.get("SWAYSOCK"):
        matched_wlroots = "sway"
    elif matched_wlroots is None and env.get("NIRI_SOCKET"):
        matched_wlroots = "niri"
    is_gnome = any("gnome" in d for d in desktops)
    is_kde = any("kde" in d or "plasma" in d for d in desktops)
    is_xfce = any("xfce" in d for d in desktops)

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
            walpe_installed=walpe_available,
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
            video_backend="walpe" if walpe_available else "unsupported",
            supports_layer_shell=True,
            supports_video_wallpaper=walpe_available,
            walpe_installed=walpe_available,
        )

    if is_gnome:
        ext_installed = is_gnome_extension_installed(home)
        ext_enabled = is_gnome_extension_enabled(runner=runner, which=_which) if ext_installed else False
        backend = ("gnome_wayland" if session_type == "wayland" and ext_enabled and mpv else
                   "x11_mpv" if session_type == "x11" and mpv else "unsupported")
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
            supports_video_wallpaper=backend != "unsupported",
            extension_installed=ext_installed,
            extension_enabled=ext_enabled,
            walpe_installed=walpe_available,
        )

    if is_kde:
        plugin_installed = is_plasma_plugin_installed(home)
        layer_shell = session_type == "wayland"
        if plugin_installed and qdbus:
            backend = "plasma_plugin"
        elif walpe_available:
            backend = "walpe"
        elif session_type == "x11" and mpv:
            backend = "x11_mpv"
        else:
            backend = "unsupported"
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
            supports_video_wallpaper=backend != "unsupported",
            plasma_plugin_installed=plugin_installed,
            walpe_installed=walpe_available,
        )

    if is_xfce:
        xflock = _which("xflock4") or _which("xfce4-screensaver-command")
        lock_tool = "xflock4" if _which("xflock4") else ("loginctl" if loginctl else None)
        if session_type == "x11":
            backend = "x11_mpv" if mpv else ("walpe" if walpe_available else "unsupported")
            return DesktopEnvironmentInfo(
                desktop="XFCE",
                session_type="x11",
                lock_supported=bool(xflock or loginctl),
                screensaver_supported=False,
                detected_lock_tool=lock_tool,
                detected_idle_tool=None,
                details="XFCE Desktop Environment (Xfwm4 / X11)",
                compositor="xfwm4",
                video_backend=backend,
                supports_layer_shell=False,
                supports_video_wallpaper=backend != "unsupported",
                walpe_installed=walpe_available,
            )
        return DesktopEnvironmentInfo(
            desktop="XFCE",
            session_type=session_type,
            lock_supported=bool(xflock or loginctl),
            screensaver_supported=False,
            detected_lock_tool=lock_tool,
            detected_idle_tool=None,
            details="XFCE Wayland session (expérimentale — xfwm4 est strictement X11)",
            compositor="unknown",
            video_backend="walpe" if walpe_available else "unsupported",
            supports_layer_shell=False,
            supports_video_wallpaper=walpe_available,
            walpe_installed=walpe_available,
        )

    # Fallback / other
    generic_lock = swaylock or hyprlock or loginctl
    compositor = "x11" if session_type == "x11" else "unknown"
    backend = "walpe" if walpe_available else ("x11_mpv" if session_type == "x11" and mpv else "unsupported")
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
        supports_video_wallpaper=backend != "unsupported",
        walpe_installed=walpe_available,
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

    @staticmethod
    def _set_lock_background(config: str, wallpaper: Path) -> str:
        """Update the first hyprlock background while preserving its styling."""
        lines = config.splitlines()
        depth = 0
        in_background = False
        start = None
        close = None
        for index, line in enumerate(lines):
            content = line.split("#", 1)[0]
            if not in_background and content.lstrip().startswith("background") and "{" in content:
                in_background = True
                start = index
            if in_background:
                depth += content.count("{") - content.count("}")
                if depth == 0:
                    close = index
                    break
        path_line = f"    path = {wallpaper.resolve()}"
        if close is None:
            if lines and lines[-1].strip():
                lines.append("")
            lines.extend(("background {", "    monitor =", path_line, "}"))
        else:
            for index in range(start + 1, close):
                if lines[index].lstrip().startswith("path") and "=" in lines[index]:
                    indent = lines[index][:len(lines[index]) - len(lines[index].lstrip())]
                    lines[index] = f"{indent}path = {wallpaper.resolve()}"
                    break
            else:
                lines.insert(close, path_line)
        return "\n".join(lines) + "\n"

    @staticmethod
    def _set_lock_timeout(config: str, seconds: int) -> str:
        """Set the existing listener that locks the session, leaving other timers intact."""
        lines = config.splitlines()
        blocks = []
        depth = 0
        start = None
        for index, line in enumerate(lines):
            content = line.split("#", 1)[0]
            if start is None and content.lstrip().startswith("listener") and "{" in content:
                start, depth = index, 0
            if start is not None:
                depth += content.count("{") - content.count("}")
                if depth == 0:
                    blocks.append((start, index))
                    start = None
        for begin, end in blocks:
            if any("loginctl lock-session" in line and line.split("#", 1)[0].lstrip().startswith("on-timeout")
                   for line in lines[begin:end + 1]):
                for index in range(begin + 1, end):
                    if lines[index].split("#", 1)[0].lstrip().startswith("timeout"):
                        indent = lines[index][:len(lines[index]) - len(lines[index].lstrip())]
                        lines[index] = f"{indent}timeout = {seconds}"
                        return "\n".join(lines) + "\n"
                lines.insert(end, f"    timeout = {seconds}")
                return "\n".join(lines) + "\n"
        if lines and lines[-1].strip():
            lines.append("")
        lines.extend(("listener {", f"    timeout = {seconds}", "    on-timeout = loginctl lock-session", "}"))
        return "\n".join(lines) + "\n"

    def apply_lockscreen(self, wallpaper_path: str, preview_only: bool = False) -> dict[str, Any]:
        target = Path(wallpaper_path)
        if not target.exists():
            raise FileNotFoundError(f"Fichier de fond introuvable : {wallpaper_path}")

        lock_config = self.config_dir / "hyprlock.conf"
        existing_config = lock_config.read_text(encoding="utf-8") if lock_config.exists() else ""
        rendered_config = self._set_lock_background(existing_config, target)
        if preview_only:
            return {
                "ok": True,
                "preview_only": True,
                "adapter": "Hyprland",
                "target_wallpaper": str(target.resolve()),
                "generated_config": rendered_config,
            }

        lock_config.parent.mkdir(parents=True, exist_ok=True)
        lock_config.write_text(rendered_config, encoding="utf-8")

        return {
            "ok": True,
            "preview_only": False,
            "adapter": "Hyprland",
            "configured_file": str(lock_config),
            "target_wallpaper": str(target.resolve()),
        }

    def apply_screensaver(self, wallpaper_path: str | None, idle_delay_seconds: int = 300, preview_only: bool = False) -> dict[str, Any]:
        if idle_delay_seconds <= 0:
            raise ValueError("Le délai d'inactivité doit être positif.")

        if preview_only:
            return {
                "ok": True,
                "preview_only": True,
                "adapter": "Hyprland",
                "idle_delay_seconds": idle_delay_seconds,
                "wallpaper": wallpaper_path,
                "generated_config": self._set_lock_timeout(
                    (self.config_dir / "hypridle.conf").read_text(encoding="utf-8")
                    if (self.config_dir / "hypridle.conf").exists() else "",
                    idle_delay_seconds,
                ),
            }

        if wallpaper_path:
            wall_target = Path(wallpaper_path)
            if not wall_target.exists():
                raise FileNotFoundError(f"Fichier de fond introuvable : {wallpaper_path}")
            self.apply_lockscreen(str(wall_target))
        idle_config = self.config_dir / "hypridle.conf"
        existing_idle = idle_config.read_text(encoding="utf-8") if idle_config.exists() else ""
        idle_config.parent.mkdir(parents=True, exist_ok=True)
        idle_config.write_text(self._set_lock_timeout(existing_idle, idle_delay_seconds), encoding="utf-8")
        started = self.runner(["systemctl", "--user", "start", "hypridle.service"],
                              capture_output=True, text=True, check=False)
        if started.returncode != 0:
            raise SystemIntegrationError(
                f"Configuration hypridle enregistrée mais service inactif : {started.stderr.strip()}"
            )

        return {
            "ok": True,
            "preview_only": False,
            "adapter": "Hyprland",
            "configured_file": str(idle_config),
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
                "tool": "gsettings org.gnome.desktop.session + org.gnome.desktop.screensaver",
                "idle_delay_adjustable": True,
                "uses_lock_screen_wallpaper": True,
                "preview_supported": True,
            },
        }

    def apply_lockscreen(self, wallpaper_path: str, preview_only: bool = False) -> dict[str, Any]:
        target = Path(wallpaper_path)
        if not target.exists():
            raise FileNotFoundError(f"Fichier de fond introuvable : {wallpaper_path}")

        uri = target.resolve().as_uri()
        cmds = [
            ["gsettings", "set", "org.gnome.desktop.screensaver", "picture-uri", uri],
            ["gsettings", "set", "org.gnome.desktop.screensaver", "picture-options", "zoom"],
            ["gsettings", "set", "org.gnome.desktop.screensaver", "lock-enabled", "true"],
        ]

        if preview_only:
            return {"ok": True, "preview_only": True, "adapter": "GNOME", "commands": cmds, "uri": uri}

        for cmd in cmds:
            res = self.runner(cmd, capture_output=True, text=True, check=False)
            if res.returncode != 0:
                raise SystemIntegrationError(f"Échec gsettings lockscreen : {res.stderr.strip()}")

        return {"ok": True, "preview_only": False, "adapter": "GNOME", "uri": uri,
                "lock_enabled": True}

    def apply_screensaver(self, wallpaper_path: str | None, idle_delay_seconds: int = 300, preview_only: bool = False) -> dict[str, Any]:
        if idle_delay_seconds <= 0:
            raise ValueError("Le délai d'inactivité doit être positif.")

        wallpaper_result = None
        if wallpaper_path:
            wallpaper_result = self.apply_lockscreen(wallpaper_path, preview_only=preview_only)
        cmd = ["gsettings", "set", "org.gnome.desktop.session", "idle-delay", str(idle_delay_seconds)]

        if preview_only:
            return {"ok": True, "preview_only": True, "adapter": "GNOME", "command": cmd,
                    "idle_delay": idle_delay_seconds, "lock_screen": wallpaper_result}

        res = self.runner(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise SystemIntegrationError(f"Échec gsettings idle-delay : {res.stderr.strip()}")

        return {"ok": True, "preview_only": False, "adapter": "GNOME",
                "idle_delay": idle_delay_seconds, "lock_screen": wallpaper_result}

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

    @staticmethod
    def _wallpaper_commands(bin_name: str, wallpaper_path: str) -> list[list[str]]:
        """Build Plasma's lock-screen image settings (same keys as Plasma 6)."""
        resolved = str(Path(wallpaper_path).resolve())
        group = ["--file", "kscreenlockerrc"]
        return [
            [bin_name, *group, "--group", "Greeter", "--key", "WallpaperPlugin", "org.kde.image"],
            [bin_name, *group, "--group", "Greeter", "--group", "Wallpaper", "--group", "org.kde.image", "--group", "General", "--key", "Image", resolved],
            [bin_name, *group, "--group", "Greeter", "--group", "Wallpaper", "--group", "org.kde.image", "--group", "General", "--key", "PreviewImage", resolved],
        ]

    def _apply_wallpaper_commands(self, commands: list[list[str]]) -> None:
        for cmd in commands:
            res = self.runner(cmd, capture_output=True, text=True, check=False)
            if res.returncode != 0:
                raise SystemIntegrationError(f"Échec configuration KDE lockscreen : {res.stderr.strip()}")

    def apply_lockscreen(self, wallpaper_path: str, preview_only: bool = False) -> dict[str, Any]:
        target = Path(wallpaper_path)
        if not target.exists():
            raise FileNotFoundError(f"Fichier de fond introuvable : {wallpaper_path}")

        bin_name = "kwriteconfig6" if shutil.which("kwriteconfig6") else "kwriteconfig5"
        commands = self._wallpaper_commands(bin_name, str(target))

        if preview_only:
            return {"ok": True, "preview_only": True, "adapter": "KDE Plasma", "commands": commands}

        self._apply_wallpaper_commands(commands)

        return {"ok": True, "preview_only": False, "adapter": "KDE Plasma", "path": str(target.resolve())}

    def apply_screensaver(self, wallpaper_path: str | None, idle_delay_seconds: int = 300, preview_only: bool = False) -> dict[str, Any]:
        minutes = max(1, idle_delay_seconds // 60)
        bin_name = "kwriteconfig6" if shutil.which("kwriteconfig6") else "kwriteconfig5"
        commands = [
            [bin_name, "--file", "kscreenlockerrc", "--group", "Daemon", "--key", "Timeout", str(minutes)],
            [bin_name, "--file", "kscreenlockerrc", "--group", "Daemon", "--key", "Autolock", "true"],
        ]
        if wallpaper_path:
            target = Path(wallpaper_path)
            if not target.exists():
                raise FileNotFoundError(f"Fichier de fond introuvable : {wallpaper_path}")
            commands.extend(self._wallpaper_commands(bin_name, str(target)))

        if preview_only:
            return {"ok": True, "preview_only": True, "adapter": "KDE Plasma", "commands": commands, "minutes": minutes}

        for cmd in commands[:2]:
            res = self.runner(cmd, capture_output=True, text=True, check=False)
            if res.returncode != 0:
                raise SystemIntegrationError(f"Échec configuration KDE screensaver : {res.stderr.strip()}")
        if wallpaper_path:
            self._apply_wallpaper_commands(commands[2:])

        return {"ok": True, "preview_only": False, "adapter": "KDE Plasma", "minutes": minutes, "wallpaper": str(Path(wallpaper_path).resolve()) if wallpaper_path else None}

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
