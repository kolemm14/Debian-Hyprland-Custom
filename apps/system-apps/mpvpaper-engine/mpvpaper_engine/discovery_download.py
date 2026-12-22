"""Downloads selected Discover pages into the local wallpaper library."""

from __future__ import annotations

from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import locale
import threading
import time
from typing import Callable
from urllib.parse import urljoin, urlparse
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from mpvpaper_download import (
    DownloadOutcome,
    IMAGE_EXTENSIONS,
    MEDIA_EXTENSIONS,
    VIDEO_EXTENSIONS,
    adapt_image_to_height,
    detect_hardware_profile,
    downloader_diagnostics,
    adapt_video_to_height,
    media_dimensions,
    force_steam_workshop_download,
    parse_ytdlp_progress,
    requested_height,
    steam_workshop_id,
    youtube_download_command,
)
from .youtube_provider import is_youtube_url


MAX_PAGE_BYTES = 4 * 1024 * 1024
MAX_MEDIA_BYTES = 8 * 1024 * 1024 * 1024


class DownloadCancelled(Exception):
    """Raised after a user cancels a streamed media download."""

_CATEGORY_TRANSLATIONS = {
    "anime": {"fr": "Anime", "en": "Anime"},
    "games": {"fr": "Jeux", "en": "Games"},
    "nature": {"fr": "Nature", "en": "Nature"},
    "city": {"fr": "Ville", "en": "City"},
    "space": {"fr": "Espace", "en": "Space"},
}


def localized_category_directory(category: str, language: str | None = None) -> str:
    """Map catalog labels to a safe folder name in the user's active language."""
    language = (language or _system_language()).split("_")[0].split("-")[0].lower()
    language = "fr" if language == "fr" else "en"
    token = re.sub(r"[^a-z]", "", str(category).casefold().translate(
        str.maketrans("éèêëàâäîïôöùûüç", "eeeeaaaiioouuuc")
    ))
    canonical = {
        "anime": "anime", "jeux": "games", "games": "games", "game": "games",
        "nature": "nature", "ville": "city", "city": "city", "urban": "city",
        "espace": "space", "space": "space",
    }.get(token)
    if canonical is None:
        canonical = "games" if token in {"gaming", "videogames"} else None
    if canonical is None:
        canonical = "nature" if token in {"paysage", "landscape"} else None
    if canonical is None:
        return "Autres" if language == "fr" else "Other"
    return _CATEGORY_TRANSLATIONS[canonical][language]


def _system_language() -> str:
    for value in (os.environ.get("LC_ALL"), os.environ.get("LC_MESSAGES"),
                  os.environ.get("LANGUAGE"), os.environ.get("LANG")):
        if value:
            return value.split(":", 1)[0].split(".", 1)[0].split("@", 1)[0]
    try:
        return locale.getlocale()[0] or "en"
    except (ValueError, TypeError):
        return "en"


