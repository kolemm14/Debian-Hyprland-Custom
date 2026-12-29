"""Bounded Unix socket JSONL client for pericored."""

from __future__ import annotations

import json
import os
import socket
from typing import Any

MAX_IPC_RESPONSE_BYTES = 4 * 1024 * 1024


def socket_path() -> str:
    if configured := os.environ.get("PERIPHX_SOCKET"):
        return configured
    if runtime_dir := os.environ.get("XDG_RUNTIME_DIR"):
        return os.path.join(runtime_dir, "periphx", "pericored.sock")
    return "/tmp/periphx-pericored.sock"


def request(
    method: str,
    params: dict[str, Any] | None = None,
    request_id: str = "periphx",
    timeout: float = 2.5,
) -> Any:
    payload = {"method": method, "request_id": request_id, "params": params or {}}
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(timeout)
        client.connect(socket_path())
        client.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        response = client.makefile("rb").readline(MAX_IPC_RESPONSE_BYTES + 1)
    if len(response) > MAX_IPC_RESPONSE_BYTES:
        raise RuntimeError("réponse IPC pericored trop volumineuse")
    if not response:
        raise RuntimeError("pericored n'a pas répondu")
    decoded = json.loads(response)
    if not decoded.get("ok"):
        error = decoded.get("error") or {}
        raise RuntimeError(error.get("message", "erreur IPC inconnue"))
    return decoded.get("result")


def list_devices() -> list[dict[str, Any]] | None:
    try:
        result = request("list_devices") or {}
        devices = result.get("devices")
        return devices if isinstance(devices, list) else []
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError):
        return None
