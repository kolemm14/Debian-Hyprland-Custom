"""Validated playback control through MPV IPC with a systemd fallback."""

from __future__ import annotations

from dataclasses import asdict, replace
import json
import math
from pathlib import Path
import re
import socket
import time
from typing import Any

from .config import (
    COLOR_DEFAULTS,
    COLOR_KEYS,
    EngineConfig,
    bounded_number,
    effective_output_config,
    validate_output_name,
)
from .adaptive_media import assess_media
from .metadata import MetadataError, media_type_for_path, probe_media
from .models import ColorProfile, PerformanceMode, PlaybackState, PlaybackStatus
from .hud import HudManager
from .hud import normalized_hud, merge_hud, effective_hud, preview_settings
from .hud_overlay import DesktopHud
from .paths import EnginePaths
from .profiles import detect_hardware_context, effective_settings, mpv_option_fragments
from .state import StateStore
from .systemd import SystemdError, SystemdManager
from .wallpaper_providers import WallpaperProviderManager


MPV_TIMEOUT = 2.0
MEDIA_EXTENSIONS = {
    ".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v",
    ".jpg", ".jpeg", ".png", ".webp", ".avif", ".bmp",
}


class PlaybackError(RuntimeError):
    pass


class MpvUnavailableError(PlaybackError):
    pass


class MpvClient:
    def __init__(self, socket_path: Path, timeout: float = MPV_TIMEOUT):
        self.socket_path = Path(socket_path)
        self.timeout = timeout
        self._request_id = 1

    def command(self, *command: Any) -> dict[str, Any]:
        request_id = self._request_id
        self._request_id += 1
        payload = json.dumps({
            "command": list(command), "request_id": request_id,
        }, separators=(",", ":")).encode() + b"\n"
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(self.timeout)
                client.connect(str(self.socket_path))
                client.sendall(payload)
                line = client.makefile("rb").readline(1024 * 1024)
        except (FileNotFoundError, ConnectionRefusedError, socket.timeout, OSError) as error:
            raise MpvUnavailableError(f"MPV socket unavailable: {self.socket_path}") from error
        try:
            response = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise PlaybackError("invalid MPV IPC response") from error
        if not isinstance(response, dict) or response.get("error") != "success":
            message = response.get("error", "MPV command failed") if isinstance(response, dict) else "MPV command failed"
            raise PlaybackError(str(message))
        return response

    def get_property(self, name: str) -> Any:
        return self.command("get_property", name).get("data")

    def set_property(self, name: str, value: Any) -> None:
        self.command("set_property", name, value)

    def loadfile(self, path: Path) -> None:
        self.command("loadfile", str(Path(path)), "replace")

    def seek(self, seconds: float, mode: str = "absolute") -> None:
        if mode not in {"absolute", "relative"}:
            raise ValueError("invalid seek mode")
        self.command("seek", seconds, mode)


def _is_transient_property_unavailable(error: PlaybackError) -> bool:
    message = str(error).casefold()
    return "property unavailable" in message or "property is unavailable" in message


def _normalized_local_path(value: Any) -> Path | None:
    if not isinstance(value, (str, Path)):
        return None
    text = str(value)
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", text):
        return None
    return Path(text).expanduser().resolve(strict=False)


def _wait_for_media_path(
    client: MpvClient,
    expected: Path,
    *,
    timeout: float = 3.0,
    interval: float = 0.075,
    monotonic=time.monotonic,
    sleep=time.sleep,
) -> str:
    expected_path = _normalized_local_path(expected)
    if expected_path is None:
        raise ValueError("expected media must be a local path")
    deadline = monotonic() + timeout
    last_value = None
    transient_error = None
    while monotonic() < deadline:
        try:
            last_value = client.get_property("path")
            transient_error = None
        except PlaybackError as error:
            if not _is_transient_property_unavailable(error):
                raise
            transient_error = error
        else:
            if _normalized_local_path(last_value) == expected_path:
                return str(last_value)
        remaining = deadline - monotonic()
        if remaining > 0:
            sleep(min(interval, remaining))
    detail = str(transient_error) if transient_error else f"last path: {last_value!r}"
    raise PlaybackError(f"timed out waiting for MPV media {expected_path} ({detail})")


