from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from archupdater.application.update_sources.check_coordinator import UpdateCheckCoordinator
from archupdater.application.update_sources.source_backend import (
    BackendCheckResult,
    SourceBackendRegistry,
)
from archupdater.domain.enums import UpdateSource
from archupdater.domain.optional_sources import OptionalSourcesSnapshot
from archupdater.domain.package_metadata import SystemPackageMetadata
from archupdater.domain.packages import PackageUpdate
from archupdater.domain.security_advisories import (
    AdvisorySeverity,
    SecurityAdvisory,
    advisories_fixed_by_update,
)
from archupdater.domain.versions import compare_versions
from archupdater.services.arch_security import ArchSecurityResult, ArchSecurityService


VERSION_CASES = (
    ("1.0", "1.0", 0),
    ("1.0", "1.0.1", -1),
    ("1.0a", "1.0", -1),
    ("1.0", "1.0rc1", 1),
    ("1.0.a", "1.0a", 1),
    ("1:1.0-1", "2.0-1", 1),
    ("1.0-1", "1.0-2", -1),
    ("1.0-2", "1.0", 0),
    ("1.001", "1.1", 0),
    ("6.11.10-1", "6.11.2-1", 1),
    ("r123.abc-1", "r99.abc-1", 1),
    ("1..2", "1.2", 1),
)


class VersionComparisonTests(unittest.TestCase):
    def test_matches_pacman_rules(self) -> None:
        for left, right, expected in VERSION_CASES:
            with self.subTest(left=left, right=right):
                self.assertEqual(compare_versions(left, right), expected)
                self.assertEqual(compare_versions(right, left), -expected)

    @unittest.skipUnless(shutil.which("vercmp"), "requires Arch's vercmp")
    def test_matches_real_vercmp(self) -> None:
        values = sorted({value for case in VERSION_CASES for value in case[:2]})
        for left in values:
            for right in values:
                output = subprocess.run(
                    ["vercmp", left, right], capture_output=True, text=True, check=True
                ).stdout
                expected = int(output)
                with self.subTest(left=left, right=right):
                    self.assertEqual(compare_versions(left, right), (expected > 0) - (expected < 0))


def _advisory(fixed: str, severity: AdvisorySeverity = AdvisorySeverity.HIGH) -> SecurityAdvisory:
    return SecurityAdvisory(
        group_id="AVG-1",
        packages=("openssl",),
        severity=severity,
        issue_type="arbitrary code execution",
        fixed_version=fixed,
    )


class AdvisoryMatchingTests(unittest.TestCase):
    def test_marks_only_updates_that_fix_the_installed_version(self) -> None:
        cases = (
            ("3.0.1-1", "3.0.2-1", "3.0.2-1", True),
            ("3.0.1-1", "3.0.3-1", "3.0.2-1", True),
            ("3.0.1-1", "3.0.2-1", "3.0.3-1", False),
            ("3.0.2-1", "3.0.3-1", "3.0.2-1", False),
        )
        for current, new, fixed, expected in cases:
            with self.subTest(current=current, new=new, fixed=fixed):
                matched = advisories_fixed_by_update(
                    [_advisory(fixed)],
                    package_name="openssl",
                    current_version=current,
                    new_version=new,
                )
                self.assertEqual(bool(matched), expected)

    def test_other_packages_are_not_marked(self) -> None:
        self.assertEqual(
            advisories_fixed_by_update(
                [_advisory("2-1")], package_name="curl", current_version="1-1", new_version="2-1"
            ),
            [],
        )


