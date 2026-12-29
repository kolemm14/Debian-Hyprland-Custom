"""Strict local storage for PeriphX macro definitions.

The daemon remains the only macro executor. This module validates and stores
declarative JSON records under ``$XDG_CONFIG_HOME/periphx/macros``.
"""

from __future__ import annotations

import json
import math
import os
import re
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

LIBRARY_SCHEMA_VERSION = 1
DEFINITION_SCHEMA_VERSION = 1
MAX_MACROS = 256
MAX_MACRO_BYTES = 256 * 1024
MAX_ACTIONS = 128
MAX_REPEAT = 50
MAX_DELAY_MS = 10_000
MAX_TOTAL_DELAY_MS = 60_000
MAX_OUTPUT_ACTIONS = 512
MACRO_ID_RE = re.compile(r"^[0-9a-f]{32}$")
INPUT_CODE_RE = re.compile(r"^(?:KEY|BTN|ABS)_[A-Z0-9_]{1,44}$")
MACRO_NAME_RE = re.compile(r"^[^\x00-\x1f\x7f/\\]{1,64}$")
DEVICE_TYPES = {"keyboard", "mouse", "gamepad"}
TRIGGER_TYPES = {"manual", "key_down", "key_up", "key_hold", "button_down", "axis_threshold"}
ACTION_TYPES = {"key_down", "key_up", "button_down", "button_up", "delay_ms"}


def macros_dir() -> Path:
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return config_home / "periphx" / "macros"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _validate_code(value: Any, label: str) -> str:
    if not isinstance(value, str) or not INPUT_CODE_RE.fullmatch(value):
        raise ValueError(f"{label} doit être un code KEY_, BTN_ ou ABS_ valide")
    return value


def validate_definition(value: Any, *, allow_draft: bool = True) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("la définition de macro doit être un objet JSON")
    allowed = {"schema_version", "name", "device_type", "trigger", "actions", "repeat", "enabled"}
    extra = set(value) - allowed
    if extra:
        raise ValueError(f"champs de définition non autorisés : {', '.join(sorted(extra))}")
    version = value.get("schema_version", DEFINITION_SCHEMA_VERSION)
    if type(version) is not int or version != DEFINITION_SCHEMA_VERSION:
        raise ValueError("schema_version de macro non pris en charge")
    raw_name = value.get("name", "")
    if not isinstance(raw_name, str):
        raise ValueError("nom de macro invalide")
    name = raw_name.strip()
    if not name or len(name) > 64 or not MACRO_NAME_RE.fullmatch(name):
        raise ValueError("nom de macro invalide (1 à 64 caractères, sans contrôle ni séparateur)")
    device_type = value.get("device_type")
    if not isinstance(device_type, str) or device_type not in DEVICE_TYPES:
        raise ValueError("device_type doit être keyboard, mouse ou gamepad")
    trigger = value.get("trigger")
    if not isinstance(trigger, dict) or not isinstance(trigger.get("type"), str) or trigger.get("type") not in TRIGGER_TYPES:
        raise ValueError("déclencheur de macro invalide")
    trigger_type = trigger["type"]
    expected = {
        "manual": {"type"},
        "key_down": {"type", "key"},
        "key_up": {"type", "key"},
        "key_hold": {"type", "key"},
        "button_down": {"type", "button"},
        "axis_threshold": {"type", "axis", "threshold"},
    }[trigger_type]
    if set(trigger) != expected:
        raise ValueError("paramètres du déclencheur invalides")
    trigger = dict(trigger)
    if trigger_type in {"key_down", "key_up", "key_hold"}:
        _validate_code(trigger["key"], "touche du déclencheur")
        if not trigger["key"].startswith("KEY_"):
            raise ValueError("le déclencheur clavier doit utiliser KEY_")
    elif trigger_type == "button_down":
        _validate_code(trigger["button"], "bouton du déclencheur")
        if not trigger["button"].startswith("BTN_"):
            raise ValueError("le déclencheur bouton doit utiliser BTN_")
    elif trigger_type == "axis_threshold":
        _validate_code(trigger["axis"], "axe du déclencheur")
        threshold = trigger["threshold"]
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or not -1 <= threshold <= 1:
            raise ValueError("seuil d'axe hors limites (-1 à 1)")
        trigger["threshold"] = float(threshold)

    actions = value.get("actions", [])
    if not isinstance(actions, list) or len(actions) > MAX_ACTIONS:
        raise ValueError(f"actions doit contenir au plus {MAX_ACTIONS} éléments")
    normalized_actions: list[dict[str, Any]] = []
    total_delay = 0
    output_count = 0
    for action in actions:
        if not isinstance(action, dict) or not isinstance(action.get("type"), str) or action.get("type") not in ACTION_TYPES:
            raise ValueError("action de macro invalide")
        kind = action["type"]
        fields = {"type", "ms"} if kind == "delay_ms" else {"type", "button" if kind.startswith("button_") else "key"}
        if set(action) != fields:
            raise ValueError("paramètres d'action invalides")
        normalized = dict(action)
        if kind == "delay_ms":
            delay = action["ms"]
            if type(delay) is not int or not 0 <= delay <= MAX_DELAY_MS:
                raise ValueError(f"délai hors limites (0 à {MAX_DELAY_MS} ms)")
            total_delay += delay
        else:
            label = "bouton" if kind.startswith("button_") else "touche"
            field = "button" if label == "bouton" else "key"
            code = _validate_code(action[field], label)
            expected_prefix = "BTN_" if label == "bouton" else "KEY_"
            if not code.startswith(expected_prefix):
                raise ValueError(f"{label} d'action doit utiliser {expected_prefix}")
            output_count += 1
        normalized_actions.append(normalized)
    repeat = value.get("repeat", 1)
    if type(repeat) is not int or not 1 <= repeat <= MAX_REPEAT:
        raise ValueError(f"repeat doit être compris entre 1 et {MAX_REPEAT}")
    if total_delay * repeat > MAX_TOTAL_DELAY_MS:
        raise ValueError("durée totale de la macro supérieure à 60 secondes")
    if output_count * repeat > MAX_OUTPUT_ACTIONS:
        raise ValueError("la macro dépasserait 512 événements de sortie")
    if not allow_draft:
        held: set[str] = set()
        for action in normalized_actions:
            kind = action["type"]
            if kind == "delay_ms":
                continue
            field = "button" if kind.startswith("button_") else "key"
            code = action[field]
            if kind.endswith("_down"):
                if code in held:
                    raise ValueError(f"action d'appui dupliquée sans relâchement : {code}")
                held.add(code)
            elif code not in held:
                raise ValueError(f"relâchement sans appui correspondant : {code}")
            else:
                held.remove(code)
        if held:
            raise ValueError(f"touches/boutons non relâchés : {', '.join(sorted(held))}")
    enabled = value.get("enabled", True)
    if type(enabled) is not bool:
        raise ValueError("enabled doit être booléen")
    if not allow_draft and (not normalized_actions or output_count == 0):
        raise ValueError("la macro doit émettre au moins une touche ou un bouton")
    return {
        "schema_version": DEFINITION_SCHEMA_VERSION,
        "name": name,
        "device_type": device_type,
        "trigger": trigger,
        "actions": normalized_actions,
        "repeat": repeat,
        "enabled": enabled,
    }


