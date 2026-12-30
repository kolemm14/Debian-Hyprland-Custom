"""Bluetooth backend for PeriphX.

Prefers structured BlueZ D-Bus communication via GLib/Gio (`org.bluez`).
Falls back cleanly to `bluetoothctl` only when D-Bus is unavailable.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from typing import Any

BLUEZ_BUS = "org.bluez"
OBJECT_MANAGER_IFACE = "org.freedesktop.DBus.ObjectManager"
ADAPTER_IFACE = "org.bluez.Adapter1"
DEVICE_IFACE = "org.bluez.Device1"
BATTERY_IFACE = "org.bluez.Battery1"
PROPS_IFACE = "org.freedesktop.DBus.Properties"
MAC_RE = re.compile(r"^[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}$")


def _get_system_bus():
    try:
        from gi.repository import Gio
        return Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    except Exception:
        return None


def _run_bluetoothctl(args: list[str], timeout: float = 5.0) -> tuple[int, str, str]:
    if not shutil.which("bluetoothctl"):
        return -1, "", "bluetoothctl introuvable"
    try:
        completed = subprocess.run(
            ["bluetoothctl", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return completed.returncode, completed.stdout, completed.stderr
    except (OSError, subprocess.TimeoutExpired) as error:
        return -1, "", str(error)


def _dbus_snapshot() -> dict[str, Any] | None:
    bus = _get_system_bus()
    if bus is None:
        return None
    try:
        from gi.repository import GLib
        reply = bus.call_sync(
            BLUEZ_BUS,
            "/",
            OBJECT_MANAGER_IFACE,
            "GetManagedObjects",
            None,
            GLib.VariantType("(a{oa{sa{sv}}})"),
            0,
            2500,
            None,
        )
        objects = reply.unpack()[0]
    except Exception as error:
        return {
            "backend": "dbus",
            "available": False,
            "adapters": [],
            "devices": [],
            "error": str(error),
        }

    adapters: list[dict[str, Any]] = []
    devices: list[dict[str, Any]] = []
    for path, ifaces in objects.items():
        if ADAPTER_IFACE in ifaces:
            props = ifaces[ADAPTER_IFACE]
            adapters.append({
                "path": path,
                "address": str(props.get("Address", "")),
                "name": str(props.get("Alias") or props.get("Name") or path),
                "powered": bool(props.get("Powered", False)),
                "discovering": bool(props.get("Discovering", False)),
                "pairable": bool(props.get("Pairable", False)),
            })
        if DEVICE_IFACE in ifaces:
            props = ifaces[DEVICE_IFACE]
            battery_props = ifaces.get(BATTERY_IFACE) or {}
            battery_pct = battery_props.get("Percentage")
            devices.append({
                "path": path,
                "address": str(props.get("Address", "")),
                "name": str(props.get("Alias") or props.get("Name") or props.get("Address", "")),
                "adapter": str(props.get("Adapter", "")),
                "paired": bool(props.get("Paired", False)),
                "bonded": bool(props.get("Bonded", False)),
                "trusted": bool(props.get("Trusted", False)),
                "connected": bool(props.get("Connected", False)),
                "icon": str(props.get("Icon", "")),
                "battery_percent": int(battery_pct) if battery_pct is not None else None,
            })
    devices.sort(key=lambda item: (not item["connected"], not item["paired"], item["name"].casefold()))
    return {
        "backend": "dbus",
        "available": True,
        "adapters": adapters,
        "devices": devices,
        "error": None,
    }


def _bluetoothctl_snapshot() -> dict[str, Any]:
    code, show_out, show_err = _run_bluetoothctl(["show"], timeout=3.0)
    if code != 0 and not show_out:
        return {
            "backend": "bluetoothctl",
            "available": False,
            "adapters": [],
            "devices": [],
            "error": show_err.strip() or "BlueZ indisponible",
        }
    adapters = [{
        "path": "default",
        "address": "",
        "name": "Adaptateur Bluetooth",
        "powered": "Powered: yes" in show_out,
        "discovering": "Discovering: yes" in show_out,
        "pairable": "Pairable: yes" in show_out,
    }]
    _, connected_out, _ = _run_bluetoothctl(["devices", "Connected"], timeout=3.0)
    connected_macs = {
        parts[1]
        for line in connected_out.splitlines()
        if (parts := line.split(None, 2)) and len(parts) >= 2 and parts[0] == "Device"
    }
    _, devices_out, _ = _run_bluetoothctl(["devices"], timeout=3.0)
    devices: list[dict[str, Any]] = []
    for line in devices_out.splitlines():
        parts = line.split(None, 2)
        if len(parts) >= 3 and parts[0] == "Device":
            mac = parts[1]
            devices.append({
                "path": mac,
                "address": mac,
                "name": parts[2].strip(),
                "adapter": "default",
                "paired": True,
                "bonded": None,
                "trusted": False,
                "connected": mac in connected_macs,
                "icon": "",
                "battery_percent": None,
            })
    return {
        "backend": "bluetoothctl",
        "available": True,
        "adapters": adapters,
        "devices": devices,
        "error": None,
    }


def status() -> dict[str, Any]:
    """Return Bluetooth adapters and known devices via D-Bus or bluetoothctl fallback."""
    snapshot = _dbus_snapshot()
    if snapshot is not None and snapshot.get("available"):
        return snapshot
    fallback = _bluetoothctl_snapshot()
    if fallback.get("available"):
        return fallback
    return snapshot or fallback


def _device_path_for_mac(mac: str) -> str | None:
    if not MAC_RE.match(mac):
        return None
    snap = _dbus_snapshot()
    if not snap or not snap.get("available"):
        return None
    for device in snap["devices"]:
        if device["address"].upper() == mac.upper():
            return device["path"]
    return None


def _call_device_method(mac: str, method: str, cli_action: str) -> dict[str, Any]:
    if not MAC_RE.match(mac):
        return {"ok": False, "error": "adresse MAC invalide"}
    bus = _get_system_bus()
    path = _device_path_for_mac(mac)
    if bus is not None and path is not None:
        try:
            bus.call_sync(BLUEZ_BUS, path, DEVICE_IFACE, method, None, None, 0, 15000, None)
            return {"ok": True, "backend": "dbus", "address": mac, "action": cli_action}
        except Exception as error:
            return {"ok": False, "backend": "dbus", "error": str(error)}
    code, stdout, stderr = _run_bluetoothctl([cli_action, mac], timeout=12.0)
    if code != 0:
        return {"ok": False, "backend": "bluetoothctl", "error": (stderr or stdout).strip()}
    return {"ok": True, "backend": "bluetoothctl", "address": mac, "action": cli_action}


def connect(mac: str) -> dict[str, Any]:
    return _call_device_method(mac, "Connect", "connect")


def disconnect(mac: str) -> dict[str, Any]:
    return _call_device_method(mac, "Disconnect", "disconnect")


def pair(mac: str) -> dict[str, Any]:
    return _call_device_method(mac, "Pair", "pair")


def remove(mac: str) -> dict[str, Any]:
    if not MAC_RE.match(mac):
        return {"ok": False, "error": "adresse MAC invalide"}
    bus = _get_system_bus()
    snap = _dbus_snapshot()
    if bus is not None and snap and snap.get("available"):
        for device in snap["devices"]:
            if device["address"].upper() == mac.upper() and device.get("adapter"):
                try:
                    from gi.repository import GLib
                    bus.call_sync(
                        BLUEZ_BUS,
                        device["adapter"],
                        ADAPTER_IFACE,
                        "RemoveDevice",
                        GLib.Variant("(o)", (device["path"],)),
                        None,
                        0,
                        8000,
                        None,
                    )
                    return {"ok": True, "backend": "dbus", "address": mac, "action": "remove"}
                except Exception as error:
                    return {"ok": False, "backend": "dbus", "error": str(error)}
    code, stdout, stderr = _run_bluetoothctl(["remove", mac], timeout=8.0)
    if code != 0:
        return {"ok": False, "backend": "bluetoothctl", "error": (stderr or stdout).strip()}
    return {"ok": True, "backend": "bluetoothctl", "address": mac, "action": "remove"}


def is_gamepad_device(device: dict[str, Any]) -> bool:
    icon = str(device.get("icon") or "").casefold()
    name = str(device.get("name") or "").casefold()
    return icon == "input-gaming" or any(
        tag in name for tag in ("controller", "gamepad", "dualshock", "dualsense", "xbox", "shanwan")
    )


def needs_pairing_repair(device: dict[str, Any]) -> bool:
    """Return True when BlueZ shows a connected, paired device without a bond key.

    Without `Bonded: true`, BlueZ skips creating `/sys/bus/hid/devices/*` and
    `/dev/input/event*`, so neither Linux nor PeriphX can see the controller.
    """
    return bool(device.get("connected")) and bool(device.get("paired")) and device.get("bonded") is False


def trust(mac: str) -> dict[str, Any]:
    if not MAC_RE.match(mac):
        return {"ok": False, "error": "adresse MAC invalide"}
    bus = _get_system_bus()
    path = _device_path_for_mac(mac)
    if bus is not None and path is not None:
        try:
            from gi.repository import GLib
            bus.call_sync(
                BLUEZ_BUS,
                path,
                PROPS_IFACE,
                "Set",
                GLib.Variant("(ssv)", (DEVICE_IFACE, "Trusted", GLib.Variant("b", True))),
                None,
                0,
                5000,
                None,
            )
            return {"ok": True, "backend": "dbus", "address": mac, "action": "trust"}
        except Exception as error:
            return {"ok": False, "backend": "dbus", "error": str(error)}
    code, stdout, stderr = _run_bluetoothctl(["trust", mac], timeout=8.0)
    if code != 0:
        return {"ok": False, "backend": "bluetoothctl", "error": (stderr or stdout).strip()}
    return {"ok": True, "backend": "bluetoothctl", "address": mac, "action": "trust"}


def repair_pairing(mac: str) -> dict[str, Any]:
    """Remove an incomplete (unbonded) BlueZ pairing so the user can re-pair cleanly."""
    if not MAC_RE.match(mac):
        return {"ok": False, "error": "adresse MAC invalide"}
    res = remove(mac)
    if not res.get("ok"):
        return res
    return {
        "ok": True,
        "backend": res.get("backend"),
        "address": mac,
        "action": "repair_pairing",
        "message": (
            f"Ancien appairage {mac} supprimé. Mettez la manette en mode appairage "
            "(ex. SHARE + PS), puis cliquez « Scanner (10 s) »."
        ),
    }


def _adapter_path() -> str | None:
    snap = _dbus_snapshot()
    if not snap or not snap.get("available"):
        return None
    adapters = snap.get("adapters") or []
    return str(adapters[0]["path"]) if adapters else None


def ensure_adapter_ready() -> dict[str, Any]:
    """Ensure the default BlueZ adapter is powered and pairable before scanning/pairing."""
    bus = _get_system_bus()
    path = _adapter_path()
    if bus is not None and path is not None:
        try:
            from gi.repository import GLib
            for prop in ("Powered", "Pairable"):
                bus.call_sync(
                    BLUEZ_BUS,
                    path,
                    PROPS_IFACE,
                    "Set",
                    GLib.Variant("(ssv)", (ADAPTER_IFACE, prop, GLib.Variant("b", True))),
                    None,
                    0,
                    5000,
                    None,
                )
            return {"ok": True, "backend": "dbus"}
        except Exception as error:
            return {"ok": False, "backend": "dbus", "error": str(error)}
    _run_bluetoothctl(["power", "on"], timeout=3.0)
    _run_bluetoothctl(["pairable", "on"], timeout=3.0)
    return {"ok": True, "backend": "bluetoothctl"}


def start_discovery() -> dict[str, Any]:
    ensure_adapter_ready()
    bus = _get_system_bus()
    path = _adapter_path()
    if bus is not None and path is not None:
        try:
            bus.call_sync(BLUEZ_BUS, path, ADAPTER_IFACE, "StartDiscovery", None, None, 0, 5000, None)
            return {"ok": True, "backend": "dbus", "action": "start_discovery"}
        except Exception as error:
            if "InProgress" in str(error):
                return {"ok": True, "backend": "dbus", "action": "start_discovery"}
            return {"ok": False, "backend": "dbus", "error": str(error)}
    code, stdout, stderr = _run_bluetoothctl(["--timeout", "10", "scan", "on"], timeout=12.0)
    if code != 0:
        return {"ok": False, "backend": "bluetoothctl", "error": (stderr or stdout).strip()}
    return {"ok": True, "backend": "bluetoothctl", "action": "start_discovery"}


def stop_discovery() -> dict[str, Any]:
    bus = _get_system_bus()
    path = _adapter_path()
    if bus is not None and path is not None:
        try:
            bus.call_sync(BLUEZ_BUS, path, ADAPTER_IFACE, "StopDiscovery", None, None, 0, 5000, None)
            return {"ok": True, "backend": "dbus", "action": "stop_discovery"}
        except Exception as error:
            if "No discovery" in str(error) or "NotReady" in str(error):
                return {"ok": True, "backend": "dbus", "action": "stop_discovery"}
            return {"ok": False, "backend": "dbus", "error": str(error)}
    code, stdout, stderr = _run_bluetoothctl(["scan", "off"], timeout=5.0)
    if code != 0:
        return {"ok": False, "backend": "bluetoothctl", "error": (stderr or stdout).strip()}
    return {"ok": True, "backend": "bluetoothctl", "action": "stop_discovery"}


def pair_and_connect(mac: str) -> dict[str, Any]:
    if not MAC_RE.match(mac):
        return {"ok": False, "error": "adresse MAC invalide"}
    ensure_adapter_ready()
    p = pair(mac)
    if not p.get("ok") and "AlreadyExists" not in str(p.get("error", "")):
        return p
    trust(mac)
    c = connect(mac)
    if not c.get("ok"):
        return c
    return {
        "ok": True,
        "backend": c.get("backend"),
        "address": mac,
        "action": "pair_and_connect",
        "message": f"Appairé, autorisé et connecté : {mac}.",
    }
