"""Controller Mapping Studio backend (click-to-assign logical mapping).

Stores vendor-independent logical mappings and calibration profiles atomically
under ``$XDG_CONFIG_HOME/periphx/controller_mappings/`` (dir 0700, files 0600).
Uses the existing ``pericored`` evdev/uinput daemon for real capture and remapping.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any

MAPPING_SCHEMA_VERSION = 1
MAX_PROFILE_BYTES = 128 * 1024
NAME_RE = re.compile(r"^[A-Za-z0-9 _.-]{1,64}$")

LOGICAL_BUTTONS: tuple[str, ...] = (
    "dpad_up",
    "dpad_down",
    "dpad_left",
    "dpad_right",
    "south",
    "east",
    "west",
    "north",
    "lb",
    "rb",
    "lt",
    "rt",
    "left_stick_click",
    "right_stick_click",
    "start",
    "back",
    "guide",
)

LOGICAL_AXES: tuple[str, ...] = (
    "left_stick_x",
    "left_stick_y",
    "right_stick_x",
    "right_stick_y",
)

ALL_LOGICAL_CONTROLS: tuple[str, ...] = LOGICAL_BUTTONS + LOGICAL_AXES

LABELS_XBOX: dict[str, str] = {
    "dpad_up": "D-Pad ↑",
    "dpad_down": "D-Pad ↓",
    "dpad_left": "D-Pad ←",
    "dpad_right": "D-Pad →",
    "south": "A (Sud)",
    "east": "B (Est)",
    "west": "X (Ouest)",
    "north": "Y (Nord)",
    "lb": "LB",
    "rb": "RB",
    "lt": "LT",
    "rt": "RT",
    "left_stick_click": "LS (Stick G)",
    "right_stick_click": "RS (Stick D)",
    "start": "Start / Menu",
    "back": "Back / View",
    "guide": "Guide / Home",
    "left_stick_x": "Stick Gauche X",
    "left_stick_y": "Stick Gauche Y",
    "right_stick_x": "Stick Droit X",
    "right_stick_y": "Stick Droit Y",
}

LABELS_PLAYSTATION: dict[str, str] = {
    **LABELS_XBOX,
    "south": "✕ (Croix)",
    "east": "○ (Rond)",
    "west": "□ (Carré)",
    "north": "△ (Triangle)",
    "lb": "L1",
    "rb": "R1",
    "lt": "L2",
    "rt": "R2",
    "left_stick_click": "L3",
    "right_stick_click": "R3",
    "start": "Options / Start",
    "back": "Share / Select",
    "guide": "PS / Home",
}

DEFAULT_LOGICAL_TO_EVDEV: dict[str, str] = {
    "dpad_up": "ABS_HAT0Y:-1",
    "dpad_down": "ABS_HAT0Y:+1",
    "dpad_left": "ABS_HAT0X:-1",
    "dpad_right": "ABS_HAT0X:+1",
    "south": "BTN_SOUTH",
    "east": "BTN_EAST",
    "west": "BTN_WEST",
    "north": "BTN_NORTH",
    "lb": "BTN_TL",
    "rb": "BTN_TR",
    "lt": "BTN_TL2",
    "rt": "BTN_TR2",
    "left_stick_click": "BTN_THUMBL",
    "right_stick_click": "BTN_THUMBR",
    "start": "BTN_START",
    "back": "BTN_SELECT",
    "guide": "BTN_MODE",
    "left_stick_x": "ABS_X",
    "left_stick_y": "ABS_Y",
    "right_stick_x": "ABS_RX",
    "right_stick_y": "ABS_RY",
}

# Maps pericored normalized event controls to canonical Linux evdev names.
CONTROL_TO_EVDEV: dict[str, str] = {
    "gamepad.button.south": "BTN_SOUTH",
    "gamepad.button.east": "BTN_EAST",
    "gamepad.button.west": "BTN_WEST",
    "gamepad.button.north": "BTN_NORTH",
    "gamepad.button.left_shoulder": "BTN_TL",
    "gamepad.button.right_shoulder": "BTN_TR",
    "gamepad.button.left_trigger": "BTN_TL2",
    "gamepad.button.right_trigger": "BTN_TR2",
    "gamepad.button.left_stick": "BTN_THUMBL",
    "gamepad.button.right_stick": "BTN_THUMBR",
    "gamepad.button.select": "BTN_SELECT",
    "gamepad.button.start": "BTN_START",
    "gamepad.button.mode": "BTN_MODE",
    "gamepad.trigger.left": "ABS_Z",
    "gamepad.trigger.right": "ABS_RZ",
    "gamepad.stick.left.x": "ABS_X",
    "gamepad.stick.left.y": "ABS_Y",
    "gamepad.stick.right.x": "ABS_RX",
    "gamepad.stick.right.y": "ABS_RY",
}

PRESETS: dict[str, dict[str, str]] = {
    "Default": dict(DEFAULT_LOGICAL_TO_EVDEV),
    "Xbox Layout": dict(DEFAULT_LOGICAL_TO_EVDEV),
    "PlayStation Layout": {
        **DEFAULT_LOGICAL_TO_EVDEV,
        "lt": "ABS_Z",
        "rt": "ABS_RZ",
    },
    "Custom": {
        **DEFAULT_LOGICAL_TO_EVDEV,
        "south": "BTN_SOUTH",  # Pass
        "east": "BTN_EAST",    # Lob / Cross
        "west": "BTN_WEST",    # Shoot
        "north": "BTN_NORTH",  # Through Ball
        "lb": "BTN_TL",        # Cursor change
        "rb": "BTN_TR",        # Dash / Sprint
        "lt": "BTN_TL2",
        "rt": "BTN_TR2",
    },
}


def mappings_dir() -> Path:
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return config_home / "periphx" / "controller_mappings"


def label_for(control: str, layout: str = "xbox") -> str:
    table = LABELS_PLAYSTATION if layout.casefold().startswith("ps") or layout.casefold() == "playstation" else LABELS_XBOX
    return table.get(control, control)


def validate_profile_name(name: str) -> str:
    cleaned = str(name).strip()
    if not cleaned or not NAME_RE.fullmatch(cleaned) or ".." in cleaned:
        raise ValueError("nom de profil manette invalide (1-64 caractères alphanumériques, espace, -, _, .)")
    return cleaned


def default_calibration() -> dict[str, Any]:
    return {
        "deadzone": 0.08,
        "sensitivity": 1.0,
        "invert_x": False,
        "invert_y": False,
        "trigger_threshold": 0.35,
        "neutral_offsets": {},
    }


def device_identity_from_info(device: dict[str, Any] | None) -> dict[str, Any]:
    """Build a stable hardware identity (never relying solely on /dev/input/eventX)."""
    if not device:
        return {"vid": None, "pid": None, "bus": None, "name": "Unknown", "serial": None, "guid": "generic"}
    vid = device.get("vendor_id")
    pid = device.get("product_id")
    bus = device.get("connection") or device.get("bus")
    name = str(device.get("name") or "Gamepad")
    serial = device.get("serial")
    guid = f"{bus or 'unk'}:{vid or '0000'}:{pid or '0000'}:{serial or name}"
    return {
        "vid": vid,
        "pid": pid,
        "bus": bus,
        "name": name,
        "serial": serial,
        "guid": guid,
    }


def new_profile(
    name: str,
    *,
    preset: str = "Default",
    device: dict[str, Any] | None = None,
    layout: str = "xbox",
) -> dict[str, Any]:
    clean_name = validate_profile_name(name)
    base_map = dict(PRESETS.get(preset, DEFAULT_LOGICAL_TO_EVDEV))
    return {
        "schema_version": MAPPING_SCHEMA_VERSION,
        "name": clean_name,
        "layout": "playstation" if layout.casefold().startswith("ps") or layout.casefold() == "playstation" else "xbox",
        "device": device_identity_from_info(device),
        "mappings": base_map,
        "calibration": default_calibration(),
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def validate_profile(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("le profil de manette doit être un objet JSON")
    version = data.get("schema_version", MAPPING_SCHEMA_VERSION)
    if type(version) is not int or version != MAPPING_SCHEMA_VERSION:
        raise ValueError("schema_version de profil manette non pris en charge")
    name = validate_profile_name(data.get("name", ""))
    layout = str(data.get("layout", "xbox")).casefold()
    if layout not in ("xbox", "playstation"):
        layout = "xbox"
    mappings_raw = data.get("mappings", {})
    if not isinstance(mappings_raw, dict):
        raise ValueError("mappings doit être un objet JSON")
    mappings: dict[str, str] = {}
    for k, v in mappings_raw.items():
        if k not in ALL_LOGICAL_CONTROLS or not isinstance(v, str) or not v.strip():
            continue
        mappings[k] = v.strip()[:64]
    cal_raw = data.get("calibration", {})
    cal = default_calibration()
    if isinstance(cal_raw, dict):
        dz = cal_raw.get("deadzone", cal["deadzone"])
        if isinstance(dz, (int, float)) and 0.0 <= float(dz) <= 0.45:
            cal["deadzone"] = float(dz)
        sens = cal_raw.get("sensitivity", cal["sensitivity"])
        if isinstance(sens, (int, float)) and 0.2 <= float(sens) <= 3.0:
            cal["sensitivity"] = float(sens)
        thr = cal_raw.get("trigger_threshold", cal["trigger_threshold"])
        if isinstance(thr, (int, float)) and 0.05 <= float(thr) <= 0.95:
            cal["trigger_threshold"] = float(thr)
        cal["invert_x"] = bool(cal_raw.get("invert_x", False))
        cal["invert_y"] = bool(cal_raw.get("invert_y", False))
        offsets = cal_raw.get("neutral_offsets", {})
        if isinstance(offsets, dict):
            cal["neutral_offsets"] = {
                str(ak): float(av)
                for ak, av in offsets.items()
                if isinstance(av, (int, float)) and -0.5 <= float(av) <= 0.5
            }
    return {
        "schema_version": MAPPING_SCHEMA_VERSION,
        "name": name,
        "layout": layout,
        "device": device_identity_from_info(data.get("device") if isinstance(data.get("device"), dict) else None),
        "mappings": mappings,
        "calibration": cal,
        "updated_at": str(data.get("updated_at") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())),
    }


def _safe_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_") or "profile"


def save_profile(profile: dict[str, Any], directory: Path | None = None) -> Path:
    validated = validate_profile(profile)
    validated["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    root = mappings_dir() if directory is None else Path(directory)
    if root.is_symlink():
        raise ValueError("refus d'écrire dans un répertoire symbolique")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.chmod(0o700)
    target = root / f"{_safe_filename(validated['name'])}.json"
    if target.is_symlink():
        raise ValueError("refus d'écrire sur un lien symbolique")
    tmp: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=root,
            prefix=".ctrl-map-",
            delete=False,
        ) as stream:
            tmp = Path(stream.name)
            json.dump(validated, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        tmp.chmod(0o600)
        os.replace(tmp, target)
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink()
    return target


def load_profile(name: str, directory: Path | None = None) -> dict[str, Any]:
    clean = validate_profile_name(name)
    root = mappings_dir() if directory is None else Path(directory)
    target = root / f"{_safe_filename(clean)}.json"
    if root.is_symlink() or target.is_symlink() or not target.is_file():
        raise FileNotFoundError(f"profil introuvable : {clean}")
    if target.stat().st_size > MAX_PROFILE_BYTES:
        raise ValueError("fichier de profil trop volumineux")
    return validate_profile(json.loads(target.read_text(encoding="utf-8")))


def list_profiles(directory: Path | None = None) -> list[dict[str, Any]]:
    root = mappings_dir() if directory is None else Path(directory)
    if not root.is_dir() or root.is_symlink():
        return []
    out: list[dict[str, Any]] = []
    for path in sorted(root.glob("*.json")):
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_PROFILE_BYTES:
            continue
        try:
            out.append(validate_profile(json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    return out


def delete_profile(name: str, directory: Path | None = None) -> bool:
    clean = validate_profile_name(name)
    root = mappings_dir() if directory is None else Path(directory)
    target = root / f"{_safe_filename(clean)}.json"
    if target.is_symlink():
        raise ValueError("refus de supprimer un lien symbolique")
    if not target.is_file():
        return False
    target.unlink()
    return True


def duplicate_profile(profile: dict[str, Any], new_name: str) -> dict[str, Any]:
    validated = validate_profile(profile)
    validated["name"] = validate_profile_name(new_name)
    validated["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return validate_profile(validated)


def to_remap_rules(profile: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert button-to-button logical mappings into pericored RemapRule dicts."""
    validated = validate_profile(profile)
    rules: list[dict[str, Any]] = []
    seen_sources: set[str] = set()
    for logical, physical in validated["mappings"].items():
        if logical not in LOGICAL_BUTTONS:
            continue
        target_code = DEFAULT_LOGICAL_TO_EVDEV.get(logical, "")
        if not physical.startswith("BTN_") or not target_code.startswith("BTN_"):
            continue
        if physical == target_code or physical in seen_sources:
            continue
        seen_sources.add(physical)
        rules.append({
            "source": physical,
            "target": {"type": "button", "code": target_code},
            "enabled": True,
        })
    return rules


