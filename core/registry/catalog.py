#!/usr/bin/env python3
"""Read the central Deblestia component catalog with legacy fallback."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "manifests" / "components.json"
LEGACY_TSV = ROOT / "manifests" / "components.tsv"
MATURITIES = {"stable", "beta", "alpha", "experimental", "prototype", "planned", "deprecated"}
IMPORTANCES = {"required", "recommended", "optional"}
REQUIRED_FIELDS = {
    "id", "name", "description", "category", "type", "canonical_location",
    "version", "maturity", "importance", "dependencies", "conflicts", "profiles",
    "commands", "independently_installable", "manager_required",
    "project_url", "documentation",
}


class CatalogError(ValueError):
    pass


def load_catalog(path: Path = CATALOG) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CatalogError(f"{path}: invalid component catalog: {error}") from error
    if data.get("schema") != 1 or not isinstance(data.get("components"), list):
        raise CatalogError(f"{path}: unsupported component catalog schema")
    if not data["components"]:
        raise CatalogError(f"{path}: component catalog is empty")

    ids = set()
    for component in data["components"]:
        missing = REQUIRED_FIELDS - component.keys()
        if missing:
            raise CatalogError(
                f"{component.get('id', '<unknown>')}: missing fields: "
                f"{', '.join(sorted(missing))}"
            )
        component_id = component["id"]
        if component_id in ids:
            raise CatalogError(f"duplicate component id: {component_id}")
        ids.add(component_id)
        if component["maturity"] not in MATURITIES:
            raise CatalogError(f"{component_id}: invalid maturity {component['maturity']!r}")
        if component["importance"] not in IMPORTANCES:
            raise CatalogError(f"{component_id}: invalid importance {component['importance']!r}")
        for key in ("dependencies", "conflicts", "profiles"):
            if not isinstance(component[key], list):
                raise CatalogError(f"{component_id}: {key} must be an array")
        if not isinstance(component["commands"], dict):
            raise CatalogError(f"{component_id}: commands must be an object")
    return data


def load_legacy_tsv(path: Path = LEGACY_TSV) -> list[dict]:
    components = []
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.reader(handle, delimiter="\t"):
                if not row or row[0].startswith("#"):
                    continue
                if len(row) < 5:
                    continue
                component_id, label, installer, profiles, critical = row[:5]
                components.append({
                    "id": component_id,
                    "name": label,
                    "description": "",
                    "category": "legacy",
                    "type": "unknown",
                    "canonical_location": "",
                    "version": None,
                    "maturity": "unknown",
                    "importance": "required" if critical == "yes" else "optional",
                    "dependencies": [],
                    "conflicts": [],
                    "profiles": profiles.split(","),
                    "commands": {
                        "check": f"./{installer} check",
                        "install": f"./{installer} install",
                        "update": "./update.sh",
                        "restore": "./uninstall.sh restore",
                    },
                    "independently_installable": True,
                    "manager_required": False,
                    "project_url": "",
                    "documentation": "",
                    "_legacy": True,
                })
    except OSError as error:
        raise CatalogError(f"{path}: cannot read legacy component TSV: {error}") from error
    return components


def resolve_catalog() -> dict:
    try:
        return load_catalog(CATALOG)
    except CatalogError as error:
        if not isinstance(error.__cause__, FileNotFoundError):
            raise
        return {"schema": 1, "components": load_legacy_tsv(LEGACY_TSV)}


def find_component(component_id: str) -> dict | None:
    for component in resolve_catalog()["components"]:
        if component["id"] == component_id:
            return component
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate", action="store_true")
    parser.add_argument("--component")
    parser.add_argument("--profile")
    parser.add_argument("--legacy-tsv", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.legacy_tsv:
            data = {"schema": 1, "components": load_legacy_tsv()}
        else:
            data = resolve_catalog()
        components = data["components"]
        if args.component:
            component = find_component(args.component)
            if component is None:
                raise CatalogError(f"unknown component: {args.component}")
            print(json.dumps(component, ensure_ascii=False, indent=2))
            return 0
        if args.profile:
            profile = args.profile.upper()
            selected = [
                component for component in components
                if profile in component["profiles"]
            ]
            print(json.dumps(selected, ensure_ascii=False, indent=2))
            return 0
        if args.validate:
            print(f"Validated {len(components)} component(s).")
            return 0
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    except CatalogError as error:
        print(f"catalog: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
