#!/usr/bin/env python3
"""What the "AI usage" bar module shows: one JSON line.

claude: tokens used in the current 5 hour window (from ~/.claude), and how many sessions are open now.
codex:  the account limits Codex itself reported last (from ~/.codex), already as a fraction.
Arguments: "claude", "codex" (default: both). --refresh-codex reads current usage
from the signed-in Codex account. --reset-credits includes the reset balance.
"""
import glob
import json
import os
import select
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

WINDOW = 5 * 3600


def claude():
    home = os.path.expanduser("~/.claude")
    now = time.time()
    if not os.path.isdir(home):
        return {"available": False}
    sessions = 0
    for path in glob.glob(os.path.join(home, "sessions", "*.json")):
        try:
            with open(path) as f:
                pid = json.load(f).get("pid")
            if pid and os.path.exists(f"/proc/{pid}"):
                sessions += 1
        except Exception:
            continue
    entries = {}
    for path in glob.glob(os.path.join(home, "projects", "*", "*.jsonl")):
        try:
            if now - os.path.getmtime(path) > WINDOW * 2:
                continue
            with open(path, errors="ignore") as f:
                for line in f:
                    if '"usage"' not in line:
                        continue
                    try:
                        data = json.loads(line)
                        ts = datetime.fromisoformat(data["timestamp"].replace("Z", "+00:00")).timestamp()
                        if now - ts > WINDOW * 2:
                            continue
                        message = data["message"]
                        usage = message["usage"]
                        key = (message.get("id"), data.get("requestId"))
                        entries[key] = (ts, usage.get("input_tokens", 0) + usage.get("output_tokens", 0)
                                        + usage.get("cache_creation_input_tokens", 0))
                    except Exception:
                        continue
        except OSError:
            continue
    tokens, start = 0, None
    for ts, count in sorted(entries.values()):
        if start is None or ts >= start + WINDOW:
            start, tokens = ts - ts % 3600, 0
        tokens += count
    if start is None or now >= start + WINDOW:
        tokens, start = 0, None
    return {"available": True, "sessions": sessions, "tokens": tokens, "resetsAt": int(start + WINDOW) if start else 0}


def codex():
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    latest = None
    def mtime(p):
        try:
            return p.stat().st_mtime
        except OSError:
            return 0
    paths = sorted((home / "sessions").glob("**/*.jsonl"), key=mtime, reverse=True)
    for path in paths:
        if time.time() - mtime(path) > 7 * 86400:
            break  # Sorted newest first; sessions older than a week hold no current limits
        try:
            with path.open(errors="replace") as stream:
                for line in stream:
                    try:
                        event = json.loads(line)
                        payload = event.get("payload", {})
                        limits = payload.get("rate_limits")
                        if (event.get("type") != "event_msg" or payload.get("type") != "token_count"
                                or not isinstance(limits, dict)
                                or limits.get("limit_id") not in (None, "codex")
                                or not isinstance(limits.get("primary"), dict)):
                            continue
                        timestamp = event.get("timestamp", "")
                        if latest is None or timestamp > latest[0]:
                            latest = (timestamp, limits)
                    except (ValueError, TypeError, AttributeError):
                        continue
        except OSError:
            continue
    if latest is None:
        return {"available": False}
    try:
        observed = datetime.fromisoformat(latest[0].replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError, OverflowError):
        observed = 0
    primary = latest[1]["primary"]
    secondary = latest[1].get("secondary") or {}
    now = time.time()

    def pct(window):  # A window that has already reset stays empty until Codex reports again
        reset = window.get("resets_at") or 0
        return 0 if reset and reset < now else (window.get("used_percent") or 0) / 100
    return {"available": True, "observedAt": observed, "percentage": pct(primary), "resetsAt": primary.get("resets_at") or 0,
            "weeklyAvailable": isinstance(secondary.get("used_percent"), (int, float)),
            "weeklyPercentage": pct(secondary), "weeklyResetsAt": secondary.get("resets_at") or 0}


