"""Persistent playlists, deterministic ordering, smart repeats and local Smart Shuffle."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
import random
from typing import Any, Iterable

from .library import Library
from .models import (
    MediaType,
    Playlist,
    PlaylistMode,
    RotationScope,
    TransitionType,
    VideoRepeatPolicy,
    Wallpaper,
)


INTERVALS = {300, 600, 1800, 3600, 7200}
MIN_IMAGE_DURATION_SECONDS = 10
MAX_IMAGE_DURATION_SECONDS = 86400
DEFAULT_IMAGE_DURATION_SECONDS = 600
MAX_AUTO_VIDEO_REPEATS = 30
LONG_VIDEO_THRESHOLD_SECONDS = 30.0
SHORT_VIDEO_TARGET_SECONDS = 150.0
LONG_VIDEO_MAX_REPEATS = 5
SCHEDULE_EVENTS = {"login", "unlock"}


def compute_video_repeats(
    duration_seconds: float | None,
    policy: VideoRepeatPolicy | str = VideoRepeatPolicy.AUTO,
) -> int:
    """Return how many full plays a video should get before advancing."""
    selected = (
        policy
        if isinstance(policy, VideoRepeatPolicy)
        else VideoRepeatPolicy(str(policy))
    )
    if selected != VideoRepeatPolicy.AUTO:
        return int(selected.value)
    if (
        duration_seconds is None
        or not isinstance(duration_seconds, (int, float))
        or not math.isfinite(duration_seconds)
        or duration_seconds <= 0
    ):
        return LONG_VIDEO_MAX_REPEATS
    if duration_seconds >= LONG_VIDEO_THRESHOLD_SECONDS:
        return LONG_VIDEO_MAX_REPEATS
    computed = math.ceil(SHORT_VIDEO_TARGET_SECONDS / float(duration_seconds))
    return max(1, min(MAX_AUTO_VIDEO_REPEATS, computed))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _datetime(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class PlaylistManager:
    def __init__(self, library: Library, rng: random.Random | None = None):
        self.library = library
        self.rng = rng or random.Random()
        self._shuffle_seen: dict[tuple[int | str, str | None], set[int]] = {}

    def create(
        self,
        name: str,
        mode: PlaylistMode | str = PlaylistMode.SEQUENTIAL,
        interval_seconds: int | None = None,
        *,
        description: str = "",
        image_duration_seconds: int = DEFAULT_IMAGE_DURATION_SECONDS,
        video_repeat_policy: VideoRepeatPolicy | str = VideoRepeatPolicy.AUTO,
        transition_type: TransitionType | str = TransitionType.FADE,
        transition_duration_ms: int = 500,
        loop_playlist: bool = True,
    ) -> Playlist:
        name = name.strip() if isinstance(name, str) else ""
        if not name:
            raise ValueError("playlist name is required")
        desc = description.strip() if isinstance(description, str) else ""
        selected = self._mode(mode)
        interval = self._interval(interval_seconds)
        img_duration = self._image_duration(image_duration_seconds)
        v_policy = self._video_repeat_policy(video_repeat_policy)
        t_type = self._transition_type(transition_type)
        t_duration = self._transition_duration(transition_duration_ms)
        loop_flag = bool(loop_playlist)
        self.library.initialize()
        now = _now()
        with self.library._connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO playlists(
                    name, description, mode, interval_seconds,
                    image_duration_seconds, video_repeat_policy,
                    transition_type, transition_duration_ms, loop_playlist,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    desc,
                    selected.value,
                    interval,
                    img_duration,
                    v_policy.value,
                    t_type.value,
                    t_duration,
                    int(loop_flag),
                    now,
                    now,
                ),
            )
            playlist_id = cursor.lastrowid
        return Playlist(
            playlist_id,
            name,
            selected,
            interval,
            _datetime(now),
            _datetime(now),
            description=desc,
            image_duration_seconds=img_duration,
            video_repeat_policy=v_policy,
            transition_type=t_type,
            transition_duration_ms=t_duration,
            loop_playlist=loop_flag,
        )

    def delete(self, playlist_id: int) -> None:
        self.library.initialize()
        with self.library._connection() as connection:
            if not connection.execute(
                "DELETE FROM playlists WHERE id = ?", (playlist_id,)
            ).rowcount:
                raise KeyError(playlist_id)
        for key in [k for k in self._shuffle_seen if k[0] == playlist_id]:
            self._shuffle_seen.pop(key, None)

    def rename(self, playlist_id: int, name: str) -> Playlist:
        name = name.strip() if isinstance(name, str) else ""
        if not name:
            raise ValueError("playlist name is required")
        self._update(playlist_id, "name", name)
        return self.get(playlist_id)

    def configure(
        self,
        playlist_id: int,
        *,
        mode: PlaylistMode | str,
        interval_seconds: int | None,
        description: str | None = None,
        image_duration_seconds: int | None = None,
        video_repeat_policy: VideoRepeatPolicy | str | None = None,
        transition_type: TransitionType | str | None = None,
        transition_duration_ms: int | None = None,
        loop_playlist: bool | None = None,
    ) -> Playlist:
        return self.update(
            playlist_id,
            mode=mode,
            interval_seconds=interval_seconds,
            description=description,
            image_duration_seconds=image_duration_seconds,
            video_repeat_policy=video_repeat_policy,
            transition_type=transition_type,
            transition_duration_ms=transition_duration_ms,
            loop_playlist=loop_playlist,
        )

    def update(
        self,
        playlist_id: int,
        *,
        name: str | None = None,
        description: str | None = None,
        mode: PlaylistMode | str | None = None,
        interval_seconds: int | None | object = ...,
        image_duration_seconds: int | None = None,
        video_repeat_policy: VideoRepeatPolicy | str | None = None,
        transition_type: TransitionType | str | None = None,
        transition_duration_ms: int | None = None,
        loop_playlist: bool | None = None,
    ) -> Playlist:
        self.library.initialize()
        existing = self.get(playlist_id)
        updates: dict[str, Any] = {}
        if name is not None:
            cleaned = name.strip() if isinstance(name, str) else ""
            if not cleaned:
                raise ValueError("playlist name is required")
            updates["name"] = cleaned
        if description is not None:
            updates["description"] = description.strip() if isinstance(description, str) else ""
        if mode is not None:
            updates["mode"] = self._mode(mode).value
        if interval_seconds is not ...:
            updates["interval_seconds"] = self._interval(interval_seconds)
        if image_duration_seconds is not None:
            updates["image_duration_seconds"] = self._image_duration(image_duration_seconds)
        if video_repeat_policy is not None:
            updates["video_repeat_policy"] = self._video_repeat_policy(video_repeat_policy).value
        if transition_type is not None:
            updates["transition_type"] = self._transition_type(transition_type).value
        if transition_duration_ms is not None:
            updates["transition_duration_ms"] = self._transition_duration(transition_duration_ms)
        if loop_playlist is not None:
            updates["loop_playlist"] = int(bool(loop_playlist))
        if not updates:
            return existing
        updates["updated_at"] = _now()
        assignments = ", ".join(f"{col} = ?" for col in updates)
        params = [*updates.values(), playlist_id]
        with self.library._connection() as connection:
            if not connection.execute(
                f"UPDATE playlists SET {assignments} WHERE id = ?", params
            ).rowcount:
                raise KeyError(playlist_id)
        return self.get(playlist_id)

    def get(self, playlist_id: int) -> Playlist:
        self.library.initialize()
        with self.library._connection() as connection:
            row = connection.execute(
                "SELECT * FROM playlists WHERE id = ?", (playlist_id,)
            ).fetchone()
        if row is None:
            raise KeyError(playlist_id)
        return self._playlist(row)

    def list(self) -> list[Playlist]:
        self.library.initialize()
        with self.library._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM playlists ORDER BY name COLLATE NOCASE"
            ).fetchall()
        return [self._playlist(row) for row in rows]

    def summary(self, playlist_id: int) -> dict[str, Any]:
        playlist = self.get(playlist_id)
        all_items = self.items(playlist_id, include_missing=True)
        available = [item for item in all_items if not item.missing]
        images = sum(1 for item in available if item.media_type == MediaType.IMAGE)
        videos = sum(1 for item in available if item.media_type == MediaType.VIDEO)
        missing = len(all_items) - len(available)
        return {
            "id": playlist.id,
            "name": playlist.name,
            "description": playlist.description,
            "mode": playlist.mode.value,
            "interval_seconds": playlist.interval_seconds,
            "image_duration_seconds": playlist.image_duration_seconds,
            "video_repeat_policy": playlist.video_repeat_policy.value,
            "transition_type": playlist.transition_type.value,
            "transition_duration_ms": playlist.transition_duration_ms,
            "loop_playlist": playlist.loop_playlist,
            "total_count": len(all_items),
            "available_count": len(available),
            "image_count": images,
            "video_count": videos,
            "missing_count": missing,
        }

    def add(self, playlist_id: int, wallpaper_id: int, *, weight: float = 1.0) -> None:
        if weight <= 0:
            raise ValueError("weight must be positive")
        self.get(playlist_id)
        if self.library.get(wallpaper_id) is None:
            raise KeyError(wallpaper_id)
        with self.library._connection() as connection:
            position = connection.execute(
                "SELECT COALESCE(MAX(position), -1) + 1 FROM playlist_items WHERE playlist_id = ?",
                (playlist_id,),
            ).fetchone()[0]
            connection.execute("""
                INSERT INTO playlist_items(playlist_id, wallpaper_id, position, weight)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(playlist_id, wallpaper_id)
                DO UPDATE SET weight=excluded.weight
            """, (playlist_id, wallpaper_id, position, float(weight)))
            self._touch(connection, playlist_id)

    def add_many(
        self,
        playlist_id: int,
        wallpaper_ids: Iterable[int],
        *,
        weight: float = 1.0,
    ) -> int:
        if weight <= 0:
            raise ValueError("weight must be positive")
        self.get(playlist_id)
        unique_ids = list(dict.fromkeys(int(wid) for wid in wallpaper_ids))
        for wid in unique_ids:
            if self.library.get(wid) is None:
                raise KeyError(wid)
        added = 0
        with self.library._connection() as connection:
            position = connection.execute(
                "SELECT COALESCE(MAX(position), -1) + 1 FROM playlist_items WHERE playlist_id = ?",
                (playlist_id,),
            ).fetchone()[0]
            for wid in unique_ids:
                existing = connection.execute(
                    "SELECT 1 FROM playlist_items WHERE playlist_id = ? AND wallpaper_id = ?",
                    (playlist_id, wid),
                ).fetchone()
                connection.execute("""
                    INSERT INTO playlist_items(playlist_id, wallpaper_id, position, weight)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(playlist_id, wallpaper_id)
                    DO UPDATE SET weight=excluded.weight
                """, (playlist_id, wid, position, float(weight)))
                if existing is None:
                    position += 1
                    added += 1
            if unique_ids:
                self._touch(connection, playlist_id)
        return added

    def remove(self, playlist_id: int, wallpaper_id: int) -> None:
        self.get(playlist_id)
        with self.library._connection() as connection:
            if not connection.execute(
                "DELETE FROM playlist_items WHERE playlist_id = ? AND wallpaper_id = ?",
                (playlist_id, wallpaper_id),
            ).rowcount:
                raise KeyError(wallpaper_id)
            self._compact(connection, playlist_id)
            self._touch(connection, playlist_id)
        for key in [k for k in self._shuffle_seen if k[0] == playlist_id]:
            self._shuffle_seen[key].discard(wallpaper_id)

    def reorder(self, playlist_id: int, wallpaper_ids: list[int]) -> None:
        current = [item.id for item in self.items(playlist_id, include_missing=True)]
        if len(wallpaper_ids) != len(set(wallpaper_ids)) or set(wallpaper_ids) != set(current):
            raise ValueError("reorder must contain every playlist item exactly once")
        with self.library._connection() as connection:
            for position, wallpaper_id in enumerate(wallpaper_ids):
                connection.execute(
                    "UPDATE playlist_items SET position = ? WHERE playlist_id = ? AND wallpaper_id = ?",
                    (position, playlist_id, wallpaper_id),
                )
            self._touch(connection, playlist_id)

    def move_item(self, playlist_id: int, wallpaper_id: int, new_index: int) -> list[int]:
        ids = [item.id for item in self.items(playlist_id, include_missing=True)]
        if wallpaper_id not in ids:
            raise KeyError(wallpaper_id)
        ids.remove(wallpaper_id)
        bounded = max(0, min(int(new_index), len(ids)))
        ids.insert(bounded, wallpaper_id)
        self.reorder(playlist_id, ids)
        return ids

    def items(self, playlist_id: int, *, include_missing: bool = False) -> list[Wallpaper]:
        self.get(playlist_id)
        missing_clause = "" if include_missing else "AND w.missing = 0"
        with self.library._connection() as connection:
            rows = connection.execute(f"""
                SELECT w.* FROM playlist_items pi
                JOIN wallpapers w ON w.id = pi.wallpaper_id
                WHERE pi.playlist_id = ? {missing_clause}
                ORDER BY pi.position
            """, (playlist_id,)).fetchall()
        return [self.library._wallpaper(row) for row in rows]

    def resolve_rotation_items(
        self,
        scope: RotationScope | str,
        *,
        playlist_id: int | None = None,
        categories: Iterable[str] | None = None,
    ) -> list[Wallpaper]:
        selected = scope if isinstance(scope, RotationScope) else RotationScope(str(scope))
        if selected == RotationScope.PLAYLIST:
            if playlist_id is None:
                raise ValueError("playlist_id is required for playlist rotation scope")
            return self.items(playlist_id, include_missing=False)
        all_items = self.library.list(include_missing=False)
        if selected == RotationScope.ALL_IMAGES:
            return [w for w in all_items if w.media_type == MediaType.IMAGE]
        if selected == RotationScope.ALL_VIDEOS:
            return [w for w in all_items if w.media_type == MediaType.VIDEO]
        if selected == RotationScope.FAVORITES:
            return [w for w in all_items if w.favorite]
        if selected == RotationScope.CATEGORIES:
            wanted = {c.strip().casefold() for c in (categories or ()) if c and c.strip()}
            if not wanted:
                return all_items
            with self.library._connection() as connection:
                rows = connection.execute(
                    """
                    SELECT DISTINCT w.* FROM wallpapers w
                    JOIN wallpaper_tags wt ON wt.wallpaper_id = w.id
                    JOIN tags t ON t.id = wt.tag_id
                    WHERE w.missing = 0 AND lower(t.name) IN ({})
                    """.format(",".join("?" for _ in wanted)),
                    tuple(sorted(wanted)),
                ).fetchall()
            return [self.library._wallpaper(row) for row in rows]
        return all_items

    def reset_cycle(self, playlist_id: int | str, *, output: str | None = None) -> None:
        self._shuffle_seen.pop((playlist_id, output), None)

    def next(
        self,
        playlist_id: int,
        *,
        current_id: int | None = None,
        output: str | None = None,
        recent_count: int = 5,
    ) -> Wallpaper | None:
        playlist = self.get(playlist_id)
        items = self.items(playlist_id)
        if not items:
            return None
        return self.pick_next(
            items,
            playlist.mode,
            current_id=current_id,
            output=output,
            playlist_id=playlist_id,
            recent_count=recent_count,
            loop_playlist=playlist.loop_playlist,
        )

    def pick_next(
        self,
        items: list[Wallpaper],
        mode: PlaylistMode | str,
        *,
        current_id: int | None = None,
        output: str | None = None,
        playlist_id: int | str | None = None,
        recent_count: int = 5,
        loop_playlist: bool = True,
    ) -> Wallpaper | None:
        if not items:
            return None
        selected_mode = self._mode(mode)
        if selected_mode == PlaylistMode.SEQUENTIAL:
            ids = [item.id for item in items]
            if current_id in ids:
                index = ids.index(current_id) + 1
                if index >= len(items) and not loop_playlist:
                    return None
                return items[index % len(items)]
            return items[0]
        if selected_mode == PlaylistMode.SHUFFLE:
            key = (playlist_id if playlist_id is not None else "global", output)
            seen = self._shuffle_seen.setdefault(key, set())
            valid_ids = {item.id for item in items}
            seen.intersection_update(valid_ids)
            if current_id is not None and current_id in valid_ids:
                seen.add(current_id)
            remaining = [item for item in items if item.id not in seen]
            if not remaining:
                if not loop_playlist:
                    return None
                seen.clear()
                remaining = [item for item in items if item.id != current_id] or list(items)
            choice = self.rng.choice(remaining)
            seen.add(choice.id)
            return choice
        return self._smart(
            playlist_id if isinstance(playlist_id, int) else None,
            items,
            current_id=current_id,
            output=output,
            recent_count=recent_count,
        )

    def _smart(self, playlist_id, items, *, current_id=None, output, recent_count):
        recent = set()
        if recent_count > 0:
            query = "SELECT wallpaper_id FROM history WHERE wallpaper_id IS NOT NULL"
            parameters: list[Any] = []
            if output is not None:
                query += " AND output = ?"
                parameters.append(output)
            query += " ORDER BY started_at DESC LIMIT ?"
            parameters.append(recent_count)
            with self.library._connection() as connection:
                recent = {row[0] for row in connection.execute(query, parameters)}
        eligible = [item for item in items if item.id not in recent]
        if not eligible:
            eligible = [item for item in items if item.id != current_id] or items
        item_weights: dict[int, float] = {}
        if playlist_id is not None:
            with self.library._connection() as connection:
                item_weights = {
                    row[0]: row[1] for row in connection.execute(
                        "SELECT wallpaper_id, weight FROM playlist_items WHERE playlist_id = ?",
                        (playlist_id,),
                    )
                }
        weights = []
        for item in eligible:
            base = item_weights.get(item.id, 1.0)
            favorite_bonus = 2.0 if item.favorite else 1.0
            rare_bonus = 1.0 + 1.0 / (1 + item.usage_count)
            weights.append(base * favorite_bonus * rare_bonus)
        return self.rng.choices(eligible, weights=weights, k=1)[0]

    def next_deadline(self, playlist_id: int, now: datetime | None = None) -> datetime | None:
        playlist = self.get(playlist_id)
        interval = playlist.interval_seconds or playlist.image_duration_seconds
        return (now or datetime.now(timezone.utc)) + timedelta(seconds=interval) if interval else None

    @staticmethod
    def should_advance(event: str) -> bool:
        return event in SCHEDULE_EVENTS

    def _update(self, playlist_id, field, value):
        self.library.initialize()
        if field != "name":
            raise ValueError("unsupported playlist field")
        with self.library._connection() as connection:
            if not connection.execute(
                f"UPDATE playlists SET {field} = ?, updated_at = ? WHERE id = ?",
                (value, _now(), playlist_id),
            ).rowcount:
                raise KeyError(playlist_id)

    @staticmethod
    def _mode(mode):
        try:
            return mode if isinstance(mode, PlaylistMode) else PlaylistMode(mode)
        except ValueError as error:
            raise ValueError("invalid playlist mode") from error

    @staticmethod
    def _interval(value):
        if value is not None and value not in INTERVALS:
            raise ValueError("invalid playlist interval")
        return value

    @staticmethod
    def _image_duration(value):
        if isinstance(value, bool):
            raise ValueError("invalid image duration")
        try:
            seconds = int(value)
        except (TypeError, ValueError) as error:
            raise ValueError("invalid image duration") from error
        if seconds < MIN_IMAGE_DURATION_SECONDS or seconds > MAX_IMAGE_DURATION_SECONDS:
            raise ValueError(
                f"image duration must be between {MIN_IMAGE_DURATION_SECONDS} and {MAX_IMAGE_DURATION_SECONDS} seconds"
            )
        return seconds

    @staticmethod
    def _video_repeat_policy(value):
        try:
            return value if isinstance(value, VideoRepeatPolicy) else VideoRepeatPolicy(str(value))
        except ValueError as error:
            raise ValueError("invalid video repeat policy") from error

    @staticmethod
    def _transition_type(value):
        try:
            return value if isinstance(value, TransitionType) else TransitionType(str(value))
        except ValueError as error:
            raise ValueError("invalid transition type") from error

    @staticmethod
    def _transition_duration(value):
        try:
            ms = int(value)
        except (TypeError, ValueError) as error:
            raise ValueError("invalid transition duration") from error
        if ms < 0 or ms > 3000:
            raise ValueError("transition duration must be between 0 and 3000 ms")
        return ms

    @staticmethod
    def _touch(connection, playlist_id):
        connection.execute(
            "UPDATE playlists SET updated_at = ? WHERE id = ?", (_now(), playlist_id)
        )

    @staticmethod
    def _compact(connection, playlist_id):
        rows = connection.execute(
            "SELECT wallpaper_id FROM playlist_items WHERE playlist_id = ? ORDER BY position",
            (playlist_id,),
        ).fetchall()
        for position, row in enumerate(rows):
            connection.execute(
                "UPDATE playlist_items SET position = ? WHERE playlist_id = ? AND wallpaper_id = ?",
                (position, playlist_id, row[0]),
            )

    @staticmethod
    def _playlist(row):
        keys = set(row.keys())
        return Playlist(
            row["id"],
            row["name"],
            PlaylistMode(row["mode"]),
            row["interval_seconds"],
            _datetime(row["created_at"]),
            _datetime(row["updated_at"]),
            description=row["description"] if "description" in keys and row["description"] is not None else "",
            image_duration_seconds=(
                int(row["image_duration_seconds"])
                if (
                    "image_duration_seconds" in keys
                    and row["image_duration_seconds"] is not None
                    and MIN_IMAGE_DURATION_SECONDS <= int(row["image_duration_seconds"]) <= MAX_IMAGE_DURATION_SECONDS
                )
                else DEFAULT_IMAGE_DURATION_SECONDS
            ),
            video_repeat_policy=(
                VideoRepeatPolicy(row["video_repeat_policy"])
                if "video_repeat_policy" in keys and row["video_repeat_policy"] in {p.value for p in VideoRepeatPolicy}
                else VideoRepeatPolicy.AUTO
            ),
            transition_type=(
                TransitionType(row["transition_type"])
                if "transition_type" in keys and row["transition_type"] in {t.value for t in TransitionType}
                else TransitionType.FADE
            ),
            transition_duration_ms=(
                int(row["transition_duration_ms"])
                if "transition_duration_ms" in keys and row["transition_duration_ms"] is not None
                else 500
            ),
            loop_playlist=(
                bool(row["loop_playlist"])
                if "loop_playlist" in keys and row["loop_playlist"] is not None
                else True
            ),
        )
