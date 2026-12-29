"""Read-only diagnostics and environment checks for PeriphX."""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Any, Callable

OPTIONAL_TOOLS = (
    ("hyprctl", "Gestion des écrans Hyprland"),
    ("ddcutil", "Luminosité / contraste DDC/CI"),
    ("bluetoothctl", "Contrôle Bluetooth BlueZ (repli CLI)"),
    ("openrgb", "Éclairage RGB via OpenRGB SDK"),
    ("libinput", "Inspection des entrées libinput"),
    ("evtest", "Diagnostic evdev"),
    ("lsusb", "Inventaire USB"),
    ("lspci", "Inventaire PCI"),
)

APT_PACKAGES = {
    "ddcutil": "ddcutil",
    "bluetoothctl": "bluez",
    "openrgb": "openrgb",
    "libinput": "libinput-tools",
    "evtest": "evtest",
    "lsusb": "usbutils",
    "lspci": "pciutils",
}


def missing_apt_packages() -> list[str]:
    """Return Debian apt package names for missing optional tools."""
    missing: list[str] = []
    for command, package in APT_PACKAGES.items():
        if shutil.which(command) is None and package not in missing:
            missing.append(package)
    return missing


def install_deps_command(packages: list[str] | None = None, use_pkexec: bool = False) -> list[str]:
    """Build an explicit apt install command for missing optional packages."""
    targets = packages if packages is not None else missing_apt_packages()
    if not targets:
        return []
    safe = [pkg for pkg in targets if pkg in APT_PACKAGES.values()]
    if not safe:
        return []
    prefix = ["pkexec"] if (use_pkexec and shutil.which("pkexec")) else ["sudo"]
    return [*prefix, "apt", "install", "-y", *safe]


def dependency_status() -> list[dict[str, Any]]:
    return [
        {
            "command": command,
            "role": role,
            "installed": shutil.which(command) is not None,
            "path": shutil.which(command),
        }
        for command, role in OPTIONAL_TOOLS
    ]


def node_permissions(pattern: str, directory: str = "/dev") -> dict[str, Any]:
    root = Path(directory)
    readable = 0
    unreadable = 0
    samples_denied: list[str] = []
    if root.is_dir():
        for entry in sorted(root.glob(pattern)):
            if os.access(entry, os.R_OK):
                readable += 1
            else:
                unreadable += 1
                if len(samples_denied) < 5:
                    samples_denied.append(str(entry))
    return {
        "total": readable + unreadable,
        "readable": readable,
        "unreadable": unreadable,
        "samples_denied": samples_denied,
    }


def collect_report(daemon_request: Callable[[str], Any] | None = None) -> dict[str, Any]:
    """Collect a non-mutating diagnostic report for PeriphX."""
    daemon_info: dict[str, Any] = {"online": False, "details": None, "error": None}
    if daemon_request is not None:
        try:
            daemon_info["details"] = daemon_request("get_diagnostics")
            daemon_info["online"] = True
        except Exception as error:
            daemon_info["error"] = str(error)

    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "daemon": daemon_info,
        "dependencies": dependency_status(),
        "permissions": {
            "hidraw": node_permissions("hidraw*", "/dev"),
            "input_event": node_permissions("event*", "/dev/input"),
        },
        "read_only_check": True,
    }
