"""Safe Wallpaper Engine .pkg archive inspector and extractor (inspired by RePKG / wallpaper-engine-extractor)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import shutil
import struct
import subprocess
from typing import Callable

from mpvpaper_engine.tex_parser import extract_tex_file


MAX_PKG_ENTRIES = 4096
MAX_ENTRY_BYTES = 256 * 1024 * 1024  # 256 MiB safety cap per entry
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
VIDEO_SUFFIXES = {".mp4", ".webm", ".mkv", ".mov"}


class PkgExtractError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class PkgEntry:
    name: str
    offset: int
    length: int


def _read_u32_str(handle) -> str:
    raw_len = handle.read(4)
    if len(raw_len) < 4:
        raise PkgExtractError("En-tête .pkg tronqué")
    (length,) = struct.unpack("<I", raw_len)
    if length > 4096:
        raise PkgExtractError("Chaîne .pkg invalide")
    raw = handle.read(length)
    if len(raw) < length:
        raise PkgExtractError("Chaîne .pkg tronquée")
    return raw.decode("utf-8", errors="replace")


def list_pkg_entries(pkg_path: Path) -> list[PkgEntry]:
    """Parse a Wallpaper Engine scene.pkg header and return its entry table."""
    pkg_path = Path(pkg_path)
    if not pkg_path.is_file():
        raise PkgExtractError(f"Fichier .pkg introuvable : {pkg_path}")
    file_size = pkg_path.stat().st_size
    with pkg_path.open("rb") as handle:
        magic = _read_u32_str(handle)
        if not magic.startswith("PKGV"):
            raise PkgExtractError(f"Format .pkg non reconnu : {magic!r}")
        raw_count = handle.read(4)
        if len(raw_count) < 4:
            raise PkgExtractError("Compteur d'entrées .pkg manquant")
        (count,) = struct.unpack("<I", raw_count)
        if count > MAX_PKG_ENTRIES:
            raise PkgExtractError(f"Trop d'entrées dans l'archive .pkg ({count})")
        entries: list[PkgEntry] = []
        for _ in range(count):
            name = _read_u32_str(handle)
            meta = handle.read(8)
            if len(meta) < 8:
                raise PkgExtractError("Table d'entrées .pkg tronquée")
            offset, length = struct.unpack("<II", meta)
            entries.append(PkgEntry(name=name, offset=offset, length=length))
        data_base = handle.tell()
        normalized: list[PkgEntry] = []
        for entry in entries:
            abs_offset = data_base + entry.offset
            if entry.length > MAX_ENTRY_BYTES or abs_offset + entry.length > file_size:
                raise PkgExtractError(f"Entrée .pkg hors limites : {entry.name}")
            normalized.append(PkgEntry(name=entry.name, offset=abs_offset, length=entry.length))
        return normalized


def _safe_dest(dest_dir: Path, rel_name: str) -> Path:
    clean_parts = [
        part for part in PurePosixPath(rel_name.replace("\\", "/")).parts
        if part not in {"", ".", ".."}
    ]
    if not clean_parts:
        raise PkgExtractError(f"Nom d'entrée .pkg invalide : {rel_name!r}")
    target = (dest_dir / Path(*clean_parts)).resolve()
    dest_root = dest_dir.resolve()
    try:
        target.relative_to(dest_root)
    except ValueError as error:
        raise PkgExtractError(f"Chemin d'entrée .pkg non sûr : {rel_name!r}") from error
    return target


def extract_pkg(
    pkg_path: Path,
    dest_dir: Path,
    *,
    extensions: set[str] | None = None,
    convert_tex: bool = False,
    runner: Callable = subprocess.run,
) -> list[Path]:
    """Extract assets from a Wallpaper Engine .pkg file safely into dest_dir.

    Uses ``repkg`` when available for full ``.tex`` conversion; otherwise falls
    back to the built-in pure-Python ``.pkg`` unpacker (and ``tex_parser``
    when ``convert_tex=True``).
    """
    pkg_path = Path(pkg_path).expanduser().resolve()
    dest_dir = Path(dest_dir).expanduser().resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)

    repkg = shutil.which("repkg") or shutil.which("RePKG")
    if repkg and extensions is None:
        result = runner(
            [repkg, "extract", "-o", str(dest_dir), str(pkg_path)],
            capture_output=True, text=True, timeout=120, check=False,
        )
        if result.returncode == 0:
            return sorted(p for p in dest_dir.rglob("*") if p.is_file())

    entries = list_pkg_entries(pkg_path)
    extracted: list[Path] = []
    with pkg_path.open("rb") as handle:
        for entry in entries:
            suffix = Path(entry.name).suffix.casefold()
            if extensions is not None and suffix not in extensions:
                continue
            target = _safe_dest(dest_dir, entry.name)
            target.parent.mkdir(parents=True, exist_ok=True)
            handle.seek(entry.offset)
            remaining = entry.length
            with target.open("wb") as out:
                while remaining > 0:
                    chunk = handle.read(min(65536, remaining))
                    if not chunk:
                        break
                    out.write(chunk)
                    remaining -= len(chunk)
            if convert_tex and suffix == ".tex":
                try:
                    converted = extract_tex_file(target, target.parent)
                    if converted:
                        extracted.extend(converted)
                        continue
                except Exception:
                    pass
            extracted.append(target)
    return extracted


def extract_scene_media(pkg_path: Path, dest_dir: Path) -> list[Path]:
    """Extract and convert image/video assets from a Wallpaper Engine scene.pkg."""
    raw_extracted = extract_pkg(pkg_path, dest_dir, convert_tex=True)
    allowed = IMAGE_SUFFIXES | VIDEO_SUFFIXES | {".gif"}
    return [p for p in raw_extracted if p.suffix.casefold() in allowed]
