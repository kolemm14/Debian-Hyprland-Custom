"""Conservative, backend-aware media assessment shared by playback paths."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .metadata import MediaMetadata
from .models import MediaType, PerformanceMode
from .profiles import HardwareContext


class Compatibility(str, Enum):
    COMPATIBLE = "compatible"
    DEMANDING = "demanding"
    UNCERTAIN = "uncertain"
    INCOMPATIBLE = "incompatible"
    INVALID = "invalid"


@dataclass(frozen=True, slots=True)
class PlaybackPlan:
    compatibility: Compatibility
    backend: str
    requested_profile: PerformanceMode
    effective_profile: PerformanceMode
    reasons: tuple[str, ...]
    recommend_optimization: bool = False


def assess_media(
    media: MediaMetadata | None,
    hardware: HardwareContext,
    backend: str,
    requested_profile: PerformanceMode | str,
) -> PlaybackPlan:
    """Assess known facts without claiming driver/backend support we cannot prove."""
    try:
        requested = requested_profile if isinstance(requested_profile, PerformanceMode) else PerformanceMode(requested_profile)
    except ValueError:
        requested = PerformanceMode.AUTO
    base = requested
    if requested == PerformanceMode.AUTO:
        # Missing hardware observations are handled by profiles.select_auto's
        # conservative policy; media pressure can only lower that choice.
        from .profiles import effective_settings
        base = effective_settings(PerformanceMode.AUTO, hardware).effective
    if media is None:
        return PlaybackPlan(Compatibility.UNCERTAIN, backend, requested, base,
                            ("Media metadata is unavailable; native playback will be attempted.",))
    if media.media_type == MediaType.IMAGE:
        return PlaybackPlan(Compatibility.COMPATIBLE, backend, requested, base, ())
    if media.video_stream_present is False or (media.width is not None and media.width <= 0) or (media.height is not None and media.height <= 0):
        return PlaybackPlan(Compatibility.INVALID, backend, requested, base,
                            ("No usable video stream or dimensions were found.",), True)
    reasons: list[str] = []
    known_codec = (media.video_codec or "").casefold()
    if not known_codec:
        reasons.append("Video codec is unknown.")
    backend_limited = backend.casefold() in {"qt", "qt_multimedia", "plasma_plugin"}
    if backend_limited:
        reasons.append("This backend does not expose MPV codec or hardware-decoder controls.")
    if media.color_transfer and media.color_transfer.casefold() in {"smpte2084", "arib-std-b67"}:
        reasons.append("HDR transfer characteristics are present; compatibility depends on the output path.")
    pixels = (media.width or 0) * (media.height or 0)
    high_rate = media.fps is not None and media.fps > 60
    uncommon_codec = known_codec not in {"h264", "avc1", "hevc", "h265", "vp8", "vp9", "av1", "mpeg4"}
    unknown_caps = not hardware.display_info_known or hardware.gpu_class == "unknown"
    demanding = pixels >= 8_000_000 or (pixels >= 3_500_000 and high_rate) or (known_codec in {"av1", "hevc", "h265"} and hardware.cpu_count <= 4)
    if demanding:
        reasons.append("Resolution, frame rate, or codec may increase decode load.")
    if uncommon_codec:
        reasons.append("Codec is outside the common compatibility set; backend support is unknown.")
    if unknown_caps and known_codec not in {"h264", "avc1"}:
        reasons.append("Hardware/backend capabilities are incomplete; no decoder support is assumed.")
    # Manual profiles are preserved. AUTO may step down to reduce load, never up.
    effective = base
    if requested == PerformanceMode.AUTO and demanding:
        effective = PerformanceMode.ECO if base in {PerformanceMode.BALANCED, PerformanceMode.PERFORMANCE} else base
    elif requested == PerformanceMode.AUTO and unknown_caps and known_codec not in {"h264", "avc1"} and base == PerformanceMode.PERFORMANCE:
        effective = PerformanceMode.BALANCED
    if backend_limited or uncommon_codec or not known_codec or (
        unknown_caps and known_codec not in {"h264", "avc1"} and not demanding
    ):
        state = Compatibility.UNCERTAIN
    elif demanding:
        state = Compatibility.DEMANDING
    else:
        state = Compatibility.COMPATIBLE
    return PlaybackPlan(state, backend, requested, effective, tuple(reasons), state in {Compatibility.INVALID, Compatibility.UNCERTAIN})
