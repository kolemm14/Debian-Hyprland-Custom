"""Runtime dependency checks and explicit package-manager installation advice."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
from typing import Callable


@dataclass(frozen=True)
class Dependency:
    command: str
    package: str
    required: bool
    reason: str


def _desktop(environ: dict[str, str]) -> tuple[str, str]:
    desktops = (environ.get("XDG_CURRENT_DESKTOP", "") + ":" +
                environ.get("XDG_SESSION_DESKTOP", "") + ":" +
                environ.get("DESKTOP_SESSION", "")).casefold()
    session = environ.get("XDG_SESSION_TYPE", "").casefold()
    if "hyprland" in desktops or environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return "hyprland", session or "wayland"
    if "plasma" in desktops or "kde" in desktops:
        return "plasma", session
    if "gnome" in desktops:
        return "gnome", session
    return "other", session


def inspect_dependencies(*, environ: dict[str, str] | None = None,
                         which: Callable[[str], str | None] = shutil.which,
                         os_release: Path = Path("/etc/os-release")) -> dict:
    """Return missing runtime capabilities without running any installer."""
    env = os.environ if environ is None else environ
    desktop, session = _desktop(env)
    required = [
        Dependency("ffmpeg", "ffmpeg", True, "conversion et optimisation des médias"),
        Dependency("ffprobe", "ffmpeg", True, "analyse des médias"),
        Dependency("systemctl", "systemd", True, "contrôle du service utilisateur"),
        Dependency("systemd-run", "systemd", True, "lancement isolé des moteurs"),
    ]
    optional = [Dependency("ffmpegthumbnailer", "ffmpegthumbnailer", False,
                           "miniatures vidéo")]
    if desktop == "hyprland":
        required.extend((
            Dependency("mpvpaper", "mpvpaper", True, "fonds d’écran animés Hyprland"),
            Dependency("hyprctl", "hyprland", True, "détection et suivi des écrans"),
        ))
    elif desktop == "gnome" or (session == "x11" and desktop in {"plasma", "other"}):
        required.append(Dependency("mpv", "mpv", True,
                                   "lecture des fonds animés GNOME ou X11 par écran"))
    available = [item for item in required + optional if which(item.command)]
    missing_required = [item for item in required if not which(item.command)]
    missing_optional = [item for item in optional if not which(item.command)]

    os_id = ""
    try:
        for line in os_release.read_text(encoding="utf-8").splitlines():
            if line.startswith("ID="):
                os_id = line.partition("=")[2].strip().strip('"\'').casefold()
                break
    except OSError:
        pass
    manager = None
    manager_path = None
    if os_id in {"debian", "ubuntu", "linuxmint", "pop"} and which("apt-get"):
        manager, manager_path = "apt-get", which("apt-get")
    elif os_id in {"fedora", "rhel", "centos"} and which("dnf"):
        manager, manager_path = "dnf", which("dnf")
    elif os_id in {"arch", "manjaro", "endeavouros"} and which("pacman"):
        manager, manager_path = "pacman", which("pacman")
    polkit_available = bool(which("pkexec"))

    return {
        "desktop": desktop,
        "session": session,
        "available": [item.command for item in available],
        "missing_required": [item.__dict__ for item in missing_required],
        "missing_optional": [item.__dict__ for item in missing_optional],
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
    packages = list(dict.fromkeys(item["package"] for item in dependencies))
    if not packages:
        return []
    pkexec = shutil.which("pkexec")
    if not pkexec:
        raise ValueError("pkexec (Polkit) est absent; aucune élévation silencieuse n’est autorisée.")
    if manager == "apt-get":
        args = [executable, "install", "--no-install-recommends", "-y", "--", *packages]
    elif manager == "dnf":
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
