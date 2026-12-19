from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from archupdater.domain.aur_release_age import aur_release_hold
from archupdater.domain.enums import UpdateSource
from archupdater.domain.package_metadata import AurPackageMetadata
from archupdater.domain.packages import PackageUpdate


def release_delay_applies(package: PackageUpdate) -> bool:
    """Development packages track upstream commits, so their AUR age says nothing."""
    metadata = package.source_metadata
    return (
        package.source is UpdateSource.AUR
        and isinstance(metadata, AurPackageMetadata)
        and not metadata.dynamic_version
    )


def apply_release_holds(
    packages: Iterable[PackageUpdate],
    *,
    delay_hours: int,
    now: datetime,
    deselect_held: bool,
) -> None:
    """Evaluate the AUR release-age hold of each package at ``now``."""
    for package in packages:
        if not release_delay_applies(package):
            continue
        metadata = package.source_metadata
        assert isinstance(metadata, AurPackageMetadata)
        metadata.release_delay_hours = delay_hours if delay_hours > 0 else None
        hold = aur_release_hold(
            metadata.last_modified_timestamp,
            delay_hours=delay_hours,
            now=now,
        )
        package.release_hold = hold
        if hold is None:
            package.release_hold_overridden = False
        elif deselect_held and not package.release_hold_overridden:
            package.selected = False
