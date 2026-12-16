from pathlib import Path
import os
import subprocess
import tempfile
import unittest
import json


ROOT = Path(__file__).parents[1]


class SetupShellTests(unittest.TestCase):
    def execute(self, command, **environment):
        env = {**os.environ, **environment}
        return subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True,
                              timeout=10, check=False)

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


if __name__ == "__main__":
    unittest.main()
