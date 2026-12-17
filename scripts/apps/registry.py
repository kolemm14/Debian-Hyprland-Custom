#!/usr/bin/env python3
"""Discover and validate independently packaged application manifests."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
REQUIRED_FIELDS = {
    "id",
    "name",
    "version",
    "category",
    "description",
    "app_entry",
    "ui_entry",
    "dependencies",
    "optional_dependencies",
    "supported_debian_versions",
    "supported_profiles",
    "installation",
    "uninstallation",
    "tests",
    "packaging",
}
VALID_CATEGORIES = {"waybar", "workspace", "system-app"}


class ManifestError(ValueError):
    """Raised when an application manifest is invalid."""


def load_manifests(root: Path = ROOT) -> list[dict[str, Any]]:
    apps: list[dict[str, Any]] = []
    ids: set[str] = set()
    central_path = root / "manifests/components.json"
    try:
        central = json.loads(central_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ManifestError(
            f"manifests/components.json: invalid central catalog: {error}"
        ) from error
    if central.get("schema") != 1 or not isinstance(central.get("components"), list):
        raise ManifestError("manifests/components.json: invalid central catalog schema")
    central_by_id = {
        component.get("id"): component
        for component in central["components"]
        if isinstance(component, dict)
    }
    for path in sorted((root / "apps").rglob("manifest.yaml")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ManifestError(f"{path.relative_to(root)}: expected JSON-compatible YAML: {error}") from error
        if not isinstance(data, dict):
            raise ManifestError(f"{path.relative_to(root)}: manifest root must be an object")
        missing = REQUIRED_FIELDS - data.keys()
        if missing:
            raise ManifestError(f"{path.relative_to(root)}: missing fields: {', '.join(sorted(missing))}")
        app_id = data["id"]
        if not isinstance(app_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", app_id):
            raise ManifestError(f"{path.relative_to(root)}: invalid id {app_id!r}")
        if app_id in ids:
            raise ManifestError(f"duplicate application id: {app_id}")
        ids.add(app_id)
        if data["category"] not in VALID_CATEGORIES:
            raise ManifestError(f"{app_id}: invalid category {data['category']!r}")
        app_root = path.parent
        for key in ("app_entry", "ui_entry"):
            entry = data[key]
            if not isinstance(entry, str) or not (app_root / entry).is_file():
                raise ManifestError(f"{app_id}: {key} does not resolve to a file: {entry!r}")
        for key in ("dependencies", "optional_dependencies", "installation", "uninstallation", "tests", "packaging"):
            if not isinstance(data[key], (dict, list)):
                raise ManifestError(f"{app_id}: {key} must be an object or array")
        lifecycle = data.get("lifecycle")
        if not isinstance(lifecycle, dict):
            raise ManifestError(f"{app_id}: lifecycle must be an object")
        central_id = lifecycle.get("updater_component_id")
        if central_id not in central_by_id:
            raise ManifestError(
                f"{app_id}: lifecycle.updater_component_id does not reference a central component: "
                f"{central_id!r}"
            )
        central_component = central_by_id[central_id]
        if data["version"] != central_component.get("version"):
            raise ManifestError(
                f"{app_id}: manifest version {data['version']!r} differs from central "
                f"{central_id} version {central_component.get('version')!r}"
            )
        central_location = central_component.get("canonical_location")
        app_location = app_root.relative_to(root).as_posix().rstrip("/") + "/"
        if central_location != app_location:
            raise ManifestError(
                f"{app_id}: manifest location {app_location!r} differs from central "
                f"{central_id} location {central_location!r}"
            )
        if lifecycle.get("manager_required") != central_component.get("manager_required"):
            raise ManifestError(
                f"{app_id}: lifecycle.manager_required differs from central catalog"
            )
        if lifecycle.get("independently_installable") != central_component.get(
            "independently_installable"
        ):
            raise ManifestError(
                f"{app_id}: lifecycle.independently_installable differs from central catalog"
            )
        data["_manifest"] = path.relative_to(root).as_posix()
        data["_root"] = app_root
        apps.append(data)
    return apps


def debian_major(override: str | None = None) -> str | None:
    if override:
        return override.split(".", 1)[0]
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            if line.startswith("VERSION_ID="):
                return line.partition("=")[2].strip('"').split(".", 1)[0]
    except OSError:
        pass
    return None


def expand_user_path(value: str) -> Path:
    value = value.replace("${XDG_DATA_HOME}", os.environ.get("XDG_DATA_HOME", "~/.local/share"))
    value = value.replace("${XDG_STATE_HOME}", os.environ.get("XDG_STATE_HOME", "~/.local/state"))
    return Path(value).expanduser()


def version_tuple(value: str) -> tuple[int, ...] | None:
    match = re.fullmatch(
        r"(\d+(?:\.\d+)*)(?:-(alpha|beta|rc)(?:[.-]?(\d+))?)?",
        value,
        re.IGNORECASE,
    )
    if not match:
        return None
    release = tuple(int(part) for part in match.group(1).split("."))
    prerelease = match.group(2)
    if prerelease is None:
        return (*release, 4)
    rank = {"alpha": 1, "beta": 2, "rc": 3}[prerelease.lower()]
    return (*release, rank, int(match.group(3) or 0))


def app_status(
    app: dict[str, Any],
    *,
    system_debian: str | None,
    profile: str | None,
    disabled: set[str],
    installed_versions: dict[str, str],
) -> tuple[str, list[str]]:
    supported_debian = app["supported_debian_versions"]
    if system_debian and supported_debian and system_debian not in supported_debian:
        return "Incompatible", [f"Debian {system_debian} is not listed as supported"]
    supported_profiles = app["supported_profiles"]
    if profile and supported_profiles and profile not in supported_profiles:
        return "Incompatible", [f"Profile {profile} is not listed as supported"]

    build_dependencies = app["dependencies"].get("build", {})
    required_commands = [*build_dependencies.get("commands", []), *app["dependencies"].get("runtime", [])]
    missing = [command for command in required_commands if shutil.which(command) is None]
    for package in build_dependencies.get("pkg_config", []):
        check = subprocess.run(["pkg-config", "--exists", package], check=False)
        if check.returncode:
            missing.append(f"pkg-config:{package}")
    if missing:
        return "Missing dependencies", missing

    marker = app["installation"].get("installed_marker")
    version_file = app["installation"].get("version_file")
    installed = bool(
        (marker and expand_user_path(marker).exists())
        or (version_file and expand_user_path(version_file).is_file())
    )
    if app["id"] in disabled and installed:
        return "Disabled", []
    if installed:
        recorded = installed_versions.get(app["id"])
        if recorded is None:
            if version_file:
                try:
                    recorded = expand_user_path(version_file).read_text(encoding="utf-8").strip()
                except OSError:
                    pass
        current, available = version_tuple(recorded or ""), version_tuple(app["version"])
        if current is not None and available is not None and available > current:
            return "Update available", [f"Installed {recorded}; available {app['version']}"]
        return "Installed", []
    return "Available", []


def parse_installed_version(items: list[str]) -> dict[str, str]:
    versions: dict[str, str] = {}
    for item in items:
        app_id, separator, version = item.partition("=")
        if not separator or not app_id or not version:
            raise ManifestError(f"invalid --installed-version value: {item!r}")
        versions[app_id] = version
    return versions


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate", action="store_true", help="validate all discovered manifests and exit")
    parser.add_argument("--format", choices=("json",), default="json")
    parser.add_argument("--profile", help="selected installation profile")
    parser.add_argument("--debian-version", help="override detected Debian version")
    parser.add_argument("--disabled", action="append", default=[], help="installed app ID currently disabled")
    parser.add_argument("--installed-version", action="append", default=[], metavar="ID=VERSION", help="installed version supplied by a caller")
    args = parser.parse_args(argv)
    try:
        apps = load_manifests()
        if args.validate:
            print(f"Validated {len(apps)} application manifest(s).")
            return 0
        versions = parse_installed_version(args.installed_version)
        system_debian = debian_major(args.debian_version)
        output = []
        for app in apps:
            status, details = app_status(
                app,
                system_debian=system_debian,
                profile=args.profile,
                disabled=set(args.disabled),
                installed_versions=versions,
            )
            record = {key: value for key, value in app.items() if not key.startswith("_")}
            record.update(manifest=app["_manifest"], status=status, status_details=details)
            output.append(record)
        print(json.dumps(output, indent=2, ensure_ascii=False))
        return 0
    except ManifestError as error:
        print(f"registry: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
