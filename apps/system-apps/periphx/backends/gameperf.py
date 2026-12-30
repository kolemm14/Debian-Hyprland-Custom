#!/usr/bin/env python3
"""Read-only Steam/Proton and legacy PhysX inventory for PeriphX."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

PROFILE_SCHEMA = 1
MAX_PROFILE_BYTES = 512 * 1024
MAX_PHYSX_FILE_BYTES = 256 * 1024 * 1024
PROFILE_MODES = ("original", "exact", "enhanced", "max")
KNOWN_STEAM_GAMES = {
    "17410": "Mirror's Edge",
    "19680": "Alice: Madness Returns",
    "35140": "Batman: Arkham Asylum GOTY",
    "43110": "Metro 2033",
    "43160": "Metro: Last Light",
    "49520": "Borderlands 2",
    "50130": "Mafia II Classic",
    "50280": "Mafia II Public Demo",
    "200260": "Batman: Arkham City GOTY",
}
PHYSX_NAMES = {
    "physxcore.dll": "physx_core",
    "physxloader.dll": "physx_loader",
    "physxcooking.dll": "physx_cooking",
    "physxextensions.dll": "physx_extensions",
}
RELATIVE_RUNTIME_DIRS = (
    ".",
    "Binaries",
    "Binaries/Win32",
    "Binaries/Win64",
    "Binaries/Win32/PhysXLocal",
    "Binaries/Win64/PhysXLocal",
    "Binaries/Win32/PhysX",
    "Binaries/Win64/PhysX",
    "Engine/Binaries/ThirdParty/PhysX",
    "Engine/Binaries/ThirdParty/PhysX3",
    "PhysXLocal",
)
RELATIVE_PREFIX_PHYSX_DIRS = (
    "drive_c/Windows/System32",
    "drive_c/Windows/SysWOW64",
    "drive_c/Program Files/NVIDIA Corporation/PhysX/Common",
    "drive_c/Program Files (x86)/NVIDIA Corporation/PhysX/Common",
)


def vdf_value(text: str, key: str) -> str | None:
    pattern = r'"' + re.escape(key) + r'"\s*"((?:\\.|[^"\\])*)"'
    match = re.search(pattern, text, flags=re.IGNORECASE)
    return match.group(1).replace(r"\\", "\\").replace(r'\"', '"') if match else None


def _unique_paths(paths):
    result, seen = [], set()
    for path in paths:
        try:
            resolved = Path(path).expanduser().resolve()
        except (OSError, RuntimeError):
            continue
        key = os.path.normcase(str(resolved))
        if key not in seen and resolved.is_dir():
            seen.add(key)
            result.append(resolved)
    return result


def default_steam_roots(home: Path | None = None):
    home = Path(home or Path.home())
    candidates = []
    if os.environ.get("STEAM_DIR"):
        candidates.append(Path(os.environ["STEAM_DIR"]))
    candidates.extend((
        home / ".steam/steam",
        home / ".steam/root",
        home / ".local/share/Steam",
        home / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
    ))
    return _unique_paths(candidates)


def steam_libraries(steam_roots=None):
    roots = _unique_paths(steam_roots if steam_roots is not None else default_steam_roots())
    libraries = list(roots)
    for root in roots:
        manifest = root / "steamapps/libraryfolders.vdf"
        try:
            if manifest.is_symlink() or not manifest.is_file():
                continue
            text = manifest.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        # libraryfolders.vdf can contain nested "apps" maps inside each library object.
        for match in re.finditer(r'"path"\s*"((?:\\.|[^"\\])*)"', text, flags=re.IGNORECASE):
            path = match.group(1).replace(r"\\", "\\").replace(r'\"', '"')
            if path:
                libraries.append(Path(path))
    return _unique_paths(libraries)


def _manifest_value(path: Path, key: str):
    try:
        if path.is_symlink() or not path.is_file():
            return None
        return vdf_value(path.read_text(encoding="utf-8", errors="replace"), key)
    except OSError:
        return None


def _child(parent: Path, name: str):
    if not parent.is_dir():
        return None
    exact = parent / name
    if exact.exists() and not exact.is_symlink():
        return exact
    try:
        wanted = name.casefold()
        for entry in os.scandir(parent):
            if entry.name.casefold() == wanted and not entry.is_symlink():
                return Path(entry.path)
    except OSError:
        pass
    return None


def _runtime_directories(game_dir: Path):
    seen = set()
    for relative in RELATIVE_RUNTIME_DIRS:
        path = game_dir
        if relative != ".":
            for part in relative.split("/"):
                path = _child(path, part)
                if path is None:
                    break
        if path is None or not path.is_dir():
            continue
        try:
            resolved = path.resolve()
        except (OSError, RuntimeError):
            continue
        key = os.path.normcase(str(resolved))
        if key not in seen:
            seen.add(key)
            yield path


def _file_metadata(path: Path):
    try:
        info = path.lstat()
        if path.is_symlink() or not path.is_file():
            return None
        if info.st_size < 0 or info.st_size > MAX_PHYSX_FILE_BYTES:
            return None
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return {
            "size_bytes": info.st_size,
            "sha256": digest.hexdigest(),
            "modified_unix": int(info.st_mtime),
        }
    except OSError:
        return None


def find_physx_files(game_dir: Path, proton_prefix: Path | None = None):
    found = []
    seen_paths = set()
    directories = [(path, "game_directory") for path in _runtime_directories(game_dir)]
    if proton_prefix is not None:
        for relative in RELATIVE_PREFIX_PHYSX_DIRS:
            path = proton_prefix
            for part in relative.split("/"):
                path = _child(path, part)
                if path is None:
                    break
            if path is not None and path.is_dir():
                directories.append((path, "proton_runtime"))
    for directory, scope in directories:
        try:
            entries = sorted(os.scandir(directory), key=lambda item: item.name.casefold())
        except OSError:
            continue
        for entry in entries:
            kind = PHYSX_NAMES.get(entry.name.casefold())
            if not kind:
                continue
            path = Path(entry.path)
            try:
                key = os.path.normcase(str(path.resolve()))
            except (OSError, RuntimeError):
                continue
            if key in seen_paths:
                continue
            metadata = _file_metadata(path)
            if metadata is None:
                continue
            seen_paths.add(key)
            found.append({
                "type": kind,
                "scope": scope,
                "name": entry.name,
                "path": str(path),
                **metadata,
            })
    return sorted(found, key=lambda item: (item["scope"], item["type"], item["path"].casefold()))


def proton_prefix_for(library: Path, app_id: str):
    candidate = library / "steamapps/compatdata" / app_id / "pfx"
    try:
        if candidate.is_dir() and not candidate.is_symlink():
            return str(candidate.resolve())
    except OSError:
        pass
    return None


def scan_steam_games(steam_roots=None):
    games, seen = [], set()
    for library in steam_libraries(steam_roots):
        apps_dir = library / "steamapps"
        try:
            manifests = sorted(apps_dir.glob("appmanifest_*.acf"))
        except OSError:
            continue
        for manifest in manifests:
            if manifest.is_symlink() or not manifest.is_file():
                continue
            app_id = _manifest_value(manifest, "appid")
            name = _manifest_value(manifest, "name")
            install_dir = _manifest_value(manifest, "installdir")
            if not app_id or not app_id.isdigit() or app_id in seen:
                continue
            if not install_dir or install_dir in (".", "..") or "/" in install_dir or "\\" in install_dir:
                continue
            game_dir = _child(apps_dir / "common", install_dir)
            if game_dir is None or not game_dir.is_dir():
                continue
            try:
                game_dir = game_dir.resolve()
            except (OSError, RuntimeError):
                continue
            prefix = proton_prefix_for(library, app_id)
            physx_files = find_physx_files(game_dir, Path(prefix) if prefix else None)
            catalogue_name = KNOWN_STEAM_GAMES.get(app_id)
            if not catalogue_name and not physx_files:
                continue
            seen.add(app_id)
            games.append({
                "app_id": app_id,
                "name": catalogue_name or name or f"Steam app {app_id}",
                "steam_name": name,
                "catalogue_name": catalogue_name,
                "catalogued_by_unhobblex_0_0_2": catalogue_name is not None,
                "compatibility_status": (
                    "game_catalogued_runtime_build_unverified"
                    if catalogue_name
                    else "unknown_game_runtime_unverified"
                ),
                "library": str(library),
                "game_dir": str(game_dir),
                "proton_prefix": prefix,
                "runtime": "proton_prefix_detected" if prefix else "prefix_not_found",
                "physx_files": physx_files,
                "physx_file_count": len(physx_files),
                "adapter_status": "inventory_only",
            })
    games.sort(key=lambda item: (item["name"].casefold(), item["app_id"]))
    return games


def profile_directory(environ=None):
    environ = os.environ if environ is None else environ
    config_home = Path(environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    if not config_home.is_absolute():
        raise ValueError("XDG_CONFIG_HOME doit être un chemin absolu")
    return config_home / "periphx/gameperf"


def profile_file(environ=None):
    return profile_directory(environ) / "profiles.json"


def _validate_profile(app_id, profile):
    if not isinstance(app_id, str) or not app_id.isdigit():
        raise ValueError("identifiant de jeu invalide")
    if not isinstance(profile, dict) or set(profile) != {
        "enabled",
        "mode",
        "worker_threads",
        "application_status",
    }:
        raise ValueError(f"profil invalide pour le jeu {app_id}")
    if type(profile["enabled"]) is not bool:
        raise ValueError("enabled doit être booléen")
    if profile["mode"] not in PROFILE_MODES:
        raise ValueError("mode PhysX invalide")
    threads = profile["worker_threads"]
    if threads is not None and (type(threads) is not int or not 1 <= threads <= 32):
        raise ValueError("worker_threads doit être compris entre 1 et 32")
    if profile["application_status"] != "not_applied_no_linux_adapter":
        raise ValueError("état d'application de profil invalide")


def load_profiles(environ=None):
    path = profile_file(environ)
    if not path.exists():
        return {"schema_version": PROFILE_SCHEMA, "profiles": {}}
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_PROFILE_BYTES:
        raise ValueError("fichier de profils absent, non régulier ou trop volumineux")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"impossible de lire les profils: {error}") from error
    if not isinstance(payload, dict) or payload.get("schema_version") != PROFILE_SCHEMA:
        raise ValueError("version du fichier de profils non prise en charge")
    profiles = payload.get("profiles")
    if not isinstance(profiles, dict):
        raise ValueError("structure des profils invalide")
    for app_id, profile in profiles.items():
        _validate_profile(app_id, profile)
    return payload


def _write_profiles(payload, environ=None):
    path = profile_file(environ)
    directory = path.parent
    if any(p.is_symlink() for p in (directory, directory.parent, directory.parent.parent)):
        raise ValueError("refus d'utiliser un répertoire de profils symbolique")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.chmod(0o700)
    if path.is_symlink():
        raise ValueError("refus d'écrire sur un lien symbolique")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=directory,
            prefix=".profiles-",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        temporary.chmod(0o600)
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def set_profile(app_id, mode=None, worker_threads=None, enabled=None, environ=None):
    if not isinstance(app_id, str) or not app_id.isdigit():
        raise ValueError("app_id doit être un identifiant Steam numérique")
    payload = load_profiles(environ)
    profile = dict(payload["profiles"].get(app_id, {
        "enabled": False,
        "mode": "original",
        "worker_threads": None,
        "application_status": "not_applied_no_linux_adapter",
    }))
    if mode is not None:
        if mode not in PROFILE_MODES:
            raise ValueError("mode PhysX invalide")
        profile["mode"] = mode
    if worker_threads is not None:
        if type(worker_threads) is not int or not 0 <= worker_threads <= 32:
            raise ValueError("worker_threads doit être compris entre 0 (auto) et 32")
        profile["worker_threads"] = worker_threads or None
    if enabled is not None:
        if type(enabled) is not bool:
            raise ValueError("enabled doit être booléen")
        profile["enabled"] = enabled
    profile["application_status"] = "not_applied_no_linux_adapter"
    _validate_profile(app_id, profile)
    payload["profiles"][app_id] = profile
    _write_profiles(payload, environ)
    return profile


def remove_profile(app_id, environ=None):
    payload = load_profiles(environ)
    removed = payload["profiles"].pop(str(app_id), None)
    if removed is not None:
        _write_profiles(payload, environ)
    return removed is not None


def build_report(games, profiles):
    for game in games:
        game["profile"] = profiles.get("profiles", {}).get(game["app_id"])
        game["profile_applied"] = False
    return {
        "component": "PeriphX Game Performance",
        "schema_version": 1,
        "safety": {
            "game_files_modified": False,
            "proton_prefixes_modified": False,
            "processes_injected": False,
            "cpu_affinity_changed": False,
            "physics_acceleration_active": False,
        },
        "adapter": {
            "name": "wine-proton-physx",
            "status": "not_implemented",
            "note": "Un adaptateur PE compatible Wine/Proton est requis avant application d'un profil.",
        },
        "games": games,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(prog="periphx-cli gameperf")
    commands = parser.add_subparsers(dest="action", required=True)
    scan = commands.add_parser("scan", help="inventorie Steam/Proton et les DLL PhysX")
    scan.add_argument("--steam-root", action="append", dest="steam_roots")
    scan.add_argument("--json", action="store_true")
    profile = commands.add_parser("profile", help="gère les profils PhysX par jeu")
    actions = profile.add_subparsers(dest="profile_action", required=True)
    actions.add_parser("list", help="liste les profils enregistrés")
    set_cmd = actions.add_parser("set", help="enregistre un profil sans l'appliquer")
    set_cmd.add_argument("app_id")
    set_cmd.add_argument("--mode", choices=PROFILE_MODES)
    set_cmd.add_argument("--threads", type=int)
    set_cmd.add_argument("--enable", action="store_true")
    set_cmd.add_argument("--disable", action="store_true")
    remove_cmd = actions.add_parser("remove", help="supprime un profil local")
    remove_cmd.add_argument("app_id")
    args = parser.parse_args(argv)
    try:
        if args.action == "scan":
            games = scan_steam_games(args.steam_roots)
            report = build_report(games, load_profiles())
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print(f"PeriphX Game Performance — {len(games)} jeu(x) PhysX trouvé(s)")
                for game in games:
                    prefix = "Proton détecté" if game["proton_prefix"] else "Préfixe Proton absent"
                    print(f"- {game['name']} [{game['app_id']}] · {prefix} · {game['physx_file_count']} DLL PhysX")
                    if game["profile"]:
                        print(
                            f"  Profil enregistré: {game['profile']['mode']}, "
                            f"{game['profile']['worker_threads'] or 'auto'} threads (non appliqué)"
                        )
                print("Accélération PhysX active: non — adaptateur Wine/Proton non implémenté.")
        elif args.profile_action == "list":
            print(json.dumps(load_profiles(), ensure_ascii=False, indent=2))
        elif args.profile_action == "set":
            if args.enable and args.disable:
                raise ValueError("--enable et --disable ne peuvent pas être combinés")
            enabled = True if args.enable else False if args.disable else None
            result = set_profile(args.app_id, args.mode, args.threads, enabled)
            print(json.dumps({
                "app_id": args.app_id,
                "profile": result,
                "applied": False,
                "reason": "wine-proton-physx adapter not implemented",
            }, ensure_ascii=False, indent=2))
        else:
            print(json.dumps({
                "app_id": args.app_id,
                "removed": remove_profile(args.app_id),
            }, ensure_ascii=False, indent=2))
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as error:
        print(f"periphx gameperf: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
