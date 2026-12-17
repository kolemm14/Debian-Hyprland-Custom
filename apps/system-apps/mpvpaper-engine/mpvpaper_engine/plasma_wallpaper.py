"""KDE Plasma 6 native wallpaper plugin controller via PlasmaShell D-Bus scripting."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
from typing import Any, Callable

from .system_integration import PLASMA_WALLPAPER_PLUGIN_ID, SystemIntegrationError

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".avif", ".bmp"}
DBUS_TIMEOUT = 5.0


def _js_target_loop(output: str, body: str) -> str:
    if output == "*":
        return (
            "var allDesktops = desktops();"
            "for (var i = 0; i < allDesktops.length; i++) {"
            "var d = allDesktops[i];"
            f"{body}"
            "}"
        )
    escaped = json.dumps(output)
    return (
        f"var sid = screenForConnector({escaped});"
        "if (sid !== -1) {"
        "var d = desktopForScreen(sid);"
        "if (d) {"
        f"{body}"
        "}"
        "} else {"
        "var allDesktops = desktops();"
        "if (allDesktops.length === 1) {"
        "var d = allDesktops[0];"
        f"{body}"
        "}"
        "}"
    )


class PlasmaWallpaperController:
    """Apply and control video/image wallpapers through Plasma 6 QML plugin."""

    def __init__(
        self,
        runner: Callable = subprocess.run,
        which: Callable[[str], str | None] | None = None,
    ):
        self.runner = runner
        self.which = which or shutil.which

    def _qdbus_binary(self) -> str:
        found = self.which("qdbus6") or self.which("qdbus")
        if not found:
            raise SystemIntegrationError("qdbus6/qdbus introuvable pour piloter KDE Plasma.")
        return found

    def evaluate(self, script: str) -> str:
        qdbus = self._qdbus_binary()
        cmd = [
            qdbus,
            "org.kde.plasmashell",
            "/PlasmaShell",
            "org.kde.PlasmaShell.evaluateScript",
            script,
        ]
        try:
            res = self.runner(
                cmd, capture_output=True, text=True, timeout=DBUS_TIMEOUT, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise SystemIntegrationError(f"Échec communication PlasmaShell : {error}") from error
        if res.returncode != 0:
            raise SystemIntegrationError(
                res.stderr.strip() or res.stdout.strip() or "PlasmaShell evaluateScript failed"
            )
        return res.stdout

    def apply(
        self,
        output: str,
        wallpaper: Path,
        *,
        muted: bool = True,
        volume: int = 0,
        speed: float = 1.0,
        loop: bool = True,
        fit_mode: str = "cover",
        paused: bool = False,
        fallback_image: Path | None = None,
    ) -> dict[str, Any]:
        resolved = Path(wallpaper).expanduser().resolve()
        is_image = resolved.suffix.casefold() in IMAGE_SUFFIXES
        writes = [
            f"d.wallpaperPlugin = {json.dumps(PLASMA_WALLPAPER_PLUGIN_ID)};",
            f"d.currentConfigGroup = ['Wallpaper', {json.dumps(PLASMA_WALLPAPER_PLUGIN_ID)}, 'General'];",
            f"d.writeConfig('VideoPath', {json.dumps(str(resolved))});",
            f"d.writeConfig('IsImage', {json.dumps(bool(is_image))});",
            f"d.writeConfig('Paused', {json.dumps(bool(paused))});",
            f"d.writeConfig('Muted', {json.dumps(bool(muted))});",
            f"d.writeConfig('Volume', {json.dumps(max(0, min(100, int(volume))))});",
            f"d.writeConfig('PlaybackRate', {json.dumps(float(speed))});",
            f"d.writeConfig('Loops', {json.dumps(bool(loop))});",
            f"d.writeConfig('FillMode', {json.dumps(str(fit_mode or 'cover'))});",
            f"d.writeConfig('FallbackImage', {json.dumps(str(fallback_image.resolve()) if fallback_image else '')});",
        ]
        self.evaluate(_js_target_loop(output, "".join(writes)))
        return {"ok": True, "backend": "plasma_plugin", "output": output, "path": str(resolved)}

    def update_settings(self, output: str, settings: dict[str, Any]) -> dict[str, Any]:
        mapping = {
            "Paused": lambda v: bool(v),
            "Muted": lambda v: bool(v),
            "Volume": lambda v: max(0, min(100, int(v))),
            "PlaybackRate": lambda v: float(v),
            "Loops": lambda v: bool(v),
            "FillMode": lambda v: str(v),
        }
        writes = [
            f"d.currentConfigGroup = ['Wallpaper', {json.dumps(PLASMA_WALLPAPER_PLUGIN_ID)}, 'General'];",
        ]
        applied = {}
        for key, value in settings.items():
            if key in mapping:
                converted = mapping[key](value)
                writes.append(f"d.writeConfig({json.dumps(key)}, {json.dumps(converted)});")
                applied[key] = converted
        if not applied:
            return {"ok": True, "updated": {}}
        self.evaluate(_js_target_loop(output, "".join(writes)))
        return {"ok": True, "updated": applied}

    def stop(self, output: str) -> dict[str, Any]:
        writes = [
            f"d.currentConfigGroup = ['Wallpaper', {json.dumps(PLASMA_WALLPAPER_PLUGIN_ID)}, 'General'];",
            "d.writeConfig('Paused', true);",
            "d.writeConfig('VideoPath', '');",
            "d.wallpaperPlugin = 'org.kde.image';",
        ]
        self.evaluate(_js_target_loop(output, "".join(writes)))
        return {"ok": True, "stopped": output}
