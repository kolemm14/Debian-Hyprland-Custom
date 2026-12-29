"""Lightweight system telemetry reader for the PeriphX Dashboard.

Reads real CPU, memory, and thermal sensor metrics from Linux `/proc` and `/sys`
with zero subprocess calls and graceful fallbacks.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

_PREV_CPU: tuple[int, int] | None = None


def memory_usage() -> dict[str, Any]:
    mem_total_kb = 0
    mem_avail_kb = 0
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                mem_total_kb = int(line.split()[1])
            elif line.startswith("MemAvailable:"):
                mem_avail_kb = int(line.split()[1])
    except (OSError, ValueError):
        return {"used_gb": None, "total_gb": None, "percent": None}
    if mem_total_kb <= 0:
        return {"used_gb": None, "total_gb": None, "percent": None}
    used_kb = max(0, mem_total_kb - mem_avail_kb)
    return {
        "used_gb": round(used_kb / (1024 * 1024), 1),
        "total_gb": round(mem_total_kb / (1024 * 1024), 1),
        "percent": round(100.0 * used_kb / mem_total_kb, 1),
    }


def cpu_usage() -> float | None:
    global _PREV_CPU
    try:
        first = Path("/proc/stat").read_text(encoding="utf-8").splitlines()[0]
        parts = [int(value) for value in first.split()[1:9]]
        idle = parts[3] + (parts[4] if len(parts) > 4 else 0)
        total = sum(parts)
    except (OSError, ValueError, IndexError):
        return None
    if _PREV_CPU is None:
        _PREV_CPU = (total, idle)
        return None
    prev_total, prev_idle = _PREV_CPU
    _PREV_CPU = (total, idle)
    delta_total = total - prev_total
    delta_idle = idle - prev_idle
    if delta_total <= 0:
        return None
    return round(100.0 * (delta_total - delta_idle) / delta_total, 1)


def cpu_temperature() -> float | None:
    thermal = Path("/sys/class/thermal")
    if not thermal.is_dir():
        return None
    preferred: list[float] = []
    fallback: list[float] = []
    for zone in sorted(thermal.glob("thermal_zone*")):
        temp_file = zone / "temp"
        type_file = zone / "type"
        try:
            raw_temp = int(temp_file.read_text(encoding="utf-8").strip())
            celsius = raw_temp / 1000.0 if raw_temp > 200 else float(raw_temp)
            if not (0.0 < celsius < 130.0):
                continue
            label = type_file.read_text(encoding="utf-8").strip().casefold() if type_file.is_file() else ""
            if any(marker in label for marker in ("x86_pkg", "cpu", "coretemp", "k10temp", "tctl")):
                preferred.append(celsius)
            else:
                fallback.append(celsius)
        except (OSError, ValueError):
            continue
    chosen = preferred or fallback
    return round(max(chosen), 1) if chosen else None


def snapshot() -> dict[str, Any]:
    return {
        "memory": memory_usage(),
        "cpu_percent": cpu_usage(),
        "temperature_c": cpu_temperature(),
    }
