"""Multi-source battery detection backend for PeriphX.

Combines:
1. Linux `/sys/class/power_supply/` (system/laptop batteries & USB/HID peripheral batteries).
2. BlueZ D-Bus `org.bluez.Battery1` via `backends.bluetooth`.

Strict separation: system/laptop batteries (e.g. `BAT0`) are never attributed to
keyboards, mice, or gamepads. Unknown levels are always `None` (never `0`).
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

POWER_SUPPLY_ROOT = Path("/sys/class/power_supply")
ESTIMATES_SCHEMA_VERSION = 1


def default_estimates_path() -> Path:
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return config_home / "periphx" / "battery_estimates.json"


def _read_text(path: Path) -> str | None:
    try:
        if path.is_file():
            return path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return None


def _parse_capacity(raw: str | None) -> int | None:
    if raw is None:
        return None
    try:
        value = int(raw)
    except ValueError:
        return None
    if 0 <= value <= 100:
        return value
    return None


def _normalize_status(percent: int | None, raw_status: str | None, raw_level: str | None) -> str:
    st = (raw_status or "").casefold()
    lvl = (raw_level or "").casefold()
    if st == "charging":
        return "charging"
    if st == "full":
        return "full"
    if lvl == "critical" or (percent is not None and percent <= 10):
        return "critical"
    if lvl == "low" or (percent is not None and percent <= 20):
        return "low"
    if st == "discharging" and percent is not None:
        return "discharging"
    if percent is not None:
        return "detected"
    return "unknown"


def _make_record(
    *,
    name: str,
    scope: str,
    source: str,
    percent: int | None,
    raw_status: str | None = None,
    raw_level: str | None = None,
    manufacturer: str | None = None,
    model: str | None = None,
    device_path: str | None = None,
    address: str | None = None,
    measurement_kind: str | None = None,
) -> dict[str, Any]:
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    available = percent is not None or bool(raw_status)
    status = _normalize_status(percent, raw_status, raw_level) if available else "unavailable"
    kind = measurement_kind or ("measured" if percent is not None else "unknown")
    return {
        "name": name,
        "scope": scope,
        "source": source,
        "measurement_kind": kind,
        "available": available,
        "percentage": percent,
        "status": status,
        "confidence": "high" if percent is not None else ("medium" if raw_status else "none"),
        "manufacturer": manufacturer,
        "model": model,
        "device_path": device_path,
        "address": address,
        "last_updated": now,
    }


def read_power_supply(root: Path = POWER_SUPPLY_ROOT) -> list[dict[str, Any]]:
    """Scan a `power_supply` directory and classify system vs peripheral batteries."""
    results: list[dict[str, Any]] = []
    if not root.is_dir():
        return results
    for entry in sorted(root.iterdir()):
        supply_type = (_read_text(entry / "type") or "").casefold()
        if supply_type and supply_type != "battery":
            continue
        percent = _parse_capacity(_read_text(entry / "capacity"))
        raw_status = _read_text(entry / "status")
        raw_level = _read_text(entry / "capacity_level")
        raw_scope = (_read_text(entry / "scope") or "").casefold()
        if percent is None and raw_status is None and raw_level is None:
            continue
        try:
            dev_target = str((entry / "device").resolve()) if (entry / "device").exists() else None
        except OSError:
            dev_target = None
        is_device = (
            raw_scope == "device"
            or any(tag in entry.name.casefold() for tag in ("hidpp", "ps-controller", "gip", "sony", "wacom"))
            or (dev_target is not None and any(bus in dev_target.casefold() for bus in ("/usb", "/bluetooth", "/hid")))
        )
        scope = "device" if is_device else "system"
        results.append(
            _make_record(
                name=entry.name,
                scope=scope,
                source="power_supply",
                percent=percent,
                raw_status=raw_status,
                raw_level=raw_level,
                manufacturer=_read_text(entry / "manufacturer"),
                model=_read_text(entry / "model_name"),
                device_path=dev_target,
            )
        )
    return results


def read_bluetooth_batteries(bt_snapshot: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Extract battery records from a BlueZ D-Bus snapshot."""
    if bt_snapshot is None:
        try:
            from . import bluetooth
            bt_snapshot = bluetooth.status()
        except Exception:
            return []
    if not bt_snapshot or not bt_snapshot.get("available"):
        return []
    results: list[dict[str, Any]] = []
    for dev in bt_snapshot.get("devices") or []:
        pct = dev.get("battery_percent")
        if pct is None:
            continue
        if not (0 <= int(pct) <= 100):
            continue
        results.append(
            _make_record(
                name=dev.get("name") or dev.get("address") or "Bluetooth",
                scope="device",
                source="bluez_dbus",
                percent=int(pct),
                raw_status="discharging" if dev.get("connected") else None,
                address=dev.get("address"),
                device_path=dev.get("path"),
            )
        )
    return results


