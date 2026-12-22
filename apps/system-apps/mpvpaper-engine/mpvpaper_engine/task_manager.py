"""Asynchronous Task Manager for MPVpaper Engine.

Handles background media optimization and download tasks with thread safety,
bounded queue/worker pool, atomic persistent journal, startup reconciliation
of interrupted jobs, real progress reporting, clean process-group cancellation,
temporary file isolation, and strict preservation of original files.
"""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import hashlib
import logging
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import threading
import time
from typing import Any, Callable
import uuid

from .ipc import RPCError
from .media_optimizer import (
    MediaMetadata,
    VideoOptimizationConfig,
    ImageOptimizationConfig,
    probe_media,
    estimate_video_optimization,
    estimate_image_optimization,
    build_ffmpeg_video_command,
    RESOLUTIONS,
    VIDEO_FPS,
    VIDEO_CODECS,
    IMAGE_FORMATS,
    DEFAULT_INITIAL_RESOLUTION,
    DEFAULT_INITIAL_MAX_MB,
    OptimizationError,
)
from .paths import EnginePaths


LOGGER = logging.getLogger(__name__)
JOURNAL_SCHEMA_VERSION = 1
MAX_PERSISTED_TASKS = 50
DEFAULT_MAX_QUEUE = 32
ACTIVE_STATES = {"queued", "running"}
TERMINAL_STATES = {"completed", "failed", "cancelled"}


def optimized_output_filename(
    source_path: Path,
    resolution: str,
    codec: str,
    cache_key: str,
    ext: str,
) -> str:
    """Build a readable optimized filename derived from the original media name."""
    safe_stem = re.sub(r"[^A-Za-z0-9._ -]+", "_", source_path.stem).strip(" ._")[:80]
    safe_stem = safe_stem or "media"
    res_tag = re.sub(r"[^A-Za-z0-9]+", "", str(resolution or "1080p")) or "1080p"
    codec_tag = re.sub(r"[^A-Za-z0-9]+", "", str(codec or "h264")).upper() or "H264"
    return f"{safe_stem}-{res_tag}-{codec_tag}-{cache_key[:8]}.{ext}"


def optimized_display_title(source_path: Path, resolution: str, codec: str) -> str:
    """Build a readable library title derived from the original media name."""
    res_tag = str(resolution or "1080p")
    codec_tag = str(codec or "h264").upper()
    return f"{source_path.stem} ({res_tag} {codec_tag})"


def terminate_process_group(process: subprocess.Popen | None, *, term_timeout: float = 1.5) -> None:
    """Terminate a child process and its process group safely."""
    if process is None or process.poll() is not None:
        return
    try:
        pgid = os.getpgid(process.pid)
    except OSError:
        pgid = None
    same_group = pgid is None or pgid == os.getpgrp()
    try:
        if same_group:
            process.terminate()
        else:
            os.killpg(pgid, signal.SIGTERM)
        try:
            process.wait(timeout=term_timeout)
        except subprocess.TimeoutExpired:
            if same_group:
                process.kill()
            else:
                os.killpg(pgid, signal.SIGKILL)
            process.wait(timeout=1.0)
    except (OSError, subprocess.TimeoutExpired):
        pass


@dataclass
class TaskRecord:
    task_id: str
    task_type: str
    state: str  # queued, running, completed, failed, cancelled
    progress: float  # 0.0 to 1.0
    created_at: str
    started_at: str | None = None
    completed_at: str | None = None
    result: dict[str, Any] | None = None
    error: dict[str, str] | None = None
    bytes_downloaded: int = 0
    total_bytes: int = 0
    phase: str = "En attente"
    # Private execution handles (not exposed to JSON API)
    _process: subprocess.Popen | None = None
    _temp_file: Path | None = None
    _cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)
    _cancel_callback: Callable[[], None] | None = field(default=None, repr=False)
    _uncancellable: bool = field(default=False, repr=False)
    _cache_key: str | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.task_id,
            "type": self.task_type,
            "state": self.state,
            "progress": round(self.progress, 3),
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "result": self.result,
            "error": self.error,
            "bytes_downloaded": self.bytes_downloaded,
            "total_bytes": self.total_bytes,
            "phase": self.phase,
        }

    def to_journal_dict(self) -> dict[str, Any]:
        payload = self.to_dict()
        payload["temp_file"] = str(self._temp_file) if self._temp_file else None
        return payload


