"""Official YouTube URL recognition and public oEmbed metadata."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
from urllib.parse import urlsplit
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

from mpvpaper_download import (
    _private_package_version, javascript_runtime, ytdlp_command_prefix,
)


YOUTUBE_HOSTS = {
    "youtube.com", "youtu.be", "youtube-nocookie.com",
}
THUMBNAIL_HOSTS = {"i.ytimg.com", "img.youtube.com"}
MAX_OEMBED_BYTES = 256 * 1024
MAX_THUMBNAIL_BYTES = 4 * 1024 * 1024


@dataclass(frozen=True)
class YouTubeVideoInfo:
    video_id: str
    url: str
    title: str
    channel: str | None
    channel_url: str | None
    thumbnail_url: str | None
    thumbnail_data: bytes | None
    thumbnail_error: str | None = None
    duration_seconds: int | None = None
    provider: str = "YouTube"


def youtube_video_id(uri: str) -> str | None:
    if not isinstance(uri, str):
        return None
    try:
        parsed = urlsplit(uri.strip())
    except ValueError:
        return None
    hostname = (parsed.hostname or "").casefold().rstrip(".")
    if (
        parsed.scheme.casefold() not in {"http", "https"}
        or not _is_youtube_host(hostname)
    ):
        return None
    if hostname == "youtu.be":
        candidate = parsed.path.strip("/").split("/", 1)[0]
    elif parsed.path == "/watch":
        candidate = parse_qs(parsed.query).get("v", [""])[0]
    else:
        parts = [part for part in parsed.path.split("/") if part]
        candidate = parts[1] if len(parts) == 2 and parts[0] in {
            "embed", "shorts", "live",
        } else ""
    if len(candidate) != 11 or not all(
        character.isascii() and (character.isalnum() or character in "_-")
        for character in candidate
    ):
        return None
    return candidate


def is_youtube_url(uri: str) -> bool:
    if not isinstance(uri, str):
        return False
    try:
        parsed = urlsplit(uri.strip())
    except ValueError:
        return False
    return (
        parsed.scheme.casefold() in {"http", "https"}
        and _is_youtube_host((parsed.hostname or "").casefold().rstrip("."))
    )


def _is_youtube_host(hostname: str) -> bool:
    return (
        hostname in YOUTUBE_HOSTS
        or hostname.endswith(".youtube.com")
        or hostname.endswith(".youtube-nocookie.com")
    )


class YouTubeProvider:
    def fetch(self, uri: str) -> YouTubeVideoInfo:
        try:
            parsed = urlsplit(uri.strip())
        except (AttributeError, ValueError) as error:
            raise ValueError("Collez une URL HTTP(S) valide.") from error
        if (
            parsed.scheme.casefold() not in {"http", "https"} or not parsed.hostname
            or parsed.username or parsed.password
        ):
            raise ValueError("Collez une URL HTTP(S) valide.")
        video_id = youtube_video_id(uri) or ""
        canonical_url = (
            f"https://www.youtube.com/watch?v={video_id}"
            if video_id else uri.strip()
        )
        provider = ("YouTube" if video_id else (parsed.hostname or "source").removeprefix("www."))
        try:
            return self._fetch_ytdlp(canonical_url, video_id, provider)
        except (OSError, ValueError, subprocess.SubprocessError, json.JSONDecodeError) as error:
            if video_id:
                try:
                    return self._fetch_oembed(canonical_url, video_id)
                except (OSError, ValueError, json.JSONDecodeError) as fallback_error:
                    raise ValueError(
                        f"Métadonnées indisponibles via yt-dlp et oEmbed : {fallback_error}"
                    ) from error
            suffix = Path(parsed.path).suffix.casefold()
            if suffix in {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v"}:
                title = Path(parsed.path).stem.strip() or "Vidéo"
                return YouTubeVideoInfo(
                    "", canonical_url, title, None, None, None, None,
                    str(error), None, provider,
                )
            raise ValueError(f"Impossible de lire les métadonnées de cette URL : {error}") from error

    @staticmethod
    def _fetch_ytdlp(uri: str, video_id: str, provider: str) -> YouTubeVideoInfo:
        command = ytdlp_command_prefix()
        if not command:
            raise ValueError("L’environnement yt-dlp privé de MPVpaper Engine est indisponible.")
        if not _private_package_version("yt-dlp-ejs"):
            raise ValueError("Le composant yt-dlp-ejs manque dans l’environnement privé.")
        runtime, runtime_path = javascript_runtime()
        if not runtime:
            raise ValueError("Deno 2.3+ ou Node.js 22+ est requis pour l’analyse yt-dlp.")
        result = subprocess.run(
            [*command, "--ignore-config", "--js-runtimes", f"{runtime}:{runtime_path}",
             "--no-playlist", "--skip-download", "--dump-single-json", uri],
            capture_output=True, text=True, timeout=30, check=False,
        )
        if result.returncode:
            raise ValueError((result.stderr or result.stdout or "yt-dlp a refusé cette URL.")[-1200:])
        data = json.loads(result.stdout)
        if not isinstance(data, dict):
            raise ValueError("yt-dlp n’a pas renvoyé de métadonnées vidéo.")
        if data.get("_type") in {"playlist", "multi_video"}:
            entries = data.get("entries")
            data = next((item for item in entries or () if isinstance(item, dict)), None)
            if data is None:
                raise ValueError("Aucune vidéo accessible dans cette playlist.")
        title = data.get("title")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Le fournisseur n’a pas renvoyé de titre vidéo.")
        thumbnail_url = data.get("thumbnail")
        thumbnails = data.get("thumbnails")
        if isinstance(thumbnails, list):
            thumbnail_url = next((item.get("url") for item in reversed(thumbnails)
                                  if isinstance(item, dict) and item.get("url")), thumbnail_url)
        thumbnail_data, thumbnail_error = _fetch_thumbnail(thumbnail_url)
        duration = data.get("duration")
        try:
            duration = max(0, int(float(duration))) if duration is not None else None
        except (TypeError, ValueError, OverflowError):
            duration = None
        return YouTubeVideoInfo(
            video_id, str(data.get("webpage_url") or uri), title.strip()[:500],
            _optional_text(data.get("uploader") or data.get("channel") or data.get("creator")),
            _optional_text(data.get("uploader_url") or data.get("channel_url")),
            thumbnail_url if isinstance(thumbnail_url, str) else None,
            thumbnail_data, thumbnail_error, duration,
            _optional_text(data.get("extractor_key") or provider) or provider,
        )

    def _fetch_oembed(self, canonical_url: str, video_id: str) -> YouTubeVideoInfo:
        oembed_url = "https://www.youtube.com/oembed?" + urlencode({
            "url": canonical_url,
            "format": "json",
        })
        request = Request(
            oembed_url,
            headers={"User-Agent": "MPVpaperEngine/2"},
        )
        with urlopen(request, timeout=10) as response:
            payload = response.read(MAX_OEMBED_BYTES + 1)
        if len(payload) > MAX_OEMBED_BYTES:
            raise ValueError("Les métadonnées YouTube dépassent la taille autorisée.")
        try:
            data = json.loads(payload)
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise ValueError("YouTube a renvoyé des métadonnées invalides.") from error
        if not isinstance(data, dict) or not isinstance(data.get("title"), str):
            raise ValueError("Les informations publiques de cette vidéo sont indisponibles.")

        channel = data.get("author_name")
        channel_url = data.get("author_url")
        if not isinstance(channel, str) or not channel.strip():
            channel = None
        if not isinstance(channel_url, str) or not channel_url.startswith("https://"):
            channel_url = None

        thumbnail_url = data.get("thumbnail_url")
        if not isinstance(thumbnail_url, str):
            thumbnail_url = None
        thumbnail_data = None
        thumbnail_error = None
        if thumbnail_url:
            parsed_thumbnail = urlsplit(thumbnail_url)
            if (
                parsed_thumbnail.scheme != "https"
                or (parsed_thumbnail.hostname or "").casefold() not in THUMBNAIL_HOSTS
            ):
                thumbnail_error = "L’adresse de la miniature renvoyée par YouTube a été refusée."
            else:
                try:
                    with urlopen(
                        Request(thumbnail_url, headers={"User-Agent": "MPVpaperEngine/2"}),
                        timeout=10,
                    ) as response:
                        thumbnail_data = response.read(MAX_THUMBNAIL_BYTES + 1)
                    if len(thumbnail_data) > MAX_THUMBNAIL_BYTES:
                        thumbnail_data = None
                        thumbnail_error = "La miniature dépasse la taille autorisée."
                except (OSError, ValueError) as error:
                    thumbnail_error = f"Miniature indisponible : {error}"

        return YouTubeVideoInfo(
            video_id=video_id,
            url=canonical_url,
            title=data["title"].strip()[:500] or f"YouTube {video_id}",
            channel=channel.strip()[:500] if channel else None,
            channel_url=channel_url,
            thumbnail_url=thumbnail_url,
            thumbnail_data=thumbnail_data,
            thumbnail_error=thumbnail_error,
        )


def _optional_text(value):
    return value.strip()[:500] if isinstance(value, str) and value.strip() else None


def _fetch_thumbnail(uri):
    if not isinstance(uri, str) or not uri:
        return None, None
    parsed = urlsplit(uri)
    if parsed.scheme.casefold() != "https" or not parsed.hostname or parsed.username or parsed.password:
        return None, "L’adresse HTTPS de la miniature est invalide."
    try:
        with urlopen(Request(uri, headers={"User-Agent": "MPVpaperEngine/2"}), timeout=10) as response:
            data = response.read(MAX_THUMBNAIL_BYTES + 1)
        if len(data) > MAX_THUMBNAIL_BYTES:
            return None, "La miniature dépasse la taille autorisée."
        return data, None
    except (OSError, ValueError) as error:
        return None, f"Miniature indisponible : {error}"
