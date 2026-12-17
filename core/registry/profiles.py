#!/usr/bin/env python3
"""Central profile adapter for Deblestia setup and compatibility installers."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PROFILE_PATH = ROOT / "manifests" / "profiles.json"
IDS = {"LITE", "BALANCED", "FULL"}
REQUIREMENT_LEVELS = {
    "ram": "recommended",
    "storage": "informational",
    "threads": "recommended",
}
REQUIRED_FIELDS = {
    "id", "name", "description", "default_shell", "installed", "recommended",
    "optional", "visual", "services", "performance", "requirements",
    "conflicts", "compatible_variants",
}


class ProfileError(ValueError):
    pass


def load_profiles(path: Path = PROFILE_PATH) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ProfileError(f"{path}: invalid profile catalog: {error}") from error
    if data.get("schema") != 1 or not isinstance(data.get("profiles"), list):
        raise ProfileError(f"{path}: unsupported profile catalog schema")
    ids = set()
    for profile in data["profiles"]:
        missing = REQUIRED_FIELDS - profile.keys()
        if missing:
            raise ProfileError(
                f"{profile.get('id', '<unknown>')}: missing fields: "
                f"{', '.join(sorted(missing))}"
            )
        profile_id = profile["id"]
        if profile_id not in IDS:
            raise ProfileError(f"unsupported profile id: {profile_id}")
        if profile_id in ids:
            raise ProfileError(f"duplicate profile id: {profile_id}")
        ids.add(profile_id)
        for key in ("installed", "recommended", "optional", "compatible_variants"):
            if not isinstance(profile[key], list):
                raise ProfileError(f"{profile_id}: {key} must be an array")
        if "conflicts" not in profile or not isinstance(profile["conflicts"], list):
            raise ProfileError(f"{profile_id}: conflicts must be an array")
        for key in ("visual", "services", "performance", "requirements"):
            if not isinstance(profile[key], dict):
                raise ProfileError(f"{profile_id}: {key} must be an object")
        requirements = profile["requirements"]
        if requirements.get("levels") != REQUIREMENT_LEVELS:
            raise ProfileError(f"{profile_id}: invalid hardware requirement levels")
        for key in ("min_ram_mb", "min_storage_mb", "min_threads"):
            value = requirements.get(key)
            if type(value) is not int or value < 1:
                raise ProfileError(
                    f"{profile_id}: requirements.{key} must be a positive integer"
                )
    if ids != IDS:
        raise ProfileError(f"profiles.json must define: {', '.join(sorted(IDS))}")
    return data


def find_profile(profile_id: str) -> dict:
    normalized = profile_id.upper()
    for profile in load_profiles()["profiles"]:
        if profile["id"] == normalized:
            return profile
    raise ProfileError(f"unknown profile: {profile_id}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate", action="store_true")
    parser.add_argument("--profile")
    args = parser.parse_args(argv)
    try:
        data = load_profiles()
        if args.profile:
            print(json.dumps(find_profile(args.profile), ensure_ascii=False, indent=2))
        elif args.validate:
            print(f"Validated {len(data['profiles'])} profile(s).")
        else:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    except ProfileError as error:
        print(f"profiles: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
