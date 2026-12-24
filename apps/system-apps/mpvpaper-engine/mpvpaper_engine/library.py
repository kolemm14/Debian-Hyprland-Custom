"""SQLite-backed local wallpaper Library, separate from recommendations."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import logging
import os
import subprocess
from typing import Callable, Iterable

from .metadata import (
    MEDIA_EXTENSIONS,
    MediaMetadata,
    MetadataError,
    content_signature,
    generate_thumbnail,
    probe_media,
    scan_fingerprint,
)
from .models import MediaType, Wallpaper
from .paths import EnginePaths


SCHEMA_VERSION = 5


SCHEMA = """
CREATE TABLE IF NOT EXISTS wallpapers (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    type TEXT NOT NULL CHECK(type IN ('image', 'video', 'scene', 'web')),
    duration REAL,
    width INTEGER,
    height INTEGER,
    fps REAL,
    video_codec TEXT,
    audio_codec TEXT,
    bitrate INTEGER,
    file_size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    fingerprint TEXT NOT NULL,
    content_signature TEXT,
    thumbnail_path TEXT,
    source TEXT NOT NULL DEFAULT 'local',
    source_url TEXT,
    creator TEXT,
    like_count INTEGER,
    license TEXT,
    favorite INTEGER NOT NULL DEFAULT 0,
    date_added TEXT NOT NULL,
    last_used TEXT,
    usage_count INTEGER NOT NULL DEFAULT 0,
    missing INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS wallpapers_title_idx ON wallpapers(title);
CREATE INDEX IF NOT EXISTS wallpapers_type_idx ON wallpapers(type);
CREATE INDEX IF NOT EXISTS wallpapers_favorite_idx ON wallpapers(favorite);
CREATE INDEX IF NOT EXISTS wallpapers_signature_idx ON wallpapers(content_signature);
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS wallpaper_tags (
    wallpaper_id INTEGER NOT NULL REFERENCES wallpapers(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (wallpaper_id, tag_id)
);
CREATE TABLE IF NOT EXISTS playlists (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    mode TEXT NOT NULL DEFAULT 'sequential',
    interval_seconds INTEGER,
    image_duration_seconds INTEGER NOT NULL DEFAULT 600,
    video_repeat_policy TEXT NOT NULL DEFAULT 'auto',
    transition_type TEXT NOT NULL DEFAULT 'fade',
    transition_duration_ms INTEGER NOT NULL DEFAULT 500,
    loop_playlist INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS playlist_items (
    playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    wallpaper_id INTEGER NOT NULL REFERENCES wallpapers(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    weight REAL NOT NULL DEFAULT 1.0,
    PRIMARY KEY (playlist_id, wallpaper_id)
);
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY,
    wallpaper_id INTEGER REFERENCES wallpapers(id) ON DELETE SET NULL,
    output TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    reason TEXT NOT NULL DEFAULT 'manual'
);
CREATE TABLE IF NOT EXISTS cache_entries (
    path TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    size INTEGER NOT NULL,
    last_accessed REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);
"""


def _utc_text() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _datetime(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


class LibraryError(RuntimeError):
    pass


class Library:
    def __init__(
        self,
        paths: EnginePaths | None = None,
        *,
        probe: Callable[[Path], MediaMetadata] = probe_media,
        thumbnail_builder: Callable = generate_thumbnail,
        trash_runner: Callable = subprocess.run,
    ):
        self.paths = paths or EnginePaths.from_environment()
        self.probe = probe
        self.thumbnail_builder = thumbnail_builder
        self.trash_runner = trash_runner
        self._initialized = False
        self.last_recovery_report: list[dict] = []

    def initialize(self) -> None:
        if self._initialized:
            return
        self.paths.data_home.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.paths.scenes_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            existing = connection.execute("SELECT sql FROM sqlite_master WHERE name='wallpapers'").fetchone()
            if existing and "'scene'" not in existing[0]:
                # Keep primary keys and all referencing history/playlist/favorite rows.
                connection.execute("PRAGMA foreign_keys = OFF")
                create = SCHEMA.split(";", 1)[0].replace("IF NOT EXISTS wallpapers", "wallpapers_new")
                existing_columns = {
                    row["name"] for row in connection.execute("PRAGMA table_info(wallpapers)")
                }
                target_columns = [
                    row["name"] for row in connection.execute("PRAGMA table_info(wallpapers)")
                ]
                target_columns.extend(("creator", "like_count", "license"))
                copied_columns = [
                    column for column in target_columns if column in existing_columns
                ]
                column_list = ", ".join(copied_columns)
                with connection:
                    connection.execute("BEGIN IMMEDIATE")
                    connection.execute(create)
                    connection.execute(
                        f"INSERT INTO wallpapers_new ({column_list}) "
                        f"SELECT {column_list} FROM wallpapers"
                    )
                    connection.execute("DROP TABLE wallpapers")
                    connection.execute("ALTER TABLE wallpapers_new RENAME TO wallpapers")
                connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript(SCHEMA)
            columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(wallpapers)")
            }
            if "creator" not in columns:
                connection.execute("ALTER TABLE wallpapers ADD COLUMN creator TEXT")
            if "like_count" not in columns:
                connection.execute("ALTER TABLE wallpapers ADD COLUMN like_count INTEGER")
            if "license" not in columns:
                connection.execute("ALTER TABLE wallpapers ADD COLUMN license TEXT")
            playlist_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(playlists)")
            }
            if "description" not in playlist_columns:
                connection.execute("ALTER TABLE playlists ADD COLUMN description TEXT NOT NULL DEFAULT ''")
            if "image_duration_seconds" not in playlist_columns:
                connection.execute("ALTER TABLE playlists ADD COLUMN image_duration_seconds INTEGER NOT NULL DEFAULT 600")
            if "video_repeat_policy" not in playlist_columns:
                connection.execute("ALTER TABLE playlists ADD COLUMN video_repeat_policy TEXT NOT NULL DEFAULT 'auto'")
            if "transition_type" not in playlist_columns:
                connection.execute("ALTER TABLE playlists ADD COLUMN transition_type TEXT NOT NULL DEFAULT 'fade'")
            if "transition_duration_ms" not in playlist_columns:
                connection.execute("ALTER TABLE playlists ADD COLUMN transition_duration_ms INTEGER NOT NULL DEFAULT 500")
            if "loop_playlist" not in playlist_columns:
                connection.execute("ALTER TABLE playlists ADD COLUMN loop_playlist INTEGER NOT NULL DEFAULT 1")
            connection.execute(
                "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (SCHEMA_VERSION, _utc_text()),
            )
        self.paths.library_db.chmod(0o600)
        self._initialized = True

    def _connect(self):
        connection = sqlite3.connect(self.paths.library_db, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    @contextmanager
    def _connection(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def import_file(
        self,
        path: Path,
        *,
        source: str = "local",
        source_url: str | None = None,
        creator: str | None = None,
        like_count: int | None = None,
        license: str | None = None,
        title: str | None = None,
    ) -> Wallpaper:
        if creator is not None:
            if not isinstance(creator, str) or not creator.strip():
                raise ValueError("creator must be a non-empty string when provided")
            creator = creator.strip()[:500]
        if like_count is not None and (
            type(like_count) is not int or like_count < 0
        ):
            raise ValueError("like_count must be a non-negative integer when provided")
        if license is not None:
            if not isinstance(license, str) or not license.strip():
                raise ValueError("license must be a non-empty string when provided")
            license = license.strip()[:2000]
        if title is not None:
            if not isinstance(title, str) or not title.strip():
                raise ValueError("title must be a non-empty string when provided")
            title = title.strip()[:500]
        self.initialize()
        path = Path(path).expanduser().resolve()
        if not path.is_file() or path.suffix.casefold() not in MEDIA_EXTENSIONS:
            raise ValueError("media is missing or unsupported")
        info = path.stat()
        with self._connection() as connection:
            existing = connection.execute(
                "SELECT * FROM wallpapers WHERE path = ?", (str(path),)
            ).fetchone()
            if (
                existing is not None
                and existing["file_size"] == info.st_size
                and existing["mtime_ns"] == info.st_mtime_ns
            ):
                updates = {}
                if existing["missing"]:
                    updates["missing"] = 0
                if source != "local":
                    updates["source"] = source
                if source_url is not None:
                    updates["source_url"] = source_url
                if creator is not None:
                    updates["creator"] = creator
                if like_count is not None:
                    updates["like_count"] = like_count
                if license is not None:
                    updates["license"] = license
                if title is not None:
                    updates["title"] = title
                if updates:
                    assignments = ", ".join(f"{key} = ?" for key in updates)
                    connection.execute(
                        f"UPDATE wallpapers SET {assignments} WHERE id = ?",
                        (*updates.values(), existing["id"]),
                    )
                    existing = connection.execute(
                        "SELECT * FROM wallpapers WHERE id = ?", (existing["id"],)
                    ).fetchone()
                return self._wallpaper(existing)

        try:
            metadata = self.probe(path)
        except MetadataError as error:
            # Keep the local library usable when FFprobe is absent or a file is
            # temporarily unreadable. Unknown values remain unknown in SQLite.
            logging.getLogger(__name__).warning("Media metadata unavailable for %s: %s", path, error)
            metadata = MediaMetadata(
                media_type=MediaType.IMAGE if path.suffix.casefold() in {".jpg", ".jpeg", ".png", ".webp", ".avif", ".bmp"} else MediaType.VIDEO,
                duration=None, width=None, height=None, fps=None,
                video_codec=None, audio_codec=None, bitrate=None,
            )
        fingerprint = scan_fingerprint(path)
        signature = content_signature(path)
        now = _utc_text()
        with self._connection() as connection:
            connection.execute("""
                INSERT INTO wallpapers (
                    path, title, type, duration, width, height, fps,
                    video_codec, audio_codec, bitrate, file_size, mtime_ns,
                    fingerprint, content_signature, source, source_url, creator,
                    like_count, license, date_added
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    title=excluded.title, type=excluded.type,
                    duration=excluded.duration, width=excluded.width,
                    height=excluded.height, fps=excluded.fps,
                    video_codec=excluded.video_codec, audio_codec=excluded.audio_codec,
                    bitrate=excluded.bitrate, file_size=excluded.file_size,
                    mtime_ns=excluded.mtime_ns, fingerprint=excluded.fingerprint,
                    content_signature=excluded.content_signature,
                    source=excluded.source,
                    source_url=COALESCE(excluded.source_url, wallpapers.source_url),
                    creator=COALESCE(excluded.creator, wallpapers.creator),
                    like_count=COALESCE(excluded.like_count, wallpapers.like_count),
                    license=COALESCE(excluded.license, wallpapers.license),
                    missing=0
            """, (
                str(path), title or path.stem, metadata.media_type.value,
                metadata.duration, metadata.width, metadata.height, metadata.fps,
                metadata.video_codec, metadata.audio_codec, metadata.bitrate,
                info.st_size, info.st_mtime_ns, fingerprint, signature,
                source, source_url, creator, like_count, license, now,
            ))
            row = connection.execute(
                "SELECT * FROM wallpapers WHERE path = ?", (str(path),)
            ).fetchone()
        return self._wallpaper(row)

    def import_project(self, path: Path) -> Wallpaper:
        """Register the complete local directory or media file in place; never reduce it to preview."""
        from .runtimes.project_detector import detect_project
        resolved = Path(path).expanduser().resolve(strict=True)
        try:
            project = detect_project(resolved)
        except ValueError:
            if not resolved.is_dir():
                raise
            media_files = sorted(
                (
                    entry for entry in resolved.rglob("*")
                    if entry.is_file() and entry.suffix.casefold() in MEDIA_EXTENSIONS
                ),
                key=lambda entry: entry.as_posix().casefold(),
            )
            if not media_files:
                raise
            imported = [self.import_file(media_file) for media_file in media_files]
            return imported[0]
        if project.kind in {"video", "image"}:
            return self.import_file(project.media)
        self.initialize()
        manifest = project.path / "project.json"
        info = manifest.stat()
        with self._connection() as connection:
            connection.execute("""
                INSERT INTO wallpapers(path,title,type,file_size,mtime_ns,fingerprint,source,date_added)
                VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(path) DO UPDATE SET
                title=excluded.title,type=excluded.type,file_size=excluded.file_size,
                mtime_ns=excluded.mtime_ns,fingerprint=excluded.fingerprint,missing=0
            """, (str(project.path), project.path.name, project.kind, info.st_size,
                  info.st_mtime_ns, scan_fingerprint(manifest), "local-project", _utc_text()))
        return self.get_by_path(project.path)

    def scan(self, roots: Iterable[Path], *, auto_recover: bool = True) -> dict[str, int | list[str]]:
        self.initialize()
        canonical_roots = [Path(root).expanduser().resolve() for root in roots]
        accessible_roots: list[Path] = []
        unavailable_roots: list[Path] = []
        for root in canonical_roots:
            if not root.exists() or not root.is_dir():
                unavailable_roots.append(root)
                continue
            try:
                if not os.access(root, os.R_OK | os.X_OK):
                    unavailable_roots.append(root)
                    continue
                os.listdir(root)
            except OSError:
                unavailable_roots.append(root)
                continue
            accessible_roots.append(root)
        with self._connection() as connection:
            existing_files = {
                row["path"]: (row["file_size"], row["mtime_ns"])
                for row in connection.execute(
                    "SELECT path, file_size, mtime_ns FROM wallpapers"
                )
            }
        found = set()
        imported = 0
        unchanged = 0
        discovered_files: list[Path] = []
        for root in accessible_roots:
            for directory, subdirectories, filenames in os.walk(root):
                current = Path(directory)
                if "project.json" in filenames:
                    # Project directories own their media files. Prune their full
                    # subtree in the same walk to avoid a second recursive pass.
                    subdirectories.clear()
                    try:
                        item = self.import_project(current)
                    except (ValueError, OSError) as error:
                        logging.getLogger(__name__).warning("Invalid project %s: %s", current, error)
                    else:
                        found.add(str(item.path))
                        imported += 1
                    continue
                for filename in filenames:
                    path = current / filename
                    if path.suffix.casefold() not in MEDIA_EXTENSIONS:
                        continue
                    try:
                        resolved = path.resolve()
                        info = resolved.stat()
                    except OSError:
                        continue
                    key = str(resolved)
                    found.add(key)
                    discovered_files.append(resolved)
                    before = existing_files.get(key)
                    self.import_file(resolved)
                    if before and before == (info.st_size, info.st_mtime_ns):
                        unchanged += 1
                    else:
                        imported += 1
                    existing_files[key] = (info.st_size, info.st_mtime_ns)
        missing = 0
        with self._connection() as connection:
            rows = connection.execute("SELECT id, path, missing FROM wallpapers").fetchall()
            for row in rows:
                path = Path(row["path"])
                in_accessible = any(path == root or root in path.parents for root in accessible_roots)
                in_unavailable = any(path == root or root in path.parents for root in unavailable_roots)
                if in_unavailable and not in_accessible:
                    # Never mark entries missing when their library root is unmounted or unreadable.
                    continue
                if in_accessible:
                    should_be_missing = str(path) not in found
                else:
                    # Imported outside configured roots: only mark missing if parent dir is accessible.
                    should_be_missing = path.parent.exists() and not path.exists()
                if path.is_dir() and (path / "project.json").is_file():
                    should_be_missing = False
                if should_be_missing and not row["missing"]:
                    connection.execute(
                        "UPDATE wallpapers SET missing = 1 WHERE id = ?", (row["id"],)
                    )
                    missing += 1
        recovered = 0
        ambiguous = 0
        if auto_recover and accessible_roots and (missing > 0 or discovered_files):
            recovery = self.recover_missing(accessible_roots, candidate_files=discovered_files)
            recovered = len(recovery["recovered"])
            ambiguous = len(recovery["ambiguous"])
            missing = max(0, missing - recovered)
        return {
            "imported": imported,
            "unchanged": unchanged,
            "missing": missing,
            "recovered": recovered,
            "ambiguous": ambiguous,
            "unavailable_roots": [str(r) for r in unavailable_roots],
        }

    def classify_path_status(self, wallpaper_id: int, library_roots: Iterable[Path] = ()) -> str:
        """Distinguish accessible, missing, permission-denied and unavailable-root paths."""
        wallpaper = self.get(wallpaper_id)
        if wallpaper is None:
            raise KeyError(wallpaper_id)
        path = wallpaper.path
        roots = [Path(r).expanduser().resolve() for r in library_roots]
        matching_roots = [r for r in roots if path == r or r in path.parents]
        for root in matching_roots:
            if not root.exists() or not root.is_dir():
                return "root_unavailable"
            try:
                if not os.access(root, os.R_OK | os.X_OK):
                    return "permission_denied"
            except OSError:
                return "root_unavailable"
        try:
            if path.is_file() or (path.is_dir() and (path / "project.json").is_file()):
                if not os.access(path, os.R_OK):
                    return "permission_denied"
                return "ok"
            parent = path.parent
            if parent.exists() and not os.access(parent, os.R_OK | os.X_OK):
                return "permission_denied"
        except PermissionError:
            return "permission_denied"
        except OSError:
            return "root_unavailable"
        return "missing"

    def find_recovery_candidates(
        self,
        wallpaper_id: int,
        library_roots: Iterable[Path],
        *,
        candidate_files: Iterable[Path] | None = None,
    ) -> dict:
        """Find ranked candidate replacements for a missing library entry."""
        self.initialize()
        wallpaper = self.get(wallpaper_id)
        if wallpaper is None:
            raise KeyError(wallpaper_id)
        if wallpaper.media_type not in {MediaType.IMAGE, MediaType.VIDEO}:
            return {
                "wallpaper_id": wallpaper.id,
                "old_path": str(wallpaper.path),
                "status": "unsupported",
                "candidates": [],
                "reason": "project_recovery_unsupported",
            }
        accessible_roots: list[Path] = []
        unavailable_roots: list[Path] = []
        for raw_root in library_roots:
            root = Path(raw_root).expanduser().resolve()
            if not root.exists() or not root.is_dir() or not os.access(root, os.R_OK | os.X_OK):
                unavailable_roots.append(root)
                continue
            accessible_roots.append(root)

        if not accessible_roots:
            return {
                "wallpaper_id": wallpaper.id,
                "old_path": str(wallpaper.path),
                "status": "root_unavailable",
                "candidates": [],
                "reason": "no_accessible_roots",
            }

        if candidate_files is None:
            files: list[Path] = []
            for root in accessible_roots:
                for directory, subdirectories, filenames in os.walk(root):
                    if "project.json" in filenames:
                        subdirectories.clear()
                        continue
                    current = Path(directory)
                    for filename in filenames:
                        candidate = current / filename
                        if candidate.suffix.casefold() in MEDIA_EXTENSIONS:
                            try:
                                files.append(candidate.resolve())
                            except OSError:
                                continue
        else:
            files = [Path(p).expanduser().resolve() for p in candidate_files]

        old_name = wallpaper.path.name.casefold()
        old_size = wallpaper.file_size
        old_sig = wallpaper.content_signature
        old_type = wallpaper.media_type
        seen: set[str] = set()
        candidates: list[dict] = []

        # Fast pre-filter: only hash files matching size (or exact name to detect content replacement).
        for candidate in files:
            key = str(candidate)
            if key in seen or key == str(wallpaper.path):
                continue
            seen.add(key)
            if not candidate.is_file():
                continue
            try:
                info = candidate.stat()
            except OSError:
                continue
            suffix = candidate.suffix.casefold()
            cand_type = (
                MediaType.IMAGE
                if suffix in {".jpg", ".jpeg", ".png", ".webp", ".avif", ".bmp"}
                else MediaType.VIDEO
            )
            if cand_type != old_type:
                continue
            size_match = info.st_size == old_size
            name_match = candidate.name.casefold() == old_name
            if not size_match and not name_match:
                continue

            reasons: list[str] = []
            score = 0.0
            cand_sig: str | None = None
            sig_match = False

            if size_match:
                score += 0.15
                reasons.append("size_match")
                if old_sig:
                    try:
                        cand_sig = content_signature(candidate)
                    except OSError:
                        cand_sig = None
                    if cand_sig == old_sig:
                        sig_match = True
                        score += 0.65
                        reasons.append("content_signature_match")
                    elif cand_sig is not None:
                        # Same size and/or name but different content: never auto-match.
                        if name_match:
                            reasons.append("content_mismatch")
                        continue
            elif name_match:
                # Same filename, different size: content was replaced, do not reuse identity.
                continue

            score += 0.05
            reasons.append("media_type_match")
            if name_match:
                score += 0.08
                reasons.append("filename_match")

            # Optional metadata verification when signature matched or candidate is strong.
            if (wallpaper.width and wallpaper.height) or wallpaper.duration:
                try:
                    meta = self.probe(candidate)
                except MetadataError:
                    meta = None
                if meta is not None:
                    if (
                        wallpaper.width
                        and wallpaper.height
                        and meta.width == wallpaper.width
                        and meta.height == wallpaper.height
                    ):
                        score += 0.05
                        reasons.append("dimensions_match")
                    if (
                        wallpaper.duration is not None
                        and meta.duration is not None
                        and abs(meta.duration - wallpaper.duration) <= 0.25
                    ):
                        score += 0.02
                        reasons.append("duration_match")

            confidence = round(min(1.0, score), 3)
            if sig_match or confidence >= 0.8:
                candidates.append({
                    "path": str(candidate),
                    "filename": candidate.name,
                    "file_size": info.st_size,
                    "media_type": cand_type.value,
                    "content_signature": cand_sig,
                    "confidence": confidence,
                    "reasons": reasons,
                })

        candidates.sort(key=lambda c: (-c["confidence"], c["path"]))
        if not candidates:
            return {
                "wallpaper_id": wallpaper.id,
                "old_path": str(wallpaper.path),
                "status": "not_found",
                "candidates": [],
                "reason": "no_matching_candidate",
            }
        top_score = candidates[0]["confidence"]
        top_matches = [c for c in candidates if c["confidence"] >= top_score - 0.02]
        if len(top_matches) > 1:
            return {
                "wallpaper_id": wallpaper.id,
                "old_path": str(wallpaper.path),
                "status": "ambiguous",
                "candidates": candidates,
                "reason": "multiple_matching_candidates",
            }
        return {
            "wallpaper_id": wallpaper.id,
            "old_path": str(wallpaper.path),
            "status": "matched",
            "candidates": candidates,
            "reason": "+".join(candidates[0]["reasons"]),
        }

    def apply_recovery(
        self,
        wallpaper_id: int,
        new_path: Path,
        *,
        expected_signature: str | None = None,
    ) -> Wallpaper:
        """Update an existing wallpaper row to a recovered path inside a transaction.

        Preserves ID, favorites, playlists (position & weight), history, tags,
        attribution, usage stats and valid thumbnails.
        """
        self.initialize()
        target = Path(new_path).expanduser().resolve(strict=True)
        if not target.is_file() or target.suffix.casefold() not in MEDIA_EXTENSIONS:
            raise LibraryError("candidate file is missing or unsupported")
        info = target.stat()
        new_sig = content_signature(target)
        new_fp = scan_fingerprint(target)

        wallpaper = self.get(wallpaper_id)
        if wallpaper is None:
            raise KeyError(wallpaper_id)
        ref_sig = expected_signature if expected_signature is not None else wallpaper.content_signature
        if ref_sig is not None and new_sig != ref_sig:
            raise LibraryError("candidate content signature does not match original media")

        keep_thumb = (
            wallpaper.thumbnail_path is not None and wallpaper.thumbnail_path.is_file()
        )
        old_path = str(wallpaper.path)
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            conflict = connection.execute(
                "SELECT id FROM wallpapers WHERE path = ? AND id != ?",
                (str(target), wallpaper_id),
            ).fetchone()
            if conflict is not None:
                # If a duplicate row was freshly scanned at the new path with no history/playlists,
                # refuse silently overwriting to preserve strict transactional safety.
                raise LibraryError(
                    f"destination path already belongs to wallpaper id={conflict['id']}"
                )
            connection.execute(
                """
                UPDATE wallpapers
                SET path = ?,
                    file_size = ?,
                    mtime_ns = ?,
                    fingerprint = ?,
                    content_signature = ?,
                    thumbnail_path = ?,
                    missing = 0
                WHERE id = ?
                """,
                (
                    str(target),
                    info.st_size,
                    info.st_mtime_ns,
                    new_fp,
                    new_sig,
                    str(wallpaper.thumbnail_path) if keep_thumb else None,
                    wallpaper_id,
                ),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

        entry = {
            "wallpaper_id": wallpaper_id,
            "old_name": Path(old_path).name,
            "new_name": target.name,
            "status": "recovered",
            "reason": "content_signature_verified" if ref_sig else "path_updated",
        }
        self.last_recovery_report.append(entry)
        logging.getLogger(__name__).info(
            "Recovered wallpaper id=%s (%s -> %s)", wallpaper_id, entry["old_name"], entry["new_name"]
        )
        return self.get(wallpaper_id)

    def recover_missing(
        self,
        library_roots: Iterable[Path],
        *,
        candidate_files: Iterable[Path] | None = None,
    ) -> dict:
        """Scan missing entries and auto-recover unambiguous high-confidence matches."""
        self.initialize()
        roots = [Path(r).expanduser().resolve() for r in library_roots]
        missing_items = [w for w in self.list(include_missing=True) if w.missing]
        if not missing_items:
            return {"recovered": [], "ambiguous": [], "not_found": [], "root_unavailable": []}

        if candidate_files is None:
            files: list[Path] = []
            for root in roots:
                if not root.exists() or not root.is_dir() or not os.access(root, os.R_OK | os.X_OK):
                    continue
                for directory, subdirectories, filenames in os.walk(root):
                    if "project.json" in filenames:
                        subdirectories.clear()
                        continue
                    current = Path(directory)
                    for filename in filenames:
                        candidate = current / filename
                        if candidate.suffix.casefold() in MEDIA_EXTENSIONS:
                            try:
                                files.append(candidate.resolve())
                            except OSError:
                                continue
        else:
            files = [Path(p).expanduser().resolve() for p in candidate_files]

        recovered: list[dict] = []
        ambiguous: list[dict] = []
        not_found: list[dict] = []
        unavailable: list[dict] = []

        for item in missing_items:
            result = self.find_recovery_candidates(item.id, roots, candidate_files=files)
            status = result["status"]
            if status == "matched" and result["candidates"]:
                best = result["candidates"][0]
                try:
                    # If scan() already inserted a fresh unattached row for the relocated path,
                    # remove that orphan duplicate before re-attaching the original entry.
                    self._remove_unreferenced_duplicate(Path(best["path"]), keep_id=item.id)
                    updated = self.apply_recovery(
                        item.id,
                        Path(best["path"]),
                        expected_signature=item.content_signature,
                    )
                    recovered.append({
                        "wallpaper_id": updated.id,
                        "old_path": str(item.path),
                        "new_path": str(updated.path),
                        "confidence": best["confidence"],
                        "reason": result["reason"],
                    })
                except LibraryError as error:
                    ambiguous.append({
                        **result,
                        "reason": f"apply_conflict:{error}",
                    })
            elif status == "ambiguous":
                ambiguous.append(result)
            elif status == "root_unavailable":
                unavailable.append(result)
            else:
                not_found.append(result)

        self.last_recovery_report = list(recovered)
        return {
            "recovered": recovered,
            "ambiguous": ambiguous,
            "not_found": not_found,
            "root_unavailable": unavailable,
        }

    def _remove_unreferenced_duplicate(self, path: Path, *, keep_id: int) -> None:
        """Delete a freshly scanned duplicate row only if it has no user relations."""
        resolved = str(Path(path).expanduser().resolve())
        with self._connection() as connection:
            dup = connection.execute(
                "SELECT id, favorite, usage_count FROM wallpapers WHERE path = ? AND id != ?",
                (resolved, keep_id),
            ).fetchone()
            if dup is None:
                return
            dup_id = dup["id"]
            if dup["favorite"] or dup["usage_count"]:
                return
            in_playlist = connection.execute(
                "SELECT 1 FROM playlist_items WHERE wallpaper_id = ? LIMIT 1", (dup_id,)
            ).fetchone()
            in_history = connection.execute(
                "SELECT 1 FROM history WHERE wallpaper_id = ? LIMIT 1", (dup_id,)
            ).fetchone()
            in_tags = connection.execute(
                "SELECT 1 FROM wallpaper_tags WHERE wallpaper_id = ? LIMIT 1", (dup_id,)
            ).fetchone()
            if in_playlist or in_history or in_tags:
                return
            connection.execute("DELETE FROM wallpapers WHERE id = ?", (dup_id,))

    def get(self, wallpaper_id: int) -> Wallpaper | None:
        self.initialize()
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM wallpapers WHERE id = ?", (wallpaper_id,)
            ).fetchone()
        return self._wallpaper(row) if row else None

    def get_by_path(self, path: Path) -> Wallpaper | None:
        self.initialize()
        resolved = str(Path(path).expanduser().resolve())
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM wallpapers WHERE path = ?", (resolved,)
            ).fetchone()
        return self._wallpaper(row) if row else None

    def list(
        self,
        *,
        media_type: MediaType | str | None = None,
        favorites_only: bool = False,
        include_missing: bool = False,
        limit: int = 1000,
    ) -> list[Wallpaper]:
        return self.search(
            "", media_type=media_type, favorites_only=favorites_only,
            include_missing=include_missing, limit=limit,
        )

    def search(
        self,
        query: str,
        *,
        media_type: MediaType | str | None = None,
        favorites_only: bool = False,
        include_missing: bool = False,
        limit: int = 1000,
    ) -> list[Wallpaper]:
        self.initialize()
        clauses = ["(title LIKE ? ESCAPE '\\' OR path LIKE ? ESCAPE '\\')"]
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        parameters: list = [f"%{escaped}%", f"%{escaped}%"]
        if media_type is not None:
            value = media_type.value if isinstance(media_type, MediaType) else str(media_type)
            if value not in {"image", "video", "scene", "web"}:
                raise ValueError("invalid media type")
            clauses.append("type = ?")
            parameters.append(value)
        if favorites_only:
            clauses.append("favorite = 1")
        if not include_missing:
            clauses.append("missing = 0")
        parameters.append(max(1, min(int(limit), 10000)))
        with self._connection() as connection:
            rows = connection.execute(
                f"SELECT * FROM wallpapers WHERE {' AND '.join(clauses)} "
                "ORDER BY favorite DESC, title COLLATE NOCASE LIMIT ?",
                parameters,
            ).fetchall()
        return [self._wallpaper(row) for row in rows]

    def set_favorite(self, wallpaper_id: int, favorite: bool) -> Wallpaper:
        if not isinstance(favorite, bool):
            raise ValueError("favorite must be boolean")
        self.initialize()
        with self._connection() as connection:
            changed = connection.execute(
                "UPDATE wallpapers SET favorite = ? WHERE id = ?",
                (int(favorite), wallpaper_id),
            ).rowcount
        if not changed:
            raise KeyError(wallpaper_id)
        return self.get(wallpaper_id)

    def mark_missing(self, wallpaper_id: int, missing: bool = True) -> None:
        if not isinstance(missing, bool):
            raise ValueError("missing must be boolean")
        self.initialize()
        with self._connection() as connection:
            if not connection.execute(
                "UPDATE wallpapers SET missing = ? WHERE id = ?",
                (int(missing), wallpaper_id),
            ).rowcount:
                raise KeyError(wallpaper_id)

    def find_duplicate(self, path: Path) -> Wallpaper | None:
        signature = content_signature(path)
        self.initialize()
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM wallpapers WHERE content_signature = ? AND path != ? LIMIT 1",
                (signature, str(Path(path).expanduser().resolve())),
            ).fetchone()
        return self._wallpaper(row) if row else None

    def rebuild_thumbnail(self, wallpaper_id: int) -> Path:
        wallpaper = self.get(wallpaper_id)
        if wallpaper is None:
            raise KeyError(wallpaper_id)
        if wallpaper.media_type in {MediaType.SCENE, MediaType.WEB}:
            raise LibraryError("Project thumbnails are not rendered automatically")
        if not wallpaper.path.is_file():
            self.mark_missing(wallpaper_id)
            raise LibraryError("wallpaper file is missing")
        destination = self.thumbnail_builder(wallpaper.path, self.paths.thumbnail_dir)
        with self._connection() as connection:
            connection.execute(
                "UPDATE wallpapers SET thumbnail_path = ? WHERE id = ?",
                (str(destination), wallpaper_id),
            )
        return destination

    def rename_wallpaper(
        self,
        wallpaper_id: int,
        new_name: str,
        *,
        rename_file: bool = False,
        library_roots: Iterable[Path] = (),
    ) -> Wallpaper:
        """Rename a media resource title and optionally its file on disk."""
        if not isinstance(new_name, str) or not new_name.strip():
            raise ValueError("Le nouveau nom ne peut pas être vide.")
        cleaned = new_name.strip()[:500]
        if any(sep in cleaned for sep in ("/", "\\", "\0")):
            raise ValueError("Le nom ne doit pas contenir de séparateur de chemin.")

        self.initialize()
        wallpaper = self.get(wallpaper_id)
        if wallpaper is None:
            raise KeyError(wallpaper_id)

        new_path = wallpaper.path
        renamed_on_disk = False
        if (
            rename_file
            and wallpaper.media_type in {MediaType.IMAGE, MediaType.VIDEO}
            and wallpaper.path.is_file()
        ):
            roots = [Path(r).expanduser().resolve() for r in library_roots]
            canonical = wallpaper.path.resolve(strict=True)
            if roots and (canonical in roots or not any(r in canonical.parents for r in roots)):
                raise LibraryError("Refus de renommer un fichier hors des racines gérées.")
            suffix = canonical.suffix
            stem = cleaned[: -len(suffix)] if suffix and cleaned.casefold().endswith(suffix.casefold()) else cleaned
            if not stem.strip():
                raise ValueError("Le nom du fichier ne peut pas être vide.")
            target = canonical.with_name(f"{stem.strip()}{suffix}")
            if target != canonical:
                if target.exists():
                    raise LibraryError(f"Un fichier nommé « {target.name} » existe déjà.")
                canonical.rename(target)
                new_path = target
                renamed_on_disk = True

        title_value = Path(new_path).stem if renamed_on_disk else cleaned
        info = new_path.stat() if renamed_on_disk else None
        new_fp = scan_fingerprint(new_path) if renamed_on_disk else wallpaper.fingerprint

        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            if renamed_on_disk and info is not None:
                connection.execute(
                    """
                    UPDATE wallpapers
                    SET title = ?, path = ?, file_size = ?, mtime_ns = ?, fingerprint = ?
                    WHERE id = ?
                    """,
                    (title_value, str(new_path), info.st_size, info.st_mtime_ns, new_fp, wallpaper_id),
                )
            else:
                connection.execute(
                    "UPDATE wallpapers SET title = ? WHERE id = ?",
                    (title_value, wallpaper_id),
                )
            connection.commit()
        except Exception:
            connection.rollback()
            if renamed_on_disk and new_path.exists() and not wallpaper.path.exists():
                try:
                    new_path.rename(wallpaper.path)
                except OSError:
                    pass
            raise
        finally:
            connection.close()

        return self.get(wallpaper_id)

    def delete_to_trash(
        self,
        wallpaper_id: int,
        *,
        library_roots: Iterable[Path],
        protected_paths: Iterable[Path] = (),
    ) -> None:
        wallpaper = self.get(wallpaper_id)
        if wallpaper is None:
            raise KeyError(wallpaper_id)
        raw_path = wallpaper.path
        roots = [Path(root).expanduser().resolve() for root in library_roots]
        # Reject symlinks that escape managed library roots.
        if raw_path.is_symlink():
            link_target = raw_path.resolve(strict=False)
            if link_target in roots or not any(root in link_target.parents for root in roots):
                raise LibraryError("Refus de supprimer un lien symbolique pointant hors de la bibliothèque gérée.")
        try:
            candidate = raw_path.resolve(strict=True)
        except FileNotFoundError:
            # File is absent at its recorded path: try automatic recovery first.
            recovery = self.find_recovery_candidates(wallpaper_id, roots)
            if recovery["status"] == "matched" and recovery["candidates"]:
                recovered_path = Path(recovery["candidates"][0]["path"])
                self._remove_unreferenced_duplicate(recovered_path, keep_id=wallpaper_id)
                wallpaper = self.apply_recovery(
                    wallpaper_id,
                    recovered_path,
                    expected_signature=wallpaper.content_signature,
                )
                candidate = wallpaper.path.resolve(strict=True)
            else:
                # File cannot be found on disk anymore: hide it from the library UI.
                self.mark_missing(wallpaper_id, True)
                return
        if candidate in roots or not any(root in candidate.parents for root in roots):
            raise LibraryError("wallpaper is outside managed Library roots")
        protected = {Path(path).expanduser().resolve() for path in protected_paths}
        if any(candidate == path or candidate in path.parents or path in candidate.parents
               for path in protected):
            raise LibraryError("Ce fond est actuellement affecté à un écran. Choisissez un autre fond avant de le supprimer.")
        try:
            result = self.trash_runner(
                ["gio", "trash", str(candidate)], capture_output=True,
                text=True, timeout=10, check=False,
            )
        except FileNotFoundError as error:
            raise LibraryError("La commande 'gio' est requise pour déplacer vers la corbeille.") from error
        if result.returncode != 0:
            raise LibraryError(result.stderr.strip() or "unable to move wallpaper to trash")
        self.mark_missing(wallpaper_id)

    @staticmethod
    def _wallpaper(row: sqlite3.Row) -> Wallpaper:
        return Wallpaper(
            id=row["id"], path=Path(row["path"]), title=row["title"],
            media_type=MediaType(row["type"]), duration=row["duration"],
            width=row["width"], height=row["height"], fps=row["fps"],
            video_codec=row["video_codec"], audio_codec=row["audio_codec"],
            bitrate=row["bitrate"], file_size=row["file_size"],
            mtime_ns=row["mtime_ns"], fingerprint=row["fingerprint"],
            content_signature=row["content_signature"],
            thumbnail_path=Path(row["thumbnail_path"]) if row["thumbnail_path"] else None,
            source=row["source"], source_url=row["source_url"],
            creator=row["creator"], like_count=row["like_count"],
            license=row["license"],
            favorite=bool(row["favorite"]), date_added=_datetime(row["date_added"]),
            last_used=_datetime(row["last_used"]), usage_count=row["usage_count"],
            missing=bool(row["missing"]),
        )
