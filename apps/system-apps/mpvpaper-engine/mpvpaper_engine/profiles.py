"""Performance profiles and explainable AUTO selection."""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
import os
from pathlib import Path
import re
import subprocess
from typing import Callable

from .models import AnimatedPreview, PerformanceMode


@dataclass(frozen=True, slots=True)
class HardwareContext:
    cpu_count: int
    ram_gib: float
    total_output_pixels: int
    gpu_class: str = "unknown"
    on_battery: bool = False
    power_saver: bool = False
    media_height: int | None = None
    media_fps: float | None = None
    available_hwdec: tuple[str, ...] = ()
    is_vm: bool = False
    is_software_renderer: bool = False
    system_profile: str = ""
    available_ram_gib: float | None = None
    memory_limit_gib: float | None = None
    monitor_count: int = 0
    max_refresh_hz: float | None = None
    display_info_known: bool = True


@dataclass(frozen=True, slots=True)
class EffectivePerformanceSettings:
    requested: PerformanceMode
    effective: PerformanceMode
    hwdec: str
    fps_limit: int | None
    render_height: int | None
    pause_on_fullscreen: bool
    pause_on_lock: bool
    pause_on_dpms: bool
    animated_preview: AnimatedPreview
    theme_analysis_frames: int
    reason: str


PROFILES = {
    PerformanceMode.ECO: EffectivePerformanceSettings(
        PerformanceMode.ECO, PerformanceMode.ECO, "auto-safe", 24, 720,
        True, False, False, AnimatedPreview.OFF, 2, "ECO selected",
    ),
    PerformanceMode.BALANCED: EffectivePerformanceSettings(
        PerformanceMode.BALANCED, PerformanceMode.BALANCED, "auto-safe", 30, 720,
        True, False, False, AnimatedPreview.SELECTION, 4, "BALANCED selected",
    ),
    PerformanceMode.PERFORMANCE: EffectivePerformanceSettings(
        PerformanceMode.PERFORMANCE, PerformanceMode.PERFORMANCE, "auto-safe", 60, 1440,
        True, False, False, AnimatedPreview.SELECTION, 4, "PERFORMANCE selected",
    ),
    PerformanceMode.ULTRA: EffectivePerformanceSettings(
        PerformanceMode.ULTRA, PerformanceMode.ULTRA, "auto-safe", None, None,
        False, False, False, AnimatedPreview.SELECTION, 4, "ULTRA selected",
    ),
    PerformanceMode.QUALITY: EffectivePerformanceSettings(
        PerformanceMode.QUALITY, PerformanceMode.QUALITY, "auto-safe", None, None,
        False, False, False, AnimatedPreview.SELECTION, 4, "QUALITY selected",
    ),
}


