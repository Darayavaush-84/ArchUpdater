from __future__ import annotations

import sys
import unittest
from types import SimpleNamespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtWidgets import QApplication

from archupdater.domain.enums import FlatpakRefKind, UpdateSource
from archupdater.domain.flatpak_permissions import FlatpakPermission, FlatpakPermissionKind
from archupdater.domain.package_metadata import FlatpakPackageMetadata
from archupdater.domain.packages import PackageUpdate
from archupdater.presentation.flatpak_permissions_dialog import FlatpakPermissionsDialog
from archupdater.presentation.package_notices import package_notices, permission_summary
from archupdater.services.flatpak import FlatpakUpdateService
from archupdater.services.flatpak_permissions import added_permissions, parse_permissions


INSTALLED = """[Application]
name=org.example.App
runtime=org.freedesktop.Platform/x86_64/24.08

[Context]
shared=ipc;
sockets=wayland;fallback-x11;
devices=dri;
filesystems=xdg-download;home:ro;

[Session Bus Policy]
org.freedesktop.Notifications=talk
"""

LATEST = """[Application]
name=org.example.App
runtime=org.freedesktop.Platform/x86_64/25.08

[Context]
shared=ipc;network;
sockets=wayland;fallback-x11;!x11;
devices=dri;all;
filesystems=xdg-download:ro;home;~/.config/example:create;

[Session Bus Policy]
org.freedesktop.Notifications=see
org.freedesktop.Flatpak=talk
org.example.Custom=own

[Environment]
EXAMPLE=1
"""


class FlatpakPermissionDiffTests(unittest.TestCase):
    def test_reports_only_added_permissions(self) -> None:
        added = added_permissions(INSTALLED, LATEST)

        self.assertEqual(
            [permission.technical_name for permission in added],
            [
                "shared=network",
                "devices=all",
                "filesystems=home",
                "filesystems=~/.config/example",
                "session-bus: org.example.Custom=own",
                "session-bus: org.freedesktop.Flatpak=talk",
            ],
        )

    def test_unreadable_metadata_reports_nothing(self) -> None:
        self.assertIsNone(parse_permissions(""))
        self.assertIsNone(parse_permissions("not a key file"))
        self.assertIsNone(added_permissions("garbage", LATEST))
        self.assertIsNone(added_permissions(INSTALLED, ""))

    def test_removed_exclusion_under_a_remaining_grant(self) -> None:
        old = INSTALLED.replace("home:ro;", "home:ro;!~/Private;")
        self.assertEqual(added_permissions(old, INSTALLED), [
            FlatpakPermission(FlatpakPermissionKind.FILESYSTEMS, "~/Private", read_only=True)
        ])
        self.assertEqual(added_permissions(old, INSTALLED.replace("home:ro;", "")), [])

    def test_failed_comparison_warns_and_deselects_the_app(self) -> None:
        replies = iter([INSTALLED, "a" * 64 + "\nunreadable"])
        runner = SimpleNamespace(run=lambda *a, **k: SimpleNamespace(exit_code=0, stdout=next(replies)))
        package = _flatpak_package([])
        warnings = []
        FlatpakUpdateService(runner)._apply_permission_changes("system", [package], [], warnings)
        self.assertIn(package.name, warnings[0])
        self.assertFalse(package.selected)
        self.assertTrue(package.selection_locked)
        self.assertIsNone(package.source_metadata.reviewed_commit)


class PermissionWordingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_known_permissions_become_sentences_and_others_keep_their_name(self) -> None:
        summary = permission_summary(added_permissions(INSTALLED, LATEST))

        self.assertIn(
            "It will be able to read and change the files in your home folder.",
            summary.sentences,
        )
        self.assertIn("It will be able to use the camera and other devices.", summary.sentences)
        self.assertIn("It will be able to run commands outside its sandbox.", summary.sentences)
        self.assertIn(
            "It will be able to read and change ~/.config/example.", summary.sentences
        )
        self.assertEqual(summary.unexplained, ["session-bus: org.example.Custom=own"])

    def test_package_notice_lists_new_permissions(self) -> None:
        package = _flatpak_package(
            [FlatpakPermission(FlatpakPermissionKind.SHARED, "network")]
        )

        notices = package_notices(package)

        self.assertEqual([notice.kind for notice in notices], ["permissions"])
        self.assertIn("connect to the Internet", notices[0].text)

    def test_summary_dialog_lets_users_skip_single_apps(self) -> None:
        first = _flatpak_package(
            [FlatpakPermission(FlatpakPermissionKind.DEVICES, "all")], name="First"
        )
        second = _flatpak_package(
            [FlatpakPermission(FlatpakPermissionKind.FILESYSTEMS, "host")],
            name="Second",
            ref="app/org.example.Second/x86_64/stable",
        )
        dialog = FlatpakPermissionsDialog([first, second])
        self.addCleanup(dialog.deleteLater)

        dialog._checkboxes[second.id].setChecked(False)

        self.assertEqual(dialog.skipped_package_ids(), {second.id})


def _flatpak_package(
    permissions: list[FlatpakPermission],
    *,
    name: str = "Example",
    ref: str = "app/org.example.App/x86_64/stable",
) -> PackageUpdate:
    return PackageUpdate(
        name=name,
        current_version="1.0",
        new_version="2.0",
        source=UpdateSource.FLATPAK,
        source_metadata=FlatpakPackageMetadata(
            ref=ref, ref_kind=FlatpakRefKind.APP, installation_scope="system", remote="flathub"
        ),
        added_permissions=permissions,
    )


if __name__ == "__main__":
    unittest.main()