class CaptureStateMachine:
    """Click-to-assign capture state machine with drift & bounce protection."""

    def __init__(self, *, axis_threshold: float = 0.55) -> None:
        self.axis_threshold = axis_threshold
        self.target_control: str | None = None
        self.neutral_offsets: dict[str, float] = {}
        self.last_captured: str | None = None

    def start(self, target_control: str, neutral_offsets: dict[str, float] | None = None) -> None:
        if target_control not in ALL_LOGICAL_CONTROLS:
            raise ValueError(f"fonction logique inconnue : {target_control}")
        self.target_control = target_control
        self.neutral_offsets = dict(neutral_offsets or {})
        self.last_captured = None

    def cancel(self) -> None:
        self.target_control = None
        self.last_captured = None

    @property
    def active(self) -> bool:
        return self.target_control is not None

    def feed_event(self, event: dict[str, Any]) -> tuple[str, str] | None:
        """Process one normalized pericored event; returns ``(logical, physical)`` when captured."""
        if self.target_control is None:
            return None
        ctl = str(event.get("control") or "")
        state = event.get("state")
        norm = event.get("normalized")

        # Buttons: capture only on fresh press (ignore release & repeats).
        if ctl.startswith("gamepad.button.") and state == "pressed":
            evdev_code = CONTROL_TO_EVDEV.get(ctl)
            if evdev_code:
                captured = (self.target_control, evdev_code)
                self.last_captured = evdev_code
                self.target_control = None
                return captured

        # D-pad hat directions
        if ctl in ("gamepad.dpad.x", "gamepad.dpad.y") and isinstance(norm, (int, float)):
            axis = "ABS_HAT0X" if ctl.endswith(".x") else "ABS_HAT0Y"
            if norm <= -0.5:
                code = f"{axis}:-1"
            elif norm >= 0.5:
                code = f"{axis}:+1"
            else:
                return None
            captured = (self.target_control, code)
            self.last_captured = code
            self.target_control = None
            return captured

        # Analog triggers
        if ctl in ("gamepad.trigger.left", "gamepad.trigger.right") and isinstance(norm, (int, float)):
            if float(norm) >= self.axis_threshold:
                evdev_code = CONTROL_TO_EVDEV[ctl]
                captured = (self.target_control, evdev_code)
                self.last_captured = evdev_code
                self.target_control = None
                return captured

        # Analog sticks: calibrate neutral offset and require strong deflection
        # so small resting drift (e.g. ShanWan RX=0xD2) never false-triggers.
        if ctl.startswith("gamepad.stick.") and isinstance(norm, (int, float)):
            val = float(norm)
            if ctl not in self.neutral_offsets:
                self.neutral_offsets[ctl] = val
                return None
            delta = abs(val - self.neutral_offsets[ctl])
            if delta >= self.axis_threshold:
                evdev_code = CONTROL_TO_EVDEV.get(ctl)
                if evdev_code:
                    captured = (self.target_control, evdev_code)
                    self.last_captured = evdev_code
                    self.target_control = None
                    return captured

        return None
