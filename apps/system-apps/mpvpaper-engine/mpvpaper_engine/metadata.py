"""Media metadata, bounded fingerprints and lazy static thumbnails."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile
from typing import Any, Callable

from .models import MediaType


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".avif", ".bmp"}
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v"}
MEDIA_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS
HASH_CHUNK_SIZE = 1024 * 1024
PROBE_TIMEOUT = 12.0
THUMBNAIL_TIMEOUT = 30.0


class MetadataError(RuntimeError):
    pass


@dataclass(slots=True)
class MediaMetadata:
    media_type: MediaType
    duration: float | None
    width: int | None
    height: int | None
    fps: float | None
    video_codec: str | None
    audio_codec: str | None
    bitrate: int | None
    container: str | None = None
    codec_tag: str | None = None
    codec_profile: str | None = None
    codec_level: int | None = None
    pixel_format: str | None = None
    bit_depth: int | None = None
    chroma_subsampling: str | None = None
    sample_aspect_ratio: str | None = None
    display_aspect_ratio: str | None = None
    color_range: str | None = None
    color_space: str | None = None
    color_transfer: str | None = None
    color_primaries: str | None = None
    stream_count: int = 0
    video_stream_present: bool | None = None
    audio_channels: int | None = None
    audio_sample_rate: int | None = None
    has_alpha: bool | None = None
    is_hdr: bool | None = None


def media_type_for_path(path: Path) -> MediaType:
    suffix = Path(path).suffix.casefold()
    if suffix in IMAGE_EXTENSIONS:
        return MediaType.IMAGE
    if suffix in VIDEO_EXTENSIONS:
        return MediaType.VIDEO
    raise ValueError("unsupported media type")


def _number(value, converter=float):
    try:
        return converter(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _fps(value: Any) -> float | None:
    if not isinstance(value, str):
        return _number(value)
    if "/" in value:
        numerator, denominator = value.split("/", 1)
        top, bottom = _number(numerator), _number(denominator)
        return top / bottom if top is not None and bottom not in {None, 0} else None
    return _number(value)


def _cache_path(path: Path) -> Path:
    from .paths import EnginePaths
    key = hashlib.sha256(str(path).encode()).hexdigest()
    return EnginePaths.from_environment().cache_home / "media-analysis" / f"{key}.json"


def _metadata_from_json(data: dict[str, Any], media_type: MediaType) -> MediaMetadata:
    streams = data.get("streams") if isinstance(data.get("streams"), list) else []
    video = next((item for item in streams if isinstance(item, dict) and item.get("codec_type") == "video"), {})
    audio = next((item for item in streams if isinstance(item, dict) and item.get("codec_type") == "audio"), {})
    fmt = data.get("format") if isinstance(data.get("format"), dict) else {}
    pixel_format = video.get("pix_fmt") if isinstance(video.get("pix_fmt"), str) else None
    bits = _number(video.get("bits_per_raw_sample"), int) or _number(video.get("bits_per_sample"), int)
    if bits is None and pixel_format:
        match = re.search(r"p(\d+)(?:le|be)?$", pixel_format)
        if match:
            bits = int(match.group(1))
        elif pixel_format.endswith("p") and any(chroma in pixel_format for chroma in ("420", "422", "444")):
            bits = 8
    transfer = video.get("color_transfer")
    side_data = video.get("side_data_list") if isinstance(video.get("side_data_list"), list) else []
    hdr_side_data = any(
        isinstance(item, dict) and any(
            marker in str(item.get("side_data_type", "")).casefold()
            for marker in ("mastering display", "content light")
        ) for item in side_data
    )
    hdr_transfer = isinstance(transfer, str) and transfer.casefold() in {"smpte2084", "arib-std-b67"}
    return MediaMetadata(
        media_type=media_type,
        duration=None if media_type == MediaType.IMAGE else _number(fmt.get("duration")),
        width=_number(video.get("width"), int), height=_number(video.get("height"), int),
        fps=_fps(video.get("avg_frame_rate") or video.get("r_frame_rate")),
        video_codec=video.get("codec_name") if isinstance(video.get("codec_name"), str) else None,
        audio_codec=audio.get("codec_name") if isinstance(audio.get("codec_name"), str) else None,
        bitrate=_number(fmt.get("bit_rate"), int),
        container=fmt.get("format_name") if isinstance(fmt.get("format_name"), str) else None,
        codec_tag=video.get("codec_tag_string") if isinstance(video.get("codec_tag_string"), str) else None,
        codec_profile=video.get("profile") if isinstance(video.get("profile"), str) else None,
        codec_level=_number(video.get("level"), int), pixel_format=pixel_format, bit_depth=bits,
        chroma_subsampling=("4:2:0" if pixel_format and "420" in pixel_format else "4:2:2" if pixel_format and "422" in pixel_format else "4:4:4" if pixel_format and "444" in pixel_format else None),
        sample_aspect_ratio=video.get("sample_aspect_ratio") if isinstance(video.get("sample_aspect_ratio"), str) else None,
        display_aspect_ratio=video.get("display_aspect_ratio") if isinstance(video.get("display_aspect_ratio"), str) else None,
        color_range=video.get("color_range") if isinstance(video.get("color_range"), str) else None,
        color_space=video.get("color_space") if isinstance(video.get("color_space"), str) else None,
        color_transfer=transfer if isinstance(transfer, str) else None,
        color_primaries=video.get("color_primaries") if isinstance(video.get("color_primaries"), str) else None,
        stream_count=len(streams), audio_channels=_number(audio.get("channels"), int),
        video_stream_present=bool(video),
        audio_sample_rate=_number(audio.get("sample_rate"), int),
        has_alpha=("a" in pixel_format.casefold()) if pixel_format else None,
        is_hdr=True if hdr_transfer or hdr_side_data else (False if isinstance(transfer, str) and transfer.casefold() in {"bt709", "smpte170m", "iec61966-2-1"} else None),
    )


def probe_media(path: Path, runner: Callable = subprocess.run) -> MediaMetadata:
    path = Path(path).expanduser().resolve()
    media_type = media_type_for_path(path)
    if not path.is_file():
        raise MetadataError(f"media does not exist: {path}")
    info = path.stat()
    cache_path = _cache_path(path)
    if runner is subprocess.run:
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if cached.get("size") == info.st_size and cached.get("mtime_ns") == info.st_mtime_ns:
                values = cached.get("metadata")
                if isinstance(values, dict):
                    values["media_type"] = MediaType(values["media_type"])
                    return MediaMetadata(**values)
        except (OSError, ValueError, TypeError, KeyError):
            pass
    command = [
        "ffprobe", "-v", "error", "-show_streams", "-show_format",
        "-of", "json", str(path),
    ]
    try:
        result = runner(
            command, capture_output=True, text=True,
            timeout=PROBE_TIMEOUT, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise MetadataError(str(error)) from error
    if result.returncode != 0:
        raise MetadataError(result.stderr.strip() or "ffprobe failed")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise MetadataError("ffprobe returned invalid JSON") from error
    metadata = _metadata_from_json(data, media_type)
    if runner is subprocess.run:
        temporary = None
        try:
            cache_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            values = {name: getattr(metadata, name) for name in metadata.__dataclass_fields__}
            values["media_type"] = metadata.media_type.value
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=cache_path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                json.dump({"size": info.st_size, "mtime_ns": info.st_mtime_ns, "metadata": values}, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temporary, 0o600)
            os.replace(temporary, cache_path)
        except OSError:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return metadata


def scan_fingerprint(path: Path) -> str:
    path = Path(path).expanduser().resolve()
    info = path.stat()
    payload = f"{path}\0{info.st_size}\0{info.st_mtime_ns}".encode()
    return hashlib.sha256(payload).hexdigest()


def content_signature(path: Path, chunk_size: int = HASH_CHUNK_SIZE) -> str:
    path = Path(path).expanduser().resolve()
    info = path.stat()
    digest = hashlib.sha256()
    digest.update(str(info.st_size).encode() + b"\0")
    with path.open("rb") as stream:
        digest.update(stream.read(chunk_size))
        if info.st_size > chunk_size:
            stream.seek(max(0, info.st_size - chunk_size))
            digest.update(stream.read(chunk_size))
    return f"{info.st_size}:{digest.hexdigest()}"


def thumbnail_destination(path: Path, thumbnail_dir: Path) -> Path:
    key = hashlib.sha256(str(Path(path).expanduser().resolve()).encode()).hexdigest()
    return Path(thumbnail_dir) / f"{key}.jpg"


def generate_thumbnail(
    path: Path,
    thumbnail_dir: Path,
    runner: Callable = subprocess.run,
) -> Path:
    path = Path(path).expanduser().resolve()
    media_type_for_path(path)
    destination = thumbnail_destination(path, thumbnail_dir)
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.stem}.new.jpg")
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        *( ["-ss", "2"] if path.suffix.casefold() in VIDEO_EXTENSIONS else [] ),
        "-i", str(path), "-frames:v", "1",
        "-vf", "scale=640:360:force_original_aspect_ratio=decrease",
        str(temporary),
    ]
    try:
        result = runner(
            command, capture_output=True, text=True,
            timeout=THUMBNAIL_TIMEOUT, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        temporary.unlink(missing_ok=True)
        raise MetadataError(str(error)) from error
    if result.returncode != 0 or not temporary.is_file() or not temporary.stat().st_size:
        temporary.unlink(missing_ok=True)
        raise MetadataError(result.stderr.strip() or "thumbnail generation failed")
    temporary.replace(destination)
    destination.chmod(0o600)
    return destination
