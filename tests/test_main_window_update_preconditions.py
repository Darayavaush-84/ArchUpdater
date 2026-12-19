from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtWidgets import QApplication

from archupdater.domain.aur_release_age import AurReleaseHold, AurReleaseHoldReason
from archupdater.domain.enums import FlatpakRefKind, UpdateSource
from archupdater.domain.flatpak_permissions import FlatpakPermission, FlatpakPermissionKind
from archupdater.domain.package_metadata import AurPackageMetadata, FlatpakPackageMetadata
from archupdater.domain.packages import PackageUpdate
from archupdater.domain.update_plan import UpdatePlan, UpdatePlanItem
from archupdater.infrastructure.settings import AppSettings
from archupdater.presentation.main_window.state import MainWindowState
from archupdater.presentation.main_window.update_preconditions import MainWindowUpdatePreconditions


class _SettingsStub:
    def __init__(self) -> None:
        self.saved: list[AppSettings] = []

    def load_app_settings(self) -> AppSettings:
        return AppSettings()

    def save_app_settings(self, app_settings: AppSettings) -> None:
        self.saved.append(app_settings)

    def has_cleanup_unused_flatpak_runtimes_preference(self) -> bool:
        return True


class _ArchNewsCoordinatorStub:
    def confirm_before_update(self, _items, **_kwargs) -> bool:  # noqa: ANN001
        return True


class _PreflightCoordinatorStub:
    def confirm(self, _plan: UpdatePlan) -> bool:
        return True


class _WindowStub:
    def __init__(self) -> None:
        self._settings = _SettingsStub()
        self._background_behavior = self._settings
        self._arch_news_coordinator = _ArchNewsCoordinatorStub()
        self._preflight_coordinator = _PreflightCoordinatorStub()

        self.refreshed = 0

    def tr(self, text: str) -> str:
        return text

    def _refresh_package_updates_view(self) -> None:
        self.refreshed += 1

    def _update_selection_actions(self) -> None:
        return None


class MainWindowUpdatePreconditionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_aur_updates_are_preserved_for_batch_pkgbuild_review(self) -> None:
        state = MainWindowState(packages=[self._aur_package("spotify")])
        preconditions = MainWindowUpdatePreconditions(_WindowStub(), state)

        with (
            patch(
                "archupdater.presentation.main_window.update_preconditions.ask_flatpak_cleanup_scopes",
                return_value=[],
            ),
        ):
            result = preconditions.confirm(UpdatePlan(items=[UpdatePlanItem(UpdateSource.AUR, "spotify")]))

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.target_ids(UpdateSource.AUR), ["spotify"])
        self.assertEqual(state.active_update_packages[0].name, "spotify")

    def test_arch_news_cancel_still_cancels_update_plan_before_batch(self) -> None:
        state = MainWindowState(packages=[self._aur_package("spotify")])
        window = _WindowStub()
        window._arch_news_coordinator.confirm_before_update = (
            lambda _items, **_kwargs: False
        )
        preconditions = MainWindowUpdatePreconditions(window, state)

        result = preconditions.confirm(UpdatePlan(items=[UpdatePlanItem(UpdateSource.AUR, "spotify")]))

        self.assertIsNone(result)
        self.assertEqual(state.active_update_packages, [])

    def test_new_flatpak_permissions_can_skip_one_app_and_keep_the_others(self) -> None:
        first = self._flatpak_package("org.example.First")
        second = self._flatpak_package("org.example.Second")
        state = MainWindowState(packages=[first, second])
        window = _WindowStub()
        preconditions = MainWindowUpdatePreconditions(window, state)
        plan = UpdatePlan(items=[UpdatePlanItem.from_package(first), UpdatePlanItem.from_package(second)])

        with (
            patch(
                "archupdater.presentation.main_window.update_preconditions.ask_flatpak_cleanup_scopes",
                return_value=[],
            ),
            patch(
                "archupdater.presentation.main_window.update_preconditions.confirm_flatpak_permissions",
                return_value={second.id},
            ) as confirm,
        ):
            result = preconditions.confirm(plan)

        self.assertEqual(confirm.call_args.args[1], [first, second])
        assert result is not None
        self.assertEqual(result.flatpak_refs(), [first.target_id])
        self.assertFalse(second.selected)
        self.assertEqual([package.name for package in state.active_update_packages], [first.name])
        self.assertEqual(window.refreshed, 1)

    def test_cancelling_the_permission_summary_cancels_the_update(self) -> None:
        package = self._flatpak_package("org.example.App")
        state = MainWindowState(packages=[package])
        preconditions = MainWindowUpdatePreconditions(_WindowStub(), state)

        with patch(
            "archupdater.presentation.main_window.update_preconditions.confirm_flatpak_permissions",
            return_value=None,
        ):
            result = preconditions.confirm(UpdatePlan(items=[UpdatePlanItem.from_package(package)]))

        self.assertIsNone(result)

    def test_release_hold_is_evaluated_again_when_the_update_starts(self) -> None:
        package = self._aur_package("spotify")
        metadata = package.source_metadata
        metadata.last_modified_timestamp = int(
            (datetime.now(timezone.utc) - timedelta(days=30)).timestamp()
        )
        package.release_hold = AurReleaseHold(
            AurReleaseHoldReason.RECENTLY_PUBLISHED,
            held_until=datetime.now(timezone.utc) - timedelta(minutes=1),
        )
        state = MainWindowState(packages=[package])
        preconditions = MainWindowUpdatePreconditions(_WindowStub(), state)

        with patch(
            "archupdater.presentation.main_window.update_preconditions.ask_flatpak_cleanup_scopes",
            return_value=[],
        ):
            result = preconditions.confirm(UpdatePlan(items=[UpdatePlanItem.from_package(package)]))

        assert result is not None
        self.assertIsNone(package.release_hold)
        self.assertEqual(result.items[0].aur_release_delay_hours, 72)

    def _flatpak_package(self, application: str) -> PackageUpdate:
        return PackageUpdate(
            name=application,
            current_version="1",
            new_version="2",
            source=UpdateSource.FLATPAK,
            source_metadata=FlatpakPackageMetadata(
                ref=f"app/{application}/x86_64/stable",
                ref_kind=FlatpakRefKind.APP,
                installation_scope="system",
            ),
            added_permissions=[FlatpakPermission(FlatpakPermissionKind.DEVICES, "all")],
        )

    def _aur_package(self, name: str) -> PackageUpdate:
        return PackageUpdate(
            name=name,
            current_version="1.0-1",
            new_version="1.1-1",
            source=UpdateSource.AUR,
            source_metadata=AurPackageMetadata(package_base=name),
            backend_id=name,
        )


if __name__ == "__main__":
    unittest.main()