def validate_record(value: Any, *, allow_draft: bool = True) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("la macro doit être un objet JSON")
    allowed = {"schema_version", "id", "name", "description", "device_id", "definition", "created_at", "updated_at"}
    extra = set(value) - allowed
    if extra:
        raise ValueError(f"champs de macro non autorisés : {', '.join(sorted(extra))}")
    version = value.get("schema_version", LIBRARY_SCHEMA_VERSION)
    if type(version) is not int or version != LIBRARY_SCHEMA_VERSION:
        raise ValueError("schema_version de bibliothèque non pris en charge")
    macro_id = value.get("id")
    if not isinstance(macro_id, str) or not MACRO_ID_RE.fullmatch(macro_id):
        raise ValueError("identifiant de macro invalide")
    definition = validate_definition(value.get("definition"), allow_draft=allow_draft)
    raw_name = value.get("name", definition["name"])
    if not isinstance(raw_name, str):
        raise ValueError("nom de macro invalide")
    name = raw_name.strip()
    if not name or len(name) > 64 or not MACRO_NAME_RE.fullmatch(name):
        raise ValueError("nom de macro invalide")
    definition["name"] = name
    device_id = value.get("device_id")
    if device_id is not None and (not isinstance(device_id, str) or not device_id.strip() or len(device_id) > 256):
        raise ValueError("device_id invalide")
    description = value.get("description", "")
    if not isinstance(description, str) or len(description) > 240:
        raise ValueError("description de macro trop longue ou invalide")
    return {
        "schema_version": LIBRARY_SCHEMA_VERSION,
        "id": macro_id,
        "name": name,
        "description": description,
        "device_id": device_id,
        "definition": definition,
        "created_at": str(value.get("created_at") or _now()),
        "updated_at": str(value.get("updated_at") or _now()),
    }


def create_macro(name: str, device_type: str = "keyboard") -> dict[str, Any]:
    return validate_record({
        "schema_version": LIBRARY_SCHEMA_VERSION,
        "id": uuid.uuid4().hex,
        "name": name,
        "description": "",
        "device_id": None,
        "definition": {
            "schema_version": DEFINITION_SCHEMA_VERSION,
            "name": name,
            "device_type": device_type,
            "trigger": {"type": "manual"},
            "actions": [],
            "repeat": 1,
            "enabled": True,
        },
        "created_at": _now(),
        "updated_at": _now(),
    })


def _ensure_directory() -> Path:
    directory = macros_dir()
    if directory.is_symlink() or directory.parent.is_symlink():
        raise ValueError("refus d'utiliser un répertoire de macros symbolique")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.chmod(0o700)
    return directory


