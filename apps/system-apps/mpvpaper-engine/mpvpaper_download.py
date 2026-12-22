#!/usr/bin/env python3

"""Politique de qualité et import Steam Workshop pour MPVpaper Engine."""

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import time
import zipfile
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen


WALLPAPER_ENGINE_APP_ID = "431960"
STEAM_DETAILS_API = (
    "https://api.steampowered.com/ISteamRemoteStorage/"
    "GetPublishedFileDetails/v1/"
)
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".avif", ".bmp"}
MEDIA_EXTENSIONS = VIDEO_EXTENSIONS | IMAGE_EXTENSIONS
ENGINE_DIR = Path(__file__).resolve().parent
PRIVATE_PYTHON = ENGINE_DIR / ".venv" / "bin" / "python"
# Kept as a compatibility constant for older diagnostic callers; never executed.
LOCAL_YTDLP = Path.home() / ".local" / "bin" / "yt-dlp"
LOCAL_DENO = Path.home() / ".local" / "bin" / "deno"
QUALITY_CHOICES = (
    ("Automatique (machine)", 0),
    ("1080p", 1080),
    ("1440p", 1440),
    ("2160p (4K)", 2160),
    ("4320p (8K)", 4320),
)


@dataclass(frozen=True)
class HardwareProfile:
    target_height: int
    display_height: int
    memory_gib: int
    gpu: str
    reason: str


@dataclass(frozen=True)
class DownloadOutcome:
    path: Path | None
    message: str
    source: str
    creator: str | None = None
    like_count: int | None = None
    converted: bool = False


def _command_text(command, timeout=4):
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip()


def _monitor_heights():
    raw = _command_text(["hyprctl", "monitors", "all", "-j"])
    if raw:
        try:
            return [int(item.get("height", 0)) for item in json.loads(raw)]
        except (ValueError, TypeError, json.JSONDecodeError):
            pass
    heights = []
    for modes in Path("/sys/class/drm").glob("card*-*/modes"):
        try:
            for line in modes.read_text(encoding="utf-8").splitlines():
                match = re.fullmatch(r"\d+x(\d+)", line.strip())
                if match:
                    heights.append(int(match.group(1)))
                    break
        except OSError:
            continue
    return heights


def _memory_kib():
    try:
        match = re.search(
            r"^MemTotal:\s+(\d+)", Path("/proc/meminfo").read_text(), re.MULTILINE
        )
        return int(match.group(1)) if match else 0
    except OSError:
        return 0


