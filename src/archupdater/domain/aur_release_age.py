from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum


AUR_RELEASE_DELAY_OPTIONS_HOURS = (0, 24, 48, 72, 96, 120)
DEFAULT_AUR_RELEASE_DELAY_HOURS = 72


class AurReleaseHoldReason(str, Enum):
    RECENTLY_PUBLISHED = "recently_published"
    UNKNOWN_PUBLICATION_TIME = "unknown_publication_time"
    CHANGED_SINCE_CHECK = "changed_since_check"


@dataclass(frozen=True, slots=True)
class AurReleaseHold:
    reason: AurReleaseHoldReason
    held_until: datetime | None = None


def aur_release_hold(
    last_modified: int | None,
    *,
    delay_hours: int,
    now: datetime,
) -> AurReleaseHold | None:
    """Return the hold for an AUR update modified at ``last_modified`` (Unix time)."""
    if delay_hours <= 0:
        return None
    if last_modified is None or last_modified <= 0:
        return AurReleaseHold(AurReleaseHoldReason.UNKNOWN_PUBLICATION_TIME)
    try:
        modified_at = datetime.fromtimestamp(last_modified, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return AurReleaseHold(AurReleaseHoldReason.UNKNOWN_PUBLICATION_TIME)
    current = now.astimezone(timezone.utc)
    held_until = modified_at + timedelta(hours=delay_hours)
    if current >= held_until:
        return None
    return AurReleaseHold(AurReleaseHoldReason.RECENTLY_PUBLISHED, held_until=held_until)