def detect_hwdec(runner: Callable = subprocess.run) -> tuple[str, ...]:
    try:
        result = runner(
            ["mpv", "--no-config", "--hwdec=help"],
            capture_output=True, text=True, timeout=5, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ()
    if result.returncode != 0:
        return ()
    known = ("vaapi", "nvdec", "vdpau", "vulkan", "drm", "cuda")
    lowered = result.stdout.casefold()
    return tuple(name for name in known if name in lowered)


def _read_number(path: Path) -> int | None:
    try:
        value = path.read_text().strip()
        if value == "max":
            return None
        number = int(value)
        return number if number >= 0 else None
    except (OSError, ValueError):
        return None


def _cgroup_file(name: str, controller: str | None = None) -> Path:
    candidates = []
    try:
        for line in Path("/proc/self/cgroup").read_text().splitlines():
            _, controllers, relative = line.split(":", 2)
            if controller is None and not controllers:
                candidates.append(Path("/sys/fs/cgroup") / relative.lstrip("/") / name)
            elif controller is not None and controller in controllers.split(","):
                candidates.extend((
                    Path("/sys/fs/cgroup") / controller / relative.lstrip("/") / name,
                    Path("/sys/fs/cgroup") / relative.lstrip("/") / name,
                ))
    except (OSError, ValueError):
        pass
    if controller is not None:
        candidates.extend((
            Path("/sys/fs/cgroup") / controller / name,
            Path("/sys/fs/cgroup") / name,
        ))
    else:
        candidates.append(Path("/sys/fs/cgroup") / name)
    return next((path for path in candidates if path.is_file()), candidates[-1])


def _memory_values() -> tuple[int, int | None, int | None]:
    """Return effective total, conservative available memory, and cgroup cap."""
    total = available = 0
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, _, raw = line.partition(":")
            if key in {"MemTotal", "MemAvailable"}:
                value = int(raw.split()[0]) * 1024
                if key == "MemTotal":
                    total = value
                else:
                    available = value
    except (OSError, ValueError, IndexError):
        pass

    limit = _read_number(_cgroup_file("memory.max"))
    current = _read_number(_cgroup_file("memory.current"))
    if limit is None:
        # cgroup v1 reports "-1" for unlimited memory.
        legacy_limit = _read_number(_cgroup_file("memory.limit_in_bytes", "memory"))
        legacy_current = _read_number(_cgroup_file("memory.usage_in_bytes", "memory"))
        if legacy_limit is not None and legacy_limit < (1 << 60):
            limit, current = legacy_limit, legacy_current

    effective_total = min(total, limit) if total and limit else (total or limit or 0)
    if available:
        if limit and current is None:
            effective_available = 0
        else:
            effective_available = min(available, max(0, limit - (current or 0))) if limit else available
    else:
        effective_available = (
            max(0, effective_total - current)
            if limit and current is not None else 0
        )
    return effective_total, effective_available, limit


def _cpu_count() -> int:
    count = os.cpu_count() or 1
    cpuset = _cgroup_file("cpuset.cpus.effective")
    if not cpuset.is_file():
        cpuset = _cgroup_file("cpuset.cpus", "cpuset")
    try:
        raw = cpuset.read_text().strip()
        allowed = 0
        for part in raw.split(","):
            start, separator, end = part.partition("-")
            allowed += (int(end) - int(start) + 1) if separator else 1
        if allowed > 0:
            count = min(count, allowed)
    except (OSError, ValueError):
        pass
    try:
        quota, period = _cgroup_file("cpu.max").read_text().split()[:2]
        if quota != "max":
            count = min(count, max(1, math.ceil(int(quota) / int(period))))
    except (OSError, ValueError, ZeroDivisionError):
        try:
            quota = int(_cgroup_file("cpu.cfs_quota_us", "cpu").read_text())
            period = int(_cgroup_file("cpu.cfs_period_us", "cpu").read_text())
            if quota > 0 and period > 0:
                count = min(count, max(1, math.ceil(quota / period)))
        except (OSError, ValueError, ZeroDivisionError):
            pass
    return max(1, count)


def _detect_gpu_class() -> str:
    """Classify only clear sysfs cases; ambiguous multi-GPU systems stay unknown."""
    devices = []
    for device_dir in Path("/sys/class/drm").glob("card[0-9]*"):
        if re.fullmatch(r"card\d+", device_dir.name) is None:
            continue
        device = device_dir / "device"
        vendor = _read_number(device / "vendor")
        if vendor is None:
            try:
                vendor = int((device / "vendor").read_text().strip(), 16)
            except (OSError, ValueError):
                continue
        boot_vga = _read_number(device / "boot_vga")
        devices.append((vendor, boot_vga == 1))
    if not devices:
        return "unknown"
    if any(vendor in {0x1002, 0x10DE} and not boot for vendor, boot in devices):
        return "discrete"
    if len(devices) == 1 and devices[0][0] == 0x8086 and devices[0][1]:
        return "integrated"
    return "unknown"


def _detect_power_saver() -> bool:
    try:
        profile = Path("/sys/firmware/acpi/platform_profile").read_text().strip().casefold()
        return profile in {"low-power", "powersave", "power-saver"}
    except OSError:
        return False


def recommended_gui_workers() -> int:
    """Keep media and discovery work concurrency modest on constrained hosts."""
    cpu_count = _cpu_count()
    total_bytes, available_bytes, _ = _memory_values()
    gib = 1024 ** 3
    if cpu_count <= 2 or total_bytes < 4 * gib or available_bytes < 1536 * 1024 ** 2:
        return 1
    if cpu_count <= 4 or total_bytes < 8 * gib:
        return 2
    return 3


def detect_hardware_context(
    *,
    total_output_pixels: int = 0,
    gpu_class: str = "unknown",
    media_height: int | None = None,
    media_fps: float | None = None,
    runner: Callable = subprocess.run,
) -> HardwareContext:
    total_bytes, available_bytes, memory_limit_bytes = _memory_values()
    supplies = Path("/sys/class/power_supply")
    batteries = list(supplies.glob("BAT*")) if supplies.is_dir() else []
    mains = list(supplies.glob("AC*/online")) + list(supplies.glob("ADP*/online"))
    online = False
    for path in mains:
        try:
            online = online or path.read_text().strip() == "1"
        except OSError:
            continue
    on_battery = bool(batteries) and not online
    is_vm = False
    try:
        virt = runner(["systemd-detect-virt"], capture_output=True, text=True, timeout=2, check=False)
        if virt.returncode == 0 and virt.stdout.strip() not in {"none", ""}:
            is_vm = True
    except (OSError, subprocess.TimeoutExpired):
        pass
    is_software_renderer = os.environ.get("LIBGL_ALWAYS_SOFTWARE") == "1"
    system_profile = ""
    state_dir = Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local/state")) / "deblestia/setup"
    profile_file = state_dir / "profile"
    try:
        if profile_file.is_file():
            system_profile = profile_file.read_text().strip().upper()
    except OSError:
        pass
    return HardwareContext(
        cpu_count=_cpu_count(),
        ram_gib=total_bytes / (1024 ** 3),
        total_output_pixels=max(0, int(total_output_pixels)),
        gpu_class=(gpu_class if gpu_class in {"integrated", "discrete"} else _detect_gpu_class()),
        on_battery=on_battery,
        power_saver=_detect_power_saver(),
        media_height=media_height,
        media_fps=media_fps,
        # Backend presence is not evidence that this file can be decoded by it;
        # avoid spawning MPV during detection until a media-specific probe exists.
        available_hwdec=(),
        is_vm=is_vm,
        is_software_renderer=is_software_renderer,
        system_profile=system_profile,
        available_ram_gib=available_bytes / (1024 ** 3),
        memory_limit_gib=memory_limit_bytes / (1024 ** 3) if memory_limit_bytes else None,
    )


def select_auto(context: HardwareContext) -> tuple[PerformanceMode, str]:
    if context.power_saver or context.on_battery:
        return PerformanceMode.ECO, "battery or power-saver active"
    if context.is_software_renderer:
        return PerformanceMode.ECO, "software rendering active"
    if context.is_vm or context.system_profile in {"LITE", "LEGACY"}:
        return PerformanceMode.ECO, "virtual machine or LITE profile active"
    if context.cpu_count <= 2 or context.ram_gib < 4 or (
        context.available_ram_gib is not None and context.available_ram_gib < 2
    ):
        return PerformanceMode.ECO, "limited CPU or RAM"
    if context.ram_gib <= 8:
        return PerformanceMode.BALANCED, "4–8 GiB RAM profile"
    if not context.display_info_known:
        return PerformanceMode.BALANCED, "display workload unknown; using a conservative limit"
    if context.total_output_pixels >= 8_000_000 or (
        context.monitor_count >= 3 and context.total_output_pixels > 4_000_000
    ):
        return PerformanceMode.BALANCED, "large combined display workload"
    if (
        context.total_output_pixels > 4_000_000
        and context.max_refresh_hz is not None
        and context.max_refresh_hz >= 120
    ):
        return PerformanceMode.BALANCED, "high refresh rate across a large display workload"
    if context.gpu_class == "integrated" and context.total_output_pixels > 4_000_000:
        return PerformanceMode.BALANCED, "integrated GPU driving a high pixel count"
    if (
        context.gpu_class == "discrete"
        and context.cpu_count >= 6
        and context.ram_gib >= 16
        and (context.available_ram_gib is None or context.available_ram_gib >= 4)
    ):
        # hwdec help lists compiled backends; it cannot prove this driver's support
        # for the selected codec/profile. Keep AUTO bounded until per-media runtime
        # decoding has been observed successfully.
        return PerformanceMode.PERFORMANCE, "ample memory and a discrete GPU; decode support remains media-dependent"
    if context.ram_gib >= 8:
        return PerformanceMode.PERFORMANCE, "8–16 GiB RAM performance profile"
    return PerformanceMode.BALANCED, "balanced default for detected resources"


def effective_settings(
    requested: PerformanceMode | str,
    context: HardwareContext | None = None,
) -> EffectivePerformanceSettings:
    try:
        mode = requested if isinstance(requested, PerformanceMode) else PerformanceMode(requested)
    except ValueError as error:
        raise ValueError("invalid performance profile") from error
    if mode != PerformanceMode.AUTO:
        return PROFILES[mode]
    if context is None:
        context = HardwareContext(4, 8, 2_073_600)
    selected, reason = select_auto(context)
    settings = PROFILES[selected]
    fps_limit = settings.fps_limit
    if fps_limit is not None and context.media_fps is not None:
        fps_limit = max(1, min(fps_limit, round(context.media_fps)))
    render_height = settings.render_height
    if render_height is not None and context.media_height is not None:
        render_height = min(render_height, context.media_height)
    return replace(
        settings, requested=PerformanceMode.AUTO,
        fps_limit=fps_limit, render_height=render_height, reason=reason,
    )


def mpv_option_fragments(settings: EffectivePerformanceSettings) -> list[str]:
    options = [f"hwdec={settings.hwdec}"] if settings.hwdec else []
    if settings.fps_limit is not None:
        options.append(f"vf-add=fps=fps={settings.fps_limit}")
    if settings.render_height is not None:
        options.append(
            f"vf-add=scale=-2:{settings.render_height}:force_original_aspect_ratio=decrease"
        )
    return options
