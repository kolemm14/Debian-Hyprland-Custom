"""Optional OpenRGB SDK TCP client for PeriphX.

Pure Python stdlib implementation (no third-party dependency). Only talks to a
running OpenRGB SDK server (default 127.0.0.1:6742). Never sends raw HID packets.
"""

from __future__ import annotations

import shutil
import socket
import struct
from typing import Any

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 6742
HEADER = struct.Struct("<4sIII")
MAGIC = b"ORGB"
CMD_GET_CONTROLLER_COUNT = 0
CMD_GET_CONTROLLER_DATA = 1
CMD_SET_CLIENT_NAME = 50
MAX_PACKET_BYTES = 2 * 1024 * 1024


def openrgb_binary_available() -> bool:
    return shutil.which("openrgb") is not None


def _send_packet(sock: socket.socket, device_idx: int, cmd: int, payload: bytes = b"") -> None:
    sock.sendall(HEADER.pack(MAGIC, device_idx, cmd, len(payload)) + payload)


def _recv_exact(sock: socket.socket, size: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < size:
        chunk = sock.recv(size - len(chunks))
        if not chunk:
            raise ConnectionError("connexion OpenRGB interrompue")
        chunks.extend(chunk)
    return bytes(chunks)


def _recv_packet(sock: socket.socket) -> tuple[int, int, bytes]:
    magic, device_idx, cmd, length = HEADER.unpack(_recv_exact(sock, HEADER.size))
    if magic != MAGIC:
        raise ValueError("en-tête OpenRGB invalide")
    if length > MAX_PACKET_BYTES:
        raise ValueError("réponse OpenRGB trop volumineuse")
    return device_idx, cmd, _recv_exact(sock, length) if length else b""


def _read_string(buf: bytes, offset: int) -> tuple[str, int]:
    if offset + 2 > len(buf):
        return "", len(buf)
    length = struct.unpack_from("<H", buf, offset)[0]
    offset += 2
    end = min(len(buf), offset + length)
    raw = buf[offset:end].rstrip(b"\x00")
    return raw.decode("utf-8", errors="replace"), end


def _parse_controller(index: int, data: bytes) -> dict[str, Any]:
    offset = 4  # data_size
    if offset + 4 > len(data):
        return {"index": index, "name": f"Controller {index}", "type": "unknown", "zones": []}
    device_type = struct.unpack_from("<i", data, offset)[0]
    offset += 4
    name, offset = _read_string(data, offset)
    vendor, offset = _read_string(data, offset) if offset + 2 <= len(data) else ("", offset)
    description, offset = _read_string(data, offset)
    _version, offset = _read_string(data, offset)
    serial, offset = _read_string(data, offset)
    location, offset = _read_string(data, offset)
    return {
        "index": index,
        "name": name or f"Controller {index}",
        "vendor": vendor,
        "description": description,
        "serial": serial,
        "location": location,
        "type_id": device_type,
    }


def list_devices(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, timeout: float = 1.5) -> dict[str, Any]:
    """Query a running OpenRGB SDK server for compatible RGB devices."""
    binary = openrgb_binary_available()
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            _send_packet(sock, 0, CMD_SET_CLIENT_NAME, b"PeriphX\x00")
            _send_packet(sock, 0, CMD_GET_CONTROLLER_COUNT)
            _, _, count_payload = _recv_packet(sock)
            if len(count_payload) < 4:
                return {
                    "binary_installed": binary,
                    "server_running": True,
                    "devices": [],
                    "error": "réponse count OpenRGB invalide",
                }
            count = min(struct.unpack("<I", count_payload[:4])[0], 64)
            devices: list[dict[str, Any]] = []
            for index in range(count):
                _send_packet(sock, index, CMD_GET_CONTROLLER_DATA)
                _, _, data = _recv_packet(sock)
                devices.append(_parse_controller(index, data))
            return {
                "binary_installed": binary,
                "server_running": True,
                "host": host,
                "port": port,
                "devices": devices,
                "error": None,
            }
    except OSError:
        return {
            "binary_installed": binary,
            "server_running": False,
            "host": host,
            "port": port,
            "devices": [],
            "error": (
                "serveur OpenRGB SDK non démarré (lancez `openrgb --server`)"
                if binary
                else "OpenRGB non installé"
            ),
        }
    except (ValueError, struct.error, ConnectionError) as error:
        return {
            "binary_installed": binary,
            "server_running": False,
            "host": host,
            "port": port,
            "devices": [],
            "error": str(error),
        }
