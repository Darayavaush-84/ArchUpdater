from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum

from archupdater.domain.versions import compare_versions


class AdvisorySeverity(str, Enum):
    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"
    UNKNOWN = "Unknown"

    @classmethod
    def parse(cls, value: object) -> AdvisorySeverity:
        try:
            return cls(str(value))
        except ValueError:
            return cls.UNKNOWN


URGENT_SEVERITIES = frozenset({AdvisorySeverity.CRITICAL, AdvisorySeverity.HIGH})
_SEVERITY_ORDER = (
    AdvisorySeverity.CRITICAL,
    AdvisorySeverity.HIGH,
    AdvisorySeverity.MEDIUM,
    AdvisorySeverity.LOW,
    AdvisorySeverity.UNKNOWN,
)


@dataclass(frozen=True, slots=True)
class SecurityAdvisory:
    """One Arch Linux vulnerability group (AVG) with the version that fixes it."""

    group_id: str
    packages: tuple[str, ...]
    severity: AdvisorySeverity
    issue_type: str
    fixed_version: str
    issues: tuple[str, ...] = ()
    advisories: tuple[str, ...] = ()

    @property
    def url(self) -> str:
        return f"https://security.archlinux.org/{self.group_id}"

    @property
    def urgent(self) -> bool:
        return self.severity in URGENT_SEVERITIES


def advisories_fixed_by_update(
    advisories: Iterable[SecurityAdvisory],
    *,
    package_name: str,
    current_version: str,
    new_version: str,
) -> list[SecurityAdvisory]:
    """Advisories that affect the installed version and are fixed by the new one."""
    fixed = [
        advisory
        for advisory in advisories
        if package_name in advisory.packages
        and advisory.fixed_version
        and compare_versions(current_version, advisory.fixed_version) < 0
        and compare_versions(new_version, advisory.fixed_version) >= 0
    ]
    return sorted(fixed, key=lambda advisory: (_SEVERITY_ORDER.index(advisory.severity), advisory.group_id))


def has_urgent_advisory(advisories: Iterable[SecurityAdvisory]) -> bool:
    return any(advisory.urgent for advisory in advisories)
