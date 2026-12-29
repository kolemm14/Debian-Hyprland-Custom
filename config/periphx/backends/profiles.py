"""Versioned local hardware profile storage for PeriphX.

Profiles are stored as strict JSON files under `$XDG_CONFIG_HOME/periphx/profiles/`.
Writes are atomic with mode 0600 and directory mode 0700.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any

PROFILE_SCHEMA_VERSION = 1
MAX_PROFILE_BYTES = 256 * 1024
NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
ALLOWED_KEYS = {
    "schema_version",
    "name",
    "description",
    "updated_at",
    "displays",
    "input",
    "rgb",
    "bluetooth",
    "preferences",
}


def profiles_dir() -> Path:
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return config_home / "periphx" / "profiles"


def validate_name(name: str) -> str:
    cleaned = str(name).strip()
    if not NAME_RE.match(cleaned) or ".." in cleaned:
        raise ValueError("nom de profil invalide (alphanumérique, '-', '_', '.', 1-64)")
    return cleaned


def validate_profile(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("le profil doit être un objet JSON")
    extra = set(data) - ALLOWED_KEYS
    if extra:
        raise ValueError(f"clés de profil non autorisées : {', '.join(sorted(extra))}")
    version = data.get("schema_version", PROFILE_SCHEMA_VERSION)
    if type(version) is not int or version != PROFILE_SCHEMA_VERSION:
        raise ValueError("schema_version de profil non pris en charge")
    name = validate_name(data.get("name", ""))
    normalized: dict[str, Any] = {
        "schema_version": PROFILE_SCHEMA_VERSION,
        "name": name,
        "description": str(data.get("description", ""))[:240],
        "updated_at": str(data.get("updated_at") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())),
    }
    for section in ("displays", "input", "rgb", "bluetooth", "preferences"):
        value = data.get(section, {})
        if not isinstance(value, (dict, list)):
            raise ValueError(f"section '{section}' invalide")
        normalized[section] = value
    return normalized


def save_profile(profile: dict[str, Any]) -> Path:
    validated = validate_profile(profile)
    directory = profiles_dir()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.chmod(0o700)
    target = directory / f"{validated['name']}.json"
    if target.is_symlink():
        raise ValueError("refus d'écrire sur un lien symbolique")
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=directory,
            prefix=".profile-",
            delete=False,
        ) as stream:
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


def load_profile(name: str) -> dict[str, Any]:
    clean = validate_name(name)
    target = profiles_dir() / f"{clean}.json"
    if target.is_symlink() or not target.is_file():
        raise FileNotFoundError(f"profil introuvable : {clean}")
    if target.stat().st_size > MAX_PROFILE_BYTES:
        raise ValueError("profil trop volumineux")
    with target.open(encoding="utf-8") as stream:
        return validate_profile(json.load(stream))


def list_profiles() -> list[dict[str, Any]]:
    directory = profiles_dir()
    if not directory.is_dir():
        return []
    result: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            if path.stat().st_size > MAX_PROFILE_BYTES:
                raise ValueError("fichier trop volumineux")
            with path.open(encoding="utf-8") as stream:
                data = validate_profile(json.load(stream))
            result.append({
                "name": data["name"],
                "description": data["description"],
                "updated_at": data["updated_at"],
                "valid": True,
                "path": str(path),
            })
        except (OSError, ValueError, json.JSONDecodeError) as error:
            result.append({
                "name": path.stem,
                "valid": False,
                "error": str(error),
                "path": str(path),
            })
    return result


def delete_profile(name: str) -> bool:
    clean = validate_name(name)
    target = profiles_dir() / f"{clean}.json"
    if target.is_symlink():
        raise ValueError("refus de supprimer un lien symbolique")
    if not target.is_file():
        return False
    target.unlink()
    return True


def check_missing_devices(profile: dict[str, Any], connected_device_ids: set[str]) -> list[str]:
    """Return device IDs referenced in a profile's input section that are currently missing."""
    input_cfg = profile.get("input")
    if not isinstance(input_cfg, dict):
        return []
    referenced = set()
    devices_map = input_cfg.get("devices")
    if isinstance(devices_map, dict):
        referenced.update(str(dev_id) for dev_id in devices_map)
    return sorted(referenced - connected_device_ids)