def _socket_suffix(output: str) -> str:
    return "all" if output == "*" else re.sub(r"[^A-Za-z0-9_.-]", "-", output)


def mpv_socket_candidates(paths: EnginePaths, output: str) -> tuple[Path, ...]:
    if not validate_output_name(output):
        raise ValueError("invalid output name")
    canonical = paths.mpv_socket(output)
    legacy = paths.runtime_home / f"{_socket_suffix(output)}.sock"
    return (canonical, legacy) if canonical != legacy else (canonical,)


def color_filter(values: dict[str, Any]) -> str:
    temperature = bounded_number(values.get("temperature"), 6500, 1000, 40000)
    channels = {
        name: bounded_number(values.get(f"{name}_balance"), 0, -100, 100) / 100
        for name in ("red", "green", "blue")
    }
    return (
        f"lavfi=[colortemperature=temperature={temperature},"
        f"colorbalance=rm={channels['red']:.2f}:gm={channels['green']:.2f}:"
        f"bm={channels['blue']:.2f}]"
    )


def _is_neutral_color_filter(profile: dict[str, Any]) -> bool:
    temperature = int(round(float(profile.get("temperature", 6500))))
    return (
        temperature == 6500
        and float(profile.get("red_balance", 0)) == 0.0
        and float(profile.get("green_balance", 0)) == 0.0
        and float(profile.get("blue_balance", 0)) == 0.0
    )


