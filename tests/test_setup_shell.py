from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest
import json


ROOT = Path(__file__).parents[1]


class SetupShellTests(unittest.TestCase):
    def execute(self, command, **environment):
        env = {**os.environ, **environment}
        return subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True,
                              timeout=30, check=False)

    def run_setup_helper(self, function_call, *, central_profiles=True, central_components=True,
                         profile_json=None, component_json=None, manifest=None):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory)
            (fixture / "core/registry").mkdir(parents=True)
            (fixture / "manifests").mkdir()
            for relative in (
                "core/setup.sh",
                "core/i18n.sh",
                "core/registry/profiles.py",
                "core/registry/catalog.py",
            ):
                shutil.copy2(ROOT / relative, fixture / relative)
            shutil.copy2(
                ROOT / "manifests/components.tsv",
                fixture / "manifests/components.tsv",
            )
            if manifest is not None:
                (fixture / "manifests/components.tsv").write_text(manifest, encoding="utf-8")
            if central_profiles:
                path = fixture / "manifests/profiles.json"
                if profile_json is None:
                    shutil.copy2(ROOT / "manifests/profiles.json", path)
                else:
                    path.write_text(profile_json, encoding="utf-8")
            if central_components:
                path = fixture / "manifests/components.json"
                if component_json is None:
                    shutil.copy2(ROOT / "manifests/components.json", path)
                else:
                    path.write_text(component_json, encoding="utf-8")
            return subprocess.run(
                ["bash", "-c", f'source "$1/core/setup.sh"; {function_call}', "_", str(fixture)],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )

    def test_help_is_non_destructive(self):
        result = self.execute(["./install.sh", "--help"])
        self.assertEqual(result.returncode, 0)
        self.assertIn("diagnostic", result.stdout)

    def test_english_can_be_selected_explicitly(self):
        result = self.execute(["./install.sh", "--lang", "en", "--help"], LANG="fr_FR.UTF-8")
        self.assertEqual(result.returncode, 0)
        self.assertIn("Usage:", result.stdout)
        self.assertIn("--lang en|fr", result.stdout)

    def test_english_is_detected_from_locale(self):
        result = self.execute(["./install.sh", "--help"], LANG="en_US.UTF-8",
                              LC_ALL="", LC_MESSAGES="", DEBLESTIA_LANG="")
        self.assertEqual(result.returncode, 0)
        self.assertIn("Usage:", result.stdout)

    def test_english_dry_run(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.execute(["./install.sh", "--lang=en", "plan"],
                                  XDG_STATE_HOME=directory)
            self.assertFalse((Path(directory) / "deblestia/setup").exists())
        self.assertEqual(result.returncode, 0)
        self.assertIn("Dry run complete: no changes were made.", result.stdout)

    def test_historical_nova_wrapper_targets_legacy_engine(self):
        text = (ROOT / "install-deblestia-nova2.sh").read_text()
        self.assertIn("install-nova2.sh", text)
        self.assertNotIn('exec "$repo_dir/install.sh"', text)

    def test_component_manifest_scripts_exist(self):
        for line in (ROOT / "manifests/components.tsv").read_text().splitlines():
            if not line or line.startswith("#"):
                continue
            installer = line.split("\t")[2]
            self.assertTrue((ROOT / installer).is_file(), installer)

    def test_uninstall_without_state_changes_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            result_en = self.execute(["./uninstall.sh"], XDG_STATE_HOME=directory, DEBLESTIA_LANG="en")
            self.assertEqual(result_en.returncode, 0)
            self.assertIn("No unified installation is recorded", result_en.stdout)

            result_fr = self.execute(["./uninstall.sh"], XDG_STATE_HOME=directory, DEBLESTIA_LANG="fr")
            self.assertEqual(result_fr.returncode, 0)
            self.assertIn("Aucune installation unifiée enregistrée", result_fr.stdout)

    def test_plan_never_requires_confirmation_or_writes_state(self):
        with tempfile.TemporaryDirectory() as directory:
            result_fr = self.execute(["./install.sh", "plan"], XDG_STATE_HOME=directory, DEBLESTIA_LANG="fr")
            self.assertFalse((Path(directory) / "deblestia/setup").exists())
            self.assertEqual(result_fr.returncode, 0)
            self.assertIn("aucune modification", result_fr.stdout)

            result_en = self.execute(["./install.sh", "plan"], XDG_STATE_HOME=directory, DEBLESTIA_LANG="en")
            self.assertFalse((Path(directory) / "deblestia/setup").exists())
            self.assertEqual(result_en.returncode, 0)
            self.assertIn("no changes were made", result_en.stdout)

    def test_json_profile_plan_distinguishes_recommended_and_optional(self):
        full = self.execute(["./install.sh", "plan", "--json"])
        self.assertEqual(full.returncode, 0)
        plan = json.loads(full.stdout)
        self.assertIn("mpvpaper-engine", plan["components"])
        self.assertIn("periphx", plan["components"])
        self.assertNotIn("mirrorbridge", plan["components"])
        self.assertNotIn("custom-manager", plan["components"])

        balanced = self.execute(
            ["./install.sh", "plan", "--json"],
            DEBLESTIA_PROFILE="BALANCED",
        )
        self.assertEqual(balanced.returncode, 0)
        balanced_plan = json.loads(balanced.stdout)
        self.assertIn("mpvpaper-engine", balanced_plan["components"])
        self.assertIn("periphx", balanced_plan["components"])

    def test_invalid_central_profiles_fail_instead_of_falling_back_to_tsv(self):
        result = self.run_setup_helper(
            "deblestia_components_for_profile FULL",
            profile_json='{"schema": 1, "profiles": []}',
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("profiles.json must define", result.stderr)

    def test_invalid_central_components_fail_profile_resolution(self):
        result = self.run_setup_helper(
            "deblestia_components_for_profile FULL",
            component_json='{"schema": 1, "components": []}',
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("component catalog is empty", result.stderr)

    def test_invalid_central_component_lookup_does_not_fall_back_to_tsv(self):
        result = self.run_setup_helper(
            "deblestia_component_field mpvpaper-engine 2",
            component_json='{"schema": 1, "components": []}',
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("component catalog is empty", result.stderr)

    def test_profile_components_missing_legacy_installers_are_reported(self):
        manifest = (ROOT / "manifests/components.tsv").read_text(encoding="utf-8")
        manifest = "\n".join(
            line for line in manifest.splitlines()
            if not line.startswith("deblestia-nova\t")
        )
        result = self.run_setup_helper(
            "deblestia_components_for_profile FULL",
            manifest=manifest,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn(
            "selected profile components lack a legacy installer mapping: deblestia-nova",
            result.stderr,
        )

    def test_legacy_tsv_fallback_remains_when_central_profiles_are_absent(self):
        result = self.run_setup_helper(
            "deblestia_components_for_profile FULL",
            central_profiles=False,
            central_components=False,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("mpvpaper-engine", result.stdout.splitlines())
        self.assertIn("mirrorbridge", result.stdout.splitlines())

    def test_json_profile_plan_rejects_an_unknown_profile(self):
        result = self.execute(
            ["./install.sh", "plan", "--json"],
            DEBLESTIA_PROFILE="UNKNOWN",
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('"status": "ok"', result.stdout)
        self.assertIn("unknown central profile: UNKNOWN", result.stderr)


if __name__ == "__main__":
    unittest.main()