class TaskManager:
    def __init__(self, paths: EnginePaths, max_workers: int = 2, max_queue: int = DEFAULT_MAX_QUEUE):
        self.paths = paths
        self.max_workers = max(1, int(max_workers))
        self.max_queue = max(1, int(max_queue))
        self.journal_file = self.paths.data_home / "tasks.json"
        self.tasks: dict[str, TaskRecord] = {}
        self._futures: dict[str, Future] = {}
        self._lock = threading.Lock()
        self._video_conversion = threading.Semaphore(1)
        self._persist_lock = threading.Lock()
        self._closing = False
        self._executor = ThreadPoolExecutor(
            max_workers=self.max_workers,
            thread_name_prefix="mpvpaper-task",
        )
        self._reconcile_on_startup()

    def _safe_temp_cleanup(self, candidate: Path | None) -> None:
        if candidate is None:
            return
        try:
            resolved = candidate.resolve(strict=False)
            temp_root = self.paths.temp_dir.resolve(strict=False)
            is_temp_artifact = (
                resolved.is_relative_to(temp_root)
                or resolved.name.endswith(".part")
                or resolved.name.endswith(".tmp")
                or resolved.name.endswith(".ytdl")
            )
            if is_temp_artifact and resolved.is_file():
                resolved.unlink(missing_ok=True)
        except OSError:
            pass

    def _cleanup_orphan_temp_files(self) -> None:
        if not self.paths.temp_dir.is_dir():
            return
        try:
            for item in self.paths.temp_dir.iterdir():
                if item.is_file() and (item.name.startswith("opt_") or item.name.endswith((".tmp", ".part", ".ytdl"))):
                    item.unlink(missing_ok=True)
        except OSError:
            pass

    def _reconcile_on_startup(self) -> None:
        self._cleanup_orphan_temp_files()
        if not self.journal_file.is_file():
            return
        try:
            raw = self.journal_file.read_text(encoding="utf-8")
            payload = json.loads(raw)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            LOGGER.warning("Journal des tâches corrompu ignoré (%s): %s", self.journal_file, error)
            return
        if not isinstance(payload, dict) or payload.get("schema_version") != JOURNAL_SCHEMA_VERSION:
            LOGGER.warning("Version du journal des tâches incompatible (%s)", self.journal_file)
            return
        entries = payload.get("tasks")
        if not isinstance(entries, list):
            LOGGER.warning("Contenu du journal des tâches invalide (%s)", self.journal_file)
            return

        now = datetime.now(timezone.utc).isoformat()
        dirty = False
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            task_id = entry.get("id")
            task_type = entry.get("type")
            state = entry.get("state")
            created_at = entry.get("created_at")
            if (
                not isinstance(task_id, str)
                or not task_id
                or not isinstance(task_type, str)
                or not isinstance(state, str)
                or not isinstance(created_at, str)
            ):
                continue
            temp_raw = entry.get("temp_file")
            temp_path = Path(temp_raw) if isinstance(temp_raw, str) and temp_raw else None
            record = TaskRecord(
                task_id=task_id,
                task_type=task_type,
                state=state if state in ACTIVE_STATES | TERMINAL_STATES else "failed",
                progress=float(entry.get("progress") or 0.0),
                created_at=created_at,
                started_at=entry.get("started_at") if isinstance(entry.get("started_at"), str) else None,
                completed_at=entry.get("completed_at") if isinstance(entry.get("completed_at"), str) else None,
                result=entry.get("result") if isinstance(entry.get("result"), dict) else None,
                error=entry.get("error") if isinstance(entry.get("error"), dict) else None,
                bytes_downloaded=int(entry.get("bytes_downloaded") or 0),
                total_bytes=int(entry.get("total_bytes") or 0),
                phase=str(entry.get("phase") or "Terminé"),
            )
            if record.state in ACTIVE_STATES:
                record.state = "failed"
                record.phase = "Interrompue"
                record.completed_at = now
                record.error = {
                    "code": "interrupted",
                    "message": "Tâche interrompue lors d'un arrêt précédent du service.",
                }
                self._safe_temp_cleanup(temp_path)
                dirty = True
            self.tasks[task_id] = record
        if dirty:
            self._persist_journal()

    def _snapshot_journal_records(self) -> list[dict[str, Any]]:
        with self._lock:
            records = sorted(self.tasks.values(), key=lambda t: t.created_at, reverse=True)
            selected = records[:MAX_PERSISTED_TASKS]
            return [t.to_journal_dict() for t in selected]

    def _persist_journal(self) -> None:
        snapshot = self._snapshot_journal_records()
        payload = {
            "schema_version": JOURNAL_SCHEMA_VERSION,
            "tasks": snapshot,
        }
        with self._persist_lock:
            try:
                self.journal_file.parent.mkdir(parents=True, exist_ok=True)
                temp_path = self.journal_file.with_suffix(".tmp")
                temp_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                temp_path.chmod(0o600)
                os.replace(temp_path, self.journal_file)
            except OSError as error:
                LOGGER.warning("Impossible d'enregistrer le journal des tâches: %s", error)

    def _ensure_capacity_locked(self) -> None:
        if self._closing:
            raise RPCError("service_stopping", "Le service est en cours d'arrêt.")
        active_count = sum(1 for t in self.tasks.values() if t.state in ACTIVE_STATES)
        if active_count >= self.max_workers + self.max_queue:
            raise RPCError("queue_full", "La file de tâches est pleine.")

    def list_tasks(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            records = list(self.tasks.values())
        records.sort(key=lambda t: t.created_at, reverse=True)
        return [t.to_dict() for t in records[:limit]]

    def get_task(self, task_id: str) -> dict[str, Any]:
        with self._lock:
            task = self.tasks.get(task_id)
        if not task:
            raise RPCError("task_not_found", f"Tâche inconnue : {task_id}")
        return task.to_dict()

    def register_process(self, task_id: str, process: subprocess.Popen | None) -> None:
        cancel_now = False
        with self._lock:
            task = self.tasks.get(task_id)
            if not task:
                return
            task._process = process
            cancel_now = task._cancel_event.is_set()
        if cancel_now and process is not None:
            terminate_process_group(process)

    def cancel_task(self, task_id: str) -> dict[str, Any]:
        with self._lock:
            task = self.tasks.get(task_id)
            if not task:
                raise RPCError("task_not_found", f"Tâche inconnue : {task_id}")

            if task.state in TERMINAL_STATES:
                return task.to_dict()
            if task._uncancellable:
                return task.to_dict()

            task.state = "cancelled"
            task.phase = "Annulation…"
            task.completed_at = datetime.now(timezone.utc).isoformat()
            task._cancel_event.set()
            process = task._process
            temp_file = task._temp_file
            cancel_callback = task._cancel_callback
            future = self._futures.get(task_id)
            snapshot = task.to_dict()

        if future is not None:
            future.cancel()

        # Terminate subprocess group outside the main lock
        terminate_process_group(process)

        if cancel_callback is not None:
            try:
                cancel_callback()
            except OSError:
                pass

        self._safe_temp_cleanup(temp_file)
        self._persist_journal()
        return snapshot

    def start_background(self, task_type: str,
                         worker: Callable[[TaskRecord], dict[str, Any]]) -> dict[str, str]:
        """Run a cancellable Engine job without holding the RPC request open."""
        task_id = uuid.uuid4().hex[:12]
        task = TaskRecord(
            task_id=task_id,
            task_type=task_type,
            state="queued",
            progress=0.0,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        with self._lock:
            self._ensure_capacity_locked()
            self.tasks[task_id] = task
            try:
                future = self._executor.submit(self._run_background, task, worker)
            except RuntimeError as error:
                self.tasks.pop(task_id, None)
                raise RPCError("service_stopping", "Le service est en cours d'arrêt.") from error
            self._futures[task_id] = future
        self._persist_journal()
        return {"task_id": task_id, "state": task.state}

    def _run_background(self, task: TaskRecord,
                        worker: Callable[[TaskRecord], dict[str, Any]]) -> None:
        try:
            with self._lock:
                if task.state == "cancelled" or task._cancel_event.is_set():
                    task.state = "cancelled"
                    task.completed_at = task.completed_at or datetime.now(timezone.utc).isoformat()
                    return
                task.state = "running"
                task.phase = "Démarrage…"
                task.started_at = datetime.now(timezone.utc).isoformat()
            self._persist_journal()
            try:
                result = worker(task)
                with self._lock:
                    if task.state == "cancelled" or (not task._uncancellable and task._cancel_event.is_set()):
                        task.state = "cancelled"
                        task.completed_at = task.completed_at or datetime.now(timezone.utc).isoformat()
                        return
                    task.state = "completed"
                    task.phase = "Terminé"
                    task.progress = 1.0
                    task.completed_at = datetime.now(timezone.utc).isoformat()
                    task.result = result
                    task._cancel_callback = None
                    task._process = None
            except Exception as error:
                with self._lock:
                    if task.state == "cancelled" or task._cancel_event.is_set():
                        task.state = "cancelled"
                        task.completed_at = task.completed_at or datetime.now(timezone.utc).isoformat()
                    else:
                        task.state = "failed"
                        task.phase = "Échec"
                        task.completed_at = datetime.now(timezone.utc).isoformat()
                        task.error = {"code": "task_failed", "message": str(error)}
                    task._cancel_callback = None
                    task._process = None
            self._persist_journal()
        finally:
            with self._lock:
                self._futures.pop(task.task_id, None)

    def update_download_progress(self, task_id: str, downloaded: int, total: int) -> None:
        with self._lock:
            task = self.tasks.get(task_id)
            if not task or task.state not in ACTIVE_STATES:
                return
            task.bytes_downloaded = max(0, int(downloaded))
            task.total_bytes = max(0, int(total))
            if task.total_bytes:
                task.progress = min(0.99, task.bytes_downloaded / task.total_bytes)

    def set_phase(self, task_id: str, phase: str) -> None:
        with self._lock:
            task = self.tasks.get(task_id)
            if task and task.state in ACTIVE_STATES:
                task.phase = str(phase)[:120]

    def set_cancel_callback(self, task_id: str, callback: Callable[[], None]) -> None:
        with self._lock:
            task = self.tasks.get(task_id)
            if not task:
                return
            if task._cancel_event.is_set():
                call_now = True
            else:
                task._cancel_callback = callback
                call_now = False
        if call_now:
            callback()

    def begin_commit(self, task_id: str) -> bool:
        """Prevent cancellation once a completed download enters library import."""
        with self._lock:
            task = self.tasks.get(task_id)
            if not task or task.state == "cancelled" or task._cancel_event.is_set():
                return False
            task._uncancellable = True
            task._cancel_callback = None
            return True

    def shutdown(self, timeout: float = 5.0) -> None:
        """Cancel pending/running tasks, stop subprocess groups, and close the worker pool."""
        with self._lock:
            self._closing = True
            active_ids = [
                tid for tid, t in self.tasks.items() if t.state in ACTIVE_STATES
            ]
            uncancellable_futures = [
                self._futures[tid]
                for tid in active_ids
                if tid in self._futures and self.tasks[tid]._uncancellable
            ]

        # Give committing tasks a short grace window before forcing cancellation.
        deadline = time.monotonic() + max(0.2, float(timeout))
        for future in uncancellable_futures:
            remaining = deadline - time.monotonic()
            if remaining > 0:
                try:
                    future.result(timeout=min(1.5, remaining))
                except Exception:
                    pass

        for tid in active_ids:
            try:
                self.cancel_task(tid)
            except RPCError:
                pass

        with self._lock:
            remaining_futures = list(self._futures.values())
            remaining_processes = [
                t._process for t in self.tasks.values() if t._process is not None
            ]

        self._executor.shutdown(wait=False, cancel_futures=True)
        for future in remaining_futures:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                future.result(timeout=remaining)
            except Exception:
                pass

        for proc in remaining_processes:
            terminate_process_group(proc, term_timeout=0.5)

        self._persist_journal()

    def estimate(self, params: dict[str, Any]) -> dict[str, Any]:
        file_path = params.get("file_path")
        if not file_path or not isinstance(file_path, str):
            raise RPCError("invalid_params", "file_path obligatoire")

        path = Path(file_path).expanduser().resolve()
        if not path.is_file():
            raise RPCError("file_not_found", f"Fichier source inexistant : {file_path}")
        if not os.access(path, os.R_OK):
            raise RPCError("permission_denied", f"Lecture impossible pour : {file_path}")

        meta = probe_media(str(path))
        media_type = params.get("media_type") or meta.media_type

        if media_type == "image":
            img_cfg = ImageOptimizationConfig(
                resolution=params.get("resolution", DEFAULT_INITIAL_RESOLUTION),
                format=params.get("format", "webp"),
                compression=params.get("compression", "medium"),
                target_max_mb=float(params.get("target_max_mb", DEFAULT_INITIAL_MAX_MB)),
                preserve_original=True,
            )
            est = estimate_image_optimization(meta, img_cfg)
        else:
            vid_cfg = VideoOptimizationConfig(
                resolution=params.get("resolution", DEFAULT_INITIAL_RESOLUTION),
                fps=str(params.get("fps", "original")),
                codec=params.get("codec", "h264"),
                compression=params.get("compression", "medium"),
                target_max_mb=float(params.get("target_max_mb", DEFAULT_INITIAL_MAX_MB)),
                preserve_original=True,
            )
            est = estimate_video_optimization(meta, vid_cfg)

        return {
            "file_path": str(path),
            "media_type": media_type,
            "metadata": {
                "width": meta.width,
                "height": meta.height,
                "size_mb": round(meta.size_bytes / (1024 * 1024), 2),
                "duration": meta.duration_seconds,
                "fps": meta.fps,
                "codec": meta.codec,
            },
            "estimate": est,
        }

    def start_optimize(self, params: dict[str, Any]) -> dict[str, Any]:
        file_path = params.get("file_path")
        if not file_path or not isinstance(file_path, str):
            raise RPCError("invalid_params", "file_path obligatoire")

        path = Path(file_path).expanduser().resolve()
        if not path.is_file():
            raise RPCError("file_not_found", f"Fichier source inexistant : {file_path}")
        if not os.access(path, os.R_OK):
            raise RPCError("permission_denied", f"Lecture impossible pour : {file_path}")

        # Estimation & validation
        est_result = self.estimate(params)
        est = est_result["estimate"]
        if est_result["media_type"] == "video":
            from .metadata import probe_media as probe_source
            source_meta = probe_source(path)
            if source_meta.is_hdr is True or source_meta.has_alpha is True:
                raise RPCError(
                    "unsupported_source_characteristics",
                    "La conversion MP4/H.264 standard ne préserve pas le HDR ou la transparence de cette source.",
                )
        else:
            source_meta = None
        confirmed_lossy = bool(params.get("confirmed_lossy", False))

        if est.get("requires_lossy_confirmation") and not confirmed_lossy:
            raise RPCError(
                "confirmation_required",
                "Cette optimisation entraîne une modification avec perte de qualité et requiert une confirmation explicite.",
            )

        # Check disk space
        try:
            self.paths.cache_home.mkdir(mode=0o700, parents=True, exist_ok=True)
            stat_vfs = shutil.disk_usage(self.paths.cache_home)
            needed_bytes = int(est.get("estimated_size_mb", 150) * 1024 * 1024 * 2)
            if stat_vfs.free < needed_bytes:
                raise RPCError(
                    "insufficient_disk_space",
                    f"Espace disque insuffisant dans le cache {self.paths.cache_home} : requis {needed_bytes // (1024*1024)} Mo, disponible {stat_vfs.free // (1024*1024)} Mo",
                )
        except OSError as err:
            raise RPCError("disk_check_failed", f"Vérification de l'espace disque impossible : {err}")

        # Unique task id
        task_id = uuid.uuid4().hex[:12]
        now = datetime.now(timezone.utc).isoformat()

        # Deterministic cache key binds the artifact to source identity and
        # conversion parameters. The source is never modified.
        output_dir = self.paths.cache_home / "media-optimized"
        output_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        source_stat = path.stat()
        params = dict(params)
        params["_source_identity"] = {"size": source_stat.st_size, "mtime_ns": source_stat.st_mtime_ns}
        if source_meta is not None and source_meta.bit_depth == 8 and source_meta.chroma_subsampling == "4:2:0" and source_meta.has_alpha is False:
            params["_target_pixel_format"] = "yuv420p"
        cache_payload = json.dumps({
            "path": str(path), "size": source_stat.st_size,
            "mtime_ns": source_stat.st_mtime_ns,
            "resolution": params.get("resolution", DEFAULT_INITIAL_RESOLUTION),
            "fps": params.get("fps", "original"), "codec": params.get("codec", "h264"),
            "compression": params.get("compression", "medium"),
        }, sort_keys=True).encode()
        cache_key = hashlib.sha256(cache_payload).hexdigest()
        ext = str(params.get("format", "mp4" if est_result["media_type"] == "video" else "webp")).lstrip(".").casefold()
        allowed_extensions = {"mp4"} if est_result["media_type"] == "video" else set(IMAGE_FORMATS)
        if ext not in allowed_extensions:
            raise RPCError("invalid_params", "Format de sortie non pris en charge.")
        resolution_tag = str(params.get("resolution", DEFAULT_INITIAL_RESOLUTION))
        codec_tag = str(params.get("codec", "h264"))
        output_file = output_dir / optimized_output_filename(path, resolution_tag, codec_tag, cache_key, ext)
        legacy_output_file = output_dir / f"{cache_key}.{ext}"
        if not output_file.is_file() and legacy_output_file.is_file():
            output_file = legacy_output_file
        if output_file.is_file() and output_file.stat().st_size:
            manifest = output_file.with_suffix(output_file.suffix + ".json")
            try:
                cached_manifest = json.loads(manifest.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                cached_manifest = {}
            cache_valid = cached_manifest.get("key") == cache_key
            if cache_valid and est_result["media_type"] == "video":
                try:
                    from .metadata import probe_media as probe_cached
                    cached_meta = probe_cached(output_file)
                    cache_valid = cached_meta.video_stream_present is True and bool(cached_meta.width and cached_meta.height)
                except (OSError, ValueError):
                    cache_valid = False
            if cache_valid:
                if est_result["media_type"] == "video":
                    from .library import Library
                    Library(self.paths).import_file(
                        output_file,
                        source="optimized",
                        title=optimized_display_title(path, resolution_tag, codec_tag),
                    )
                task_id = uuid.uuid4().hex[:12]
                now = datetime.now(timezone.utc).isoformat()
                record = TaskRecord(task_id, "media_optimize", "completed", 1.0, now,
                                    started_at=now, completed_at=now, phase="Cache disponible",
                                    result={"input_path": str(path), "output_path": str(output_file), "cached": True})
                with self._lock:
                    self.tasks[task_id] = record
                self._persist_journal()
                return {"task_id": task_id, "state": "completed", "output_path": str(output_file), "cached": True}

        record = TaskRecord(
            task_id=task_id,
            task_type="media_optimize",
            state="queued",
            progress=0.0,
            created_at=now,
            _cache_key=cache_key,
        )

        with self._lock:
            for active in self.tasks.values():
                if active._cache_key == cache_key and active.state in ACTIVE_STATES:
                    return {"task_id": active.task_id, "state": active.state, "output_path": str(output_file), "deduplicated": True}
            self._ensure_capacity_locked()
            self.tasks[task_id] = record
            try:
                future = self._executor.submit(
                    self._run_optimize_worker,
                    record,
                    path,
                    output_file,
                    est_result["media_type"],
                    params,
                    est_result,
                )
            except RuntimeError as error:
                self.tasks.pop(task_id, None)
                raise RPCError("service_stopping", "Le service est en cours d'arrêt.") from error
            self._futures[task_id] = future

        self._persist_journal()
        return {"task_id": task_id, "state": "queued", "output_path": str(output_file)}

    def _run_optimize_worker(
        self,
        task: TaskRecord,
        input_path: Path,
        output_path: Path,
        media_type: str,
        params: dict[str, Any],
        est_result: dict[str, Any],
    ) -> None:
        try:
            with self._lock:
                if task.state == "cancelled" or task._cancel_event.is_set():
                    task.state = "cancelled"
                    task.completed_at = task.completed_at or datetime.now(timezone.utc).isoformat()
                    return
                task.state = "running"
                task.phase = "Optimisation…"
                task.started_at = datetime.now(timezone.utc).isoformat()

            self.paths.temp_dir.mkdir(parents=True, exist_ok=True)
            temp_file = self.paths.temp_dir / f"opt_{task.task_id}_{output_path.stem}.tmp{output_path.suffix}"
            with self._lock:
                task._temp_file = temp_file
            self._persist_journal()

            try:
                if media_type == "image":
                    self._execute_image_optimization(task, input_path, temp_file, params)
                else:
                    with self._video_conversion:
                        if task._cancel_event.is_set():
                            self._safe_temp_cleanup(temp_file)
                            return
                        self._execute_video_optimization(task, input_path, temp_file, params, est_result)

                if task.state == "cancelled" or task._cancel_event.is_set():
                    self._safe_temp_cleanup(temp_file)
                    return

                # Verify result
                if not temp_file.exists() or temp_file.stat().st_size == 0:
                    raise OptimizationError("Le fichier produit est vide ou manquant.")
                current_stat = input_path.stat()
                source_identity = params.get("_source_identity", {})
                if (current_stat.st_size, current_stat.st_mtime_ns) != (source_identity.get("size"), source_identity.get("mtime_ns")):
                    raise OptimizationError("Le média source a changé pendant l’optimisation; la sortie est abandonnée.")

                if media_type == "video":
                    from .metadata import probe_media as probe_output
                    checked = probe_output(temp_file)
                    if checked.video_stream_present is not True or not checked.width or not checked.height:
                        raise OptimizationError("La sortie ne contient pas de flux vidéo exploitable.")
                    if params.get("_target_pixel_format") == "yuv420p" and checked.pixel_format != "yuv420p":
                        raise OptimizationError("Le format pixel de sortie ne correspond pas à la cible yuv420p.")

                # Atomic move to final destination
                shutil.move(str(temp_file), str(output_path))
                if media_type == "video":
                    manifest = output_path.with_suffix(output_path.suffix + ".json")
                    temporary_manifest = manifest.with_name(f".{manifest.name}.tmp")
                    temporary_manifest.write_text(json.dumps({"key": hashlib.sha256(json.dumps({
                        "path": str(input_path), "size": input_path.stat().st_size,
                        "mtime_ns": input_path.stat().st_mtime_ns,
                        "resolution": params.get("resolution", DEFAULT_INITIAL_RESOLUTION),
                        "fps": params.get("fps", "original"), "codec": params.get("codec", "h264"),
                        "compression": params.get("compression", "medium"),
                    }, sort_keys=True).encode()).hexdigest(), "source": str(input_path)}), encoding="utf-8")
                    os.replace(temporary_manifest, manifest)
                if media_type == "video":
                    from .library import Library
                    Library(self.paths).import_file(
                        output_path,
                        source="optimized",
                        title=optimized_display_title(
                            input_path,
                            str(params.get("resolution", DEFAULT_INITIAL_RESOLUTION)),
                            str(params.get("codec", "h264")),
                        ),
                    )

                final_size_mb = round(output_path.stat().st_size / (1024 * 1024), 2)
                with self._lock:
                    task.state = "completed"
                    task.phase = "Terminé"
                    task.progress = 1.0
                    task.completed_at = datetime.now(timezone.utc).isoformat()
                    task._process = None
                    task._temp_file = None
                    task.result = {
                        "input_path": str(input_path),
                        "output_path": str(output_path),
                        "final_size_mb": final_size_mb,
                        "saved_size_mb": max(0.0, round(input_path.stat().st_size / (1024 * 1024) - final_size_mb, 2)),
                    }
            except Exception as error:
                self._safe_temp_cleanup(temp_file)
                with self._lock:
                    task._process = None
                    task._temp_file = None
                    if task.state == "cancelled" or task._cancel_event.is_set():
                        task.state = "cancelled"
                        task.completed_at = task.completed_at or datetime.now(timezone.utc).isoformat()
                    else:
                        task.state = "failed"
                        task.phase = "Échec"
                        task.completed_at = datetime.now(timezone.utc).isoformat()
                        task.error = {"code": "optimization_error", "message": str(error)}
            self._persist_journal()
        finally:
            with self._lock:
                self._futures.pop(task.task_id, None)

    def _execute_image_optimization(
        self, task: TaskRecord, input_path: Path, temp_file: Path, params: dict[str, Any]
    ) -> None:
        fmt = params.get("format", "webp").lower()
        quality_map = {"weak": 92, "medium": 80, "strong": 65}
        quality = quality_map.get(params.get("compression", "medium"), 80)
        res = RESOLUTIONS.get(params.get("resolution", DEFAULT_INITIAL_RESOLUTION))

        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            cmd = [ffmpeg, "-y", "-i", str(input_path)]
            if res:
                cmd.extend(["-vf", f"scale={res[0]}:{res[1]}:force_original_aspect_ratio=decrease"])
            if fmt == "webp":
                cmd.extend(["-c:v", "libwebp", "-quality", str(quality)])
            elif fmt == "jpeg":
                cmd.extend(["-q:v", str(int((100 - quality) / 3))])
            cmd.append(str(temp_file))

            task.progress = 0.3
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
            )
            self.register_process(task.task_id, proc)
            _stdout, stderr_output = proc.communicate()
            ret = proc.wait()
            task.progress = 0.9
            if task.state == "cancelled" or task._cancel_event.is_set():
                return
            if ret != 0:
                raise OptimizationError(f"Échec conversion FFmpeg image : {(stderr_output or '').strip()[:200]}")
        else:
            # Fallback to PIL if ffmpeg not in path
            from PIL import Image
            with Image.open(input_path) as img:
                if res:
                    img.thumbnail(res)
                img.save(temp_file, format=fmt.upper(), quality=quality)
            task.progress = 0.9

    def _execute_video_optimization(
        self,
        task: TaskRecord,
        input_path: Path,
        temp_file: Path,
        params: dict[str, Any],
        est_result: dict[str, Any],
    ) -> None:
        cfg = VideoOptimizationConfig(
            resolution=params.get("resolution", DEFAULT_INITIAL_RESOLUTION),
            fps=str(params.get("fps", "original")),
            codec=params.get("codec", "h264"),
            compression=params.get("compression", "medium"),
            target_max_mb=float(params.get("target_max_mb", DEFAULT_INITIAL_MAX_MB)),
            preserve_original=True,
        )

        base_cmd = build_ffmpeg_video_command(str(input_path), str(temp_file), cfg)
        target_pixel_format = params.get("_target_pixel_format")
        if target_pixel_format == "yuv420p":
            base_cmd[base_cmd.index(str(temp_file)):base_cmd.index(str(temp_file))] = ["-pix_fmt", "yuv420p"]
        from .profiles import _cpu_count
        thread_count = max(1, min(4, _cpu_count()))
        output_index = base_cmd.index(str(temp_file))
        base_cmd[output_index:output_index] = ["-threads", str(thread_count)]
        # Add real progress reporting after -i <input>
        idx = base_cmd.index(str(input_path)) + 1
        cmd = base_cmd[:idx] + ["-progress", "pipe:1", "-nostats"] + base_cmd[idx:]

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            start_new_session=True,
        )
        self.register_process(task.task_id, proc)

        total_duration = est_result.get("metadata", {}).get("duration") or 30.0
        stderr_lines: list[str] = []

        def _drain_stderr() -> None:
            if proc.stderr:
                stderr_lines.append(proc.stderr.read())

        stderr_thread = threading.Thread(target=_drain_stderr, name=f"ffmpeg-err-{task.task_id}", daemon=True)
        stderr_thread.start()

        # Read progress output lines
        if proc.stdout:
            for line in proc.stdout:
                if task.state == "cancelled" or task._cancel_event.is_set():
                    break
                line = line.strip()
                if line.startswith("out_time_us="):
                    try:
                        us = int(line.split("=", 1)[1])
                        curr_sec = us / 1_000_000.0
                        ratio = min(0.98, max(0.0, curr_sec / max(1.0, total_duration)))
                        task.progress = ratio
                    except (ValueError, IndexError):
                        pass

        if task.state == "cancelled" or task._cancel_event.is_set():
            terminate_process_group(proc)
        ret = proc.wait()
        stderr_thread.join(timeout=1.0)
        if task.state == "cancelled" or task._cancel_event.is_set():
            return

        stderr_output = "".join(stderr_lines)
        if ret != 0:
            raise OptimizationError(f"Erreur FFmpeg ({ret}) : {stderr_output.strip()[-300:]}")
