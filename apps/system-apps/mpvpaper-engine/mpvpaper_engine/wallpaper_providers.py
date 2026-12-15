"""Ownership handoff from legacy wallpaper providers to MPVpaper."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
from typing import Callable


PROVIDER_COMMANDS = (
    ("WallpaperAutoChange.sh", ["pkill", "-f", r"(^|/)WallpaperAutoChange[.]sh( |$)"]),
    ("swww-daemon", ["pkill", "-x", "swww-daemon"]),
)

HYPRLAND_SHELL_PROVIDER_COMMANDS = (
    ("hyprpaper", ["pkill", "-x", "hyprpaper"]),
    ("swaybg", ["pkill", "-x", "swaybg"]),
)


class WallpaperProviderError(RuntimeError):
    pass


class WallpaperProviderManager:
    """Stop known legacy providers through one injectable process boundary."""

    def __init__(self, runner: Callable = subprocess.run, config_home: Path | None = None):
        self._runner = runner
        self._config_home = config_home or (Path.home() / ".config")

    def _stop_commands(self, commands) -> list[str]:
        stopped = []
        for name, command in commands:
            try:
                result = self._runner(
                    command, capture_output=True, text=True, timeout=3, check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as error:
                raise WallpaperProviderError(
                    f"unable to stop wallpaper provider {name}: {error}"
                ) from error
            # pkill returns 1 when the provider is already absent.
            if result.returncode == 0:
                stopped.append(name)
            elif result.returncode not in (1,):
                message = result.stderr.strip() or f"failed to stop {name}"
                raise WallpaperProviderError(message)
        return stopped

    def stop_conflicting(self) -> list[str]:
        return self._stop_commands(PROVIDER_COMMANDS)

    def stop_hyprland_shell_conflicts(self) -> list[str]:
        stopped = self._stop_commands(HYPRLAND_SHELL_PROVIDER_COMMANDS)
        caelestia_shell = self._config_home / "caelestia" / "shell.json"
        if caelestia_shell.is_file():
            try:
                data = json.loads(caelestia_shell.read_text(encoding="utf-8"))
                bg = data.get("background") if isinstance(data, dict) else None
                if isinstance(bg, dict) and bg.get("wallpaperEnabled") is True:
                    bg["wallpaperEnabled"] = False
                    caelestia_shell.write_text(
                        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8",
                    )
                    stopped.append("caelestia-wallpaper")
            except (OSError, ValueError):
                pass
        nova_config = self._config_home / "illogical-impulse" / "config.json"
        if nova_config.is_file():
            try:
                data = json.loads(nova_config.read_text(encoding="utf-8"))
                bg = data.get("background") if isinstance(data, dict) else None
                if isinstance(bg, dict):
                    changed = False
                    if bg.get("centeredWallpaper") is True:
                        bg["centeredWallpaper"] = False
                        changed = True
                    if bg.get("wallpaperPath"):
                        bg["wallpaperPath"] = ""
                        changed = True
                    if bg.get("thumbnailPath"):
                        bg["thumbnailPath"] = ""
                        changed = True
                    if changed:
                        nova_config.write_text(
                            json.dumps(data, indent=4, ensure_ascii=False) + "\n",
                            encoding="utf-8",
                        )
                        stopped.append("nova-shell-wallpaper")
            except (OSError, ValueError):
                pass
        return stopped
