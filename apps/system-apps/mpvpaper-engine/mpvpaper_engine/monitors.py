"""Hyprland monitor discovery and multi-output policy without polling."""

from __future__ import annotations

from dataclasses import dataclass
import json
import subprocess
from typing import Any, Callable

from .config import EngineConfig, validate_output_name
from .models import OutputMode, PlaybackStatus
from .playback import PlaybackController, PlaybackError
from .state import StateStore


HYPRCTL_TIMEOUT = 3.0
SYNC_DRIFT_THRESHOLD = 0.2
SYNC_CHECK_INTERVAL = 7.0


class MonitorError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class MonitorInfo:
    name: str
    width: int | None = None
    height: int | None = None
    refresh_rate: float | None = None
    x: int | None = None
    y: int | None = None
    scale: float | None = None
    focused: bool = False
    transform: int = 0


def detect_monitors(runner: Callable = subprocess.run) -> list[MonitorInfo]:
    try:
        result = runner(
            ["hyprctl", "-j", "monitors", "all"],
            capture_output=True, text=True, timeout=HYPRCTL_TIMEOUT, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise MonitorError(str(error)) from error
    if result.returncode != 0:
        raise MonitorError(result.stderr.strip() or "hyprctl monitors failed")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise MonitorError("hyprctl returned invalid JSON") from error
    if not isinstance(data, list):
        raise MonitorError("hyprctl monitor response is not a list")
    monitors = []
    for item in data:
        if not isinstance(item, dict) or item.get("disabled") is True or not validate_output_name(item.get("name")):
            continue
        monitors.append(MonitorInfo(
            name=item["name"],
            width=item.get("width") if isinstance(item.get("width"), int) else None,
            height=item.get("height") if isinstance(item.get("height"), int) else None,
            refresh_rate=(
                float(item["refreshRate"])
                if isinstance(item.get("refreshRate"), (int, float)) else None
            ),
            x=item.get("x") if isinstance(item.get("x"), int) else None,
            y=item.get("y") if isinstance(item.get("y"), int) else None,
            scale=(
                float(item["scale"])
                if isinstance(item.get("scale"), (int, float)) else None
            ),
            focused=item.get("focused") is True,
            transform=item.get("transform", 0) if isinstance(item.get("transform", 0), int) else 0,
        ))
    return monitors


def _run_json_probe(runner: Callable, command: list[str]) -> Any:
    try:
        result = runner(
            command, capture_output=True, text=True, timeout=HYPRCTL_TIMEOUT, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise MonitorError(str(error)) from error
    if result.returncode != 0:
        raise MonitorError(result.stderr.strip() or f"{command[0]} failed")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise MonitorError(f"{command[0]} returned invalid JSON") from error


def detect_sway_monitors(runner: Callable = subprocess.run) -> list[MonitorInfo]:
    data = _run_json_probe(runner, ["swaymsg", "-t", "get_outputs"])
    if not isinstance(data, list):
        raise MonitorError("swaymsg response is not a list")
    monitors = []
    for item in data:
        if not isinstance(item, dict) or item.get("active") is False:
            continue
        name = item.get("name")
        if not validate_output_name(name):
            continue
        rect = item.get("rect") if isinstance(item.get("rect"), dict) else {}
        mode = item.get("current_mode") if isinstance(item.get("current_mode"), dict) else {}
        refresh = mode.get("refresh")
        refresh_hz = round(float(refresh) / 1000.0, 2) if isinstance(refresh, (int, float)) and refresh > 1000 else (
            float(refresh) if isinstance(refresh, (int, float)) else None
        )
        monitors.append(MonitorInfo(
            name=name,
            width=rect.get("width") if isinstance(rect.get("width"), int) else mode.get("width"),
            height=rect.get("height") if isinstance(rect.get("height"), int) else mode.get("height"),
            refresh_rate=refresh_hz,
            x=rect.get("x") if isinstance(rect.get("x"), int) else None,
            y=rect.get("y") if isinstance(rect.get("y"), int) else None,
            scale=float(item["scale"]) if isinstance(item.get("scale"), (int, float)) else None,
            focused=item.get("focused") is True,
        ))
    return monitors


def detect_niri_monitors(runner: Callable = subprocess.run) -> list[MonitorInfo]:
    data = _run_json_probe(runner, ["niri", "msg", "-j", "outputs"])
    items = data.values() if isinstance(data, dict) else (data if isinstance(data, list) else [])
    monitors = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not validate_output_name(name):
            continue
        logical = item.get("logical") if isinstance(item.get("logical"), dict) else {}
        modes = item.get("modes") if isinstance(item.get("modes"), list) else []
        current_idx = item.get("current_mode")
        mode = modes[current_idx] if isinstance(current_idx, int) and 0 <= current_idx < len(modes) else {}
        refresh = mode.get("refresh_rate")
        refresh_hz = round(float(refresh) / 1000.0, 2) if isinstance(refresh, (int, float)) and refresh > 1000 else (
            float(refresh) if isinstance(refresh, (int, float)) else None
        )
        monitors.append(MonitorInfo(
            name=name,
            width=logical.get("width") or mode.get("width"),
            height=logical.get("height") or mode.get("height"),
            refresh_rate=refresh_hz,
            x=logical.get("x") if isinstance(logical.get("x"), int) else None,
            y=logical.get("y") if isinstance(logical.get("y"), int) else None,
            scale=float(logical["scale"]) if isinstance(logical.get("scale"), (int, float)) else None,
            focused=False,
        ))
    return monitors


def detect_wlr_randr_monitors(runner: Callable = subprocess.run) -> list[MonitorInfo]:
    data = _run_json_probe(runner, ["wlr-randr", "--json"])
    if not isinstance(data, list):
        raise MonitorError("wlr-randr response is not a list")
    monitors = []
    for item in data:
        if not isinstance(item, dict) or item.get("enabled") is False:
            continue
        name = item.get("name")
        if not validate_output_name(name):
            continue
        pos = item.get("position") if isinstance(item.get("position"), dict) else {}
        modes = item.get("modes") if isinstance(item.get("modes"), list) else []
        current_mode = next((m for m in modes if isinstance(m, dict) and m.get("current") is True), {})
        monitors.append(MonitorInfo(
            name=name,
            width=current_mode.get("width"),
            height=current_mode.get("height"),
            refresh_rate=float(current_mode["refresh"]) if isinstance(current_mode.get("refresh"), (int, float)) else None,
            x=pos.get("x") if isinstance(pos.get("x"), int) else None,
            y=pos.get("y") if isinstance(pos.get("y"), int) else None,
            scale=float(item["scale"]) if isinstance(item.get("scale"), (int, float)) else None,
        ))
    return monitors


def detect_kde_monitors(runner: Callable = subprocess.run) -> list[MonitorInfo]:
    data = _run_json_probe(runner, ["kscreen-doctor", "-j"])
    outputs = data.get("outputs") if isinstance(data, dict) else None
    if not isinstance(outputs, list):
        raise MonitorError("kscreen-doctor returned invalid outputs")
    monitors = []
    for item in outputs:
        if not isinstance(item, dict):
            continue
        if item.get("connected") is False or item.get("enabled") is False:
            continue
        name = item.get("name")
        if not validate_output_name(name):
            continue
        pos = item.get("pos") if isinstance(item.get("pos"), dict) else {}
        size = item.get("size") if isinstance(item.get("size"), dict) else {}
        modes_raw = item.get("modes")
        current_mode_id = item.get("currentModeId")
        current_mode: dict[str, Any] = {}
        if isinstance(modes_raw, dict) and current_mode_id is not None:
            candidate = modes_raw.get(str(current_mode_id))
            if isinstance(candidate, dict):
                current_mode = candidate
        elif isinstance(modes_raw, list) and current_mode_id is not None:
            for candidate in modes_raw:
                if isinstance(candidate, dict) and str(candidate.get("id")) == str(current_mode_id):
                    current_mode = candidate
                    break
        mode_size = current_mode.get("size") if isinstance(current_mode.get("size"), dict) else {}
        width = size.get("width") if isinstance(size.get("width"), int) else mode_size.get("width")
        height = size.get("height") if isinstance(size.get("height"), int) else mode_size.get("height")
        refresh = current_mode.get("refreshRate")
        monitors.append(MonitorInfo(
            name=name,
            width=width if isinstance(width, int) else None,
            height=height if isinstance(height, int) else None,
            refresh_rate=round(float(refresh), 2) if isinstance(refresh, (int, float)) else None,
            x=pos.get("x") if isinstance(pos.get("x"), int) else 0,
            y=pos.get("y") if isinstance(pos.get("y"), int) else 0,
            scale=float(item["scale"]) if isinstance(item.get("scale"), (int, float)) else None,
            focused=item.get("priority") == 1,
        ))
    return monitors


def detect_xrandr_monitors(runner: Callable = subprocess.run) -> list[MonitorInfo]:
    import re
    try:
        res = runner(["xrandr", "--query"], capture_output=True, text=True, timeout=HYPRCTL_TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise MonitorError(str(error)) from error
    if res.returncode != 0:
        raise MonitorError(res.stderr.strip() or "xrandr failed")
    found: list[MonitorInfo] = []
    current_idx = -1
    for line in res.stdout.splitlines():
        match = re.match(r"^(\S+)\s+connected(?:\s+primary)?\s+(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", line)
        if match:
            name, w, h, x, y = match.groups()
            if validate_output_name(name):
                found.append(MonitorInfo(
                    name=name, width=int(w), height=int(h),
                    x=int(x), y=int(y), focused=" primary " in line,
                ))
                current_idx = len(found) - 1
            else:
                current_idx = -1
            continue
        if current_idx >= 0 and line.startswith((" ", "\t")) and "*" in line:
            rate_match = re.search(r"(\d+(?:\.\d+)?)\s*\*", line)
            if rate_match:
                mon = found[current_idx]
                found[current_idx] = MonitorInfo(
                    name=mon.name, width=mon.width, height=mon.height,
                    refresh_rate=float(rate_match.group(1)),
                    x=mon.x, y=mon.y, scale=mon.scale, focused=mon.focused, transform=mon.transform,
                )
            current_idx = -1
    return found


def detect_gdk_monitors() -> list[MonitorInfo]:
    try:
        import gi
        gi.require_version("Gdk", "4.0")
        from gi.repository import Gdk
        display = Gdk.Display.get_default()
        if display is None:
            return []
        monitors_model = display.get_monitors()
        found: list[MonitorInfo] = []
        for idx in range(monitors_model.get_n_items()):
            mon = monitors_model.get_item(idx)
            if mon is None:
                continue
            connector = mon.get_connector() or f"monitor-{idx}"
            if not validate_output_name(connector):
                continue
            geom = mon.get_geometry()
            rate = mon.get_refresh_rate()
            found.append(MonitorInfo(
                name=connector,
                width=int(geom.width) if geom.width > 0 else None,
                height=int(geom.height) if geom.height > 0 else None,
                refresh_rate=round(rate / 1000.0, 2) if rate > 0 else None,
                x=int(geom.x),
                y=int(geom.y),
                scale=float(mon.get_scale_factor()) if mon.get_scale_factor() > 0 else None,
                focused=(idx == 0),
            ))
        return found
    except Exception:
        return []


def detect_desktop_monitors(runner: Callable = subprocess.run, environ=None) -> list[MonitorInfo]:
    import os
    env = os.environ if environ is None else environ
    xdg_desktop = env.get("XDG_CURRENT_DESKTOP", "").strip().lower()

    if env.get("HYPRLAND_INSTANCE_SIGNATURE") or "hyprland" in xdg_desktop:
        return detect_monitors(runner)

    probes: list[Callable[[], list[MonitorInfo]]] = []
    if "kde" in xdg_desktop or "plasma" in xdg_desktop:
        probes.append(lambda: detect_kde_monitors(runner))
    if "sway" in xdg_desktop or env.get("SWAYSOCK"):
        probes.append(lambda: detect_sway_monitors(runner))
    if "niri" in xdg_desktop or env.get("NIRI_SOCKET"):
        probes.append(lambda: detect_niri_monitors(runner))
    if any(w in xdg_desktop for w in ("wayfire", "river", "labwc", "hikari")):
        probes.append(lambda: detect_wlr_randr_monitors(runner))

    probes.extend([
        lambda: detect_monitors(runner),
        lambda: detect_xrandr_monitors(runner),
    ])

    for probe in probes:
        try:
            found = probe()
            if found:
                return found
        except MonitorError:
            continue

    if environ is None:
        gdk_found = detect_gdk_monitors()
        if gdk_found:
            return gdk_found

    if any(env.get(key) for key in ("WAYLAND_DISPLAY", "DISPLAY", "XDG_CURRENT_DESKTOP", "SWAYSOCK", "NIRI_SOCKET")):
        return [MonitorInfo(name="default", width=1920, height=1080, x=0, y=0, scale=1.0, focused=True)]
    raise MonitorError("Aucune session graphique active détectée.")


def detect_all_monitors(runner: Callable = subprocess.run, environ=None) -> list[MonitorInfo]:
    """Detect monitors for Hyprland or any supported Wayland/X11 desktop."""
    import os
    env = os.environ if environ is None else environ
    xdg_desktop = env.get("XDG_CURRENT_DESKTOP", "").strip().lower()
    if env.get("HYPRLAND_INSTANCE_SIGNATURE") or "hyprland" in xdg_desktop:
        return detect_monitors(runner)
    return detect_desktop_monitors(runner, environ=env)


class MonitorManager:
    def __init__(
        self,
        config: EngineConfig,
        playback: PlaybackController | None = None,
        state: StateStore | None = None,
    ):
        self.config = config
        self.playback = playback
        self.state = state

    def reconcile(self, monitors: list[MonitorInfo]) -> dict[str, str]:
        connected = {monitor.name for monitor in monitors}
        names = connected | set(self.config.outputs)
        return {
            output: "available" if output in connected else "unavailable"
            for output in sorted(names) if output != "*"
        }

    def handle_hotplug(
        self,
        previous: list[MonitorInfo],
        current: list[MonitorInfo],
    ) -> dict[str, list[str]]:
        before = {monitor.name for monitor in previous}
        after = {monitor.name for monitor in current}
        disconnected = sorted(before - after)
        reconnected = sorted(after - before)
        if self.state is not None:
            for output in disconnected:
                if output in self.config.outputs:
                    self.state.update_output(output, status=PlaybackStatus.UNAVAILABLE)
        restored = []
        if self.playback is not None and self.config.mode != OutputMode.DISABLED:
            for output in reconnected:
                profile = self.config.outputs.get(output)
                if not profile or not profile.get("autostart") or not profile.get("wallpaper"):
                    continue
                self.playback.play(output, profile["wallpaper"])
                restored.append(output)
        return {
            "disconnected": disconnected,
            "reconnected": reconnected,
            "restored": restored,
        }

    def set_mode(self, mode: OutputMode | str) -> OutputMode:
        try:
            selected = mode if isinstance(mode, OutputMode) else OutputMode(mode)
        except ValueError as error:
            raise ValueError("invalid output mode") from error
        self.config.mode = selected
        return selected

    def targets(self, monitors: list[MonitorInfo]) -> list[str]:
        if self.config.mode == OutputMode.DISABLED:
            return []
        connected = [monitor.name for monitor in monitors]
        if self.config.mode == OutputMode.SAME:
            return ["*"] if connected else []
        return [name for name in connected if name in self.config.outputs]

    def correct_sync_drift(self, monitors: list[MonitorInfo]) -> dict[str, float]:
        if self.config.mode != OutputMode.SYNC:
            raise MonitorError("sync correction requires SYNC mode")
        if self.playback is None:
            raise MonitorError("playback controller is unavailable")
        outputs = self.targets(monitors)
        if len(outputs) < 2:
            return {}
        leader = outputs[0]
        leader_state = self.playback.get_state(leader)
        if leader_state.position is None:
            return {}
        corrected = {}
        for output in outputs[1:]:
            try:
                state = self.playback.get_state(output)
                if state.position is None:
                    continue
                drift = state.position - leader_state.position
                if abs(drift) > SYNC_DRIFT_THRESHOLD:
                    self.playback.seek(output, leader_state.position)
                    corrected[output] = drift
            except PlaybackError:
                continue
        return corrected