class PlaybackController:
    def __init__(
        self,
        config: EngineConfig,
        paths: EnginePaths | None = None,
        state: StateStore | None = None,
        systemd: SystemdManager | None = None,
        provider_manager: WallpaperProviderManager | None = None,
        monitor_detector=None,
        env_detector=None,
        plasma_controller=None,
        walpe_runtime=None,
    ):
        self.config = config
        self.paths = paths or EnginePaths.from_environment()
        self.state = state
        self.systemd = systemd or SystemdManager()
        self.provider_manager = provider_manager or WallpaperProviderManager()
        self.monitor_detector = monitor_detector
        self.env_detector = env_detector
        self._plasma_controller = plasma_controller
        self._walpe_runtime = walpe_runtime
        self.hud = HudManager(self.paths.cache_home, self.paths.config_home)
        self.hud.configure(self.config.ui.get("hud", {}))
        self._hud_previews: dict[str, dict[str, Any]] = {}
        self.desktop_hud = DesktopHud(self.paths)
        self._hardware_context = None
        self._hardware_context_at = 0.0

    def _detect_env(self):
        if self.env_detector is not None:
            return self.env_detector()
        from .system_integration import detect_environment
        return detect_environment()

    def _plasma(self):
        if self._plasma_controller is None:
            from .plasma_wallpaper import PlasmaWallpaperController
            self._plasma_controller = PlasmaWallpaperController()
        return self._plasma_controller

    def _walpe(self):
        if self._walpe_runtime is None:
            from .runtimes.walpe_runtime import WalpeRuntime
            self._walpe_runtime = WalpeRuntime(systemd=self.systemd)
        return self._walpe_runtime

    def _output_geometry(self, output: str) -> tuple[int, int, int, int] | None:
        if output == "*":
            return None
        try:
            detector = self.monitor_detector
            if detector is None:
                from .monitors import detect_all_monitors
                detector = detect_all_monitors
            for mon in detector():
                if mon.name == output and mon.width and mon.height:
                    return (int(mon.x or 0), int(mon.y or 0), int(mon.width), int(mon.height))
        except Exception:
            pass
        return None

    def _get_hardware_context(self):
        # Hardware probes invoke a small number of bounded system commands. Cache
        # their result across rapid output changes, but refresh on a later apply so
        # battery and hotplug changes are eventually reflected without a poller.
        if self._hardware_context is None or time.monotonic() - self._hardware_context_at >= 60:
            monitors = []
            try:
                detector = self.monitor_detector
                if detector is None:
                    from .monitors import detect_all_monitors
                    detector = detect_all_monitors
                detected = detector()
                monitors = detected if isinstance(detected, (list, tuple)) else []
            except Exception:
                pass
            display_info_known = bool(monitors) and all(
                monitor.name != "default"
                and isinstance(monitor.width, int) and monitor.width > 0
                and isinstance(monitor.height, int) and monitor.height > 0
                for monitor in monitors
            )
            self._hardware_context = detect_hardware_context(
                total_output_pixels=sum(
                    max(0, int(monitor.width or 0)) * max(0, int(monitor.height or 0))
                    for monitor in monitors if display_info_known
                ),
            )
            self._hardware_context = replace(
                self._hardware_context,
                monitor_count=len(monitors) if display_info_known else 0,
                max_refresh_hz=max(
                    (float(monitor.refresh_rate) for monitor in monitors
                     if display_info_known and monitor.refresh_rate is not None
                     and monitor.refresh_rate > 0),
                    default=None,
                ),
                display_info_known=display_info_known,
            )
            self._hardware_context_at = time.monotonic()
        return self._hardware_context

    def _validate_output(self, output: str) -> None:
        if not validate_output_name(output):
            raise ValueError("invalid output name")

    def _profile(self, output: str) -> dict[str, Any]:
        self._validate_output(output)
        return effective_output_config(self.config, output)

    def _client(self, output: str) -> MpvClient:
        candidates = mpv_socket_candidates(self.paths, output)
        existing = next((path for path in candidates if path.is_socket()), candidates[0])
        return MpvClient(existing)

    def _state_update(self, output: str, **changes) -> None:
        if self.state is not None:
            self.state.update_output(output, **changes)

    def _mpv_options(self, output: str, profile: dict[str, Any], wallpaper: Path | None = None) -> str:
        self.paths.mpv_socket_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        socket_path = self.paths.mpv_socket(output)
        options = [
            "load-scripts=no", "terminal=no",
            "osc=no",
            f"input-ipc-server={socket_path}",
            f"speed={profile['speed']}",
            *(f"{key}={int(profile[key])}" for key in (
                "brightness", "contrast", "gamma", "saturation", "hue"
            )),
            *([f"vf={color_filter(profile)}"] if not _is_neutral_color_filter(profile) else []),
            *self._fit_options(profile.get("fit_mode", "cover")),
            "image-display-duration=inf", "keep-open=yes",
            "vd-lavc-dr=yes", "vd-lavc-fast=yes", "framedrop=vo",
            "demuxer-max-bytes=32MiB", "demuxer-max-back-bytes=8MiB",
        ]
        options.append("sub-auto=no")
        if profile.get("loop", True):
            options.append("loop-file=inf")
        performance = self._effective_performance(profile, wallpaper)
        is_image = wallpaper is not None and wallpaper.suffix.casefold() in {
            ".jpg", ".jpeg", ".png", ".webp", ".avif", ".bmp"
        }
        hwdec_enabled = profile.get("hardware_decode", "auto") != "disabled"
        keep_cpu_filters = (
            performance.requested == PerformanceMode.ECO
            or performance.effective == PerformanceMode.ECO
            or not hwdec_enabled
        )
        has_cpu_filters = (not _is_neutral_color_filter(profile)) or (not is_image and keep_cpu_filters)
        for option in mpv_option_fragments(performance):
            if option.startswith(("vf-add=fps=", "vf-add=scale=")) and (is_image or not keep_cpu_filters):
                continue
            if not hwdec_enabled and option.startswith("hwdec="):
                continue
            if option == "hwdec=auto-safe" and has_cpu_filters:
                options.append("hwdec=auto-copy")
            else:
                options.append(option)
        # Keep the audio stream available even while muted. `no-audio` prevents
        # mpv from initializing audio output, so changing mute/volume over IPC
        # later cannot make a wallpaper audible until it is restarted.
        options.extend([
            "aid=auto",
            f"volume={int(profile.get('volume', 0))}",
            f"mute={'yes' if profile.get('muted', True) else 'no'}",
        ])
        return " ".join(options)

    def _effective_performance(self, profile: dict[str, Any], wallpaper: Path | None = None):
        requested = profile.get("performance_profile", "auto")
        context = self._get_hardware_context() if requested == "auto" else None
        if requested == "auto" and wallpaper is not None:
            try:
                if media_type_for_path(wallpaper).value == "video":
                    media = probe_media(wallpaper)
                    backend = self._detect_env().video_backend
                    plan = assess_media(media, context, backend, requested)
                    if plan.effective_profile != PerformanceMode.AUTO:
                        return effective_settings(plan.effective_profile, context)
            except (MetadataError, OSError, ValueError):
                # Probe failure is uncertainty, never grounds for rejecting native playback.
                pass
        return effective_settings(requested, context)

    @staticmethod
    def _fit_options(mode: str) -> list[str]:
        values = {
            "cover": ["video-unscaled=no", "keepaspect=yes", "panscan=1.0"],
            "contain": ["video-unscaled=no", "keepaspect=yes", "panscan=0.0"],
            "stretch": ["video-unscaled=no", "keepaspect=no", "panscan=0.0"],
        }
        if mode not in values:
            raise ValueError("invalid fit mode")
        return values[mode]

    def play(self, output: str, wallpaper: Path) -> str:
        self._validate_output(output)
        env = self._detect_env()
        if not env.supports_video_wallpaper:
            if env.compositor == "hyprland":
                raise PlaybackError(
                    "Hyprland détecté, mais mpvpaper est absent; installez-le pour appliquer un fond d’écran."
                )
            raise PlaybackError(f"{env.desktop} n'est pas pris en charge: aucun moteur de fond compatible détecté.")
        if output == "*":
            detector = self.monitor_detector
            if detector is None:
                from .monitors import detect_all_monitors
                detector = detect_all_monitors
            monitors = detector()
            targets = [monitor.name for monitor in monitors]
            if not targets:
                raise PlaybackError("no connected monitors for wildcard playback")
            strategies = [self.play(target, wallpaper) for target in targets]
            if all(strategy == "loadfile" for strategy in strategies):
                return "loadfile"
            if all(strategy == "plasma_plugin" for strategy in strategies):
                return "plasma_plugin"
            return "systemd"
        return self._play_output(output, wallpaper)

    def _play_output(self, output: str, wallpaper: Path) -> str:
        profile = self._profile(output)
        wallpaper = Path(wallpaper).expanduser().resolve()
        if not wallpaper.is_file() or wallpaper.suffix.casefold() not in MEDIA_EXTENSIONS:
            raise ValueError("wallpaper is missing or unsupported")
        env = self._detect_env()
        if env.video_backend == "walpe":
            try:
                self._walpe().apply(output, wallpaper)
            except (RuntimeError, OSError, ValueError) as error:
                self._state_update(output, status=PlaybackStatus.ERROR, last_error=str(error))
                raise PlaybackError(str(error)) from error
            self._state_update(output, path=wallpaper, status=PlaybackStatus.PLAYING,
                               position=0.0, duration=None, last_error=None)
            return "walpe"
        try:
            self.systemd.stop_output("*")
        except SystemdError:
            # A healthy existing MPV socket does not require systemd to be present.
            pass
        try:
            self.provider_manager.stop_conflicting()
            if hasattr(self.provider_manager, "stop_hyprland_shell_conflicts") and env.compositor in {
                "hyprland", "sway", "niri", "wlroots"
            }:
                self.provider_manager.stop_hyprland_shell_conflicts()
        except Exception as error:
            raise PlaybackError(str(error)) from error

        if env.video_backend == "plasma_plugin":
            try:
                self.systemd.stop_output(output)
            except SystemdError:
                pass
            self._plasma().apply(
                output,
                wallpaper,
                muted=bool(profile.get("muted", True)),
                volume=int(profile.get("volume", 0)),
                speed=float(profile.get("speed", 1.0)),
                loop=bool(profile.get("loop", True)),
                fit_mode=str(profile.get("fit_mode", "cover")),
                paused=False,
            )
            self._state_update(
                output, path=wallpaper, status=PlaybackStatus.PLAYING,
                position=0.0, duration=None, last_error=None,
            )
            return "plasma_plugin"

        is_image = wallpaper.suffix.casefold() in {".jpg", ".jpeg", ".png", ".webp", ".avif", ".bmp"}
        client = self._client(output)
        try:
            if is_image:
                filters = client.get_property("vf")
                if isinstance(filters, list):
                    client.set_property("vf", [value for value in filters if value.get("name") != "fps"])
            client.loadfile(wallpaper)
            _wait_for_media_path(client, wallpaper)
            self._apply_live_profile(client, profile)
            self._apply_hud(client, output)
            strategy = "loadfile"
        except PlaybackError:
            self.systemd.stop_output(output)
            if env.video_backend in {"gnome_wayland", "x11_mpv"}:
                self.systemd.start_output(
                    output,
                    wallpaper,
                    self._mpv_options(output, profile, wallpaper),
                    auto_pause=(bool(profile.get("auto_pause", True))
                                and self._effective_performance(profile, wallpaper).pause_on_fullscreen),
                    backend=env.video_backend,
                    socket_path=self.paths.mpv_socket(output),
                    geometry=self._output_geometry(output),
                )
            else:
                self.systemd.start_output(
                    output, wallpaper, self._mpv_options(output, profile, wallpaper),
                    auto_pause=(bool(profile.get("auto_pause", True))
                                and self._effective_performance(profile, wallpaper).pause_on_fullscreen),
                )
            strategy = "systemd"
        self._state_update(
            output, path=wallpaper, status=PlaybackStatus.PLAYING,
            position=0.0, duration=None, last_error=None,
        )
        return strategy

    def _apply_hud(self, client: MpvClient, output: str) -> None:
        self._remove_hud_track(client, output)
        if self._detect_env().video_backend != "gnome_wayland":
            return
        geometry = self._output_geometry(output)
        width, height = geometry[2:] if geometry else (1920, 1080)
        settings = preview_settings(self.hud._config, output, self._hud_previews)
        subtitle = self.hud.render(
            output, width=width, height=height, settings_override=settings,
        )
        if subtitle is not None:
            client.command("sub-add", str(subtitle), "select")

    def _remove_hud_track(self, client: MpvClient, output: str) -> None:
        """Remove only this output's generated ASS track from its MPV player."""
        tracks = client.get_property("track-list")
        for track in tracks if isinstance(tracks, list) else ():
            if not isinstance(track, dict) or track.get("type") != "sub":
                continue
            filename = track.get("external-filename")
            if isinstance(filename, str) and Path(filename) == self.hud.path(output):
                client.command("sub-remove", track["id"])

    def refresh_hud(self, output: str) -> bool:
        self._validate_output(output)
        if self._detect_env().video_backend == "gnome_wayland":
            outputs = [output] if output != "*" else self._active_hud_outputs()
            refreshed = False
            for target in outputs:
                try:
                    self._apply_hud(self._client(target), target)
                    refreshed = True
                except (PlaybackError, OSError, TimeoutError):
                    continue
            return refreshed
        return self.desktop_hud.update(self.hud._config, self._hud_previews)

    def start_hud(self):
        gnome_mpv = self._detect_env().video_backend == "gnome_wayland"
        if gnome_mpv:
            self.desktop_hud.close()
            outputs = self._active_hud_outputs()
        else:
            self.desktop_hud.start(self.hud._config, self._hud_previews)
            outputs = self._active_hud_outputs()
        for output in outputs:
            try:
                self._apply_hud(self._client(output), output)
            except (PlaybackError, OSError, TimeoutError):
                continue

    def stop_hud(self):
        if self._detect_env().video_backend == "gnome_wayland":
            for output in self._active_hud_outputs():
                try:
                    self._remove_hud_track(self._client(output), output)
                except (PlaybackError, OSError, TimeoutError):
                    continue
        self.desktop_hud.close()

    def _active_hud_outputs(self) -> list[str]:
        candidates = {output for output in self.config.outputs if output != "*"}
        if self.state is not None:
            try:
                snapshot = self.state.snapshot()
                candidates.update(
                    output for output in snapshot.outputs if output != "*"
                )
            except (AttributeError, TypeError):
                pass
        return sorted(
            output for output in candidates
            if any(path.is_socket() for path in mpv_socket_candidates(self.paths, output))
        )

    def _hud_outputs(self, output: str) -> list[str]:
        self._validate_output(output)
        if output != "*":
            return [output]
        from .monitors import detect_all_monitors, MonitorError
        try:
            return [monitor.name for monitor in (self.monitor_detector or detect_all_monitors)()]
        except MonitorError:
            return list(self.state.outputs) if self.state is not None else []

    def preview_hud(self, output: str, settings: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(settings, dict):
            raise ValueError("HUD settings must be an object")
        # Validate through the same normalization used by regular HUD rendering.
        self.hud.settings_for_output(output, settings)
        outputs = self._hud_outputs(output)
        self._hud_previews[output] = normalized_hud(effective_hud(self.hud._config, output, settings))
        refreshed = []
        if not outputs:
            self.refresh_hud("*")
        for target in outputs:
            if self.refresh_hud(target):
                refreshed.append(target)
        return {"previewed": refreshed}

    def clear_hud_preview(self, output: str) -> dict[str, Any]:
        outputs = self._hud_outputs(output)
        self._hud_previews.pop(output, None)
        refreshed = []
        if not outputs:
            self.refresh_hud("*")
        for target in outputs:
            if self.refresh_hud(target):
                refreshed.append(target)
        return {"cleared": refreshed}

    def configure_hud(self, settings: dict[str, Any]) -> None:
        self.hud.configure(normalized_hud(merge_hud(self.hud._config, settings)))
        self._hud_previews.clear()

    def stop(self, output: str) -> None:
        self._validate_output(output)
        if self._detect_env().video_backend == "plasma_plugin":
            self._plasma().stop(output)
        self.systemd.stop_output(output)
        self._state_update(output, status=PlaybackStatus.STOPPED, position=None)

    def pause(self, output: str) -> None:
        if self._detect_env().video_backend == "plasma_plugin":
            self._plasma().update_settings(output, {"Paused": True})
            self._state_update(output, status=PlaybackStatus.PAUSED)
            return
        self._client(output).set_property("pause", True)
        self._state_update(output, status=PlaybackStatus.PAUSED)

    def resume(self, output: str) -> None:
        if self._detect_env().video_backend == "plasma_plugin":
            self._plasma().update_settings(output, {"Paused": False})
            self._state_update(output, status=PlaybackStatus.PLAYING)
            return
        self._client(output).set_property("pause", False)
        self._state_update(output, status=PlaybackStatus.PLAYING)

    def toggle_pause(self, output: str) -> bool:
        if self._detect_env().video_backend == "plasma_plugin":
            current = self.state.snapshot().outputs.get(output) if self.state is not None else None
            paused = not (current is not None and current.status == PlaybackStatus.PAUSED)
            self._plasma().update_settings(output, {"Paused": paused})
            self._state_update(
                output, status=PlaybackStatus.PAUSED if paused else PlaybackStatus.PLAYING
            )
            return paused
        client = self._client(output)
        paused = not bool(client.get_property("pause"))
        client.set_property("pause", paused)
        self._state_update(
            output, status=PlaybackStatus.PAUSED if paused else PlaybackStatus.PLAYING
        )
        return paused

    def restart(self, output: str) -> None:
        self._validate_output(output)
        if self._detect_env().video_backend == "plasma_plugin":
            current = self.state.snapshot().outputs.get(output) if self.state is not None else None
            path = current.path if current is not None else None
            if path is None:
                configured = self._profile(output).get("wallpaper")
                path = Path(configured) if isinstance(configured, str) and configured else None
            if path is not None and path.is_file():
                self._play_output(output, path)
                return
        self.systemd.restart_output(output)
        self._state_update(output, status=PlaybackStatus.LOADING, position=None)

    def set_performance_profile(self, output: str, mode: PerformanceMode | str) -> str:
        """Apply a performance profile to one running output without persisting config."""
        self._validate_output(output)
        try:
            selected = mode if isinstance(mode, PerformanceMode) else PerformanceMode(mode)
        except ValueError as error:
            raise ValueError("invalid performance profile") from error
        if self._detect_env().video_backend == "plasma_plugin":
            raise PlaybackError(
                "Le backend Plasma Qt Multimedia ne permet pas d’appliquer les limites des profils Engine."
            )
        profile = self.config.outputs.setdefault(output, {})
        profile["performance_profile"] = selected.value
        current = self.state.snapshot().outputs.get(output) if self.state is not None else None
        path = current.path if current is not None else None
        if path is None:
            configured = self._profile(output).get("wallpaper")
            path = Path(configured) if isinstance(configured, str) and configured else None
        if path is not None and path.is_file():
            effective = self._profile(output)
            env = self._detect_env()
            auto_pause = (bool(effective.get("auto_pause", True))
                          and self._effective_performance(effective, path).pause_on_fullscreen)
            self.systemd.stop_output(output)
            if env.video_backend in {"gnome_wayland", "x11_mpv"}:
                self.systemd.start_output(
                    output, path, self._mpv_options(output, effective, path),
                    auto_pause=auto_pause,
                    backend=env.video_backend,
                    socket_path=self.paths.mpv_socket(output),
                    geometry=self._output_geometry(output),
                )
            else:
                self.systemd.start_output(
                    output, path, self._mpv_options(output, effective, path),
                    auto_pause=auto_pause,
                )
        self._state_update(output, performance_profile=selected)
        return selected.value

    def seek(self, output: str, seconds: float) -> None:
        seconds = self._finite_number(seconds, minimum=0)
        self._client(output).seek(seconds, "absolute")
        self._state_update(output, position=seconds)

    def seek_relative(self, output: str, delta: float) -> None:
        delta = self._finite_number(delta)
        self._client(output).seek(delta, "relative")

    def set_volume(self, output: str, volume: int) -> int:
        value = bounded_number(volume, 0, 0, 100)
        if self._detect_env().video_backend == "plasma_plugin":
            self._plasma().update_settings(output, {"Volume": value})
            self._state_update(output, volume=value)
            return value
        client = self._client(output)
        if value > 0:
            client.set_property("aid", "auto")
        client.set_property("volume", value)
        self._state_update(output, volume=value)
        return value

    def set_mute(self, output: str, muted: bool) -> None:
        if not isinstance(muted, bool):
            raise ValueError("muted must be boolean")
        if self._detect_env().video_backend == "plasma_plugin":
            self._plasma().update_settings(output, {"Muted": muted})
            self._state_update(output, muted=muted)
            return
        client = self._client(output)
        if not muted:
            client.set_property("aid", "auto")
        client.set_property("mute", muted)
        self._state_update(output, muted=muted)

    def set_speed(self, output: str, speed: float) -> float:
        value = bounded_number(speed, 1.0, 0.1, 5.0, float)
        if self._detect_env().video_backend == "plasma_plugin":
            self._plasma().update_settings(output, {"PlaybackRate": value})
            self._state_update(output, speed=value)
            return value
        self._client(output).set_property("speed", value)
        self._state_update(output, speed=value)
        return value

    def set_loop(self, output: str, enabled: bool) -> None:
        if not isinstance(enabled, bool):
            raise ValueError("enabled must be boolean")
        if self._detect_env().video_backend == "plasma_plugin":
            self._plasma().update_settings(output, {"Loops": enabled})
            return
        self._client(output).set_property("loop-file", "inf" if enabled else "no")

    def set_fit(self, output: str, mode: str) -> None:
        options = self._fit_options(mode)
        if self._detect_env().video_backend == "plasma_plugin":
            self._plasma().update_settings(output, {"FillMode": mode})
            return
        client = self._client(output)
        for option in options:
            name, value = option.split("=", 1)
            converted: Any = float(value) if name == "panscan" else value == "yes"
            client.set_property(name, converted)

    def set_color(self, output: str, color_profile: ColorProfile | dict[str, Any]) -> None:
        values = asdict(color_profile) if isinstance(color_profile, ColorProfile) else color_profile
        if not isinstance(values, dict):
            raise ValueError("invalid color profile")
        normalized = {}
        for key in COLOR_KEYS:
            low, high = (1000, 40000) if key == "temperature" else (-100, 100)
            normalized[key] = bounded_number(values.get(key), COLOR_DEFAULTS[key], low, high)
        client = self._client(output)
        for key in ("brightness", "contrast", "gamma", "saturation", "hue"):
            client.set_property(key, normalized[key])
        client.set_property("vf", color_filter(normalized))
        profile_name = values.get("name") if isinstance(values.get("name"), str) else "Custom"
        self._state_update(output, color_profile=profile_name)

    def get_state(self, output: str) -> PlaybackState:
        if self._detect_env().video_backend == "plasma_plugin":
            existing = self.state.snapshot().outputs.get(output) if self.state is not None else None
            if existing is not None:
                return existing
            profile = self._profile(output)
            configured = profile.get("wallpaper")
            return PlaybackState(
                output=output,
                status=PlaybackStatus.PLAYING if configured else PlaybackStatus.STOPPED,
                path=Path(configured) if isinstance(configured, str) and configured else None,
                volume=int(profile.get("volume", 0)),
                muted=bool(profile.get("muted", True)),
                speed=float(profile.get("speed", 1.0)),
                performance_profile=PerformanceMode.AUTO,
            )
        client = self._client(output)
        path = client.get_property("path")
        paused = client.get_property("pause")
        position = client.get_property("time-pos")
        duration = client.get_property("duration")
        volume = client.get_property("volume")
        muted = client.get_property("mute")
        speed = client.get_property("speed")
        state = PlaybackState(
            output=output,
            status=PlaybackStatus.PAUSED if paused else PlaybackStatus.PLAYING,
            path=Path(path) if isinstance(path, str) and path else None,
            position=position if isinstance(position, (int, float)) else None,
            duration=duration if isinstance(duration, (int, float)) else None,
            volume=int(volume) if isinstance(volume, (int, float)) else None,
            muted=muted if isinstance(muted, bool) else None,
            speed=float(speed) if isinstance(speed, (int, float)) else None,
            performance_profile=PerformanceMode.AUTO,
        )
        if self.state is not None:
            self.state.update_output(output, value=state)
        return state

    def _apply_live_profile(self, client: MpvClient, profile: dict[str, Any]) -> None:
        client.set_property("speed", profile["speed"])
        client.set_property("aid", "auto")
        client.set_property("volume", profile["volume"])
        client.set_property("mute", profile.get("muted", True))
        client.set_property("loop-file", "inf" if profile.get("loop", True) else "no")
        self.set_fit_via_client(client, profile.get("fit_mode", "cover"))
        normalized = {key: profile[key] for key in COLOR_KEYS}
        for key in ("brightness", "contrast", "gamma", "saturation", "hue"):
            client.set_property(key, normalized[key])
        client.set_property("vf", color_filter(normalized))

    def set_fit_via_client(self, client: MpvClient, mode: str) -> None:
        for option in self._fit_options(mode):
            name, value = option.split("=", 1)
            converted: Any = float(value) if name == "panscan" else value == "yes"
            client.set_property(name, converted)

    @staticmethod
    def _finite_number(value: Any, minimum: float | None = None) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError) as error:
            raise ValueError("value must be numeric") from error
        if not math.isfinite(number) or (minimum is not None and number < minimum):
            raise ValueError("numeric value is outside allowed range")
        return number