def snapshot(
    power_supply_root: Path = POWER_SUPPLY_ROOT,
    bt_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return all detected system and peripheral batteries with low-battery alerts."""
    sys_bats = []
    dev_bats = []
    for item in read_power_supply(power_supply_root):
        (dev_bats if item["scope"] == "device" else sys_bats).append(item)
    dev_bats.extend(read_bluetooth_batteries(bt_snapshot))
    low_alerts = [
        item for item in [*sys_bats, *dev_bats]
        if item["status"] in ("low", "critical")
    ]
    return {
        "system": sys_bats,
        "devices": dev_bats,
        "low_alerts": low_alerts,
        "total": len(sys_bats) + len(dev_bats),
    }


def scan_hid_descriptor_battery_fields(descriptor: bytes) -> list[dict[str, Any]]:
    """Read-only HID report descriptor scanner for Battery System / Strength usages."""
    fields: list[dict[str, Any]] = []
    i = 0
    usage_page = 0
    report_id: int | None = None
    report_size = 0
    report_count = 0
    usages: list[int] = []
    n = len(descriptor)
    while i < n:
        prefix = descriptor[i]
        i += 1
        if prefix == 0xFE:
            if i + 2 > n:
                break
            i += 2 + descriptor[i]
            continue
        size_code = prefix & 0x03
        data_len = 4 if size_code == 3 else size_code
        if i + data_len > n:
            break
        val = int.from_bytes(descriptor[i : i + data_len], "little", signed=False)
        i += data_len
        item_type = (prefix >> 2) & 0x03
        item_tag = (prefix >> 4) & 0x0F
        if item_type == 1 and item_tag == 0x0:
            usage_page = val
        elif item_type == 1 and item_tag == 0x7:
            report_size = val
        elif item_type == 1 and item_tag == 0x8:
            report_id = val
        elif item_type == 1 and item_tag == 0x9:
            report_count = val
        elif item_type == 2 and item_tag == 0x0:
            usages.append(val)
        elif item_type == 0 and item_tag in (0x8, 0x9, 0xB):
            report_type = {0x8: "input", 0x9: "output", 0xB: "feature"}[item_tag]
            for usage in usages:
                if usage_page in (0x84, 0x85) or (usage_page == 0x06 and usage == 0x20):
                    fields.append({
                        "report_type": report_type,
                        "report_id": report_id,
                        "usage_page": usage_page,
                        "usage_id": usage,
                        "bit_size": report_size,
                        "report_count": report_count,
                    })
            usages.clear()
        elif item_type == 0 and item_tag in (0xA, 0xC):
            usages.clear()
    return fields


class BatteryCache:
    """Lightweight TTL cache to avoid hammering sysfs/BlueZ/HID nodes."""

    def __init__(self, ttl_seconds: float = 15.0) -> None:
        self.ttl_seconds = ttl_seconds
        self._last_ts: float | None = None
        self._cached: dict[str, Any] | None = None

    def get(self, collector, *, force: bool = False, now: float | None = None) -> dict[str, Any]:
        ts = time.monotonic() if now is None else now
        if not force and self._cached is not None and self._last_ts is not None:
            if (ts - self._last_ts) < self.ttl_seconds:
                return self._cached
        result = collector()
        self._cached = result
        self._last_ts = ts
        return result


class BatteryEstimator:
    """Honest software-only battery estimator for devices with no hardware telemetry.

    Uses calibrated active-usage time since the last manual full charge.
    Radio/input latency is intentionally *not* converted into a fake percentage;
    unexpected disconnects are surfaced separately as a link/battery warning hint.
    All readings carry ``measurement_kind="estimated"`` and ``confidence="low"``.
    """

    def __init__(self) -> None:
        self._profiles: dict[str, dict[str, Any]] = {}

    def register_device(
        self,
        device_id: str,
        *,
        rated_active_hours: float,
        name: str | None = None,
        charged_at: float | None = None,
    ) -> None:
        if rated_active_hours <= 0:
            raise ValueError("rated_active_hours must be > 0")
        now = time.time() if charged_at is None else charged_at
        self._profiles[device_id] = {
            "name": name or device_id,
            "rated_active_hours": float(rated_active_hours),
            "active_seconds": 0.0,
            "charged_at": now,
            "unexpected_disconnects": 0,
            "last_jitter_ms": None,
        }

    def mark_charged(self, device_id: str, *, charged_at: float | None = None) -> None:
        profile = self._profiles[device_id]
        profile["active_seconds"] = 0.0
        profile["charged_at"] = time.time() if charged_at is None else charged_at
        profile["unexpected_disconnects"] = 0

    def record_activity(self, device_id: str, active_seconds: float) -> None:
        if active_seconds < 0:
            raise ValueError("active_seconds must be >= 0")
        self._profiles[device_id]["active_seconds"] += float(active_seconds)

    def record_link_event(
        self,
        device_id: str,
        *,
        unexpected_disconnect: bool = False,
        jitter_ms: float | None = None,
    ) -> None:
        profile = self._profiles[device_id]
        if unexpected_disconnect:
            profile["unexpected_disconnects"] += 1
        if jitter_ms is not None and jitter_ms >= 0:
            profile["last_jitter_ms"] = float(jitter_ms)

    def estimate(self, device_id: str) -> dict[str, Any]:
        profile = self._profiles[device_id]
        rated_h = profile["rated_active_hours"]
        used_h = profile["active_seconds"] / 3600.0
        remaining_h = max(0.0, rated_h - used_h)
        percent = int(round(max(0.0, min(100.0, (remaining_h / rated_h) * 100.0))))
        if percent <= 10:
            status = "critical"
        elif percent <= 20:
            status = "low"
        else:
            status = "discharging"
        link_warning = profile["unexpected_disconnects"] >= 2
        return {
            "name": profile["name"],
            "device_id": device_id,
            "scope": "device",
            "source": "usage_estimate",
            "measurement_kind": "estimated",
            "confidence": "low",
            "available": True,
            "percentage": percent,
            "status": status,
            "remaining_hours_est": round(remaining_h, 2),
            "used_hours": round(used_h, 2),
            "rated_active_hours": rated_h,
            "unexpected_disconnects": profile["unexpected_disconnects"],
            "last_jitter_ms": profile["last_jitter_ms"],
            "link_warning": link_warning,
            "basis": "active_usage_time",
            "note": (
                "Estimation basée sur le temps d'utilisation déclaré depuis la dernière charge "
                "(pas une mesure matérielle)."
            ),
            "last_updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }

    def has_device(self, device_id: str) -> bool:
        return device_id in self._profiles

    def save(self, path: Path | None = None) -> Path:
        target = default_estimates_path() if path is None else Path(path)
        if target.parent.is_symlink() or target.is_symlink():
            raise ValueError("refus d'écrire battery_estimates.json sur un lien symbolique")
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        target.parent.chmod(0o700)
        payload = {
            "schema_version": ESTIMATES_SCHEMA_VERSION,
            "profiles": self._profiles,
        }
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=target.parent,
                prefix=".battery-est-",
                delete=False,
            ) as stream:
                tmp_path = Path(stream.name)
                json.dump(payload, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            tmp_path.chmod(0o600)
            os.replace(tmp_path, target)
        finally:
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink()
        return target

    @classmethod
    def load(cls, path: Path | None = None) -> BatteryEstimator:
        est = cls()
        source = default_estimates_path() if path is None else Path(path)
        if source.parent.is_symlink() or source.is_symlink() or not source.is_file():
            return est
        try:
            data = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError):
            return est
        if not isinstance(data, dict) or data.get("schema_version") != ESTIMATES_SCHEMA_VERSION:
            return est
        profiles = data.get("profiles")
        if not isinstance(profiles, dict):
            return est
        for device_id, raw in profiles.items():
            if not isinstance(device_id, str) or not isinstance(raw, dict):
                continue
            rated = raw.get("rated_active_hours")
            if not isinstance(rated, (int, float)) or rated <= 0:
                continue
            est._profiles[device_id] = {
                "name": str(raw.get("name") or device_id),
                "rated_active_hours": float(rated),
                "active_seconds": max(0.0, float(raw.get("active_seconds") or 0.0)),
                "charged_at": float(raw.get("charged_at") or time.time()),
                "unexpected_disconnects": max(0, int(raw.get("unexpected_disconnects") or 0)),
                "last_jitter_ms": (
                    float(raw["last_jitter_ms"])
                    if isinstance(raw.get("last_jitter_ms"), (int, float))
                    else None
                ),
            }
        return est