class _MediaLinks(HTMLParser):
    CREATOR_META_KEYS = {
        "author", "article:author", "og:video:author", "twitter:creator",
        "creator", "dc.creator", "parsely-author",
    }
    LIKE_META_KEYS = {
        "like_count", "likes_count", "likes", "og:like_count",
        "twitter:like_count", "article:likes", "interaction:likes",
    }

    def __init__(self):
        super().__init__()
        self.links: list[str] = []
        self.preferred_links: list[str] = []
        self.creator: str | None = None
        self.like_count: int | None = None
        self._jsonld: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "meta":
            key = (values.get("property") or values.get("name") or "").casefold()
            content = (values.get("content") or "").strip()
            if key in self.CREATOR_META_KEYS and content and self.creator is None:
                self.creator = content[:500]
            elif key in self.LIKE_META_KEYS and self.like_count is None:
                self.like_count = _parse_like_count(content)
        elif tag == "script" and "ld+json" in (values.get("type") or "").casefold():
            self._jsonld = []

        candidates = []
        preferred = False
        if tag == "a":
            candidates.append(values.get("href", ""))
        elif tag == "meta":
            key = (values.get("property") or values.get("name") or "").casefold()
            if key in {
                "og:video", "og:video:url", "og:video:secure_url", "twitter:player:stream",
                "og:image", "og:image:url", "twitter:image", "twitter:image:src",
            }:
                candidates.append(values.get("content", ""))
                preferred = True
        elif tag == "link":
            rel = {item.casefold() for item in (values.get("rel") or "").split()}
            if "preload" in rel and (values.get("as") or "").casefold() in {"image", "video"}:
                candidates.append(values.get("href", ""))
                preferred = True
        elif tag in {"img", "source", "video"}:
            candidates.extend((values.get("src", ""), values.get("data-src", "")))
            candidates.extend(
                value.strip().split(" ", 1)[0]
                for value in values.get("srcset", "").split(",") if value.strip()
            )
            if tag in {"source", "video"}:
                preferred = True
        for value in candidates:
            if not isinstance(value, str) or not value:
                continue
            path = urlparse(value).path.casefold()
            if "/dl/" in path or Path(path).suffix in MEDIA_EXTENSIONS:
                (self.preferred_links if preferred else self.links).append(value)

    def handle_data(self, data):
        if self._jsonld is not None:
            self._jsonld.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._jsonld is not None:
            try:
                self._read_jsonld(json.loads("".join(self._jsonld)))
            except json.JSONDecodeError:
                pass
            self._jsonld = None

    def _read_jsonld(self, value):
        if isinstance(value, list):
            for entry in value:
                self._read_jsonld(entry)
            return
        if not isinstance(value, dict):
            return

        if self.creator is None:
            for key in ("author", "creator"):
                name = _creator_name(value.get(key))
                if name:
                    self.creator = name
                    break

        statistics = value.get("interactionStatistic", ())
        if isinstance(statistics, dict):
            statistics = (statistics,)
        if self.like_count is None and isinstance(statistics, (list, tuple)):
            for statistic in statistics:
                if not isinstance(statistic, dict):
                    continue
                action = statistic.get("interactionType")
                action_types = (
                    [action.get("@type", ""), action.get("@id", "")]
                    if isinstance(action, dict) else [action or ""]
                )
                if any("likeaction" in str(item).casefold() for item in action_types):
                    count = _parse_like_count(statistic.get("userInteractionCount"))
                    if count is not None:
                        self.like_count = count
                        break

        for nested in value.values():
            if isinstance(nested, (dict, list)):
                self._read_jsonld(nested)


def _creator_name(value) -> str | None:
    if isinstance(value, dict):
        value = value.get("name")
    if isinstance(value, list):
        for entry in value:
            name = _creator_name(entry)
            if name:
                return name
        return None
    if isinstance(value, str) and value.strip():
        return value.strip()[:500]
    return None


def _parse_like_count(value) -> int | None:
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str):
        normalized = value.strip().replace(",", "").replace(" ", "")
        if normalized.isdecimal():
            return int(normalized)
    return None


