"""Small systemd-user abstraction preserving the current transient units."""

from __future__ import annotations

from pathlib import Path
import os
import re
import hashlib
import shutil
import subprocess
import sys
from typing import Callable

from .config import validate_output_name
from .system_integration import detect_environment


UNIT_PREFIX = "mpvpaper-engine-wallpaper"
COMMAND_TIMEOUT = 8.0


class SystemdError(RuntimeError):
    pass


def unit_for_output(output: str) -> str:
    if not validate_output_name(output):
        raise ValueError("invalid output name")
    suffix = "all" if output == "*" else re.sub(r"[^A-Za-z0-9_.-]", "-", output)
    return f"{UNIT_PREFIX}-{suffix}.service"


def runtime_description(runtime, wallpaper):
    identity = str(Path(wallpaper).expanduser().resolve()).encode()
    return f"mpvpaper-engine:{runtime}:{hashlib.sha256(identity).hexdigest()}"


def _default_runner(command, **options):
    return subprocess.run(command, **options)


class SystemdManager:
    def __init__(self, runner: Callable = _default_runner):
        self._runner = runner

    def _run(self, command, *, check=False):
        try:
            result = self._runner(
                command, capture_output=True, text=True,
                timeout=COMMAND_TIMEOUT, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise SystemdError(str(error)) from error
        if check and result.returncode != 0:
            message = result.stderr.strip() or result.stdout.strip() or "systemd command failed"
            raise SystemdError(message)
        return result

    def start_output(
        self,
        output: str,
        wallpaper: Path,
        mpv_options: str,
        *,
        auto_pause: bool = True,
        backend: str | None = None,
        socket_path: Path | None = None,
        geometry: tuple[int, int, int, int] | None = None,
    ) -> None:
        if not validate_output_name(output):
            raise ValueError("invalid output name")
        wallpaper = Path(wallpaper).expanduser()
        if not wallpaper.is_file():
            raise ValueError(f"wallpaper does not exist: {wallpaper}")

        selected_backend = backend
        if selected_backend is None:
            selected_backend = detect_environment(which=shutil.which).video_backend
        if selected_backend in {"unsupported", "plasma_plugin"}:
            selected_backend = "mpvpaper"

        if output != "*":
            # A previous wildcard unit must not retain ownership of the desktop.
            self.stop_output("*")

        if selected_backend in {"gnome_wayland", "x11_mpv"}:
            player_backend = "gnome-wayland" if selected_backend == "gnome_wayland" else "x11"
            if player_backend == "x11" and shutil.which("mpv") is None:
                raise SystemdError("mpv is not installed")
            pkg_root = str(Path(__file__).resolve().parents[1])
            existing_pp = os.environ.get("PYTHONPATH", "")
            pythonpath = f"{pkg_root}:{existing_pp}" if existing_pp else pkg_root
            command = [
                "systemd-run", "--user", "--quiet",
                f"--unit={unit_for_output(output)}", "--property=Type=exec",
                f"--description={runtime_description(selected_backend, wallpaper)}",
                f"--setenv=PYTHONPATH={pythonpath}",
            ]
            for env_key in ("DISPLAY", "WAYLAND_DISPLAY", "XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP"):
                val = os.environ.get(env_key)
                if val:
                    command.append(f"--setenv={env_key}={val}")
            target_socket = socket_path or (
                Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
                / "mpvpaper-engine"
                / "mpv"
                / f"{'all' if output == '*' else re.sub(r'[^A-Za-z0-9_.-]', '-', output)}.sock"
            )
            command.extend([
                sys.executable, "-m", "mpvpaper_engine.desktop_player",
                "--backend", player_backend,
                "--output", output,
                "--socket", str(target_socket),
            ])
            if geometry is not None and len(geometry) == 4:
                command.extend(["--geometry", f"{geometry[0]},{geometry[1]},{geometry[2]}x{geometry[3]}"])
            if mpv_options:
                command.extend(["--mpv-options", mpv_options])
            command.append(str(wallpaper))
            self._run(command, check=True)
            return

        executable = shutil.which("mpvpaper")
        if executable is None:
            raise SystemdError("mpvpaper is not installed")
        command = [
            "systemd-run", "--user", "--quiet",
            f"--unit={unit_for_output(output)}", "--property=Type=exec",
            f"--description={runtime_description('mpvpaper', wallpaper)}", executable,
        ]
        if auto_pause:
            command.extend(["--auto-pause", "--auto-mode", "full"])
        command.extend(["--mpv-options", mpv_options, output, str(wallpaper)])
        self._run(command, check=True)

    def stop_output(self, output: str) -> None:
        self._run(["systemctl", "--user", "stop", unit_for_output(output)], check=False)

    def restart_output(self, output: str) -> None:
        self._run(["systemctl", "--user", "restart", unit_for_output(output)], check=True)

    def unit_status(self, output: str) -> str:
        result = self._run([
            "systemctl", "--user", "is-active", unit_for_output(output),
        ])
        status = result.stdout.strip()
        if status in {"active", "activating", "deactivating", "failed", "inactive"}:
            return status
        return "unknown"

    def details(self, output):
        result = self._run(["systemctl", "--user", "show", unit_for_output(output),
                            "--property=ActiveState,SubState,MainPID,ExecMainStatus,Description,LoadState"])
        values = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
        return {"state": values.get("ActiveState", "unknown"),
                "substate": values.get("SubState", "unknown"),
                "process": int(values.get("MainPID", "0") or 0),
                "exit_code": int(values.get("ExecMainStatus", "0") or 0),
                "description": values.get("Description", ""),
                "load_state": values.get("LoadState", "not-found")}

    def stop_checked(self, output):
        if self.details(output)["load_state"] == "not-found":
            return
        self._run(["systemctl", "--user", "stop", unit_for_output(output)], check=True)
        self._run(["systemctl", "--user", "reset-failed", unit_for_output(output)])
