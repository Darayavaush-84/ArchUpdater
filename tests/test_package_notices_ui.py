from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from archupdater.domain.aur_release_age import AurReleaseHold, AurReleaseHoldReason
from archupdater.domain.enums import FlatpakRefKind, UpdateSource
from archupdater.domain.flatpak_permissions import FlatpakPermission, FlatpakPermissionKind
from archupdater.domain.package_metadata import (
    AurPackageMetadata,
    FlatpakPackageMetadata,
    SystemPackageMetadata,
)
from archupdater.domain.packages import PackageUpdate
from archupdater.domain.security_advisories import AdvisorySeverity, SecurityAdvisory
from archupdater.presentation.widgets.package_details_panel import PackageDetailsPanel
from archupdater.presentation.widgets.package_updates_widget import (
    PackageNameBadgeDelegate,
    PackageUpdatesWidget,
)


class _IconResolverStub:
    def icon_path_for(self, _package: PackageUpdate) -> None:
        return None


SOURCE_TEXTS = {source: source.value for source in UpdateSource}


def _secure_package(severity: AdvisorySeverity = AdvisorySeverity.CRITICAL) -> PackageUpdate:
    return PackageUpdate(
        "openssl",
        "3.0.1-1",
        "3.0.2-1",
        UpdateSource.SYSTEM,
        SystemPackageMetadata(repository="core"),
        security_advisories=[
            SecurityAdvisory(
                "AVG-10", ("openssl",), severity, "arbitrary code execution", "3.0.2-1",
                issues=("CVE-2026-1234",),
            )
        ],
    )


def _held_package() -> PackageUpdate:
    return PackageUpdate(
        "foo",
        "1-1",
        "2-1",
        UpdateSource.AUR,
        AurPackageMetadata(package_base="foo"),
        selected=False,
        release_hold=AurReleaseHold(
            AurReleaseHoldReason.RECENTLY_PUBLISHED,
            held_until=datetime.now(timezone.utc) + timedelta(days=2),
        ),
    )


def _flatpak_package() -> PackageUpdate:
    return PackageUpdate(
        "Example",
        "1",
        "2",
        UpdateSource.FLATPAK,
        FlatpakPackageMetadata(ref="app/org.example/x86_64/stable", ref_kind=FlatpakRefKind.APP),
        added_permissions=[FlatpakPermission(FlatpakPermissionKind.FILESYSTEMS, "home")],
    )


class PackageListNoticeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.widget = PackageUpdatesWidget(icon_resolver=_IconResolverStub())  # type: ignore[arg-type]
        self.addCleanup(self.widget.deleteLater)

    def _badges(self, package: PackageUpdate) -> tuple:
        return self.widget._items_by_id[package.id].data(0, PackageNameBadgeDelegate.BADGES_ROLE)

    def test_rows_show_badges_and_urgent_security_note(self) -> None:
        packages = [_secure_package(), _held_package(), _flatpak_package()]

        self.widget.set_packages(packages, source_texts=SOURCE_TEXTS, system_tooltip="")

        self.assertEqual(self._badges(packages[0]), (("security", "Security fix"),))
        self.assertEqual(self._badges(packages[1]), (("waiting", "Waiting"),))
        self.assertEqual(self._badges(packages[2]), (("permissions", "New permissions"),))
        self.assertFalse(self.widget.security_note_label.isHidden())

    def test_low_severity_fixes_do_not_add_the_note(self) -> None:
        self.widget.set_packages(
            [_secure_package(AdvisorySeverity.LOW)], source_texts=SOURCE_TEXTS, system_tooltip=""
        )

        self.assertTrue(self.widget.security_note_label.isHidden())

    def test_held_package_needs_confirmation_to_be_selected(self) -> None:
        package = _held_package()
        answers: list[bool] = [False, True]
        self.widget.confirm_install_now = lambda _package: answers.pop(0)
        self.widget.set_packages([package], source_texts=SOURCE_TEXTS, system_tooltip="")
        item = self.widget._items_by_id[package.id]

        item.setCheckState(0, Qt.CheckState.Checked)
        self.assertFalse(package.selected)
        self.assertEqual(item.checkState(0), Qt.CheckState.Unchecked)

        item.setCheckState(0, Qt.CheckState.Checked)
        self.assertTrue(package.selected)
        self.assertTrue(package.release_hold_overridden)
        self.assertEqual(self._badges(package), ())

    def test_select_all_skips_held_packages(self) -> None:
        package = _held_package()
        self.widget.set_packages([package], source_texts=SOURCE_TEXTS, system_tooltip="")

        self.widget.select_visible_packages()

        self.assertFalse(package.selected)


class PackageDetailsNoticeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.panel = PackageDetailsPanel(icon_resolver=_IconResolverStub())  # type: ignore[arg-type]
        self.addCleanup(self.panel.deleteLater)

    def _show(self, package: PackageUpdate) -> list[str]:
        self.panel.set_package(
            package, source_text="Source", unavailable_text="-", no_description_text="-"
        )
        return [
            label.text()
            for label in self.panel._notices_widget.findChildren(QLabel)
            if label.objectName() == "packageDetailsNoticeText"
        ]

    def test_security_notice_is_plain_and_details_are_technical(self) -> None:
        texts = self._show(_secure_package())

        self.assertEqual(
            texts,
            ["This update fixes serious security problems. Updating soon is recommended."],
        )
        section, _caption, chips, _layout = self.panel._list_sections["security_details"]
        self.assertFalse(section.isHidden())
        self.assertTrue(chips.isHidden())
        chip_texts = [label.text() for label in chips.findChildren(QLabel)]
        self.assertTrue(any("AVG-10" in text and "CVE-2026-1234" in text for text in chip_texts))

    def test_held_package_offers_install_now(self) -> None:
        package = _held_package()
        requested: list[PackageUpdate] = []
        self.panel.install_now_requested.connect(requested.append)

        texts = self._show(package)
        button = next(
            button
            for button in self.panel._notices_widget.findChildren(QPushButton)
            if button.text() == "Install Now"
        )
        button.click()

        self.assertIn("Published recently", texts[0])
        self.assertEqual(requested, [package])

    def test_packages_without_notices_hide_the_area(self) -> None:
        self._show(
            PackageUpdate("bash", "1", "2", UpdateSource.SYSTEM, SystemPackageMetadata())
        )

        self.assertTrue(self.panel._notices_widget.isHidden())


if __name__ == "__main__":
    unittest.main()
