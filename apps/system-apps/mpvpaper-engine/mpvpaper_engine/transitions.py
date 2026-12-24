"""Honest, resource-safe desktop wallpaper transitions for MPVpaper Engine."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import shutil
import subprocess
import time
from typing import Any, Callable

from .models import MediaType, PerformanceMode, TransitionType

LOGGER = logging.getLogger(__name__)

MIN_TRANSITION_MS = 0
MAX_TRANSITION_MS = 3000
DEFAULT_TRANSITION_MS = 500


@dataclass(frozen=True, slots=True)
class TransitionSpec:
    transition_type: TransitionType = TransitionType.FADE
    duration_ms: int = DEFAULT_TRANSITION_MS
    enabled: bool = True

    def normalized(self) -> "TransitionSpec":
        try:
            t_type = (
                self.transition_type
                if isinstance(self.transition_type, TransitionType)
                else TransitionType(str(self.transition_type))
            )
        except ValueError:
            t_type = TransitionType.NONE
        ms = max(MIN_TRANSITION_MS, min(MAX_TRANSITION_MS, int(self.duration_ms)))
        if not self.enabled or ms == 0:
            t_type = TransitionType.NONE
        return TransitionSpec(transition_type=t_type, duration_ms=ms, enabled=bool(self.enabled))


@dataclass(frozen=True, slots=True)
class TransitionResult:
    requested: str
    applied: str
    duration_ms: int
    backend: str
    used_fallback: bool = False
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "requested": self.requested,
            "applied": self.applied,
            "duration_ms": self.duration_ms,
            "backend": self.backend,
            "used_fallback": self.used_fallback,
            "reason": self.reason,
        }


def detect_transition_capabilities(*, has_mpv_ipc: bool = True, which: Callable[[str], str | None] = shutil.which) -> dict[str, Any]:
    """Report which transitions are genuinely supported on the current desktop."""
    swww_available = which("swww") is not None
    supported: dict[str, dict[str, Any]] = {
        TransitionType.NONE.value: {
            "supported": True,
            "backend": "direct",
            "fallback": None,
            "note": "Changement immédiat sans coût GPU.",
        },
        TransitionType.FADE.value: {
            "supported": bool(has_mpv_ipc or swww_available),
            "backend": "mpv-brightness" if has_mpv_ipc else ("swww" if swww_available else "none"),
            "fallback": TransitionType.NONE.value,
            "note": "Fondu fluide via la luminosité MPV sans second décodeur vidéo."
            if has_mpv_ipc
            else ("Fondu natif via swww." if swww_available else "Backend de fondu indisponible."),
        },
        TransitionType.CROSSFADE.value: {
            "supported": swww_available,
            "backend": "swww" if swww_available else ("mpv-brightness" if has_mpv_ipc else "none"),
            "fallback": TransitionType.FADE.value if has_mpv_ipc else TransitionType.NONE.value,
            "note": "Fondu croisé natif pour images via swww; repli en fondu simple sur vidéo MPV."
            if swww_available
            else "Surface double absente sous mpvpaper : repli honnête en fondu simple.",
        },
        TransitionType.DISSOLVE.value: {
            "supported": swww_available,
            "backend": "swww" if swww_available else ("mpv-brightness" if has_mpv_ipc else "none"),
            "fallback": TransitionType.FADE.value if has_mpv_ipc else TransitionType.NONE.value,
            "note": "Dissolution via swww pour images; repli en fondu simple sur vidéo MPV."
            if swww_available
            else "Repli en fondu simple (swww absent).",
        },
        TransitionType.SLIDE.value: {
            "supported": swww_available,
            "backend": "swww" if swww_available else ("mpv-brightness" if has_mpv_ipc else "none"),
            "fallback": TransitionType.FADE.value if has_mpv_ipc else TransitionType.NONE.value,
            "note": "Glissement via swww pour images; repli en fondu simple sur vidéo MPV."
            if swww_available
            else "Repli en fondu simple (swww absent).",
        },
    }
    return {
        "has_mpv_ipc": bool(has_mpv_ipc),
        "has_swww": swww_available,
        "transitions": supported,
    }


def resolve_transition(
    spec: TransitionSpec,
    *,
    media_type: MediaType | None = None,
    performance_profile: PerformanceMode = PerformanceMode.AUTO,
    has_mpv_ipc: bool = True,
    which: Callable[[str], str | None] = shutil.which,
) -> TransitionResult:
    norm = spec.normalized()
    requested = norm.transition_type.value
    if norm.transition_type == TransitionType.NONE:
        return TransitionResult(requested, TransitionType.NONE.value, 0, "direct")
    if performance_profile == PerformanceMode.ECO:
        return TransitionResult(
            requested,
            TransitionType.NONE.value,
            0,
            "direct",
            used_fallback=True,
            reason="eco_profile",
        )
    swww_ok = which("swww") is not None and media_type == MediaType.IMAGE
    if norm.transition_type in {TransitionType.CROSSFADE, TransitionType.DISSOLVE, TransitionType.SLIDE}:
        if swww_ok:
            return TransitionResult(requested, requested, norm.duration_ms, "swww")
        if has_mpv_ipc:
            return TransitionResult(
                requested,
                TransitionType.FADE.value,
                norm.duration_ms,
                "mpv-brightness",
                used_fallback=True,
                reason="single_surface_mpv_fallback",
            )
        return TransitionResult(
            requested,
            TransitionType.NONE.value,
            0,
            "direct",
            used_fallback=True,
            reason="backend_unavailable",
        )
    if norm.transition_type == TransitionType.FADE:
        if has_mpv_ipc:
            return TransitionResult(requested, TransitionType.FADE.value, norm.duration_ms, "mpv-brightness")
        if swww_ok:
            return TransitionResult(requested, TransitionType.FADE.value, norm.duration_ms, "swww")
        return TransitionResult(
            requested,
            TransitionType.NONE.value,
            0,
            "direct",
            used_fallback=True,
            reason="backend_unavailable",
        )
    return TransitionResult(requested, TransitionType.NONE.value, 0, "direct", used_fallback=True, reason="unsupported")


def _ease_in_out(t: float) -> float:
    return t * t * (3.0 - 2.0 * t)


def run_mpv_brightness_fade(
    mpv_client: Any,
    load_fn: Callable[[], None],
    duration_ms: int,
    *,
    base_brightness: float = 0.0,
    steps: int = 8,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Perform a single-surface smooth fade via MPV brightness without extra decoders."""
    total_s = max(0.0, min(MAX_TRANSITION_MS, int(duration_ms))) / 1000.0
    if total_s <= 0.04 or mpv_client is None:
        load_fn()
        return False
    half_s = total_s / 2.0
    step_count = max(2, min(steps, 16))
    step_sleep = half_s / step_count
    try:
        for i in range(1, step_count + 1):
            progress = _ease_in_out(i / step_count)
            value = base_brightness + (-100.0 - base_brightness) * progress
            mpv_client.set_property("brightness", round(value, 2))
            sleep(step_sleep)
        load_fn()
        for i in range(1, step_count + 1):
            progress = _ease_in_out(i / step_count)
            value = -100.0 + (base_brightness - (-100.0)) * progress
            mpv_client.set_property("brightness", round(value, 2))
            sleep(step_sleep)
        return True
    except Exception as error:
        LOGGER.debug("MPV fade interrupted, restoring brightness: %s", error)
        try:
            mpv_client.set_property("brightness", round(base_brightness, 2))
        except Exception:
            pass
        load_fn()
        return False


def swww_transition_args(transition_type: TransitionType | str, duration_ms: int) -> list[str]:
    selected = (
        transition_type
        if isinstance(transition_type, TransitionType)
        else TransitionType(str(transition_type))
    )
    mapping = {
        TransitionType.NONE: "none",
        TransitionType.FADE: "fade",
        TransitionType.CROSSFADE: "fade",
        TransitionType.DISSOLVE: "random",
        TransitionType.SLIDE: "left",
    }
    return [
        "--transition-type",
        mapping.get(selected, "fade"),
        "--transition-duration",
        f"{max(0.0, duration_ms / 1000.0):.2f}",
    ]


def apply_swww_transition(
    path: str,
    output: str,
    transition_type: TransitionType | str,
    duration_ms: int,
    *,
    runner: Callable[..., Any] = subprocess.run,
) -> bool:
    cmd = ["swww", "img", path, *swww_transition_args(transition_type, duration_ms)]
    if output and output != "*":
        cmd.extend(["--outputs", output])
    try:
        result = runner(cmd, capture_output=True, text=True, timeout=10, check=False)
        return getattr(result, "returncode", 1) == 0
    except Exception as error:
        LOGGER.debug("swww transition failed: %s", error)
        return False
