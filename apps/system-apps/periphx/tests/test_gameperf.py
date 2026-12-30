import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backends import gameperf as GAMEPERF


class GamePerfTests(unittest.TestCase):
    def test_vdf_value_reads_escaped_library_path(self):
        self.assertEqual(GAMEPERF.vdf_value('"path" "D:\\\\SteamLibrary"', "path"), "D:\\SteamLibrary")

    def test_libraryfolders_adds_secondary_library(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            steam = root / "Steam"
            secondary = root / "Games" / "SteamLibrary"
            (steam / "steamapps").mkdir(parents=True)
            (secondary / "steamapps").mkdir(parents=True)
            text = (
                '"libraryfolders" { '
                '"0" { "path" "' + str(steam).replace("\\", "\\\\") + '" '
                '"apps" { "49520" "123" } } '
                '"1" { "path" "' + str(secondary).replace("\\", "\\\\") + '" '
                '"apps" { "17410" "456" } } }'
            )
            (steam / "steamapps/libraryfolders.vdf").write_text(text, encoding="utf-8")
            self.assertIn(secondary.resolve(), GAMEPERF.steam_libraries([steam]))

    def test_scan_finds_known_game_and_proton_prefix(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            steam = root / "Steam"
            apps = steam / "steamapps"
            game = apps / "common/Borderlands 2"
            prefix = apps / "compatdata/49520/pfx"
            (game / "Binaries/Win32").mkdir(parents=True)
            prefix.mkdir(parents=True)
            (apps / "appmanifest_49520.acf").write_text(
                '"AppState" { "appid" "49520" "name" "Borderlands 2" "installdir" "Borderlands 2" }',
                encoding="utf-8",
            )
            (game / "Binaries/Win32/PhysXCore.dll").write_bytes(b"physx-test-core")
            prefix_runtime = prefix / "drive_c/Windows/System32"
            prefix_runtime.mkdir(parents=True)
            (prefix_runtime / "PhysXLoader.dll").write_bytes(b"prefix-loader")
            result = GAMEPERF.scan_steam_games([steam])
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0]["app_id"], "49520")
            self.assertEqual(result[0]["proton_prefix"], str(prefix.resolve()))
            self.assertEqual(result[0]["physx_file_count"], 2)
            self.assertEqual(
                {item["scope"] for item in result[0]["physx_files"]},
                {"game_directory", "proton_runtime"},
            )
            self.assertTrue(all(len(item["sha256"]) == 64 for item in result[0]["physx_files"]))

    def test_unknown_game_requires_physx_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            steam = pathlib.Path(temporary) / "Steam"
            apps = steam / "steamapps"
            game = apps / "common/Unknown Game"
            game.mkdir(parents=True)
            (apps / "appmanifest_123456.acf").write_text(
                '"AppState" { "appid" "123456" "name" "Unknown Game" "installdir" "Unknown Game" }',
                encoding="utf-8",
            )
            self.assertEqual(GAMEPERF.scan_steam_games([steam]), [])
            (game / "PhysXLoader.dll").write_bytes(b"loader")
            self.assertEqual(len(GAMEPERF.scan_steam_games([steam])), 1)

    def test_profiles_are_private_and_explicitly_not_applied(self):
        with tempfile.TemporaryDirectory() as temporary:
            env = {"XDG_CONFIG_HOME": str(pathlib.Path(temporary) / "config")}
            profile = GAMEPERF.set_profile("49520", mode="exact", worker_threads=8, enabled=True, environ=env)
            path = GAMEPERF.profile_file(env)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(profile["application_status"], "not_applied_no_linux_adapter")
            self.assertEqual(GAMEPERF.load_profiles(env)["profiles"]["49520"], profile)
            automatic = GAMEPERF.set_profile("49520", worker_threads=0, environ=env)
            self.assertIsNone(automatic["worker_threads"])
            self.assertTrue(GAMEPERF.remove_profile("49520", environ=env))
            self.assertFalse(GAMEPERF.remove_profile("49520", environ=env))

    def test_invalid_modes_threads_and_symlink_dir_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            env = {"XDG_CONFIG_HOME": str(root / "config")}
            with self.assertRaises(ValueError):
                GAMEPERF.set_profile("49520", mode="unsafe", environ=env)
            with self.assertRaises(ValueError):
                GAMEPERF.set_profile("49520", worker_threads=33, environ=env)
            with self.assertRaises(ValueError):
                GAMEPERF.set_profile("../49520", mode="exact", environ=env)
            real = root / "real"
            real.mkdir()
            link = root / "link"
            link.symlink_to(real)
            with self.assertRaises(ValueError):
                GAMEPERF.set_profile("49520", mode="exact", environ={"XDG_CONFIG_HOME": str(link)})

    def test_report_marks_physics_as_inactive(self):
        report = GAMEPERF.build_report([], {"profiles": {}})
        self.assertFalse(report["safety"]["game_files_modified"])
        self.assertFalse(report["safety"]["physics_acceleration_active"])
        self.assertEqual(report["adapter"]["status"], "not_implemented")


if __name__ == "__main__":
    unittest.main()
