"""Official YouTube URL recognition and public oEmbed metadata."""

from __future__ import annotations

from dataclasses import dataclass
import json
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen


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
        video_id = youtube_video_id(uri)
        if video_id is None:
            raise ValueError("Collez une URL de vidéo YouTube reconnue.")
        canonical_url = f"https://www.youtube.com/watch?v={video_id}"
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
