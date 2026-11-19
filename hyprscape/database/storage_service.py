#!/usr/bin/env python3
"""Local JSON-lines storage service for the HyprScape Quickshell process."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


MAX_REQUEST_BYTES = 1_048_576
SCHEMA_VERSION = 1
MIGRATIONS_DIR = Path(__file__).with_name("migrations")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))


def data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))


class StorageService:
    """Owns schema changes and transactional operations for local user data."""

    def __init__(self, database_path: Path | None = None) -> None:
        os.umask(0o077)
        self.data_dir = (database_path.parent if database_path else data_home() / "hyprscape")
        self.database_path = database_path or self.data_dir / "hyprscape.db"
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            self.data_dir.chmod(0o700)
        except OSError:
            pass
        self.connection = sqlite3.connect(self.database_path, timeout=5.0)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("PRAGMA busy_timeout = 5000")
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.execute("PRAGMA synchronous = FULL")
        self._migrate()
        self._secure_database_files()

    def close(self) -> None:
        self.connection.close()

    def _secure_database_files(self) -> None:
        for path in (self.database_path, Path(f"{self.database_path}-wal"), Path(f"{self.database_path}-shm")):
            if path.exists():
                try:
                    path.chmod(0o600)
                except OSError:
                    pass

    def _migrate(self) -> None:
        current = int(self.connection.execute("PRAGMA user_version").fetchone()[0])
        migrations = sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql"))
        available = {int(path.name[:3]): path for path in migrations}
        if current > SCHEMA_VERSION:
            raise RuntimeError(f"Database schema {current} is newer than supported schema {SCHEMA_VERSION}")

        for version in range(current + 1, SCHEMA_VERSION + 1):
            path = available.get(version)
            if path is None:
                raise RuntimeError(f"Missing database migration {version:03d}")
            sql = path.read_text(encoding="utf-8")
            self.connection.execute("BEGIN IMMEDIATE")
            try:
                statement = ""
                for line in sql.splitlines():
                    statement += line + "\n"
                    if sqlite3.complete_statement(statement):
                        if statement.strip():
                            self.connection.execute(statement)
                        statement = ""
                if statement.strip():
                    raise RuntimeError(f"Incomplete SQL statement in migration {path.name}")
                self.connection.execute(f"PRAGMA user_version = {version}")
                self.connection.commit()
            except Exception:
                self.connection.rollback()
                raise

    def dispatch(self, request: dict[str, Any]) -> dict[str, Any]:
        request_id = request.get("id")
        method = request.get("method")
        params = request.get("params", {})
        if not isinstance(method, str) or not isinstance(params, dict):
            raise ValueError("request requires a method and object params")

        handlers = {
            "system.ping": self.ping,
            "tasks.list": self.list_tasks,
            "tasks.create": self.create_task,
            "tasks.set_completed": self.set_task_completed,
            "tasks.delete": self.delete_task,
            "tasks.import_legacy": self.import_legacy_tasks,
            "storage.backup": self.backup,
        }
        handler = handlers.get(method)
        if handler is None:
            raise ValueError("unknown storage method")
        result = handler(params)
        return {"id": request_id, "ok": True, "result": result}

    def ping(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {"schema_version": SCHEMA_VERSION}

    def list_tasks(self, _params: dict[str, Any]) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT id, text, done, created_at, updated_at FROM tasks ORDER BY created_at, id"
        ).fetchall()
        return [dict(row) for row in rows]

    def create_task(self, params: dict[str, Any]) -> dict[str, Any]:
        text = params.get("text")
        if not isinstance(text, str):
            raise ValueError("task text must be a string")
        text = text.strip()
        if not text or len(text) > 240:
            raise ValueError("task text must contain 1 to 240 characters")
        now = utc_now()
        task = {"id": str(uuid.uuid4()), "text": text, "done": 0, "created_at": now, "updated_at": now}
        with self.connection:
            self.connection.execute(
                "INSERT INTO tasks(id, text, done, created_at, updated_at) VALUES (?, ?, 0, ?, ?)",
                (task["id"], text, now, now),
            )
        self._secure_database_files()
        return task

    def set_task_completed(self, params: dict[str, Any]) -> dict[str, Any]:
        task_id, completed = params.get("id"), params.get("done")
        if not isinstance(task_id, str) or not task_id:
            raise ValueError("task id must be a non-empty string")
        if not isinstance(completed, bool):
            raise ValueError("done must be a boolean")
        with self.connection:
            cursor = self.connection.execute(
                "UPDATE tasks SET done = ?, updated_at = ? WHERE id = ?",
                (int(completed), utc_now(), task_id),
            )
            if cursor.rowcount != 1:
                raise KeyError("task not found")
            row = self.connection.execute(
                "SELECT id, text, done, created_at, updated_at FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
        self._secure_database_files()
        return dict(row)

    def delete_task(self, params: dict[str, Any]) -> dict[str, bool]:
        task_id = params.get("id")
        if not isinstance(task_id, str) or not task_id:
            raise ValueError("task id must be a non-empty string")
        with self.connection:
            cursor = self.connection.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        self._secure_database_files()
        return {"deleted": cursor.rowcount == 1}

    def import_legacy_tasks(self, params: dict[str, Any]) -> dict[str, Any]:
        source = config_home() / "hyprscape" / "tasks.json"
        source_key = str(source)
        imported_before = self.connection.execute(
            "SELECT 1 FROM legacy_imports WHERE source = ?", (source_key,)
        ).fetchone()
        if imported_before:
            return {"imported": False, "already_imported": True, "count": 0}
        normalized: list[tuple[str, str, int, str, str]] = []
        source_missing = not source.exists()
        if source_missing:
            existing = self.connection.execute("SELECT 1 FROM tasks LIMIT 1").fetchone()
            if existing is None:
                payload = [
                    {"id": 1, "text": "Bienvenue sur HyprScape", "done": True},
                    {"id": 2, "text": "Tester le lecteur audio", "done": False},
                    {"id": 3, "text": "Lancer une session Focus", "done": False},
                ]
            else:
                payload = []
        else:
            payload = json.loads(source.read_text(encoding="utf-8"))
            if not isinstance(payload, list):
                raise ValueError("legacy tasks file must contain a JSON list")
        for index, item in enumerate(payload):
            if not isinstance(item, dict) or not isinstance(item.get("text"), str):
                raise ValueError(f"legacy task at index {index} is invalid")
            text = item["text"].strip()
            if not text or len(text) > 240:
                raise ValueError(f"legacy task at index {index} has invalid text")
            legacy_id = item.get("id")
            task_id = f"legacy-{legacy_id}" if isinstance(legacy_id, (str, int)) else f"legacy-{uuid.uuid4()}"
            done = item.get("done", False)
            if not isinstance(done, bool):
                raise ValueError(f"legacy task at index {index} has invalid completion state")
            now = utc_now()
            normalized.append((task_id, text, int(done), now, now))

        with self.connection:
            self.connection.executemany(
                "INSERT OR IGNORE INTO tasks(id, text, done, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                normalized,
            )
            self.connection.execute(
                "INSERT INTO legacy_imports(source, imported_at, imported_count) VALUES (?, ?, ?)",
                (source_key, utc_now(), len(normalized)),
            )
        self._secure_database_files()
        return {
            "imported": True,
            "already_imported": False,
            "count": len(normalized),
            "source_missing": source_missing,
            "seeded_defaults": source_missing and bool(normalized),
        }

    def backup(self, _params: dict[str, Any]) -> dict[str, str]:
        backup_dir = self.data_dir / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        backup_dir.chmod(0o700)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        destination = backup_dir / f"hyprscape-{stamp}.db"
        temporary = backup_dir / f".{destination.name}.tmp"
        target = sqlite3.connect(temporary)
        try:
            self.connection.backup(target)
            target.close()
            temporary.chmod(0o600)
            os.replace(temporary, destination)
            destination.chmod(0o600)
        except Exception:
            target.close()
            temporary.unlink(missing_ok=True)
            raise
        return {"path": str(destination)}


def response_for_line(service: StorageService, raw_line: bytes) -> dict[str, Any]:
    request: Any = None
    try:
        if len(raw_line) > MAX_REQUEST_BYTES:
            raise ValueError("request too large")
        request = json.loads(raw_line)
        if not isinstance(request, dict):
            raise ValueError("request must be a JSON object")
        return service.dispatch(request)
    except Exception as error:
        request_id = request.get("id") if isinstance(request, dict) else None
        return {
            "id": request_id,
            "ok": False,
            "error": {"type": type(error).__name__, "message": str(error)},
        }


def main() -> int:
    try:
        service = StorageService()
    except Exception as error:
        print(f"HyprScape storage startup failed: {error}", file=sys.stderr, flush=True)
        return 1

    try:
        while True:
            # Bound each read so a malformed client cannot make the service
            # allocate an arbitrarily large JSONL request before validation.
            raw_line = sys.stdin.buffer.readline(MAX_REQUEST_BYTES + 2)
            if not raw_line:
                break
            if len(raw_line) > MAX_REQUEST_BYTES and not raw_line.endswith(b"\n"):
                while True:
                    remainder = sys.stdin.buffer.readline(65_536)
                    if not remainder or remainder.endswith(b"\n"):
                        break
            response = response_for_line(service, raw_line)
            sys.stdout.write(json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n")
            sys.stdout.flush()
    finally:
        service.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
