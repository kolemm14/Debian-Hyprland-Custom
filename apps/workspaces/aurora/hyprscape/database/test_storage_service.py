from __future__ import annotations

import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
from storage_service import SCHEMA_VERSION, StorageService, response_for_line


SERVICE_SCRIPT = Path(__file__).with_name("storage_service.py")


class StorageServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db_path = self.root / "data" / "hyprscape" / "hyprscape.db"
        self.config_path = self.root / "config" / "hyprscape" / "tasks.json"
        self.env_patch = patch.dict(os.environ, {
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_DATA_HOME": str(self.root / "data"),
        })
        self.env_patch.start()
        self.service = StorageService(self.db_path)

    def tearDown(self):
        self.service.close()
        self.env_patch.stop()
        self.temp.cleanup()

    def call(self, method, params=None, request_id="test"):
        return self.service.dispatch({"id": request_id, "method": method, "params": params or {}})

    def test_schema_migrates_once_and_secures_user_database(self):
        version = self.service.connection.execute("PRAGMA user_version").fetchone()[0]
        self.assertEqual(version, SCHEMA_VERSION)
        self.assertEqual(stat.S_IMODE(self.db_path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.db_path.parent.stat().st_mode), 0o700)
        self.assertEqual(self.call("system.ping")["result"]["schema_version"], SCHEMA_VERSION)

    def test_task_crud_is_committed_and_validated(self):
        created = self.call("tasks.create", {"text": "  Écrire les notes  "})["result"]
        self.assertEqual(created["text"], "Écrire les notes")
        self.assertEqual(self.call("tasks.list")["result"][0]["id"], created["id"])

        updated = self.call("tasks.set_completed", {"id": created["id"], "done": True})["result"]
        self.assertEqual(updated["done"], 1)
        self.assertEqual(self.call("tasks.list")["result"][0]["done"], 1)
        self.assertTrue(self.call("tasks.delete", {"id": created["id"]})["result"]["deleted"])
        self.assertEqual(self.call("tasks.list")["result"], [])

        bad_text = response_for_line(self.service, b'{"id":7,"method":"tasks.create","params":{"text":" "}}\n')
        self.assertFalse(bad_text["ok"])
        self.assertEqual(bad_text["id"], 7)
        bad_state = response_for_line(self.service, b'{"id":8,"method":"tasks.set_completed","params":{"id":"x","done":1}}\n')
        self.assertFalse(bad_state["ok"])
        self.assertEqual(bad_state["id"], 8)

    def test_legacy_tasks_import_is_transactional_and_idempotent(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text(json.dumps([
            {"id": 4, "text": "Ancienne tâche", "done": True},
            {"id": 5, "text": "À faire", "done": False},
        ]), encoding="utf-8")

        first = self.call("tasks.import_legacy")["result"]
        second = self.call("tasks.import_legacy")["result"]
        rows = self.call("tasks.list")["result"]
        self.assertEqual(first, {"imported": True, "already_imported": False, "count": 2, "source_missing": False, "seeded_defaults": False})
        self.assertEqual(second, {"imported": False, "already_imported": True, "count": 0})
        self.assertEqual([row["id"] for row in rows], ["legacy-4", "legacy-5"])
        self.assertEqual([row["done"] for row in rows], [1, 0])

    def test_malformed_legacy_file_does_not_partially_import_or_mark_complete(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text(json.dumps([
            {"id": 1, "text": "Valid"},
            {"id": 2, "text": "   "},
        ]), encoding="utf-8")
        result = response_for_line(self.service, b'{"id":"imp","method":"tasks.import_legacy","params":{}}\n')
        self.assertFalse(result["ok"])
        self.assertEqual(self.call("tasks.list")["result"], [])
        self.assertEqual(self.service.connection.execute("SELECT count(*) FROM legacy_imports").fetchone()[0], 0)

    def test_missing_legacy_tasks_seed_defaults_once_and_do_not_resurrect_deleted_tasks(self):
        first = self.call("tasks.import_legacy")["result"]
        self.assertTrue(first["seeded_defaults"])
        self.assertEqual(len(self.call("tasks.list")["result"]), 3)
        for task in self.call("tasks.list")["result"]:
            self.call("tasks.delete", {"id": task["id"]})
        second = self.call("tasks.import_legacy")["result"]
        self.assertTrue(second["already_imported"])
        self.assertEqual(self.call("tasks.list")["result"], [])

    def test_backup_is_private_and_integrity_checked(self):
        self.call("tasks.create", {"text": "Backup fixture"})
        backup_path = Path(self.call("storage.backup")["result"]["path"])
        self.assertEqual(stat.S_IMODE(backup_path.stat().st_mode), 0o600)
        with sqlite3.connect(backup_path) as backup:
            self.assertEqual(backup.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(backup.execute("SELECT count(*) FROM tasks").fetchone()[0], 1)

    def test_json_lines_process_handles_multiple_requests_and_errors(self):
        env = {
            **os.environ,
            "XDG_CONFIG_HOME": str(self.root / "protocol-config"),
            "XDG_DATA_HOME": str(self.root / "protocol-data"),
        }
        requests = "\n".join([
            json.dumps({"id": "a", "method": "system.ping", "params": {}}),
            json.dumps({"id": "b", "method": "tasks.create", "params": {"text": "Via QML"}}),
            json.dumps({"id": "c", "method": "tasks.list", "params": {}}),
            json.dumps({"id": "d", "method": "unknown", "params": {}}),
        ]) + "\n"
        result = subprocess.run(
            [sys.executable, str(SERVICE_SCRIPT)], input=requests, text=True,
            capture_output=True, env=env, check=True, timeout=5,
        )
        responses = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([item["id"] for item in responses], ["a", "b", "c", "d"])
        self.assertTrue(all(item["ok"] for item in responses[:3]))
        self.assertFalse(responses[3]["ok"])
        self.assertIn("unknown storage method", responses[3]["error"]["message"])
        self.assertEqual(responses[2]["result"][0]["text"], "Via QML")
        self.assertEqual(result.stderr, "")

    def test_oversized_jsonl_request_is_rejected_and_next_request_is_read(self):
        env = {
            **os.environ,
            "XDG_CONFIG_HOME": str(self.root / "large-config"),
            "XDG_DATA_HOME": str(self.root / "large-data"),
        }
        oversized = json.dumps({"id": "large", "method": "system.ping", "params": {"pad": "x" * 1_048_600}})
        requests = oversized + "\n" + json.dumps({"id": "next", "method": "system.ping", "params": {}}) + "\n"
        result = subprocess.run(
            [sys.executable, str(SERVICE_SCRIPT)], input=requests, text=True,
            capture_output=True, env=env, check=True, timeout=5,
        )
        responses = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([response["id"] for response in responses], [None, "next"])
        self.assertFalse(responses[0]["ok"])
        self.assertIn("request too large", responses[0]["error"]["message"])
        self.assertTrue(responses[1]["ok"])


if __name__ == "__main__":
    unittest.main()
