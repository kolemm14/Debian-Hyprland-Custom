import importlib.util
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "deblestia_component_catalog",
    ROOT / "core/registry/catalog.py",
)
assert SPEC and SPEC.loader
catalog = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(catalog)

PROFILE_SPEC = importlib.util.spec_from_file_location(
    "deblestia_profile_catalog",
    ROOT / "core/registry/profiles.py",
)
assert PROFILE_SPEC and PROFILE_SPEC.loader
profiles = importlib.util.module_from_spec(PROFILE_SPEC)
PROFILE_SPEC.loader.exec_module(profiles)


class ComponentCatalogTests(unittest.TestCase):
    def test_central_catalog_validates_and_covers_legacy_ids(self):
        data = catalog.load_catalog()
        ids = {component["id"] for component in data["components"]}
        legacy = {component["id"] for component in catalog.load_legacy_tsv()}
        self.assertTrue(legacy.issubset(ids))
        self.assertIn("mpvpaper-engine", ids)
        self.assertIn("periphx", ids)
        self.assertIn("mirrorbridge", ids)

    def test_maturity_and_importance_are_separate(self):
        mpv = catalog.find_component("mpvpaper-engine")
        periphx = catalog.find_component("periphx")
        mirror = catalog.find_component("mirrorbridge")
        self.assertEqual(mpv["importance"], "recommended")
        self.assertEqual(mpv["maturity"], "beta")
        self.assertEqual(periphx["importance"], "recommended")
        self.assertEqual(periphx["maturity"], "prototype")
        self.assertEqual(mirror["importance"], "optional")
        self.assertEqual(mirror["maturity"], "prototype")

    def test_manager_is_never_required(self):
        data = catalog.load_catalog()
        self.assertTrue(all(
            component["manager_required"] is False
            for component in data["components"]
        ))

    def test_component_and_profile_queries(self):
        bar = catalog.find_component("deblestia-bar")
        self.assertEqual(bar["canonical_location"], "config/waybar/")
        balanced = [
            component["id"]
            for component in catalog.load_catalog()["components"]
            if "BALANCED" in component["profiles"]
        ]
        self.assertIn("mpvpaper-engine", balanced)
        self.assertIn("periphx", balanced)
        self.assertNotIn("mirrorbridge", balanced)

    def test_catalog_covers_real_priority_and_variant_components(self):
        ids = {component["id"] for component in catalog.load_catalog()["components"]}
        required = {
            "deblestia-bar",
            "deblestia-nova-lite",
            "deblestia-nova-mini",
            "deblestia-nova",
            "nova2",
            "caelestia-v2",
            "mpvpaper-engine",
            "mpvpaper-hub",
            "periphx",
            "pericored",
            "mirrorbridge",
            "aurora-core",
            "hyprscape",
            "custom-manager",
            "deblestia-installer",
        }
        self.assertTrue(required.issubset(ids), sorted(required - ids))

        mpv = catalog.find_component("mpvpaper-engine")
        self.assertEqual(mpv["version"], "1.0.0")
        mirror = catalog.find_component("mirrorbridge")
        self.assertEqual(mirror["version"], "0.1.0")
        aurora = catalog.find_component("aurora-core")
        self.assertEqual(aurora["version"], "pre-alpha4")
        manager = catalog.find_component("custom-manager")
        self.assertEqual(manager["version"], "0.1.0")
        periphx = catalog.find_component("periphx")
        self.assertIsNone(periphx["version"])

    def test_invalid_catalog_falls_back_to_legacy_tsv(self):
        broken = ROOT / "manifests"
        with __import__("tempfile").TemporaryDirectory() as temporary:
            path = Path(temporary) / "components.json"
            path.write_text(json.dumps({"schema": 1, "components": []}), encoding="utf-8")
            try:
                catalog.load_catalog(path)
            except catalog.CatalogError:
                pass
            else:
                self.fail("empty central catalog should be invalid")
        legacy = catalog.load_legacy_tsv()
        self.assertTrue(legacy)


class ProfileCatalogTests(unittest.TestCase):
    def test_central_profiles_validate(self):
        data = profiles.load_profiles()
        self.assertEqual(
            [profile["id"] for profile in data["profiles"]],
            ["LITE", "BALANCED", "FULL"],
        )

    def test_priority_recommendations_and_full_opt_in(self):
        lite = profiles.find_profile("lite")
        balanced = profiles.find_profile("balanced")
        full = profiles.find_profile("full")
        self.assertNotIn("mpvpaper-engine", lite["recommended"])
        self.assertIn("mpvpaper-engine", balanced["recommended"])
        self.assertIn("periphx", balanced["recommended"])
        self.assertIn("mirrorbridge", full["optional"])
        self.assertNotIn("custom-manager", balanced["installed"])
        self.assertNotIn("custom-manager", full["installed"])

    def test_hardware_requirements_and_effects_are_separate(self):
        lite = profiles.find_profile("lite")
        full = profiles.find_profile("full")
        self.assertLess(
            lite["requirements"]["min_ram_mb"],
            full["requirements"]["min_ram_mb"],
        )
        self.assertFalse(lite["visual"]["heavy_effects"])
        self.assertTrue(full["visual"]["heavy_effects"])

    def test_profiles_do_not_select_conflicting_bar_variants(self):
        lite = profiles.find_profile("lite")
        balanced = profiles.find_profile("balanced")
        full = profiles.find_profile("full")
        lite_bars = set(lite["installed"] + lite["recommended"]) & {
            "deblestia-bar", "deblestia-nova-lite", "nova2"
        }
        balanced_bars = set(balanced["installed"] + balanced["recommended"]) & {
            "deblestia-bar", "deblestia-nova-lite", "nova2"
        }
        self.assertEqual(lite_bars, {"deblestia-nova-lite"})
        self.assertEqual(balanced_bars, {"deblestia-bar"})
        self.assertNotIn("deblestia-nova-lite", full["installed"] + full["recommended"])
        self.assertIn("deblestia-nova", full["installed"])


if __name__ == "__main__":
    unittest.main()