class DiscoveryDownloader:
    def __init__(self, library_dir: Path):
        self.library_dir = Path(library_dir)

    def profile(self):
        return detect_hardware_profile()

    def diagnostics(self):
        return {**downloader_diagnostics(), "profile": self.profile()}

    def download(self, uri: str, title: str, selected_height: int = 0,
                 *, firefox=False, category: str | None = None,
                 language: str | None = None,
                 trusted_redirect_hosts: set[str] | None = None,
                 media_suffix_hint: str | None = None,
                 trusted_media_types: tuple[str, ...] = ("image/",),
                 preferred_codecs: tuple[str, ...] = (),
                 destination_dir: Path | None = None,
                 cancel_event: threading.Event | None = None,
                 progress_callback: Callable[[int, int], None] | None = None,
                 detail_callback: Callable[[dict], None] | None = None,
                 conversion_callback: Callable[[dict], None] | None = None,
                 phase_callback: Callable[[str], None] | None = None,
                 cancel_callback: Callable[[Callable[[], None]], None] | None = None) -> DownloadOutcome:
        if media_suffix_hint is not None:
            media_suffix_hint = media_suffix_hint.casefold()
            parsed_uri = urlparse(uri)
            if (
                parsed_uri.scheme != "https"
                or not parsed_uri.hostname
                or media_suffix_hint not in VIDEO_EXTENSIONS
            ):
                raise ValueError(
                    "Le téléchargement autorisé exige un lien HTTPS direct vers un fichier vidéo."
                )
        if destination_dir is not None and category:
            raise ValueError("Choisissez une destination ou une catégorie, pas les deux.")
        library_dir = (
            Path(destination_dir).expanduser().resolve()
            if destination_dir is not None else self.library_dir
        )
        if category:
            base_dir = library_dir.resolve()
            category_dir = base_dir / localized_category_directory(category, language)
            library_dir = category_dir.resolve()
            if not library_dir.is_relative_to(base_dir):
                raise ValueError("le dossier de catégorie sort de la bibliothèque Engine")
        library_dir.mkdir(parents=True, exist_ok=True)
        profile = self.profile()
        height = requested_height(selected_height, profile)
        if steam_workshop_id(uri):
            return force_steam_workshop_download(uri, library_dir, height)
        if phase_callback:
            phase_callback("Préparation du téléchargement…")
        if media_suffix_hint:
            media_uri, creator, like_count = uri, None, None
        else:
            media_uri, creator, like_count = self._resolve_page(uri, height)
        suffix = (media_suffix_hint or Path(urlparse(media_uri).path).suffix).casefold()
        if suffix in MEDIA_EXTENSIONS:
            try:
                path = self._direct(media_uri, title, suffix, library_dir,
                                    trusted_redirect_hosts=trusted_redirect_hosts,
                                    trusted_media_types=trusted_media_types,
                                    cancel_event=cancel_event,
                                    progress_callback=progress_callback,
                                    phase_callback=phase_callback,
                                    cancel_callback=cancel_callback,
                                    resume_download=bool(media_suffix_hint))
            except DownloadCancelled as error:
                return DownloadOutcome(None, str(error), "cancelled")
            converted = False
            if suffix in IMAGE_EXTENSIONS:
                if phase_callback:
                    phase_callback("Adaptation de la résolution de l’image…")
                source_path = path
                path = adapt_image_to_height(path, height)
                converted = path != source_path
            elif suffix in VIDEO_EXTENSIONS:
                source_path = path
                conversion_ran = False
                adapt_options = {}
                if cancel_event is not None:
                    adapt_options["cancel_event"] = cancel_event
                if cancel_callback is not None:
                    adapt_options["cancel_callback"] = cancel_callback

                def _on_conv_phase(phase_text):
                    nonlocal conversion_ran
                    conversion_ran = True
                    if phase_callback is not None:
                        phase_callback(phase_text)

                def _on_conv_progress(snapshot):
                    nonlocal conversion_ran
                    conversion_ran = True
                    if conversion_callback is not None:
                        conversion_callback(snapshot)

                if phase_callback is not None:
                    adapt_options["phase_callback"] = _on_conv_phase
                if conversion_callback is not None:
                    adapt_options["progress_callback"] = _on_conv_progress
                path = adapt_video_to_height(path, height, **adapt_options)
                converted = conversion_ran or (path != source_path)
            if suffix in IMAGE_EXTENSIONS | VIDEO_EXTENSIONS:
                if phase_callback:
                    phase_callback("Finalisation du fichier…")
                if cancel_event and cancel_event.is_set():
                    path.unlink(missing_ok=True)
                    return DownloadOutcome(None, "Téléchargement annulé", "cancelled")
                _width, actual_height = media_dimensions(path)
                if actual_height <= 0 or actual_height > height:
                    return DownloadOutcome(
                        None,
                        f"La limite {height}p n’a pas pu être vérifiée ou appliquée; le fichier source a été conservé.",
                        "quality",
                        creator,
                        like_count,
                    )
            if suffix in VIDEO_EXTENSIONS and converted:
                message = f"Vidéo téléchargée et convertie · {actual_height}p obtenus · plafond {height}p"
            elif suffix in VIDEO_EXTENSIONS:
                message = f"Vidéo téléchargée · {actual_height}p obtenus · plafond {height}p"
            else:
                message = f"Média téléchargé · cible {height}p"
            return DownloadOutcome(path, message, "direct", creator, like_count, converted=converted)
        outcome = self._yt_dlp(
            media_uri, title, height, firefox=firefox,
            library_dir=library_dir, preferred_codecs=preferred_codecs,
            cancel_event=cancel_event, progress_callback=progress_callback,
            detail_callback=detail_callback,
            phase_callback=phase_callback, cancel_callback=cancel_callback,
        )
        return DownloadOutcome(
            outcome.path, outcome.message, outcome.source, creator, like_count,
            converted=outcome.converted,
        )

    def _page_media(self, uri: str, target_height: int) -> str:
        return self._resolve_page(uri, target_height)[0]

    def _resolve_page(
        self, uri: str, target_height: int
    ) -> tuple[str, str | None, int | None]:
        if is_youtube_url(uri):
            return uri, None, None
        if Path(urlparse(uri).path).suffix.casefold() in MEDIA_EXTENSIONS:
            return uri, None, None
        try:
            request = Request(uri, headers={"User-Agent": "Mozilla/5.0 MPVpaperEngine/2"})
            with urlopen(request, timeout=20) as response:
                contents = response.read(MAX_PAGE_BYTES + 1)
            if len(contents) > MAX_PAGE_BYTES:
                return uri, None, None
            parser = _MediaLinks()
            parser.feed(contents.decode("utf-8", "replace"))
            all_links = parser.preferred_links + parser.links
            video_links = [
                link for link in all_links
                if Path(urlparse(link).path).suffix.casefold() in VIDEO_EXTENSIONS
            ]
            candidates = video_links or parser.preferred_links or parser.links
            links = {urljoin(uri, link) for link in candidates}
            media_uri = (
                max(links, key=lambda link: self._link_rank(link, target_height))
                if links else uri
            )
            return media_uri, parser.creator, parser.like_count
        except (OSError, ValueError):
            return uri, None, None

    @staticmethod
    def _link_rank(uri: str, target_height: int):
        lowered = uri.casefold()
        resolution = 0
        for token, height in (("8k", 4320), ("4k", 2160), ("1440", 1440),
                              ("1080", 1080), ("720", 720)):
            if token in lowered:
                resolution = height
                break
        within_target = resolution <= target_height
        is_video = Path(urlparse(uri).path).suffix.casefold() in VIDEO_EXTENSIONS
        return is_video, within_target, resolution if within_target else -resolution

    def _direct(self, uri: str, title: str, suffix: str,
                library_dir: Path | None = None,
                *, trusted_redirect_hosts: set[str] | None = None,
                trusted_media_types: tuple[str, ...] = ("image/",),
                cancel_event: threading.Event | None = None,
                progress_callback: Callable[[int, int], None] | None = None,
                phase_callback: Callable[[str], None] | None = None,
                cancel_callback: Callable[[Callable[[], None]], None] | None = None,
                resume_download: bool = False) -> Path:
        library_dir = Path(library_dir or self.library_dir)
        library_dir.mkdir(parents=True, exist_ok=True)
        stem = re.sub(r"[^A-Za-z0-9._ -]+", "_", title).strip(" ._")[:150]
        stem = stem or "wallpaper"
        destination = library_dir / f"{stem}{suffix}"
        counter = 2
        while destination.exists():
            destination = library_dir / f"{stem}-{counter}{suffix}"
            counter += 1
        partial = destination.with_name(f".{destination.name}.part")
        resume_offset = 0
        if resume_download and partial.is_file():
            resume_offset = partial.stat().st_size
            if resume_offset > MAX_MEDIA_BYTES:
                partial.unlink(missing_ok=True)
                raise ValueError("fragment de reprise trop volumineux")
        headers = {
            "User-Agent": "Mozilla/5.0 MPVpaperEngine/2",
            "Accept-Encoding": "identity",
            "Connection": "keep-alive",
        }
        if resume_offset:
            headers["Range"] = f"bytes={resume_offset}-"
        request = Request(uri, headers=headers)
        opener = None
        if trusted_redirect_hosts is not None:
            allowed_hosts = {host.lower() for host in trusted_redirect_hosts}

            class SameHostRedirects(HTTPRedirectHandler):
                def redirect_request(self, req, fp, code, msg, headers, newurl):
                    from urllib.parse import urlsplit
                    redirect = urlsplit(newurl)
                    if redirect.scheme != "https" or (redirect.hostname or "").lower() not in allowed_hosts:
                        raise ValueError("redirection externe refusée")
                    return super().redirect_request(req, fp, code, msg, headers, newurl)

            opener = build_opener(SameHostRedirects())
        total = resume_offset
        try:
            if cancel_event and cancel_event.is_set():
                raise DownloadCancelled("Téléchargement annulé")
            if phase_callback:
                phase_callback("Téléchargement depuis la source…")
            try:
                response_context = (
                    opener.open(request, timeout=20)
                    if opener else urlopen(request, timeout=20)
                )
            except HTTPError as error:
                if resume_offset and error.code == 416:
                    complete = re.fullmatch(
                        r"bytes \*/(\d+)",
                        (error.headers or {}).get("Content-Range", ""),
                    )
                    if complete and int(complete.group(1)) == resume_offset:
                        if cancel_event and cancel_event.is_set():
                            raise DownloadCancelled("Téléchargement annulé")
                        os.replace(partial, destination)
                        return destination
                    partial.unlink(missing_ok=True)
                    raise ValueError(
                        "la source a refusé la reprise; le prochain téléchargement "
                        "repartira de zéro"
                    ) from error
                raise
            with response_context as response:
                if cancel_callback:
                    cancel_callback(response.close)
                if trusted_redirect_hosts is not None:
                    from urllib.parse import urlsplit
                    final = urlsplit(response.geturl())
                    if final.scheme != "https" or (final.hostname or "").lower() not in allowed_hosts:
                        raise ValueError("redirection externe refusée")
                    content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                    if not any(content_type.startswith(prefix) for prefix in trusted_media_types):
                        raise ValueError("la source n’a pas renvoyé un média du type attendu")
                try:
                    response_headers = getattr(response, "headers", {})
                    expected_size = int(response_headers.get("Content-Length", "0"))
                except ValueError:
                    expected_size = 0
                append = False
                expected_total = expected_size
                if resume_offset and getattr(response, "status", 200) == 206:
                    content_range = response_headers.get("Content-Range", "")
                    match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)", content_range)
                    if (
                        not match
                        or int(match.group(1)) != resume_offset
                        or int(match.group(2)) < resume_offset
                        or (
                            match.group(3) != "*"
                            and int(match.group(2)) >= int(match.group(3))
                        )
                        or (
                            expected_size
                            and expected_size
                            != int(match.group(2)) - resume_offset + 1
                        )
                    ):
                        partial.unlink(missing_ok=True)
                        raise ValueError("réponse de reprise invalide")
                    append = True
                    if match.group(3) != "*":
                        expected_total = int(match.group(3))
                    elif expected_size:
                        expected_total = resume_offset + expected_size
                elif resume_offset:
                    total = 0
                    expected_total = expected_size
                mode = "ab" if append else "wb"
                with partial.open(mode) as stream:
                    if progress_callback:
                        progress_callback(total, expected_total)
                    while True:
                        if cancel_event and cancel_event.is_set():
                            raise DownloadCancelled("Téléchargement annulé")
                        block = response.read(1024 * 1024)
                        if not block:
                            break
                        total += len(block)
                        if total > MAX_MEDIA_BYTES:
                            raise ValueError("média distant trop volumineux")
                        stream.write(block)
                        if progress_callback:
                            progress_callback(total, expected_total)
                    if cancel_event and cancel_event.is_set():
                        raise DownloadCancelled("Téléchargement annulé")
                if expected_total and total != expected_total:
                    raise ValueError("taille téléchargée différente de la taille annoncée")
            os.replace(partial, destination)
        except Exception as error:
            if cancel_event and cancel_event.is_set():
                raise DownloadCancelled("Téléchargement annulé") from error
            raise
        finally:
            if not resume_download:
                partial.unlink(missing_ok=True)
        return destination

    def _yt_dlp(self, uri: str, title: str, height: int,
                *, firefox=False, library_dir: Path | None = None,
                preferred_codecs: tuple[str, ...] = (),
                cancel_event: threading.Event | None = None,
                progress_callback: Callable[[int, int], None] | None = None,
                detail_callback: Callable[[dict], None] | None = None,
                phase_callback: Callable[[str], None] | None = None,
                cancel_callback: Callable[[Callable[[], None]], None] | None = None) -> DownloadOutcome:
        library_dir = Path(library_dir or self.library_dir)
        library_dir.mkdir(parents=True, exist_ok=True)
        stem = re.sub(r"[^A-Za-z0-9._ -]+", "_", title).strip(" ._")[:150]
        stem = stem or "wallpaper"
        candidate = stem
        counter = 2
        while any(
            path.name.startswith(candidate + ".")
            and not path.name.endswith(".part")
            and ".part-Frag" not in path.name
            for path in library_dir.iterdir()
        ):
            candidate = f"{stem}-{counter}"
            counter += 1
        output_template = library_dir / f"{candidate}.%(ext)s"
        try:
            command = youtube_download_command(
                uri, output_template,
                height, firefox=firefox,
                preferred_codecs=preferred_codecs,
            )
        except FileNotFoundError as error:
            return DownloadOutcome(None, str(error), "yt-dlp")

        if cancel_event and cancel_event.is_set():
            return DownloadOutcome(None, "Téléchargement annulé", "cancelled")
        if phase_callback:
            phase_callback("Téléchargement de la vidéo…")
        try:
            process = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, start_new_session=True,
            )
        except OSError as error:
            return DownloadOutcome(None, str(error), "yt-dlp")

        recent_output: list[str] = []
        output_paths: list[Path] = []

        def terminate_download():
            if process.poll() is not None:
                return
            try:
                os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except OSError:
                    pass
            except OSError:
                pass

        if cancel_callback:
            cancel_callback(terminate_download)

        def read_output():
            if process.stdout is None:
                return
            for raw_line in process.stdout:
                line = raw_line.strip()
                if not line:
                    continue
                marker = line.find("__MPVPAPER_PROGRESS__")
                if marker >= 0:
                    payload = line[marker + len("__MPVPAPER_PROGRESS__"):]
                    parsed = parse_ytdlp_progress(payload)
                    if parsed is not None:
                        if progress_callback:
                            progress_callback(parsed["downloaded"], parsed["total"])
                        if detail_callback:
                            detail_callback(parsed)
                elif line.startswith(str(library_dir)):
                    output_paths.append(Path(line))
                else:
                    recent_output.append(line)
                    del recent_output[:-8]

        reader = threading.Thread(target=read_output, name="mpvpaper-ytdlp-output", daemon=True)
        reader.start()
        started = time.monotonic()
        timed_out = False
        try:
            while process.poll() is None:
                if cancel_event and cancel_event.is_set():
                    terminate_download()
                    break
                if time.monotonic() - started >= 1800:
                    timed_out = True
                    terminate_download()
                    break
                time.sleep(0.1)
            return_code = process.wait()
        finally:
            reader.join(timeout=2)
            if process.stdout:
                process.stdout.close()

        cancelled = bool(cancel_event and cancel_event.is_set())
        if cancelled or timed_out:
            for completed_path in output_paths:
                completed_path.unlink(missing_ok=True)
            for partial in library_dir.iterdir():
                if partial.name.startswith(candidate + ".") and (
                    partial.name.endswith(".part") or ".part-Frag" in partial.name
                ):
                    partial.unlink(missing_ok=True)
            if cancelled:
                return DownloadOutcome(None, "Téléchargement annulé", "cancelled")
            return DownloadOutcome(None, "téléchargement interrompu après 30 minutes", "yt-dlp")

        path = output_paths[-1] if return_code == 0 and output_paths else None
        if path is not None and path.is_file():
            _width, actual_height = media_dimensions(path)
            if actual_height <= 0 or actual_height > height:
                path.unlink(missing_ok=True)
                return DownloadOutcome(
                    None,
                    f"yt-dlp n’a pas respecté la limite de résolution {height}p; téléchargement refusé.",
                    "quality",
                )
            return DownloadOutcome(
                path,
                f"Vidéo téléchargée · {actual_height}p obtenus · plafond {height}p",
                "yt-dlp",
            )
        message = "\n".join(recent_output) if recent_output else "aucun média détecté"
        lowered = message.casefold()
        if any(token in lowered for token in (
            "sign in", "not a bot", "private video", "members-only",
            "page needs to be reloaded",
        )):
            source = "authentication-required"
            message += "\nCette vidéo exige un accès privé ou une authentification; Engine ne tente pas de contourner ces restrictions."
        elif "403" in lowered or "forbidden" in lowered:
            source = "http-403"
            message += "\nLe fournisseur a refusé cette requête HTTP; vérifiez sa disponibilité et réessayez plus tard."
        elif any(token in lowered for token in ("sabr", "requested format is not available", "no formats found")):
            source = "formats-unavailable"
            message += "\nLes formats sont indisponibles pour cette requête; mettez à jour yt-dlp et vérifiez les formats accessibles."
        elif any(token in lowered for token in (
            "javascript runtime", "js challenge", "challenge solver", "yt-dlp-ejs",
        )):
            source = "javascript-runtime"
            message += "\nLe moteur JavaScript ou les composants EJS requis sont absents, trop anciens ou indisponibles."
        elif "ffmpeg" in lowered or "merg" in lowered:
            source = "ffmpeg"
            message += "\nFFmpeg est requis pour fusionner les flux vidéo et audio séparés."
        else:
            source = "yt-dlp"
        return DownloadOutcome(None, message, source)