def choose_hardware_profile(heights, memory_kib, gpu_text):
    display_height = max([int(value) for value in heights if int(value) > 0] or [1080])
    memory_gib = max(1, memory_kib // 1024 // 1024)
    gpu = (gpu_text or "GPU non détecté").strip()
    lowered = gpu.casefold()
    discrete = any(name in lowered for name in ("nvidia", "geforce", "radeon", "amd"))
    modern_integrated = any(name in lowered for name in ("intel arc", "iris xe", "780m", "680m"))

    if display_height <= 1080:
        display_target = 1080
    elif display_height <= 1440:
        display_target = 1440
    else:
        display_target = 2160

    if memory_gib < 4:
        hardware_cap = 720
    elif memory_gib <= 8:
        hardware_cap = 720
    elif memory_gib < 16:
        hardware_cap = 1080
    elif discrete:
        hardware_cap = 2160
    elif modern_integrated:
        hardware_cap = 1440
    else:
        hardware_cap = 1080
    target = min(display_target, hardware_cap)
    reason = (
        f"écran {display_height}p, {memory_gib} Gio RAM, "
        f"plafond matériel {hardware_cap}p"
    )
    return HardwareProfile(target, display_height, memory_gib, gpu, reason)


def detect_hardware_profile():
    gpu = _command_text(["lspci"])
    gpu_lines = [line for line in gpu.splitlines()
                 if re.search(r"VGA|3D|Display", line, re.IGNORECASE)]
    return choose_hardware_profile(_monitor_heights(), _memory_kib(), " · ".join(gpu_lines))


def requested_height(selected_height, profile=None):
    return int(selected_height) or (profile or detect_hardware_profile()).target_height


def ytdlp_command_prefix():
    """Use only the application-owned yt-dlp environment."""
    if PRIVATE_PYTHON.is_file():
        return [str(PRIVATE_PYTHON), "-m", "yt_dlp"]
    return []


def _private_package_version(package):
    if not PRIVATE_PYTHON.is_file():
        return ""
    result = _command_text(
        [str(PRIVATE_PYTHON), "-m", "pip", "show", package], timeout=8
    )
    match = re.search(r"(?m)^Version:\s*(\S+)", result)
    return match.group(1) if match else ""


def javascript_runtime():
    """Return a supported, executable JS runtime, preferring Deno."""
    deno = str(LOCAL_DENO) if LOCAL_DENO.is_file() and os.access(LOCAL_DENO, os.X_OK) else shutil.which("deno")
    if deno and _javascript_runtime_supported("deno", deno):
        return "deno", deno
    node = shutil.which("node")
    if not node:
        versions = Path.home() / ".nvm" / "versions" / "node"
        candidates = list(versions.glob("*/bin/node")) if versions.is_dir() else []
        def version_key(path):
            match = re.search(r"v?(\d+(?:\.\d+)+)", path.parents[1].name)
            return tuple(int(part) for part in match.group(1).split(".")) if match else ()
        candidates = [path for path in candidates if os.access(path, os.X_OK)]
        node = str(max(candidates, key=version_key)) if candidates else None
    return ("node", node) if node and _javascript_runtime_supported("node", node) else (None, None)


def _javascript_runtime_supported(name, executable):
    version = _command_text([executable, "--version"], timeout=5)
    match = re.search(r"(\d+)\.(\d+)", version)
    if not match:
        return False
    major, minor = map(int, match.groups())
    minimum = (2, 3) if name == "deno" else (22, 0)
    return (major, minor) >= minimum


def youtube_download_command(uri, output_template, height, *, firefox=False,
                             preferred_codecs=()):
    prefix = ytdlp_command_prefix()
    if not prefix:
        raise FileNotFoundError("L’environnement yt-dlp privé de MPVpaper Engine n’est pas installé.")
    if not _private_package_version("yt-dlp-ejs"):
        raise FileNotFoundError("Le composant yt-dlp-ejs manque dans l’environnement privé de MPVpaper Engine.")
    runtime, runtime_path = javascript_runtime()
    if not runtime:
        raise FileNotFoundError("Installez Deno 2.3+ ou Node.js 22+ pour les défis JavaScript yt-dlp.")
    maximum_height = int(height)
    height_filter = f"[height<={maximum_height}]" if maximum_height > 0 else ""
    fallback_format = f"bv*{height_filter}+ba/b{height_filter}"
    preferred_formats = [
        f"bv*{height_filter}[vcodec^={codec}]+ba/"
        f"b{height_filter}[vcodec^={codec}]"
        for codec in preferred_codecs if codec in {"avc1", "av01", "hev1", "hvc1"}
    ]
    format_selector = "/".join([*preferred_formats, fallback_format])
    command = [
        *prefix, "--ignore-config", "--no-playlist", "--continue",
        "--concurrent-fragments", "4", "--buffer-size", "1M",
        "--retries", "10", "--fragment-retries", "10",
        "--newline",
        "--progress-template",
        "download:__MPVPAPER_PROGRESS__%(progress.downloaded_bytes)s\t%(progress.total_bytes)s\t%(progress.total_bytes_estimate)s\t%(progress.speed)s\t%(progress.eta)s",
        "--file-access-retries", "5",
        "--retry-sleep", "http:exp=1:20",
        "--retry-sleep", "fragment:exp=1:20",
        "-f", format_selector,
        "--merge-output-format", "mp4", "--remux-video", "mp4",
        "--print", "after_move:filepath", "-o", str(output_template),
    ]
    command.extend(["--js-runtimes", f"{runtime}:{runtime_path}"])
    if firefox:
        command.extend(["--cookies-from-browser", "firefox"])
    command.append(uri)
    return command


def downloader_diagnostics():
    prefix = ytdlp_command_prefix()
    version = _command_text([*prefix, "--version"], timeout=8) if prefix else ""
    runtime, runtime_path = javascript_runtime()
    runtime_version = _command_text([runtime_path, "--version"], timeout=5) \
        if runtime_path else ""
    ejs_version = _private_package_version("yt-dlp-ejs")
    ffmpeg = shutil.which("ffmpeg")
    firefox_profiles = Path.home() / ".mozilla" / "firefox"
    return {
        "yt_dlp": bool(prefix and version),
        "yt_dlp_version": version.splitlines()[0] if version else "indisponible",
        "private_environment": bool(PRIVATE_PYTHON.is_file()),
        "yt_dlp_ejs": bool(ejs_version),
        "yt_dlp_ejs_version": ejs_version or "indisponible",
        "deno": runtime == "deno",
        "deno_version": runtime_version.splitlines()[0] if runtime == "deno" and runtime_version else "indisponible",
        "javascript_runtime": bool(runtime and runtime_version),
        "javascript_runtime_name": runtime or "indisponible",
        "javascript_runtime_version": runtime_version.splitlines()[0] if runtime_version else "indisponible",
        "ffmpeg": bool(ffmpeg),
        "ffprobe": bool(shutil.which("ffprobe")),
        "firefox_session": firefox_profiles.is_dir(),
    }


def steam_workshop_id(uri):
    uri = uri.strip()
    if re.fullmatch(r"[1-9][0-9]*", uri):
        return uri
    try:
        parsed = urlparse(uri)
    except ValueError:
        return ""
    if parsed.hostname not in {"steamcommunity.com", "www.steamcommunity.com"}:
        return ""
    match = re.search(r"(?:^|&)id=([1-9]\d*)(?:&|$)", parsed.query)
    return match.group(1) if match else ""


def steam_file_details(item_id, opener=urlopen):
    body = urlencode({"itemcount": "1", "publishedfileids[0]": item_id}).encode()
    request = Request(
        STEAM_DETAILS_API, data=body,
        headers={"User-Agent": "MPVpaperEngine/2", "Content-Type": "application/x-www-form-urlencoded"},
    )
    with opener(request, timeout=20) as response:
        payload = response.read(2 * 1024 * 1024 + 1)
    if len(payload) > 2 * 1024 * 1024:
        raise ValueError("réponse Steam trop volumineuse")
    data = json.loads(payload)
    details = data.get("response", {}).get("publishedfiledetails", [])
    if not details or str(details[0].get("publishedfileid", "")) != item_id:
        raise ValueError("fiche Steam Workshop introuvable")
    return details[0]


def steam_library_roots(home=None):
    home = Path(home or Path.home())
    roots = [home / ".local/share/Steam", home / ".steam/steam", home / ".steam/root",
             home / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
             home / "snap/steam/common/.local/share/Steam"]
    discovered = []
    for root in roots:
        if root.exists():
            discovered.append(root.resolve())
        for rel_manifest in ("steamapps/libraryfolders.vdf", "config/libraryfolders.vdf"):
            manifest = root / rel_manifest
            try:
                text = manifest.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for value in re.findall(r'"path"\s+"([^"]+)"', text):
                path = Path(value.replace("\\\\", "\\"))
                if path.exists():
                    discovered.append(path.resolve())
    return list(dict.fromkeys(discovered))


def find_workshop_item(item_id, roots=None):
    for root in roots or steam_library_roots():
        candidate = root / "steamapps/workshop/content" / WALLPAPER_ENGINE_APP_ID / item_id
        if candidate.is_dir():
            return candidate
    return None


def _safe_title(value, fallback):
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "_", value or "").strip(" ._")
    return (cleaned[:120] or fallback)


