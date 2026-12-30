#!/usr/bin/env python3
"""PeriphX CLI client."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

_ROOT = str(Path(__file__).resolve().parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backends import bluetooth, diagnostics, displays, ipc, profiles, rgb

READ_ONLY_DRIVER_CAPABILITIES = {
    "device.info",
    "hid.inspect",
    "hid.report_descriptor",
}


def print_json(value) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def wait_for_macro(name: str, initial: dict) -> dict:
    current = initial
    try:
        while current.get("state") in {"starting", "running", "active"}:
            ipc.request("heartbeat_macros", timeout=1.0)
            result = ipc.request("get_macro_status", timeout=1.0) or {}
            current = next(
                (item for item in result.get("macros", []) if item.get("name") == name),
                {"name": name, "state": "stopped", "error": "session absente ou expirée"},
            )
            if current.get("state") not in {"starting", "running", "active"}:
                break
            time.sleep(0.25)
    except KeyboardInterrupt:
        stopped = ipc.request("stop_macro", {"name": name})
        return {"name": name, "state": "stopped", "stop": stopped}
    if current.get("state") in {"completed", "failed", "stopped"}:
        try:
            ipc.request("stop_macro", {"name": name}, timeout=1.0)
        except (OSError, RuntimeError, ValueError):
            pass
    return current


def custom_driver_directory() -> Path:
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return config_home / "periphx" / "drivers.d"


def load_driver_manifest(path: str | Path) -> dict:
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise ValueError("manifest introuvable ou non régulier")
    if p.stat().st_size > 256 * 1024:
        raise ValueError("manifest trop volumineux")
    manifest = json.loads(p.read_text(encoding="utf-8"))
    allowed = {"schema_version", "name", "version", "match", "capabilities"}
    if not isinstance(manifest, dict) or set(manifest) != allowed:
        raise ValueError("clés de manifest invalides")
    if type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1:
        raise ValueError("schema_version non pris en charge")
    if not isinstance(manifest["name"], str) or not re.fullmatch(r"[A-Za-z0-9_.-]{3,64}", manifest["name"]):
        raise ValueError("nom de pilote invalide")
    if not isinstance(manifest["version"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+_-]{0,31}", manifest["version"]):
        raise ValueError("version de pilote invalide")
    match = manifest["match"]
    if not isinstance(match, dict) or not {"vendor_id", "product_id"}.issubset(match):
        raise ValueError("bloc match invalide (VID et PID obligatoires)")
    if not set(match).issubset({"vendor_id", "product_id", "descriptor_sha256", "interface_number"}):
        raise ValueError("clés match non autorisées")
    for key in ("vendor_id", "product_id"):
        if not isinstance(match[key], str) or not re.fullmatch(r"(?:0x)?[0-9A-Fa-f]{4}", match[key]):
            raise ValueError(f"{key} invalide")
    caps = manifest["capabilities"]
    if not isinstance(caps, list) or not caps or any(c not in READ_ONLY_DRIVER_CAPABILITIES for c in caps):
        raise ValueError("seules les capacités en lecture seule sont autorisées")
    return manifest


def install_driver_manifest(source: str | Path, update: bool = False) -> Path:
    manifest = load_driver_manifest(source)
    directory = custom_driver_directory()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.chmod(0o700)
    target = directory / f"{manifest['name']}.json"
    if update and not target.exists():
        raise ValueError("pilote absent : utilisez drivers install")
    if not update and target.exists():
        raise ValueError("pilote déjà installé : utilisez drivers update")
    tmp: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, prefix=".driver-", delete=False) as s:
            tmp = Path(s.name)
            json.dump(manifest, s, ensure_ascii=False, indent=2)
            s.write("\n")
            s.flush()
            os.fsync(s.fileno())
        tmp.chmod(0o600)
        os.replace(tmp, target)
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink()
    return target


def list_driver_manifests() -> list[dict]:
    directory = custom_driver_directory()
    if not directory.is_dir():
        return []
    result = []
    for path in sorted(directory.glob("*.json")):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            manifest = load_driver_manifest(path)
            result.append({"name": manifest["name"], "version": manifest["version"], "path": str(path), "valid": True})
        except (OSError, ValueError, json.JSONDecodeError) as err:
            result.append({"path": str(path), "valid": False, "error": str(err)})
    return result


def _reload_daemon() -> bool:
    try:
        ipc.request("reload_drivers")
        return True
    except Exception:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(prog="periphx", description="Client CLI PeriphX")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    sub.add_parser("ping")
    sub.add_parser("version")
    sub.add_parser("capabilities")
    info = sub.add_parser("info")
    info.add_argument("device_id")
    insp = sub.add_parser("inspect")
    insp.add_argument("device_id")
    insp.add_argument("--json", action="store_true")
    insp.add_argument("--export")
    ev = sub.add_parser("events")
    ev.add_argument("--limit", type=int, default=50)
    sub.add_parser("batteries", help="niveaux de batterie système et périphériques (Rust)")
    compat = sub.add_parser("compat", help="compatibilité matérielle d'un périphérique")
    compat.add_argument("device_id", nargs="?")
    diag = sub.add_parser("diagnostics")
    diag.add_argument("--export")
    deps = sub.add_parser("install-deps", help="installe les dépendances optionnelles manquantes via apt")
    deps.add_argument("--dry-run", action="store_true")
    disp = sub.add_parser("displays")
    disp_sub = disp.add_subparsers(dest="display_action", required=True)
    disp_sub.add_parser("list")
    disp_sub.add_parser("ddc")
    bt = sub.add_parser("bluetooth")
    bt_sub = bt.add_subparsers(dest="bt_action", required=True)
    bt_sub.add_parser("status")
    for act in ("connect", "disconnect", "pair", "remove"):
        sp = bt_sub.add_parser(act)
        sp.add_argument("address")
    rgb_p = sub.add_parser("rgb")
    rgb_sub = rgb_p.add_subparsers(dest="rgb_action", required=True)
    rgb_sub.add_parser("list")
    prof = sub.add_parser("profiles")
    prof_sub = prof.add_subparsers(dest="profile_action", required=True)
    prof_sub.add_parser("list")
    ps = prof_sub.add_parser("show")
    ps.add_argument("name")
    pd = prof_sub.add_parser("delete")
    pd.add_argument("name")
    drv = sub.add_parser("drivers")
    drv_sub = drv.add_subparsers(dest="driver_action", required=True)
    drv_sub.add_parser("list")
    for act in ("validate", "install", "update"):
        sp = drv_sub.add_parser(act)
        sp.add_argument("manifest")
    rm = drv_sub.add_parser("remove")
    rm.add_argument("name")
    macros = sub.add_parser("macros", help="macros clavier/souris/manette déclaratives")
    macro_sub = macros.add_subparsers(dest="macro_action", required=True)
    macro_sub.add_parser("status")
    for action in ("validate", "start", "run"):
        macro_command = macro_sub.add_parser(action)
        if action == "start":
            macro_command.add_argument("device_id")
        macro_command.add_argument("definition", help="fichier JSON de définition de macro")
    gp = sub.add_parser("gameperf", help="inventaire PhysX et profils de jeux Steam/Proton")
    gp.add_argument("gameperf_args", nargs=argparse.REMAINDER)

    args = parser.parse_args()
    try:
        if args.command == "gameperf":
            from backends import gameperf as gameperf_backend
            return gameperf_backend.main(args.gameperf_args)
        if args.command == "list":
            print_json(ipc.request("list_devices"))
        elif args.command == "ping":
            print_json(ipc.request("ping"))
        elif args.command == "version":
            print_json(ipc.request("version"))
        elif args.command == "capabilities":
            print_json(ipc.request("get_capabilities"))
        elif args.command == "info":
            print_json(ipc.request("get_device", {"id": args.device_id}))
        elif args.command == "inspect":
            result = ipc.request("inspect", {"id": args.device_id})
            if args.export:
                p = Path(args.export)
                if p.is_symlink():
                    raise ValueError("refus d'écrire sur un lien symbolique")
                p.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                print_json({"exported": str(p), "safety": "read-only"})
            else:
                print_json(result)
        elif args.command == "events":
            print_json(ipc.request("get_events", {"limit": max(1, min(args.limit, 200))}))
        elif args.command == "batteries":
            print_json(ipc.request("get_batteries"))
        elif args.command == "compat":
            if args.device_id:
                print_json(ipc.request("get_device_compatibility", {"device_id": args.device_id}))
            else:
                print_json(ipc.request("get_compatibility_profiles"))
        elif args.command == "diagnostics":
            report = diagnostics.collect_report(ipc.request)
            if args.export:
                p = Path(args.export)
                if p.is_symlink():
                    raise ValueError("refus d'écrire sur un lien symbolique")
                p.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                print_json({"exported": str(p)})
            else:
                print_json(report)
        elif args.command == "install-deps":
            import subprocess
            missing = diagnostics.missing_apt_packages()
            if not missing:
                print_json({"ok": True, "missing": [], "message": "Toutes les dépendances optionnelles sont installées."})
            else:
                cmd = diagnostics.install_deps_command(missing, use_pkexec=False)
                if args.dry_run:
                    print_json({"dry_run": True, "missing": missing, "command": cmd})
                else:
                    code = subprocess.call(cmd)
                    print_json({"ok": code == 0, "missing": missing, "command": cmd, "exit_code": code})
                    return 0 if code == 0 else 1
        elif args.command == "displays":
            print_json(displays.list_monitors() if args.display_action == "list" else displays.detect_ddc_displays())
        elif args.command == "bluetooth":
            if args.bt_action == "status":
                print_json(bluetooth.status())
            else:
                print_json(getattr(bluetooth, args.bt_action)(args.address))
        elif args.command == "rgb":
            print_json(rgb.list_devices())
        elif args.command == "profiles":
            if args.profile_action == "list":
                print_json(profiles.list_profiles())
            elif args.profile_action == "show":
                print_json(profiles.load_profile(args.name))
            else:
                print_json({"deleted": profiles.delete_profile(args.name), "name": args.name})
        elif args.command == "drivers":
            if args.driver_action == "list":
                print_json(list_driver_manifests())
            elif args.driver_action == "validate":
                m = load_driver_manifest(args.manifest)
                print_json({"valid": True, "name": m["name"], "safety": "read-only"})
            elif args.driver_action in ("install", "update"):
                target = install_driver_manifest(args.manifest, update=args.driver_action == "update")
                print_json({"installed": str(target), "daemon_reloaded": _reload_daemon(), "safety": "read-only"})
            else:
                if not re.fullmatch(r"[A-Za-z0-9_.-]{3,64}", args.name):
                    raise ValueError("nom de pilote invalide")
                target = custom_driver_directory() / f"{args.name}.json"
                if target.is_symlink() or not target.is_file():
                    raise ValueError("pilote custom introuvable")
                target.unlink()
                print_json({"removed": str(target), "daemon_reloaded": _reload_daemon()})
        elif args.command == "macros":
            if args.macro_action == "status":
                print_json(ipc.request("get_macro_status"))
            else:
                source = Path(args.definition)
                if source.is_symlink() or not source.is_file() or source.stat().st_size > 256 * 1024:
                    raise ValueError("fichier de définition introuvable, non régulier ou trop volumineux")
                definition = json.loads(source.read_text(encoding="utf-8"))
                if not isinstance(definition, dict):
                    raise ValueError("la définition de macro doit être un objet JSON")
                if args.macro_action == "validate":
                    print_json(ipc.request("validate_macro", definition))
                elif args.macro_action == "run":
                    result = ipc.request("run_macro", {"definition": definition})
                    print_json(wait_for_macro(str(definition.get("name", "")), result or {}))
                else:
                    result = ipc.request("start_macro", {"device_id": args.device_id, "definition": definition})
                    print_json(wait_for_macro(str(definition.get("name", "")), result or {}))
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as err:
        print(f"periphx: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
