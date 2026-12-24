"""Event-driven rotation scheduler for playlists and global wallpaper rotation."""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
import threading
import time
from typing import Any, Callable

from .history import HistoryManager
from .models import (
    MediaType,
    PerformanceMode,
    PlaylistMode,
    RotationScope,
    TransitionType,
    VideoRepeatPolicy,
    Wallpaper,
)
from .playlists import (
    DEFAULT_IMAGE_DURATION_SECONDS,
    PlaylistManager,
    compute_video_repeats,
)
from .transitions import TransitionSpec, resolve_transition

LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class RotationSession:
    output: str
    scope: RotationScope = RotationScope.PLAYLIST
    playlist_id: int | None = None
    categories: list[str] = field(default_factory=list)
    mode: PlaylistMode = PlaylistMode.SEQUENTIAL
    image_duration_seconds: int = DEFAULT_IMAGE_DURATION_SECONDS
    video_repeat_policy: VideoRepeatPolicy = VideoRepeatPolicy.AUTO
    transition: TransitionSpec = field(default_factory=TransitionSpec)
    loop_playlist: bool = True
    state: str = "stopped"  # stopped | playing | paused | error
    current_wallpaper: Wallpaper | None = None
    play_count: int = 0
    target_repeats: int = 1
    next_deadline: float | None = None
    remaining_on_pause: float | None = None
    last_transition: dict[str, Any] | None = None
    last_error: str | None = None
    consecutive_errors: int = 0
    history_stack: list[int] = field(default_factory=list)


