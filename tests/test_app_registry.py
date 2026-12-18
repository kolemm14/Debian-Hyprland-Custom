import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import configparser
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("app_registry", ROOT / "scripts/apps/registry.py")
assert SPEC and SPEC.loader
registry = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(registry)
sys.path.insert(0, str(ROOT / "core/update"))
import files as updater_files
import main as updater_main


class ApplicationRegistryTests(unittest.TestCase):
    def test_alpha_versions_sort_before_stable_versions(self):
        self.assertLess(
            registry.version_tuple("1.0.0-alpha"),
            registry.version_tuple("1.0.0-beta"),
        )
        self.assertLess(
            registry.version_tuple("1.0.0-beta"),
            registry.version_tuple("1.0.0"),
        )

    def test_discovers_valid_manifests(self):
        apps = registry.load_manifests(ROOT)
        self.assertEqual(
            [app["id"] for app in apps],
            ["mirrorbridge", "mpvpaper-engine", "aurora"],
        )

    def test_local_manifests_match_central_catalog_versions_and_locations(self):
        central = json.loads((ROOT / "manifests/components.json").read_text(encoding="utf-8"))
        central_by_id = {item["id"]: item for item in central["components"]}
        for app in registry.load_manifests(ROOT):
            lifecycle = app["lifecycle"]
            central_id = lifecycle["updater_component_id"]
            item = central_by_id[central_id]
            self.assertEqual(app["version"], item["version"])
            self.assertEqual(lifecycle["manager_required"], item["manager_required"])
            self.assertEqual(
                lifecycle["independently_installable"],
                item["independently_installable"],
            )

    def test_manager_registry_uses_central_component_ownership_ids(self):
        parser = configparser.ConfigParser()
        parser.optionxform = str
        parser.read(ROOT / "manager/data/components.ini", encoding="utf-8")
        central = json.loads((ROOT / "manifests/components.json").read_text(encoding="utf-8"))
        central_by_id = {item["id"]: item for item in central["components"]}
        historical_ids = {
            "core",
            "mpvpaper-engine",
            "aurora",
            "mirrorbridge",
            "nova-shell",
            "hyprscape",
            "pericored",
        }
        sections = {
            section.removeprefix("component:")
            for section in parser.sections()
            if section.startswith("component:")
        }
        self.assertEqual(sections, historical_ids)

        ownership_ids = []
        expected_ownership = {
            "core": "core",
            "mpvpaper-engine": "mpvpaper-engine",
            "aurora": "aurora-core",
            "mirrorbridge": "mirrorbridge",
            "nova-shell": "deblestia-nova",
            "hyprscape": "hyprscape",
            "pericored": "pericored",
        }
        for historical_id in sorted(historical_ids):
            section = f"component:{historical_id}"
            self.assertTrue(parser.has_option(section, "ownership_id"), historical_id)
            ownership_id = parser.get(section, "ownership_id")
            self.assertEqual(ownership_id, expected_ownership[historical_id])
            self.assertIn(ownership_id, central_by_id)
            ownership_ids.append(ownership_id)

        self.assertEqual(len(ownership_ids), len(set(ownership_ids)))

    def test_reports_available_and_incompatible(self):
        app = next(item for item in registry.load_manifests(ROOT) if item["id"] == "mirrorbridge")
        app["dependencies"]["runtime"] = []
        app["installation"]["installed_marker"] = "/path/that/does/not/exist/mirrorbridge"
        state, _ = registry.app_status(
            app, system_debian="13", profile="FULL", disabled=set(), installed_versions={}
        )
        self.assertEqual(state, "Available")
        state, _ = registry.app_status(
            app, system_debian="12", profile="FULL", disabled=set(), installed_versions={}
        )
        self.assertEqual(state, "Incompatible")

    def test_installed_disabled_and_update_states(self):
        app = next(item for item in registry.load_manifests(ROOT) if item["id"] == "mirrorbridge")
        with tempfile.TemporaryDirectory() as temporary:
            marker = Path(temporary) / "mirrorbridge"
            marker.touch()
            app["installation"]["installed_marker"] = str(marker)
            common = dict(system_debian="13", profile="FULL", installed_versions={})
            state, _ = registry.app_status(app, disabled=set(), **common)
            self.assertEqual(state, "Installed")
            state, _ = registry.app_status(app, disabled={"mirrorbridge"}, **common)
            self.assertEqual(state, "Disabled")
            state, details = registry.app_status(
                app,
                system_debian="13",
                profile="FULL",
                disabled=set(),
                installed_versions={"mirrorbridge": "0.0.9"},
            )
            self.assertEqual(state, "Update available")
            self.assertIn("0.1.0", details[0])

    def test_manifest_is_json_compatible_yaml(self):
        path = ROOT / "apps/system-apps/mirrorbridge/manifest.yaml"
        parsed = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(parsed["id"], "mirrorbridge")

    def test_mirrorbridge_manifest_matches_cargo_and_updater_version_record(self):
        app = registry.load_manifests(ROOT)[0]
        cargo = (ROOT / "apps/system-apps/mirrorbridge/Cargo.toml").read_text(encoding="utf-8")
        cargo_version = next(
            line.split('"')[1]
            for line in cargo.splitlines()
            if line.startswith("version = ")
        )
        self.assertEqual(app["version"], cargo_version)

        update_manifest = json.loads((ROOT / "manifests/update-files.json").read_text(encoding="utf-8"))
        version_file = app["installation"]["version_file"].removeprefix("${XDG_STATE_HOME}/")
        rules = [rule for rule in update_manifest["rules"] if rule["component"] == app["id"]]
        self.assertTrue(any(
            rule.get("destination") == "state:" + version_file
            and rule.get("source") == app["_manifest"]
            and rule.get("generate_app_version") is True
            for rule in rules
        ))
        self.assertTrue(any(
            rule.get("destination") == "data:applications/{name}"
            and rule.get("source") == "apps/system-apps/mirrorbridge/*.desktop"
            for rule in rules
        ))

    def test_record_component_claims_mirrorbridge_desktop_and_version(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            state = root / ".local/state/deblestia/apps/mirrorbridge.version"
            state.parent.mkdir(parents=True)
            state.write_text("0.1.0\n")
            state.chmod(0o644)
            desktop = root / ".local/share/applications/io.github.kebemouhamet08.MirrorBridge.desktop"
            desktop.parent.mkdir(parents=True)
            source = ROOT / "apps/system-apps/mirrorbridge/io.github.kebemouhamet08.MirrorBridge.desktop"
            desktop.write_bytes(source.read_bytes())
            desktop.chmod(0o644)
            env = {
                **os.environ,
                "HOME": str(root),
                "XDG_DATA_HOME": str(root / ".local/share"),
                "XDG_STATE_HOME": str(root / ".local/state"),
                "PYTHONDONTWRITEBYTECODE": "1",
            }
            locations = updater_files.Locations(ROOT, env)
            with mock.patch.object(
                updater_main,
                "run",
                return_value=mock.Mock(stdout="a" * 40),
            ), mock.patch.object(updater_main.install_state, "migrate"):
                updater_main.record(ROOT, locations, "mirrorbridge")
            recorded = json.loads((root / ".local/share/debian-hyprland-custom/installed-files.json").read_text())
            self.assertIn("data:applications/io.github.kebemouhamet08.MirrorBridge.desktop", recorded["files"])
            self.assertIn("state:deblestia/apps/mirrorbridge.version", recorded["files"])

    def test_mpvpaper_engine_manifest_matches_runtime_and_updater_destinations(self):
        app = next(item for item in registry.load_manifests(ROOT) if item["id"] == "mpvpaper-engine")
        module = (ROOT / "apps/system-apps/mpvpaper-engine/mpvpaper_engine/__init__.py").read_text(encoding="utf-8")
        runtime_version = next(line.split('"')[1] for line in module.splitlines() if line.startswith("__version__"))
        self.assertEqual(app["version"], runtime_version.removesuffix(".dev1"))
        runtime_dependencies = set(app["dependencies"]["runtime"])
        optional_dependencies = set(app["optional_dependencies"])
        self.assertTrue({
            "ffmpeg", "ffmpegthumbnailer", "ffprobe", "python3", "python3-gi",
            "gir1.2-gtk-4.0", "gir1.2-adw-1", "systemctl", "systemd-run",
            "mpvpaper", "hyprctl",
        }.issubset(runtime_dependencies))
        self.assertTrue({"mpv", "qdbus6", "gir1.2-webkit-6.0"}
                        .issubset(optional_dependencies))
        self.assertFalse({"hyprctl", "mpvpaper"} & optional_dependencies)
        self.assertTrue((ROOT / "apps/system-apps/mpvpaper-engine" / app["app_entry"]).is_file())
        self.assertTrue((ROOT / "apps/system-apps/mpvpaper-engine" / app["ui_entry"]).is_file())

        update_manifest = json.loads((ROOT / "manifests/update-files.json").read_text(encoding="utf-8"))
        rules = [rule for rule in update_manifest["rules"] if rule["component"] == app["id"]]
        self.assertTrue(any(
            rule.get("source") == "apps/system-apps/mpvpaper-engine/manifest.yaml"
            and rule.get("destination") == "state:deblestia/apps/mpvpaper-engine.version"
            and rule.get("generate_app_version") is True
            for rule in rules
        ))
        self.assertTrue(any(
            rule.get("source") == "apps/system-apps/mpvpaper-engine/mpvpaper_engine/**/*.py"
            and rule.get("strip") == "apps/system-apps/mpvpaper-engine/"
            for rule in rules
        ))
        self.assertTrue(any(
            rule.get("source") == "apps/system-apps/mpvpaper-engine/io.github.kebemouhamet08.MPVpaperEngine.Hub.desktop"
            and rule.get("generate_mpvpaper_hub_desktop") is True
            for rule in rules
        ))
        self.assertTrue(any(
            rule.get("source") == "apps/system-apps/mpvpaper-engine/integrations/**/*"
            and rule.get("destination") == "home:.local/lib/mpvpaper-engine/{relative}"
            for rule in rules
        ))

    def test_mpvpaper_graphical_compatibility_routes_to_v2(self):
        app_dir = ROOT / "apps/system-apps/mpvpaper-engine"
        app = next(item for item in registry.load_manifests(ROOT) if item["id"] == "mpvpaper-engine")
        self.assertEqual(app["app_entry"], "mpvpaper-engine-v2.py")

        desktop = (app_dir / "io.github.kebemouhamet08.MPVpaperEngine.desktop").read_text(encoding="utf-8")
        self.assertIn("Exec=mpvpaper-engine --colors", desktop)
        self.assertIn("Name=Couleurs du fond vidéo", desktop)

        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            install_dir = home / ".local/lib/mpvpaper-engine"
            install_dir.mkdir(parents=True)
            for entry in ("mpvpaper-engine.py", "mpvpaper-engine-v2.py"):
                executable = install_dir / entry
                executable.write_text(
                    f'#!/bin/sh\nprintf "%s|%s\\n" {entry} "$*"\n', encoding="utf-8"
                )
                executable.chmod(0o755)

            expected = (
                (("--colors",), "mpvpaper-engine-v2.py|--colors"),
                (("--legacy",), "mpvpaper-engine-v2.py|"),
                ((), "mpvpaper-engine-v2.py|"),
            )
            for arguments, expected_output in expected:
                result = subprocess.run(
                    ["bash", str(app_dir / "mpvpaper-engine-launcher"), *arguments],
                    env={**os.environ, "HOME": str(home), "XDG_DATA_HOME": str(home / ".local/share")},
                    check=True, capture_output=True, text=True,
                )
                self.assertEqual(result.stdout.strip(), expected_output)

            result = subprocess.run(
                ["bash", str(app_dir / "mpvpaper-engine-launcher"), "--prefetch"],
                env={**os.environ, "HOME": str(home), "XDG_DATA_HOME": str(home / ".local/share")},
                check=True, capture_output=True, text=True,
            )
            self.assertEqual(result.stdout.strip(), "mpvpaper-engine.py|--prefetch")

    def test_mpvpaper_updater_inventory_has_distinct_managed_destinations(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            env = {
                **os.environ,
                "HOME": str(root / "home"),
                "XDG_CONFIG_HOME": str(root / "config"),
                "XDG_DATA_HOME": str(root / "data"),
                "XDG_STATE_HOME": str(root / "state"),
                "XDG_CACHE_HOME": str(root / "cache"),
            }
            locations = updater_files.Locations(ROOT, env)
            inventory = updater_files.inventory(ROOT, locations, {"mpvpaper-engine"})

        self.assertIn(
            "home:.local/share/applications/io.github.kebemouhamet08.MPVpaperEngine.desktop",
            inventory,
        )
        self.assertIn(
            "home:.local/share/applications/io.github.kebemouhamet08.MPVpaperEngine.Hub.desktop",
            inventory,
        )
        self.assertIn(
            "home:.local/lib/mpvpaper-engine/integrations/gnome-shell/mpvpaper-engine-bg@kebemouhamet08.github.io/extension.js",
            inventory,
        )
        self.assertNotIn(
            "home:.local/share/gnome-shell/extensions/mpvpaper-engine-bg@kebemouhamet08.github.io/extension.js",
            inventory,
        )
        self.assertNotIn(
            "home:.local/share/plasma/wallpapers/io.github.kebemouhamet08.mpvpaper/contents/ui/main.qml",
            inventory,
        )


if __name__ == "__main__":
    unittest.main()