def _project_media(item_dir):
    # Use the same type and preview policy as the structured resolver.
    from mpvpaper_engine.steam_workshop import SteamWorkshopResolver
    result = SteamWorkshopResolver()._resolve_local("", Path(item_dir))
    return result.media if result.renderer == "mpvpaper" else None


def import_workshop_item(item_dir, library_dir, item_id, title=""):
    media = _project_media(item_dir)
    if media is not None:
        library_dir.mkdir(parents=True, exist_ok=True)
        stem = _safe_title(title, f"Steam Workshop {item_id}")
        destination = library_dir / f"{stem} [Steam-{item_id}]{media.suffix.casefold()}"
        if destination.resolve() != media.resolve():
            shutil.copy2(media, destination)
        return destination

    scene_pkg = Path(item_dir) / "scene.pkg"
    if scene_pkg.is_file():
        try:
            from mpvpaper_engine.pkg_extractor import extract_scene_media
        except ImportError:
            extract_scene_media = None
        if extract_scene_media is not None:
            with tempfile.TemporaryDirectory(prefix="mpvpaper-scene-") as tmp:
                try:
                    candidates = extract_scene_media(scene_pkg, Path(tmp))
                except Exception:
                    candidates = []
                if candidates:
                    # Pick the largest extracted image/video (main background asset).
                    best = max(candidates, key=lambda p: p.stat().st_size if p.is_file() else 0)
                    library_dir.mkdir(parents=True, exist_ok=True)
                    stem = _safe_title(title, f"Steam Workshop {item_id}")
                    destination = library_dir / f"{stem} [Steam-{item_id}]{best.suffix.casefold()}"
                    shutil.copy2(best, destination)
                    return destination
    return None


