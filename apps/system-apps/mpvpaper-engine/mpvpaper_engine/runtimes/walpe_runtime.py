"""Optional WalPE adapter with per-output confirmation and daemon ownership."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import time
from typing import Callable

from ..config import validate_output_name
from ..systemd import SystemdManager, unit_for_output


class WalpeError(RuntimeError):
    pass


class WalpeRuntime:
    """Control an installed WalPE runtime without taking over external daemons."""

    UNIT_DESCRIPTION = "MPVpaper Engine managed WalPE runtime"

    def __init__(self, *, ctl=None, daemon=None, systemd=None,
                 which: Callable[[str], str | None] = shutil.which,
                 runner: Callable = subprocess.run,
                 environ=None, monotonic: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep,
                 startup_timeout: float = 10.0, apply_timeout: float = 45.0):
        self.which = which
        self.runner = runner
        self.environ = os.environ if environ is None else environ
        self.monotonic = monotonic
        self.sleep = sleep
        self.startup_timeout = startup_timeout
        self.apply_timeout = apply_timeout
        self.ctl = ctl
        self.daemon = daemon
        self.systemd = systemd or SystemdManager(runner=runner)
        self._unit = unit_for_output("walpe")
        self._started_by_adapter = False

    def capabilities(self) -> dict:
        ctl = self.ctl or self.which("walpe-ctl")
        daemon = self.daemon or self.which("walpe-daemon")
        return {
            "available": bool(ctl and daemon),
            "ctl": ctl,
            "daemon": daemon,
            "missing": [name for name, path in (("walpe-ctl", ctl), ("walpe-daemon", daemon)) if not path],
        }

    def _command(self, *args: str, timeout=8.0) -> subprocess.CompletedProcess:
        caps = self.capabilities()
        if not caps["ctl"]:
            raise WalpeError("walpe-ctl is not installed")
        try:
            result = self.runner([caps["ctl"], *args], capture_output=True,
                                 text=True, timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise WalpeError(str(error)) from error
        if result.returncode != 0:
            message = (result.stderr or result.stdout or "WalPE command failed").strip()
            raise WalpeError(message[-2000:])
        return result

    def status(self) -> dict:
        result = self._command("status", "--json")
        try:
            payload = json.loads(result.stdout)
        except (TypeError, json.JSONDecodeError) as error:
            raise WalpeError("WalPE returned invalid status JSON") from error
        if not isinstance(payload, dict) or payload.get("ok") is False:
            raise WalpeError("WalPE status did not confirm a running daemon")
        state = payload.get("state", payload)
        if not isinstance(state, dict) or not isinstance(state.get("monitors"), list):
            raise WalpeError("WalPE status is missing its monitor list")
        return state

    def _start_daemon(self) -> None:
        caps = self.capabilities()
        if not caps["available"]:
            missing = ", ".join(caps["missing"])
            raise WalpeError(f"WalPE runtime is incomplete: {missing}")
        command = ["systemd-run", "--user", "--quiet", f"--unit={self._unit}",
                   f"--description={self.UNIT_DESCRIPTION}",
                   "--property=Type=exec"]
        for key in ("DISPLAY", "WAYLAND_DISPLAY", "XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP",
                    "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "XAUTHORITY"):
            value = self.environ.get(key)
            if value and "\n" not in value and "\r" not in value:
                command.append(f"--setenv={key}={value}")
        command.append(caps["daemon"])
        self.systemd._run(command, check=True)
        self._started_by_adapter = True

    def ensure_running(self) -> tuple[dict, bool]:
        """Return status and whether this adapter owns the systemd daemon unit."""
        try:
            state = self.status()
            details = self.systemd.details("walpe")
            self._started_by_adapter = (
                self._started_by_adapter
                or details.get("description") == self.UNIT_DESCRIPTION
            )
            return state, self._started_by_adapter
        except WalpeError as status_error:
            if self.systemd.unit_status("walpe") in {"active", "activating", "deactivating"}:
                raise WalpeError(
                    f"WalPE systemd unit is already active but status is unavailable; refusing to start a duplicate daemon: {status_error}"
                ) from status_error
        self._start_daemon()
        deadline = self.monotonic() + self.startup_timeout
        last_error = "WalPE daemon did not answer"
        while self.monotonic() < deadline:
            try:
                state = self.status()
                return state, True
            except WalpeError as error:
                last_error = str(error)
                self.sleep(0.2)
        try:
            self.systemd._run(["systemctl", "--user", "stop", self._unit], check=False)
        except Exception:
            pass
        raise WalpeError(f"WalPE did not become ready: {last_error}")

    @staticmethod
    def _monitor(state: dict, output: str) -> dict:
        monitors = state.get("monitors")
        if not isinstance(monitors, list):
            raise WalpeError("WalPE status has no monitor list")
        monitor = next((entry for entry in monitors
                        if isinstance(entry, dict) and entry.get("name") == output), None)
        if monitor is None:
            available = ", ".join(str(entry.get("name", "?")) for entry in monitors
                                   if isinstance(entry, dict)) or "aucun"
            raise WalpeError(f"WalPE ne connaît pas l’écran {output}; sorties WalPE : {available}")
        return monitor

    def apply(self, output: str, path: str | Path) -> dict:
        if output != "*" and not validate_output_name(output):
            raise ValueError("invalid monitor name")
        target = Path(path).expanduser().resolve(strict=True)
        state, owned = self.ensure_running()
        if output != "*":
            self._monitor(state, output)
        args = ["open", str(target)]
        if output != "*":
            args.extend(["--monitor", output])
        self._command(*args, timeout=30.0)

        deadline = self.monotonic() + self.apply_timeout
        targets = None if output == "*" else [output]
        while self.monotonic() < deadline:
            state = self.status()
            monitors = state["monitors"]
            selected = [item for item in monitors if isinstance(item, dict)
                        and (targets is None or item.get("name") in targets)]
            if targets is not None and not selected:
                raise WalpeError(f"WalPE output disappeared while applying {target}")
            failures = [item for item in selected if item.get("load_error")]
            if failures:
                detail = "; ".join(f"{item.get('name')}: {item['load_error']}" for item in failures)
                raise WalpeError(f"WalPE a refusé le fond et a conservé/restauré l’ancien : {detail}")
            def matches(item):
                current = item.get("current")
                try:
                    return isinstance(current, str) and Path(current).expanduser().resolve() == target
                except OSError:
                    return False
            if selected and all(matches(item) and not item.get("loading") for item in selected):
                return {"ok": True, "runtime": "walpe", "output": output,
                        "path": str(target), "daemon_owned": owned, "monitors": selected}
            self.sleep(0.25)
        raise WalpeError(f"WalPE n’a pas confirmé l’application de {target} après {self.apply_timeout:g} s")

    def stop_owned_daemon(self) -> bool:
        """Stop only the systemd unit created by this adapter; never quit an external daemon."""
        details = self.systemd.details("walpe")
        owned = self._started_by_adapter or details.get("description") == self.UNIT_DESCRIPTION
        if not owned or self.systemd.unit_status("walpe") not in {
            "active", "activating", "deactivating"
        }:
            return False
        self.systemd._run(["systemctl", "--user", "stop", self._unit], check=True)
        self._started_by_adapter = False
        return True
