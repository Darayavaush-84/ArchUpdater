from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QCoreApplication

from archupdater import __version__
from archupdater.domain.security_advisories import AdvisorySeverity, SecurityAdvisory
from archupdater.services.io_limits import read_limited


OpenUrl = Callable[[str, float], bytes]

_GROUP_ID_RE = re.compile(r"^AVG-[0-9]{1,9}$")
_ISSUE_ID_RE = re.compile(r"^(?:CVE-[0-9]{4}-[0-9]{1,9}|ASA-[0-9]{6}-[0-9]{1,9})$")
_PACKAGE_NAME_RE = re.compile(r"^[A-Za-z0-9@._+-]{1,255}$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9._+:~-]{1,255}$")


def _default_open_url(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": f"ArchUpdater/{__version__}"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        try:
            return read_limited(response, ArchSecurityService.MAX_FEED_BYTES)
        except ValueError as exc:
            raise OSError("Arch Linux security feed is too large.") from exc


@dataclass(slots=True)
class ArchSecurityResult:
    advisories: list[SecurityAdvisory] = field(default_factory=list)
    warning: str | None = None


@dataclass(slots=True)
class ArchSecurityService:
    """Read the vulnerability groups published at security.archlinux.org."""

    open_url: OpenUrl = _default_open_url

    FEED_URL = "https://security.archlinux.org/issues/all.json"
    TIMEOUT_SECONDS = 15.0
    MAX_FEED_BYTES = 16 * 1024 * 1024

    def fetch(self) -> ArchSecurityResult:
        try:
            raw_json = self.open_url(self.FEED_URL, self.TIMEOUT_SECONDS)
        except (OSError, urllib.error.URLError, TimeoutError) as exc:
            return ArchSecurityResult(warning=self._warning(str(exc)))
        try:
            payload = json.loads(raw_json.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            return ArchSecurityResult(warning=self._warning(str(exc)))
        if not isinstance(payload, list):
            return ArchSecurityResult(
                warning=self._warning(
                    QCoreApplication.translate("ArchSecurityService", "Unexpected feed format.")
                )
            )
        advisories = [
            advisory
            for advisory in (self._parse_group(item) for item in payload)
            if advisory is not None
        ]
        return ArchSecurityResult(advisories=advisories)

    def _parse_group(self, item: object) -> SecurityAdvisory | None:
        if not isinstance(item, dict):
            return None
        group_id = item.get("name")
        fixed = item.get("fixed")
        status = item.get("status")
        packages = item.get("packages")
        if (
            not isinstance(group_id, str)
            or not _GROUP_ID_RE.fullmatch(group_id)
            or not isinstance(fixed, str)
            or not _VERSION_RE.fullmatch(fixed)
            or status == "Not affected"
            or not isinstance(packages, list)
        ):
            return None
        package_names = tuple(
            name for name in packages if isinstance(name, str) and _PACKAGE_NAME_RE.fullmatch(name)
        )
        if not package_names:
            return None
        issue_type = item.get("type")
        return SecurityAdvisory(
            group_id=group_id,
            packages=package_names,
            severity=AdvisorySeverity.parse(item.get("severity")),
            issue_type=issue_type[:200] if isinstance(issue_type, str) else "",
            fixed_version=fixed,
            issues=self._identifiers(item.get("issues")),
            advisories=self._identifiers(item.get("advisories")),
        )

    def _identifiers(self, value: object) -> tuple[str, ...]:
        if not isinstance(value, list):
            return ()
        return tuple(
            identifier
            for identifier in value[:200]
            if isinstance(identifier, str) and _ISSUE_ID_RE.fullmatch(identifier)
        )

    def _warning(self, details: str) -> str:
        return QCoreApplication.translate(
            "ArchSecurityService",
            "Arch Linux security advisories could not be checked: {details}",
        ).format(
            details=details
            or QCoreApplication.translate("ArchSecurityService", "Unknown error.")
        )