def adapt_image_to_height(path, target_height, runner=subprocess.run):
    path = Path(path)
    if path.suffix.casefold() not in IMAGE_EXTENSIONS or target_height <= 0:
        return path
    try:
        probe = runner(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=height", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=20, check=False,
        )
        height = int((json.loads(probe.stdout).get("streams") or [{}])[0].get("height", 0))
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return path
    if height <= target_height or probe.returncode != 0:
        return path
    destination = path.with_name(f"{path.stem}-{target_height}p{path.suffix.casefold()}")
    result = runner(
        ["ffmpeg", "-y", "-i", str(path), "-vf", f"scale=-2:{target_height}",
         "-frames:v", "1", str(destination)],
        capture_output=True, text=True, timeout=600, check=False,
    )
    return destination if result.returncode == 0 and destination.is_file() else path


def _parse_optional_int(raw):
    try:
        value = int(float(str(raw).strip()))
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def _parse_optional_float(raw):
    try:
        value = float(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def parse_ytdlp_progress(raw):
    """Parse enriched __MPVPAPER_PROGRESS__ payload without inventing metrics."""
    parts = raw.split("\t")
    downloaded = _parse_optional_int(parts[0]) if len(parts) > 0 else None
    if downloaded is None:
        return None
    if len(parts) == 2:
        # Backward compatibility with legacy 2-field progress lines.
        total = _parse_optional_int(parts[1]) or 0
        return {"downloaded": downloaded, "total": total, "speed": None, "eta": None}
    total_exact = _parse_optional_int(parts[1]) if len(parts) > 1 else None
    total_estimate = _parse_optional_int(parts[2]) if len(parts) > 2 else None
    total = total_exact or total_estimate or 0
    speed = _parse_optional_float(parts[3]) if len(parts) > 3 else None
    eta = _parse_optional_float(parts[4]) if len(parts) > 4 else None
    return {"downloaded": downloaded, "total": total, "speed": speed, "eta": eta}


def media_duration(path, runner=subprocess.run):
    """Return media duration in seconds via ffprobe, or 0.0 if unknown."""
    try:
        result = runner(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True, timeout=20, check=False,
        )
        if result.returncode != 0:
            return 0.0
        value = float((result.stdout or "").strip())
        return value if value > 0 else 0.0
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired):
        return 0.0