def save_macro(record: dict[str, Any]) -> Path:
    validated = validate_record(record)
    directory = _ensure_directory()
    target = directory / f"{validated['id']}.json"
    if len(list(directory.glob("*.json"))) >= MAX_MACROS and not target.exists():
        raise ValueError(f"maximum de {MAX_MACROS} macros atteint")
    if target.is_symlink():
        raise ValueError("refus d'écrire sur un lien symbolique")
    if target.exists() and target.resolve().parent != directory.resolve():
        raise ValueError("chemin de macro hors du répertoire autorisé")
    validated["updated_at"] = _now()
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, prefix=".macro-", delete=False) as stream:
            temp_path = Path(stream.name)
            json.dump(validated, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        temp_path.chmod(0o600)
        os.replace(temp_path, target)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()
    return target


def load_macro(macro_id: str) -> dict[str, Any]:
    if not isinstance(macro_id, str) or not MACRO_ID_RE.fullmatch(macro_id):
        raise ValueError("identifiant de macro invalide")
    directory = macros_dir()
    if directory.is_symlink() or directory.parent.is_symlink():
        raise ValueError("refus d'utiliser un répertoire de macros symbolique")
    target = directory / f"{macro_id}.json"
    if target.is_symlink() or not target.is_file():
        raise FileNotFoundError(f"macro introuvable : {macro_id}")
    if target.stat().st_size > MAX_MACRO_BYTES:
        raise ValueError("fichier de macro trop volumineux")
    with target.open(encoding="utf-8") as stream:
        data = json.load(stream)
    record = validate_record(data)
    if record["id"] != macro_id:
        raise ValueError("identifiant du fichier et identifiant de la macro différents")
    return record


def list_macros() -> list[dict[str, Any]]:
    directory = macros_dir()
    if not directory.is_dir() or directory.is_symlink():
        return []
    result: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            if path.stat().st_size > MAX_MACRO_BYTES:
                raise ValueError("fichier de macro trop volumineux")
            with path.open(encoding="utf-8") as stream:
                record = validate_record(json.load(stream))
            if record["id"] != path.stem:
                raise ValueError("identifiant du fichier et identifiant de la macro différents")
            result.append({**record, "valid": True, "path": str(path)})
        except (OSError, ValueError, json.JSONDecodeError) as error:
            result.append({"id": path.stem, "name": path.stem, "valid": False, "error": str(error), "path": str(path)})
    return result


def delete_macro(macro_id: str) -> bool:
    if not isinstance(macro_id, str) or not MACRO_ID_RE.fullmatch(macro_id):
        raise ValueError("identifiant de macro invalide")
    directory = macros_dir()
    if directory.is_symlink() or directory.parent.is_symlink():
        raise ValueError("refus d'utiliser un répertoire de macros symbolique")
    target = directory / f"{macro_id}.json"
    if target.is_symlink():
        raise ValueError("refus de supprimer un lien symbolique")
    if not target.is_file():
        return False
    target.unlink()
    return True


def duplicate_macro(record: dict[str, Any], name: str) -> dict[str, Any]:
    source = validate_record(record)
    duplicate = dict(source)
    duplicate["id"] = uuid.uuid4().hex
    duplicate["name"] = name
    duplicate["definition"] = {**source["definition"], "name": name}
    duplicate["created_at"] = _now()
    duplicate["updated_at"] = duplicate["created_at"]
    return validate_record(duplicate)


def import_macro_file(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    if source.is_symlink() or not source.is_file() or source.stat().st_size > MAX_MACRO_BYTES:
        raise ValueError("fichier de macro absent, symbolique ou trop volumineux")
    with source.open(encoding="utf-8") as stream:
        value = json.load(stream)
    if isinstance(value, dict) and "definition" in value:
        record = validate_record(value)
    else:
        definition = validate_definition(value)
        record = validate_record({
            "id": uuid.uuid4().hex,
            "name": definition["name"],
            "description": "",
            "device_id": None,
            "definition": definition,
            "created_at": _now(),
            "updated_at": _now(),
        })
    record["id"] = uuid.uuid4().hex
    record["created_at"] = _now()
    record["updated_at"] = record["created_at"]
    return validate_record(record)


def export_macro_file(record: dict[str, Any], path: str | Path) -> Path:
    validated = validate_record(record)
    target = Path(path)
    if target.is_symlink():
        raise ValueError("refus d'écrire sur un lien symbolique")
    if target.exists() and not target.is_file():
        raise ValueError("la destination d'export n'est pas un fichier")
    if not target.parent.is_dir():
        raise ValueError("le répertoire d'export n'existe pas")
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, prefix=".periphx-macro-", delete=False) as stream:
            temp_path = Path(stream.name)
            json.dump(validated, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        temp_path.chmod(0o600)
        os.replace(temp_path, target)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()
    return target
