from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backends import macros


def sample_definition(name: str = "Test macro") -> dict:
    return {
        "schema_version": 1,
        "name": name,
        "device_type": "keyboard",
        "trigger": {"type": "manual"},
        "actions": [
            {"type": "key_down", "key": "KEY_A"},
            {"type": "delay_ms", "ms": 25},
            {"type": "key_up", "key": "KEY_A"},
        ],
        "repeat": 2,
        "enabled": True,
    }


class MacroStorageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.temp.name})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_create_save_load_and_restrict_permissions(self) -> None:
        record = macros.create_macro("Nouvelle macro")
        record["definition"]["actions"] = sample_definition(record["name"])["actions"]
        saved = macros.save_macro(record)

        self.assertEqual(saved, macros.macros_dir() / f"{record['id']}.json")
        self.assertEqual(stat.S_IMODE(macros.macros_dir().stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(saved.stat().st_mode), 0o600)
        self.assertEqual(macros.load_macro(record["id"])["name"], "Nouvelle macro")

    def test_duplicate_rename_and_delete_use_unique_ids(self) -> None:
        source = macros.create_macro("Original")
        source["definition"]["actions"] = sample_definition("Original")["actions"]
        macros.save_macro(source)
        duplicate = macros.duplicate_macro(source, "Copie")
        path = macros.save_macro(duplicate)
        duplicate["name"] = "Renommée"
        duplicate["definition"]["name"] = "Renommée"
        macros.save_macro(duplicate)

        self.assertNotEqual(source["id"], duplicate["id"])
        self.assertEqual(macros.load_macro(duplicate["id"])["name"], "Renommée")
        self.assertTrue(macros.delete_macro(duplicate["id"]))
        self.assertFalse(path.exists())
        self.assertFalse(macros.delete_macro(duplicate["id"]))
        self.assertEqual(macros.load_macro(source["id"])["name"], "Original")

    def test_import_export_round_trip_supports_library_and_cli_json(self) -> None:
        record = macros.create_macro("Exportée")
        record["definition"] = macros.validate_definition(sample_definition("Exportée"))
        with tempfile.TemporaryDirectory() as directory:
            wrapped = Path(directory) / "wrapped.json"
            raw = Path(directory) / "raw.json"
            macros.export_macro_file(record, wrapped)
            raw.write_text(json.dumps(sample_definition("Brute")), encoding="utf-8")
            exported_mode = stat.S_IMODE(wrapped.stat().st_mode)

            imported_wrapped = macros.import_macro_file(wrapped)
            imported_raw = macros.import_macro_file(raw)

        self.assertNotEqual(imported_wrapped["id"], record["id"])
        self.assertEqual(imported_wrapped["definition"]["actions"], record["definition"]["actions"])
        self.assertEqual(imported_raw["name"], "Brute")
        self.assertEqual(exported_mode, 0o600)

    def test_rejects_bad_types_unknown_fields_and_unbounded_sequences(self) -> None:
        for edit in (
            lambda item: item.update(device_type=[]),
            lambda item: item.update(trigger={"type": []}),
            lambda item: item.update(unexpected=True),
            lambda item: item.update(repeat=51),
            lambda item: item.update(actions=[{"type": "delay_ms", "ms": 10_001}]),
            lambda item: item.update(actions=[{"type": "delay_ms", "ms": 10_000}] * 7),
            lambda item: item.update(trigger={"type": "axis_threshold", "axis": "ABS_X", "threshold": float("nan")}),
        ):
            definition = sample_definition()
            edit(definition)
            with self.subTest(definition=definition), self.assertRaises(ValueError):
                macros.validate_definition(definition)

    def test_listing_reports_malformed_json_without_aborting(self) -> None:
        record = macros.create_macro("Valide")
        macros.save_macro(record)
        (macros.macros_dir() / "bad.json").write_text("{not-json", encoding="utf-8")

        items = macros.list_macros()
        self.assertEqual(len(items), 2)
        self.assertEqual(sum(item.get("valid", False) for item in items), 1)
        self.assertTrue(any(item.get("error") for item in items))

    def test_refuses_symlink_import_export_and_storage_directory(self) -> None:
        record = macros.create_macro("Sûre")
        with tempfile.TemporaryDirectory() as directory:
            outside = Path(directory) / "outside.json"
            outside.write_text("{}", encoding="utf-8")
            link = Path(directory) / "linked.json"
            link.symlink_to(outside)
            with self.assertRaises(ValueError):
                macros.import_macro_file(link)
            with self.assertRaises(ValueError):
                macros.export_macro_file(record, link)

        parent = macros.macros_dir().parent
        parent.parent.mkdir(parents=True, exist_ok=True)
        parent.symlink_to(Path(self.temp.name) / "elsewhere")
        with self.assertRaises(ValueError):
            macros.save_macro(record)


if __name__ == "__main__":
    unittest.main()