def parse_ffmpeg_progress_line(line, state, duration_seconds=0.0):
    """Update FFmpeg -progress state dict and return progress snapshot if complete."""
    if "=" not in line:
        return None
    key, _, raw_value = line.strip().partition("=")
    if not key:
        return None
    state[key] = raw_value.strip()
    if key != "progress":
        return None
    out_seconds = None
    if state.get("out_time_us", "").lstrip("-").isdigit():
        out_seconds = max(0.0, int(state["out_time_us"]) / 1_000_000.0)
    elif state.get("out_time_ms", "").lstrip("-").isdigit():
        out_seconds = max(0.0, int(state["out_time_ms"]) / 1_000_000.0)
    elif state.get("out_time"):
        match = re.fullmatch(r"(\d+):(\d+):(\d+(?:\.\d+)?)", state["out_time"])
        if match:
            hours, minutes, seconds = match.groups()
            out_seconds = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    speed_factor = None
    speed_match = re.match(r"([0-9]+(?:\.[0-9]+)?)x", state.get("speed", ""))
    if speed_match:
        speed_factor = float(speed_match.group(1))
    done = state.get("progress") == "end"
    fraction = None
    eta = None
    if done:
        fraction = 1.0
        eta = 0.0
    elif out_seconds is not None and duration_seconds > 0:
        fraction = min(0.99, max(0.0, out_seconds / duration_seconds))
        if speed_factor and speed_factor > 0:
            eta = max(0.0, (duration_seconds - out_seconds) / speed_factor)
    snapshot = {
        "fraction": fraction,
        "out_seconds": out_seconds,
        "duration_seconds": duration_seconds if duration_seconds > 0 else None,
        "speed_factor": speed_factor,
        "eta": eta,
        "done": done,
    }
    state.clear()
    return snapshot


def adapt_video_to_height(path, target_height, runner=subprocess.run,
                         *, cancel_event=None, cancel_callback=None,
                         progress_callback=None, phase_callback=None):
    """Transcode an over-height download atomically, preserving it on failure."""
    path = Path(path)
    if path.suffix.casefold() not in VIDEO_EXTENSIONS or target_height <= 0:
        return path
    _width, height = media_dimensions(path, runner=runner)
    if height <= target_height:
        return path

    output = path if path.suffix.casefold() == ".mp4" else path.with_suffix(".mp4")
    temporary = None
    try:
        if phase_callback is not None:
            phase_callback(f"Conversion FFmpeg en {target_height}p…")
        duration = media_duration(path, runner=runner) if progress_callback is not None else 0.0
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=f".{path.stem}-{target_height}p-",
            suffix=".mp4", delete=False,
        ) as stream:
            temporary = Path(stream.name)
        command = [
            "ffmpeg", "-nostdin", "-y", "-i", str(path), "-map", "0:v:0",
            "-map", "0:a:0?", "-vf", f"scale=-2:{target_height}",
            "-c:v", "libx264", "-preset", "veryfast", "-threads", "2", "-crf", "20",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
        ]
        use_popen = (
            cancel_event is not None
            or cancel_callback is not None
            or progress_callback is not None
        )
        if progress_callback is not None:
            command.extend(["-progress", "pipe:1", "-nostats"])
        command.append(str(temporary))
        cancelled = False
        if use_popen:
            if cancel_event is not None and cancel_event.is_set():
                return path
            stdout_pipe = subprocess.PIPE if progress_callback is not None else subprocess.DEVNULL
            process = subprocess.Popen(
                command, stdout=stdout_pipe, stderr=subprocess.DEVNULL,
                text=(progress_callback is not None),
                bufsize=1 if progress_callback is not None else -1,
                start_new_session=True,
            )

            def terminate():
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

            if cancel_callback is not None:
                cancel_callback(terminate)
            reader = None
            if progress_callback is not None and process.stdout is not None:
                import threading

                def read_ffmpeg():
                    state = {}
                    for raw_line in process.stdout:
                        snapshot = parse_ffmpeg_progress_line(raw_line, state, duration)
                        if snapshot is not None:
                            progress_callback(snapshot)

                reader = threading.Thread(
                    target=read_ffmpeg, name="mpvpaper-ffmpeg-progress", daemon=True
                )
                reader.start()
            started = time.monotonic()
            while process.poll() is None:
                if cancel_event is not None and cancel_event.is_set():
                    cancelled = True
                    terminate()
                    break
                if time.monotonic() - started >= 1800:
                    terminate()
                    break
                time.sleep(0.1)
            return_code = process.wait()
            if reader is not None:
                reader.join(timeout=2)
                if process.stdout:
                    process.stdout.close()
            cancelled = cancelled or bool(cancel_event and cancel_event.is_set())
        else:
            result = runner(command, capture_output=True, text=True, timeout=1800, check=False)
            return_code = result.returncode
        if cancelled or return_code != 0 or not temporary.is_file():
            return path
        if cancel_event is not None and cancel_event.is_set():
            return path
        _output_width, output_height = media_dimensions(temporary, runner=runner)
        if not output_height or output_height > target_height:
            return path
        os.replace(temporary, output)
        temporary = None
        if output != path:
            path.unlink(missing_ok=True)
        return output
    except (OSError, subprocess.TimeoutExpired):
        return path
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def media_dimensions(path, runner=subprocess.run):
    try:
        result = runner(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=20, check=False,
        )
        stream = (json.loads(result.stdout).get("streams") or [{}])[0]
        return int(stream.get("width", 0)), int(stream.get("height", 0))
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return 0, 0


