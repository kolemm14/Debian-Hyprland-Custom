"""Display discovery and DDC/CI backend for PeriphX.

Uses Hyprland IPC (`hyprctl monitors -j`) for monitor topology and optionally
`ddcutil` for hardware brightness, contrast, and input-source control. Never
fakes DDC/CI capabilities when `ddcutil` or display support is unavailable.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any


def _run(command: list[str], timeout: float = 5.0) -> tuple[int, str, str]:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return completed.returncode, completed.stdout, completed.stderr
    except (OSError, subprocess.TimeoutExpired) as error:
        return -1, "", str(error)


def hyprland_available() -> bool:
    return shutil.which("hyprctl") is not None


def ddcutil_available() -> bool:
    return shutil.which("ddcutil") is not None


def list_monitors() -> dict[str, Any]:
    """Return active Hyprland monitors and whether DDC/CI tooling is available."""
    monitors: list[dict[str, Any]] = []
    error: str | None = None
    if not hyprland_available():
        return {
            "available": False,
            "ddcutil_available": ddcutil_available(),
            "monitors": [],
            "error": "hyprctl introuvable",
        }
    code, stdout, stderr = _run(["hyprctl", "monitors", "-j"], timeout=3.0)
    if code != 0:
        error = stderr.strip() or "hyprctl monitors a échoué"
        return {
            "available": False,
            "ddcutil_available": ddcutil_available(),
            "monitors": [],
            "error": error,
        }
    try:
        raw = json.loads(stdout)
    except json.JSONDecodeError as exc:
        return {
            "available": False,
            "ddcutil_available": ddcutil_available(),
            "monitors": [],
            "error": f"réponse hyprctl invalide : {exc}",
        }
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        monitors.append({
            "name": entry.get("name", "unknown"),
            "description": entry.get("description", ""),
            "make": entry.get("make", ""),
            "model": entry.get("model", ""),
            "serial": entry.get("serial", ""),
            "width": entry.get("width"),
            "height": entry.get("height"),
            "refresh_rate": entry.get("refreshRate"),
            "x": entry.get("x", 0),
            "y": entry.get("y", 0),
            "scale": entry.get("scale", 1.0),
            "transform": entry.get("transform", 0),
            "focused": bool(entry.get("focused", False)),
            "dpms_status": entry.get("dpmsStatus"),
            "vrr": bool(entry.get("vrr", False)),
        })
    return {
        "available": True,
        "ddcutil_available": ddcutil_available(),
        "monitors": monitors,
        "error": error,
    }


def detect_ddc_displays() -> dict[str, Any]:
    """Probe DDC/CI capable displays via `ddcutil detect --brief`."""
    if not ddcutil_available():
        return {
            "available": False,
            "displays": [],
            "error": "ddcutil non installé",
        }
    code, stdout, stderr = _run(["ddcutil", "detect", "--brief"], timeout=8.0)
    if code != 0:
        return {
            "available": False,
            "displays": [],
            "error": stderr.strip() or "échec de ddcutil detect",
        }
    displays: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in stdout.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        match_display = re.match(r"^Display\s+(\d+)$", stripped)
        if match_display:
            if current:
                displays.append(current)
            current = {"display": int(match_display.group(1)), "bus": None, "model": "", "connector": ""}
            continue
        if current is None:
            continue
        if stripped.startswith("I2C bus:"):
            current["bus"] = stripped.split(":", 1)[1].strip()
        elif stripped.startswith("DRM connector:"):
            current["connector"] = stripped.split(":", 1)[1].strip()
        elif stripped.startswith("Monitor:"):
            current["model"] = stripped.split(":", 1)[1].strip()
    if current:
        displays.append(current)
    return {"available": True, "displays": displays, "error": None}


def get_vcp(display: int, feature: str) -> dict[str, Any]:
    """Read a VCP feature value (e.g. '10' brightness, '12' contrast) via ddcutil."""
    if not ddcutil_available():
        return {"ok": False, "error": "ddcutil non installé"}
    if not re.fullmatch(r"[0-9A-Fa-f]{2}", feature):
        return {"ok": False, "error": "code VCP invalide"}
    code, stdout, stderr = _run(
        ["ddcutil", "--display", str(int(display)), "getvcp", feature, "--brief"],
        timeout=6.0,
    )
    if code != 0:
        return {"ok": False, "error": stderr.strip() or "lecture VCP impossible"}
    # Format: VCP 10 C 50 100
    parts = stdout.strip().split()
    if len(parts) >= 5 and parts[0] == "VCP" and parts[2] == "C":
        try:
            return {
                "ok": True,
                "feature": feature.upper(),
                "current": int(parts[3]),
                "max": int(parts[4]),
            }
        except ValueError:
            pass
    return {"ok": True, "feature": feature.upper(), "raw": stdout.strip()}


def set_vcp(display: int, feature: str, value: int) -> dict[str, Any]:
    """Write a bounded VCP feature value via ddcutil."""
    if not ddcutil_available():
        return {"ok": False, "error": "ddcutil non installé"}
    if not re.fullmatch(r"[0-9A-Fa-f]{2}", feature):
        return {"ok": False, "error": "code VCP invalide"}
    bounded = max(0, min(int(value), 65535))
    code, _stdout, stderr = _run(
        ["ddcutil", "--display", str(int(display)), "setvcp", feature, str(bounded)],
        timeout=6.0,
    )
    if code != 0:
        return {"ok": False, "error": stderr.strip() or "écriture VCP impossible"}
    return {"ok": True, "display": int(display), "feature": feature.upper(), "value": bounded}
