#!/usr/bin/env python3
"""Compatibility and performance are deliberately evaluated separately."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
from hardware import detect  # noqa: E402
from registry.profiles import REQUIREMENT_LEVELS, load_profiles  # noqa: E402


def _profile_requirements():
    requirements = {}
    for profile in load_profiles()["profiles"]:
        profile_id = profile["id"]
        values = profile["requirements"]
        if values.get("levels") != REQUIREMENT_LEVELS:
            raise ValueError(f"{profile_id}: unsupported hardware requirement levels")
        for key in ("min_ram_mb", "min_storage_mb", "min_threads"):
            value = values.get(key)
            if type(value) is not int or value < 1:
                raise ValueError(f"{profile_id}: requirements.{key} must be a positive integer")
        requirements[profile_id] = values
    return requirements


def evaluate(data):
    reasons = []
    supported_arch = data["architecture"] in {"x86_64", "amd64", "aarch64", "arm64"}
    debian = data["distribution"] == "debian"
    gpu_known = bool(data["gpu"]) and data["gpu"] != ["unknown"]
    restricted_environment = data["virtualization"].startswith("container")
    graphics = bool(data["dri"]) or (restricted_environment and gpu_known and data["hyprland"])
    software = "llvmpipe" in data["opengl_renderer"].casefold()
    compatibility = "RECOMMENDED"
    if not debian or not supported_arch or not graphics:
        compatibility = "UNSUPPORTED"
    elif software or (data["virtualization"] != "none" and not restricted_environment):
        compatibility = "LIMITED"
    elif not data["hyprland"]:
        compatibility = "COMPATIBLE"
    if not debian:
        reasons.append("distribution non Debian")
    if not supported_arch:
        reasons.append("architecture non prise en charge")
    if not graphics:
        reasons.append("accélération graphique non détectée")
    elif restricted_environment and not data["dri"]:
        reasons.append("/dev/dri masqué par l’environnement de diagnostic ; session Hyprland utilisée comme preuve")
    if software:
        reasons.append("rendu logiciel llvmpipe")
    if data["virtualization"] != "none" and not restricted_environment:
        reasons.append("machine virtuelle détectée (profil LITE recommandé)")

    profile_requirements = _profile_requirements()
    ram_mb = data["ram_bytes"] // 1024 ** 2
    ram_gib = data["ram_bytes"] / 1024 ** 3
    threads = data["threads"]
    if compatibility == "UNSUPPORTED":
        profile = "LEGACY"
    elif (data["virtualization"] != "none" and not restricted_environment) or software:
        profile = "LITE"
    elif not ram_mb or not threads:
        profile = "LITE"
    else:
        profile = "LITE"
        for candidate in ("FULL", "BALANCED", "LITE"):
            candidate_requirements = profile_requirements[candidate]
            if (
                ram_mb >= candidate_requirements["min_ram_mb"]
                and threads >= candidate_requirements["min_threads"]
            ):
                profile = candidate
                break

    if compatibility != "UNSUPPORTED":
        lite_requirements = profile_requirements["LITE"]
        if not ram_mb or not threads:
            reasons.append(
                "RAM ou threads non détectés; profil LITE conseillé par défaut (seuils non bloquants)"
            )
        elif ram_mb < lite_requirements["min_ram_mb"] or threads < lite_requirements["min_threads"]:
            reasons.append("ressources matérielles limitées (profil LITE recommandé)")

        disk_bytes = data["disk_free_bytes"]
        if disk_bytes is None:
            reasons.append("espace disque libre non détecté (seuil informatif non évalué)")
        elif disk_bytes // 1024 ** 2 < profile_requirements[profile]["min_storage_mb"]:
            reasons.append("espace disque inférieur au repère informatif du profil conseillé")
    return {
        "compatibility": compatibility,
        "profile": profile,
        "performance_score": max(0, min(100, round(ram_gib * 3 + threads * 4))),
        "reasons": reasons,
        "features": {
            "hyprland": compatibility,
            "deblestia": "UNSUPPORTED" if compatibility == "UNSUPPORTED" else "RECOMMENDED",
            "video_wallpaper": "LIMITED" if profile in {"LEGACY", "LITE"} else "COMPATIBLE",
            "blur": "LIMITED" if profile in {"LEGACY", "LITE"} else "COMPATIBLE",
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--lang", choices=("en", "fr"))
    args = parser.parse_args(argv)
    result = evaluate(detect())
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        locale = args.lang or os.environ.get("DEBLESTIA_LANG") or os.environ.get("LANG", "fr")
        english = locale.lower().replace("-", "_").startswith("en")
        print(f'{"Compatibility" if english else "Compatibilité":20} {result["compatibility"]}')
        print(f'{"Recommended profile" if english else "Profil recommandé":20} {result["profile"]}')
        print(f'Performance         {result["performance_score"]}/100')
        for reason in result["reasons"]:
            translations = {
                "distribution non Debian": "non-Debian distribution",
                "architecture non prise en charge": "unsupported architecture",
                "accélération graphique non détectée": "graphics acceleration not detected",
                "/dev/dri masqué par l’environnement de diagnostic ; session Hyprland utilisée comme preuve":
                    "/dev/dri hidden by the diagnostic environment; Hyprland session used as evidence",
                "rendu logiciel llvmpipe": "llvmpipe software rendering",
                "machine virtuelle détectée (profil LITE recommandé)":
                    "virtual machine detected (LITE profile recommended)",
                "ressources matérielles limitées (profil LITE recommandé)":
                    "limited hardware resources (LITE profile recommended)",
                "RAM ou threads non détectés; profil LITE conseillé par défaut (seuils non bloquants)":
                    "RAM or threads not detected; LITE is the default recommendation (non-blocking thresholds)",
                "espace disque libre non détecté (seuil informatif non évalué)":
                    "free disk space not detected (informational threshold not evaluated)",
                "espace disque inférieur au repère informatif du profil conseillé":
                    "free disk space is below the profile's informational reference",
            }
            label = "WARNING" if english else "ATTENTION"
            message = translations.get(reason, reason) if english else reason
            print(f'{label:20} {message}')


if __name__ == "__main__":
    main()