def _download(url, destination, maximum_bytes):
    request = Request(url, headers={"User-Agent": "Mozilla/5.0 MPVpaperEngine/2"})
    temporary = destination.with_name(f".{destination.name}.part")
    destination.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    try:
        with urlopen(request, timeout=45) as response, temporary.open("wb") as stream:
            while block := response.read(1024 * 1024):
                total += len(block)
                if total > maximum_bytes:
                    raise ValueError("fichier distant trop volumineux")
                stream.write(block)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def _direct_destination(details, item_id, library_dir, url, preview=False):
    title = _safe_title(details.get("title", ""), f"Steam Workshop {item_id}")
    suffix = Path(str(details.get("filename") or urlparse(url).path)).suffix.casefold()
    if suffix not in MEDIA_EXTENSIONS:
        suffix = ".jpg" if preview else ".bin"
    marker = "preview" if preview else "file"
    return library_dir / f"{title} [Steam-{item_id}-{marker}]{suffix}"


def _import_downloaded_archive(archive, library_dir, item_id, title):
    try:
        is_zip = zipfile.is_zipfile(archive)
    except OSError:
        return None
    if not is_zip:
        return None
    with tempfile.TemporaryDirectory(prefix="mpvpaper-steam-") as directory:
        root = Path(directory).resolve()
        with zipfile.ZipFile(archive) as bundle:
            for member in bundle.infolist():
                target = (root / member.filename).resolve()
                if not target.is_relative_to(root):
                    raise ValueError("archive Workshop non sûre")
            bundle.extractall(root)
        return import_workshop_item(root, library_dir, item_id, title)


