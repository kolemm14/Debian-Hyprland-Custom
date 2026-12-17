import struct
import tempfile
import unittest
from pathlib import Path

from mpvpaper_engine.pkg_extractor import (
    PkgExtractError,
    extract_pkg,
    extract_scene_media,
    list_pkg_entries,
)


def _build_pkg(path: Path, entries: list[tuple[str, bytes]]) -> None:
    magic = b"PKGV0018"
    header = bytearray()
    header += struct.pack("<I", len(magic)) + magic
    header += struct.pack("<I", len(entries))
    offset = 0
    payload = bytearray()
    for name, data in entries:
        encoded = name.encode("utf-8")
        header += struct.pack("<I", len(encoded)) + encoded
        header += struct.pack("<II", offset, len(data))
        payload += data
        offset += len(data)
    path.write_bytes(bytes(header) + bytes(payload))


class PkgExtractorTests(unittest.TestCase):
    def test_list_and_extract_pkg_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "scene.pkg"
            _build_pkg(pkg, [
                ("materials/bg.png", b"\x89PNG\r\n\x1a\nhello"),
                ("scene.json", b'{"objects":[]}'),
            ])
            entries = list_pkg_entries(pkg)
            self.assertEqual([e.name for e in entries], ["materials/bg.png", "scene.json"])

            out = root / "out"
            extracted = extract_pkg(pkg, out, extensions={".png"})
            self.assertEqual(extracted, [(out / "materials/bg.png").resolve()])
            self.assertEqual((out / "materials/bg.png").read_bytes(), b"\x89PNG\r\n\x1a\nhello")
            self.assertFalse((out / "scene.json").exists())

    def test_rejects_invalid_magic(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "bad.pkg"
            pkg.write_bytes(struct.pack("<I", 4) + b"NOPE")
            with self.assertRaises(PkgExtractError):
                list_pkg_entries(pkg)

    def test_sanitizes_traversal_entry_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "evil.pkg"
            _build_pkg(pkg, [("../../etc/passwd", b"safe")])
            out = root / "out"
            extracted = extract_pkg(pkg, out)
            self.assertEqual(len(extracted), 1)
            self.assertTrue(extracted[0].is_relative_to(out.resolve()))

    def test_extract_scene_media_decodes_tex(self):
        # Minimal TEXV0005 + TEXI0001 + TEXB0001 2x2 RGBA8888 texture.
        pixels = bytes([255, 0, 0, 255] * 4)
        tex = bytearray()
        tex += b"TEXV0005\x00"
        tex += b"TEXI0001\x00"
        tex += struct.pack("<7i", 0, 0, 2, 2, 2, 2, 0)
        tex += b"TEXB0001\x00"
        tex += struct.pack("<i", 1)  # image_count
        tex += struct.pack("<i", 1)  # mipmap_count
        tex += struct.pack("<3i", 2, 2, len(pixels))
        tex += pixels

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "scene.pkg"
            _build_pkg(pkg, [("materials/bg.tex", bytes(tex)), ("scene.json", b"{}")])
            out = root / "out"
            media = extract_scene_media(pkg, out)
            self.assertEqual(len(media), 1)
            self.assertIn(media[0].suffix.casefold(), {".png", ".bmp"})
            self.assertTrue(media[0].is_file())