class RotationManager:
    """Manage one independent rotation session per display output."""

    def __init__(
        self,
        playlists: PlaylistManager,
        history: HistoryManager,
        *,
        apply_wallpaper: Callable[[str, Wallpaper, TransitionSpec], dict[str, Any] | None],
        pause_output: Callable[[str], Any] | None = None,
        resume_output: Callable[[str], Any] | None = None,
        get_performance_profile: Callable[[str], PerformanceMode] | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        max_consecutive_errors: int = 5,
    ):
        self.playlists = playlists
        self.history = history
        self.apply_wallpaper = apply_wallpaper
        self.pause_output = pause_output
        self.resume_output = resume_output
        self.get_performance_profile = get_performance_profile
        self.monotonic = monotonic
        self.max_consecutive_errors = max(1, int(max_consecutive_errors))
        self._lock = threading.RLock()
        self._wakeup = threading.Event()
        self._stop = threading.Event()
        self._sessions: dict[str, RotationSession] = {}
        self._thread: threading.Thread | None = None

    def start_worker(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._run_loop, name="mpvpaper-rotation", daemon=True
            )
            self._thread.start()

    def shutdown(self) -> None:
        self._stop.set()
        self._wakeup.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=3.0)
        self._thread = None

    def start_playlist(self, output: str, playlist_id: int, *, start_worker: bool = True) -> dict[str, Any]:
        playlist = self.playlists.get(playlist_id)
        session = RotationSession(
            output=output,
            scope=RotationScope.PLAYLIST,
            playlist_id=playlist.id,
            mode=playlist.mode,
            image_duration_seconds=playlist.image_duration_seconds,
            video_repeat_policy=playlist.video_repeat_policy,
            transition=TransitionSpec(
                transition_type=playlist.transition_type,
                duration_ms=playlist.transition_duration_ms,
                enabled=playlist.transition_type != TransitionType.NONE,
            ),
            loop_playlist=playlist.loop_playlist,
            state="playing",
        )
        return self._activate(session, start_worker=start_worker)

    def start_global(
        self,
        output: str,
        scope: RotationScope | str,
        *,
        playlist_id: int | None = None,
        categories: list[str] | None = None,
        mode: PlaylistMode | str = PlaylistMode.SHUFFLE,
        image_duration_seconds: int = DEFAULT_IMAGE_DURATION_SECONDS,
        video_repeat_policy: VideoRepeatPolicy | str = VideoRepeatPolicy.AUTO,
        transition_type: TransitionType | str = TransitionType.FADE,
        transition_duration_ms: int = 500,
        loop_playlist: bool = True,
        start_worker: bool = True,
    ) -> dict[str, Any]:
        selected_scope = scope if isinstance(scope, RotationScope) else RotationScope(str(scope))
        if selected_scope == RotationScope.PLAYLIST:
            if playlist_id is None:
                raise ValueError("playlist_id is required when scope is 'playlist'")
            return self.start_playlist(output, playlist_id, start_worker=start_worker)
        selected_mode = mode if isinstance(mode, PlaylistMode) else PlaylistMode(str(mode))
        selected_policy = (
            video_repeat_policy
            if isinstance(video_repeat_policy, VideoRepeatPolicy)
            else VideoRepeatPolicy(str(video_repeat_policy))
        )
        selected_transition = (
            transition_type
            if isinstance(transition_type, TransitionType)
            else TransitionType(str(transition_type))
        )
        session = RotationSession(
            output=output,
            scope=selected_scope,
            categories=list(categories or ()),
            mode=selected_mode,
            image_duration_seconds=int(image_duration_seconds),
            video_repeat_policy=selected_policy,
            transition=TransitionSpec(
                transition_type=selected_transition,
                duration_ms=int(transition_duration_ms),
                enabled=selected_transition != TransitionType.NONE,
            ),
            loop_playlist=bool(loop_playlist),
            state="playing",
        )
        return self._activate(session, start_worker=start_worker)

    def _activate(self, session: RotationSession, *, start_worker: bool = True) -> dict[str, Any]:
        with self._lock:
            cycle_key = session.playlist_id if session.playlist_id is not None else f"global:{session.scope.value}"
            self.playlists.reset_cycle(cycle_key, output=session.output)
            self._sessions[session.output] = session
            self._advance_locked(session, reason="playlist" if session.playlist_id else "random")
        if start_worker:
            self.start_worker()
        self._wakeup.set()
        return self.status(session.output)

    def pause(self, output: str) -> dict[str, Any]:
        with self._lock:
            session = self._sessions.get(output)
            if session is None or session.state != "playing":
                return self.status(output)
            if session.next_deadline is not None:
                session.remaining_on_pause = max(0.0, session.next_deadline - self.monotonic())
                session.next_deadline = None
            session.state = "paused"
        if self.pause_output is not None:
            try:
                self.pause_output(output)
            except Exception as error:
                LOGGER.debug("pause_output failed for %s: %s", output, error)
        self._wakeup.set()
        return self.status(output)

    def resume(self, output: str) -> dict[str, Any]:
        with self._lock:
            session = self._sessions.get(output)
            if session is None or session.state != "paused":
                return self.status(output)
            session.state = "playing"
            if session.remaining_on_pause is not None:
                session.next_deadline = self.monotonic() + session.remaining_on_pause
                session.remaining_on_pause = None
        if self.resume_output is not None:
            try:
                self.resume_output(output)
            except Exception as error:
                LOGGER.debug("resume_output failed for %s: %s", output, error)
        self._wakeup.set()
        return self.status(output)

    def stop(self, output: str) -> dict[str, Any]:
        with self._lock:
            session = self._sessions.get(output)
            if session is not None:
                session.state = "stopped"
                session.next_deadline = None
                session.remaining_on_pause = None
        self._wakeup.set()
        return self.status(output)

    def next_item(self, output: str) -> dict[str, Any]:
        with self._lock:
            session = self._sessions.get(output)
            if session is None:
                raise KeyError(output)
            if session.state == "stopped":
                session.state = "playing"
            reason = "playlist" if session.playlist_id is not None else "random"
            self._advance_locked(session, reason=reason)
        self._wakeup.set()
        return self.status(output)

    def prev_item(self, output: str) -> dict[str, Any]:
        with self._lock:
            session = self._sessions.get(output)
            if session is None:
                raise KeyError(output)
            if session.state == "stopped":
                session.state = "playing"
            candidate: Wallpaper | None = None
            while session.history_stack:
                prev_id = session.history_stack.pop()
                item = self.playlists.library.get(prev_id)
                if item is not None and not item.missing and item.path.is_file():
                    candidate = item
                    break
            if candidate is None:
                # Fallback for sequential playlists: wrap to previous item in order.
                items = [
                    item
                    for item in self.playlists.resolve_rotation_items(
                        session.scope,
                        playlist_id=session.playlist_id,
                        categories=session.categories,
                    )
                    if not item.missing and item.path.is_file()
                ]
                if not items:
                    session.state = "stopped"
                    session.next_deadline = None
                    session.last_error = "Aucun média disponible pour la rotation."
                    return self.status(output)
                current_id = session.current_wallpaper.id if session.current_wallpaper else None
                ids = [item.id for item in items]
                if current_id in ids:
                    candidate = items[(ids.index(current_id) - 1) % len(items)]
                else:
                    candidate = items[-1]
            reason = "playlist" if session.playlist_id is not None else "random"
            self._apply_candidate_locked(session, candidate, reason=reason, push_history=False)
        self._wakeup.set()
        return self.status(output)

    def on_media_finished(self, output: str, *, reason: str = "eof") -> dict[str, Any]:
        """Handle MPV end-file events without polling."""
        with self._lock:
            session = self._sessions.get(output)
            if session is None or session.state != "playing" or session.current_wallpaper is None:
                return self.status(output)
            if reason == "error":
                session.consecutive_errors += 1
                session.last_error = f"Playback error on {session.current_wallpaper.title}"
                if session.consecutive_errors >= self.max_consecutive_errors:
                    session.state = "error"
                    session.next_deadline = None
                    return self.status(output)
                self._advance_locked(
                    session,
                    reason="playlist" if session.playlist_id is not None else "random",
                )
                return self.status(output)
            if session.current_wallpaper.media_type == MediaType.VIDEO:
                session.play_count += 1
                if session.play_count >= session.target_repeats:
                    self._advance_locked(
                        session,
                        reason="playlist" if session.playlist_id is not None else "random",
                    )
        self._wakeup.set()
        return self.status(output)

    def tick(self, now: float | None = None) -> list[str]:
        """Advance any output whose monotonic image deadline has elapsed."""
        current = self.monotonic() if now is None else now
        advanced: list[str] = []
        with self._lock:
            for output, session in self._sessions.items():
                if (
                    session.state == "playing"
                    and session.next_deadline is not None
                    and current >= session.next_deadline
                ):
                    self._advance_locked(
                        session,
                        reason="playlist" if session.playlist_id is not None else "random",
                    )
                    advanced.append(output)
        return advanced

    def next_timeout(self, now: float | None = None) -> float | None:
        current = self.monotonic() if now is None else now
        with self._lock:
            deadlines = [
                session.next_deadline
                for session in self._sessions.values()
                if session.state == "playing" and session.next_deadline is not None
            ]
        if not deadlines:
            return None
        return max(0.05, min(deadlines) - current)

    def _run_loop(self) -> None:
        while not self._stop.is_set():
            timeout = self.next_timeout()
            self._wakeup.wait(timeout=timeout)
            self._wakeup.clear()
            if self._stop.is_set():
                break
            try:
                self.tick()
            except Exception as error:
                LOGGER.warning("Rotation scheduler tick failed: %s", error)

    def _advance_locked(self, session: RotationSession, *, reason: str) -> bool:
        try:
            items = self.playlists.resolve_rotation_items(
                session.scope,
                playlist_id=session.playlist_id,
                categories=session.categories,
            )
        except Exception as error:
            session.state = "error"
            session.last_error = str(error)
            session.next_deadline = None
            return False

        # Skip missing files cleanly on disk without deleting library records.
        valid_items = [item for item in items if not item.missing and item.path.is_file()]
        if not valid_items:
            session.state = "stopped"
            session.next_deadline = None
            session.last_error = "Aucun média disponible pour la rotation."
            return False

        current_id = session.current_wallpaper.id if session.current_wallpaper else None
        cycle_key = session.playlist_id if session.playlist_id is not None else f"global:{session.scope.value}"

        candidate = self.playlists.pick_next(
            valid_items,
            session.mode,
            current_id=current_id,
            output=session.output,
            playlist_id=cycle_key,
            loop_playlist=session.loop_playlist,
        )
        if candidate is None:
            session.state = "stopped"
            session.next_deadline = None
            return False

        return self._apply_candidate_locked(session, candidate, reason=reason, push_history=True)

    def _apply_candidate_locked(
        self,
        session: RotationSession,
        candidate: Wallpaper,
        *,
        reason: str,
        push_history: bool,
    ) -> bool:
        perf = (
            self.get_performance_profile(session.output)
            if self.get_performance_profile is not None
            else PerformanceMode.AUTO
        )
        transition_info = resolve_transition(
            session.transition,
            media_type=candidate.media_type,
            performance_profile=perf,
        )
        try:
            applied = self.apply_wallpaper(session.output, candidate, session.transition)
            session.last_transition = applied or transition_info.as_dict()
            session.consecutive_errors = 0
            session.last_error = None
        except Exception as error:
            session.consecutive_errors += 1
            session.last_error = str(error)
            if session.consecutive_errors >= self.max_consecutive_errors:
                session.state = "error"
                session.next_deadline = None
                return False
            return False

        if push_history and session.current_wallpaper is not None and session.current_wallpaper.id != candidate.id:
            session.history_stack.append(session.current_wallpaper.id)
            if len(session.history_stack) > 50:
                del session.history_stack[:-50]
        session.current_wallpaper = candidate
        session.play_count = 0
        if candidate.media_type == MediaType.IMAGE:
            session.target_repeats = 1
            session.next_deadline = self.monotonic() + max(1, session.image_duration_seconds)
            session.remaining_on_pause = None
        else:
            session.target_repeats = compute_video_repeats(
                candidate.duration, session.video_repeat_policy
            )
            # Never interrupt a video because an image interval elapsed.
            session.next_deadline = None
            session.remaining_on_pause = None
        try:
            self.history.start(candidate.id, session.output, reason)
        except Exception as error:
            LOGGER.debug("Failed to record history entry: %s", error)
        return True

    def status(self, output: str) -> dict[str, Any]:
        with self._lock:
            session = self._sessions.get(output)
            if session is None:
                return {"output": output, "state": "stopped", "playlist_id": None}
            remaining = None
            if session.state == "playing" and session.next_deadline is not None:
                remaining = max(0.0, session.next_deadline - self.monotonic())
            elif session.state == "paused":
                remaining = session.remaining_on_pause
            current = session.current_wallpaper
            return {
                "output": session.output,
                "state": session.state,
                "scope": session.scope.value,
                "playlist_id": session.playlist_id,
                "mode": session.mode.value,
                "image_duration_seconds": session.image_duration_seconds,
                "video_repeat_policy": session.video_repeat_policy.value,
                "loop_playlist": session.loop_playlist,
                "current_wallpaper_id": current.id if current else None,
                "current_title": current.title if current else None,
                "current_path": str(current.path) if current else None,
                "current_type": current.media_type.value if current else None,
                "play_count": session.play_count,
                "target_repeats": session.target_repeats,
                "remaining_seconds": remaining,
                "transition": {
                    "type": session.transition.transition_type.value,
                    "duration_ms": session.transition.duration_ms,
                    "enabled": session.transition.enabled,
                },
                "last_transition": session.last_transition,
                "last_error": session.last_error,
            }

    def status_all(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            outputs = list(self._sessions)
        return {output: self.status(output) for output in outputs}