def force_steam_workshop_download(uri, library_dir, target_height, runner=subprocess.run):
    item_id = steam_workshop_id(uri)
    if not item_id:
        return DownloadOutcome(None, "Adresse Steam Workshop invalide", "steam")
    library_dir = Path(library_dir)
    local = find_workshop_item(item_id)
    if local:
        imported = import_workshop_item(local, library_dir, item_id)
        if imported:
            imported = adapt_image_to_height(imported, target_height)
            return DownloadOutcome(
                imported, f"Contenu Steam local importé ({target_height}p cible)", "local"
            )
    details = {}
    try:
        details = steam_file_details(item_id)
    except (OSError, ValueError, json.JSONDecodeError):
        pass
    title = str(details.get("title") or "")
    file_url = str(details.get("file_url") or "")
    if file_url and file_url != details.get("preview_url") and urlparse(file_url).scheme == "https":
        destination = _direct_destination(details, item_id, library_dir, file_url)
        try:
            _download(file_url, destination, 8 * 1024 * 1024 * 1024)
            if destination.suffix.casefold() in MEDIA_EXTENSIONS:
                width, height = media_dimensions(destination, runner=runner)
                if not width or not height:
                    raise ValueError("Workshop file is not decodable media")
                destination = adapt_image_to_height(destination, target_height)
                return DownloadOutcome(destination, "Fichier Workshop téléchargé directement", "steam-api")
            imported = _import_downloaded_archive(destination, library_dir, item_id, title)
            if imported:
                imported = adapt_image_to_height(imported, target_height)
                destination.unlink(missing_ok=True)
                return DownloadOutcome(imported, "Archive Workshop téléchargée et extraite", "steam-api")
            destination.unlink(missing_ok=True)
        except (OSError, ValueError):
            destination.unlink(missing_ok=True)

    steamcmd = shutil.which("steamcmd")
    if steamcmd:
        command = [
            steamcmd, "+login", "anonymous", "+workshop_download_item",
            WALLPAPER_ENGINE_APP_ID, item_id, "validate", "+quit",
        ]
        result = None
        for attempt in range(2):
            try:
                result = runner(command, capture_output=True, text=True, timeout=1800, check=False)
            except (OSError, subprocess.TimeoutExpired):
                result = None
                break
            combined = f"{result.stdout or ''}\n{result.stderr or ''}"
            if "Timeout downloading item" in combined and attempt == 0:
                continue
            break
        paths = [] if result is None else re.findall(r'(?i)downloaded item \d+ to "([^"]+)"', result.stdout or "")
        local = Path(paths[-1]) if paths else find_workshop_item(item_id)
        if local and local.is_dir():
            imported = import_workshop_item(local, library_dir, item_id, title)
            if imported:
                imported = adapt_image_to_height(imported, target_height)
                return DownloadOutcome(imported, "Téléchargement forcé par steamcmd", "steamcmd")
        if result is not None:
            combined_lower = f"{result.stdout or ''}\n{result.stderr or ''}".lower()
            if any(tok in combined_lower for tok in ("no cached credentials", "login failure", "not logged on", "requires a purchase")):
                return DownloadOutcome(
                    None,
                    "Authentification Steam requise pour cet élément Workshop ; connectez-vous via Steam ou steamcmd.",
                    "steam-auth",
                )

    if details.get("preview_url"):
        return DownloadOutcome(
            None,
            "Seul un aperçu Steam est disponible ; le média original exige Steam ou steamcmd authentifié.",
            "preview",
        )
    return DownloadOutcome(
        None,
        "Steam n’expose aucun média importable. Installez steamcmd ou abonnez-vous à l’élément dans Steam.",
        "steam",
    )


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Télécharger ou importer de force un fond Steam Workshop"
    )
    parser.add_argument("uri", nargs="?", help="URL de la fiche Steam Workshop")
    parser.add_argument(
        "--quality", choices=("auto", "1080", "1440", "2160", "4320"),
        default="auto", help="résolution cible (auto par défaut)",
    )
    parser.add_argument(
        "--library", type=Path, default=Path.home() / "Pictures/Wallpapers/Live",
        help="bibliothèque de destination",
    )
    parser.add_argument("--profile", action="store_true", help="afficher le profil matériel")
    args = parser.parse_args(argv)
    profile = detect_hardware_profile()
    if args.profile:
        print(f"{profile.target_height}p automatique — {profile.reason}")
        if not args.uri:
            return 0
    if not args.uri:
        parser.error("une URL Steam Workshop est requise")
    height = profile.target_height if args.quality == "auto" else int(args.quality)
    outcome = force_steam_workshop_download(args.uri, args.library, height)
    print(outcome.message)
    if outcome.path:
        print(outcome.path)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