def codex_account_limits():
    # Use the CLI's read-only account method. Never open or export its credentials.
    try:
        with subprocess.Popen(
            ["codex", "app-server", "--listen", "stdio://"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            bufsize=0,
        ) as server:
            try:
                deadline = time.monotonic() + 8
                pending = b""

                def send(message):
                    server.stdin.write(json.dumps(message).encode() + b"\n")

                def response(request_id):
                    nonlocal pending
                    while time.monotonic() < deadline:
                        if b"\n" in pending:
                            line, pending = pending.split(b"\n", 1)
                            try:
                                message = json.loads(line)
                            except ValueError:
                                continue
                            if isinstance(message, dict) and message.get("id") == request_id:
                                return message.get("result")
                            continue
                        until = max(0, deadline - time.monotonic())
                        if not select.select([server.stdout], [], [], until)[0]:
                            break
                        data = os.read(server.stdout.fileno(), 4096)
                        if not data or len(pending) + len(data) > 1024 * 1024:
                            break
                        pending += data
                    return None

                send({"id": 1, "method": "initialize", "params": {
                    "clientInfo": {"name": "end4pc", "title": "end4pC", "version": "1"},
                }})
                if response(1) is None:
                    return None
                send({"method": "initialized"})
                send({"id": 2, "method": "account/rateLimits/read"})
                return response(2)
            finally:
                server.terminate()
                try:
                    server.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    server.kill()
    except (OSError, ValueError):
        return None


def codex_live_usage(result):
    if not isinstance(result, dict):
        return None
    buckets = result.get("rateLimitsByLimitId") or {}
    limits = buckets.get("codex") or result.get("rateLimits")
    if not isinstance(limits, dict) or limits.get("limitId") not in (None, "codex"):
        return None

    def read_window(window):
        if not isinstance(window, dict) or type(window.get("usedPercent")) is not int:
            return None
        reset = window.get("resetsAt")
        reset = reset if type(reset) is int and reset > 0 else 0
        return min(100, max(0, window["usedPercent"])) / 100, reset

    primary = read_window(limits.get("primary"))
    weekly = read_window(limits.get("secondary"))
    if primary is None and weekly is None:
        return None
    percentage, reset = primary or (0, 0)
    weekly_percentage, weekly_reset = weekly or (0, 0)
    return {"available": primary is not None, "observedAt": time.time(), "live": True,
            "percentage": percentage, "resetsAt": reset, "weeklyAvailable": weekly is not None,
            "weeklyPercentage": weekly_percentage, "weeklyResetsAt": weekly_reset}


def codex_reset_balance(result):
    summary = result.get("rateLimitResetCredits") if isinstance(result, dict) else None
    count = summary.get("availableCount") if isinstance(summary, dict) else None
    if type(count) is not int or not 0 <= count <= 2**31 - 1:
        return None
    expiries = []
    credits = summary.get("credits")
    if isinstance(credits, list):
        for credit in credits:
            if not isinstance(credit, dict) or credit.get("status") != "available":
                continue
            expiry = credit.get("expiresAt", -1)
            if expiry is None:
                expiries.append(0)
            elif type(expiry) is int and 0 < expiry <= 253402300799:
                expiries.append(expiry)
            else:
                expiries.append(-1)
        expiries.sort(key=lambda expiry: (expiry <= 0, expiry))
    return count, expiries[:count]


if __name__ == "__main__":
    reset_credits = "--reset-credits" in sys.argv[1:]
    refresh_codex = "--refresh-codex" in sys.argv[1:]
    want = [arg for arg in sys.argv[1:] if arg in ("claude", "codex")] or ["claude", "codex"]
    out = {}
    for name, fn in (("claude", claude), ("codex", codex)):
        if name in want:
            try:
                out[name] = fn()  # One failing provider must not stop the others
            except Exception:
                out[name] = {"available": False}
    if (refresh_codex or reset_credits) and "codex" in out:
        account = codex_account_limits()
        if refresh_codex and (live := codex_live_usage(account)) is not None:
            out["codex"] = live
        if reset_credits and (balance := codex_reset_balance(account)) is not None:
            out["codex"]["availableResets"], out["codex"]["resetExpiries"] = balance
    print(json.dumps(out, separators=(",", ":")))