class ArchSecurityServiceTests(unittest.TestCase):
    def test_parses_fixed_groups_and_skips_invalid_entries(self) -> None:
        feed = [
            {
                "name": "AVG-10",
                "packages": ["openssl", "bad name"],
                "status": "Fixed",
                "severity": "Critical",
                "type": "arbitrary code execution",
                "affected": "3.0.1-1",
                "fixed": "3.0.2-1",
                "issues": ["CVE-2026-1234", "<script>"],
                "advisories": ["ASA-202601-01"],
            },
            {"name": "AVG-11", "packages": ["pam"], "status": "Vulnerable", "fixed": None},
            {"name": "AVG-12", "packages": ["zlib"], "status": "Not affected", "fixed": "1-1"},
            {"name": "not-an-id", "packages": ["x"], "status": "Fixed", "fixed": "1-1"},
        ]
        service = ArchSecurityService(open_url=lambda _url, _timeout: json.dumps(feed).encode())

        result = service.fetch()

        self.assertIsNone(result.warning)
        self.assertEqual(len(result.advisories), 1)
        advisory = result.advisories[0]
        self.assertEqual(advisory.packages, ("openssl",))
        self.assertEqual(advisory.severity, AdvisorySeverity.CRITICAL)
        self.assertEqual(advisory.issues, ("CVE-2026-1234",))
        self.assertEqual(advisory.url, "https://security.archlinux.org/AVG-10")

    def test_unreadable_feed_becomes_a_warning(self) -> None:
        def fail(_url: str, _timeout: float) -> bytes:
            raise OSError("network down")

        for open_url in (fail, lambda _url, _timeout: b"{not json"):
            with self.subTest(open_url=open_url):
                result = ArchSecurityService(open_url=open_url).fetch()
                self.assertEqual(result.advisories, [])
                self.assertIn("security advisories could not be checked", result.warning or "")


@dataclass
class _Backend:
    packages: list[PackageUpdate]
    source: UpdateSource = UpdateSource.SYSTEM
    check_percent: int = 5

    def check_label(self, translate):  # noqa: ANN001, ANN201
        return "checking"

    def check_updates(self, **_kwargs):  # noqa: ANN003, ANN201
        return BackendCheckResult(packages=list(self.packages))


@dataclass
class _Provider:
    result: object
    calls: int = 0

    def fetch(self):  # noqa: ANN201
        self.calls += 1
        return self.result


@dataclass
class _News:
    items: list = field(default_factory=list)
    warning: str | None = None


class SecurityCheckIntegrationTests(unittest.TestCase):
    def _coordinator(self, packages: list[PackageUpdate], provider: _Provider) -> UpdateCheckCoordinator:
        return UpdateCheckCoordinator(
            source_registry=SourceBackendRegistry((_Backend(packages),)),
            arch_news_provider=_Provider(_News()),
            optional_sources_provider=lambda: OptionalSourcesSnapshot(statuses={}),
            translate=lambda text: text,
            security_advisory_provider=provider,
        )

    def test_attaches_advisories_to_system_packages(self) -> None:
        package = PackageUpdate(
            "openssl", "3.0.1-1", "3.0.2-1", UpdateSource.SYSTEM, SystemPackageMetadata()
        )
        provider = _Provider(ArchSecurityResult(advisories=[_advisory("3.0.2-1")]))

        result = self._coordinator([package], provider).check_updates()

        self.assertEqual([item.group_id for item in result.packages[0].security_advisories], ["AVG-1"])
        self.assertEqual(result.warnings, [])

    def test_feed_failure_is_a_warning_and_never_blocks_the_check(self) -> None:
        package = PackageUpdate(
            "openssl", "3.0.1-1", "3.0.2-1", UpdateSource.SYSTEM, SystemPackageMetadata()
        )
        provider = _Provider(ArchSecurityResult(warning="security feed unavailable"))

        result = self._coordinator([package], provider).check_updates()

        self.assertEqual(len(result.packages), 1)
        self.assertEqual(result.warnings, ["security feed unavailable"])
        self.assertIsInstance(result.checked_at, datetime)

    def test_feed_is_not_read_without_system_updates(self) -> None:
        provider = _Provider(ArchSecurityResult())

        self._coordinator([], provider).check_updates()

        self.assertEqual(provider.calls, 0)


if __name__ == "__main__":
    unittest.main()
