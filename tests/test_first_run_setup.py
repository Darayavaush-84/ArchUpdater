from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QCoreApplication, QSettings
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from archupdater.i18n.manager import SYSTEM_LANGUAGE, TranslationManager
from archupdater.infrastructure.settings import AppSettings, SettingsService
from archupdater.presentation.first_run_setup import (
    FirstRunSetupDialog,
    run_first_run_setup,
    setup_defaults,
)
from archupdater.presentation.preferences_coordinator import PreferencesCoordinator
from archupdater.presentation.preferences_dialog import PreferencesDialog


class _IsolatedSettingsMixin:
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])
        QCoreApplication.setOrganizationName("ArchUpdaterTests")
        QCoreApplication.setApplicationName("ArchUpdaterTests")

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()


class SetupDetectionTests(_IsolatedSettingsMixin, unittest.TestCase):
    def test_new_user_needs_setup_until_it_is_completed(self) -> None:
        service = SettingsService()

        self.assertTrue(service.setup_required())
        service.mark_setup_completed()
        self.assertFalse(SettingsService().setup_required())

    def test_upgrade_with_existing_settings_skips_the_window(self) -> None:
        QSettings().setValue("ui/systray_enabled", False)

        self.assertFalse(SettingsService().setup_required())
        self.assertTrue(QSettings().value("setup/completed", False, type=bool))

    def test_release_delay_defaults_to_three_days_and_rejects_other_values(self) -> None:
        service = SettingsService()
        self.assertEqual(service.load_app_settings().aur_release_delay_hours, 72)

        service.save_app_settings(AppSettings(aur_release_delay_hours=24))
        self.assertEqual(service.load_app_settings().aur_release_delay_hours, 24)

        QSettings().setValue(SettingsService.AUR_RELEASE_DELAY_HOURS_KEY, 7)
        self.assertEqual(service.load_app_settings().aur_release_delay_hours, 72)


class FirstRunSetupDialogTests(_IsolatedSettingsMixin, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.translations = TranslationManager(self._app)
        self.addCleanup(self.translations.install, "en")

    def test_preselects_start_on_login_and_daily_checks_in_this_window_only(self) -> None:
        dialog = FirstRunSetupDialog(self.translations)
        self.addCleanup(dialog.deleteLater)

        selected = dialog.selected_app_settings()

        self.assertEqual(selected, setup_defaults())
        self.assertTrue(selected.start_on_login)
        self.assertTrue(selected.auto_check_enabled)
        self.assertEqual(selected.language_preference, SYSTEM_LANGUAGE)
        self.assertFalse(AppSettings().start_on_login)
        self.assertFalse(AppSettings().auto_check_enabled)

    def test_language_applies_immediately_and_keeps_other_choices(self) -> None:
        dialog = FirstRunSetupDialog(self.translations)
        self.addCleanup(dialog.deleteLater)
        dialog._show_page(1)
        dialog.aur_checkbox.setChecked(True)

        combo = dialog.language_card.language_combo
        combo.setCurrentIndex(combo.findData("it"))
        self._app.processEvents()

        self.assertEqual(dialog.windowTitle(), "Benvenuto in ArchUpdater")
        self.assertEqual(dialog._page_index, 1)
        self.assertTrue(dialog.aur_checkbox.isChecked())
        self.assertEqual(dialog.selected_app_settings().language_preference, "it")

    def test_use_default_settings_resets_only_the_current_page(self) -> None:
        dialog = FirstRunSetupDialog(self.translations)
        self.addCleanup(dialog.deleteLater)
        dialog._show_page(1)
        dialog.aur_checkbox.setChecked(True)
        dialog._show_page(2)
        dialog.startup_card.start_on_login_checkbox.setChecked(False)

        dialog._reset_page()

        selected = dialog.selected_app_settings()
        self.assertTrue(selected.start_on_login)
        self.assertTrue(selected.aur_updates_enabled)

    def test_finishing_saves_choices_and_closing_keeps_stored_defaults(self) -> None:
        for accepted in (True, False):
            with self.subTest(accepted=accepted):
                saved: list[AppSettings] = []
                autostart = MagicMock()
                completed = MagicMock()
                code = QDialog.DialogCode.Accepted if accepted else QDialog.DialogCode.Rejected
                with patch.object(FirstRunSetupDialog, "exec", return_value=code):
                    result = run_first_run_setup(
                        translation_manager=self.translations,
                        save_settings=saved.append,
                        set_autostart=autostart,
                        mark_completed=completed,
                    )
                completed.assert_called_once_with()
                if accepted:
                    self.assertEqual(saved, [setup_defaults()])
                    self.assertEqual(result, setup_defaults())
                    autostart.assert_called_once_with(True)
                else:
                    self.assertIsNone(result)
                    self.assertEqual(saved, [])
                    autostart.assert_not_called()


class RestartAfterLanguageChangeTests(_IsolatedSettingsMixin, unittest.TestCase):
    def _coordinator(self, *, restart, update_running=False):  # noqa: ANN001, ANN202
        settings = MagicMock()
        return PreferencesCoordinator(
            parent=None,  # type: ignore[arg-type]
            settings=settings,
            autostart_service=MagicMock(),
            translation_manager=TranslationManager(self._app),
            update_service=MagicMock(),
            load_app_settings=lambda: AppSettings(),
            current_optional_sources_snapshot=MagicMock(),
            apply_optional_sources_snapshot=MagicMock(),
            apply_tray_settings=MagicMock(),
            apply_background_behavior_settings=MagicMock(),
            start_check_updates=MagicMock(),
            translate=lambda text: text,
            restart_application=restart,
            is_update_running=lambda: update_running,
        )

    def _run(self, coordinator: PreferencesCoordinator, *, click: str) -> list[QMessageBox]:
        shown: list[QMessageBox] = []

        def fake_exec(box: QMessageBox) -> int:
            shown.append(box)
            for button in box.buttons():
                if button.text() == click and button.isEnabled():
                    button.click()
            return 0

        with (
            patch.object(PreferencesDialog, "exec", return_value=QDialog.DialogCode.Accepted),
            patch.object(
                PreferencesDialog,
                "selected_app_settings",
                return_value=AppSettings(language_preference="it"),
            ),
            patch.object(QMessageBox, "exec", fake_exec),
        ):
            coordinator.open()
        return shown

    def test_restart_now_relaunches_in_the_new_language(self) -> None:
        restart = MagicMock(return_value=True)

        shown = self._run(self._coordinator(restart=restart), click="Restart Now")

        restart.assert_called_once_with()
        self.assertEqual(len(shown), 1)

    def test_restart_is_disabled_while_an_update_runs(self) -> None:
        restart = MagicMock(return_value=True)

        shown = self._run(
            self._coordinator(restart=restart, update_running=True), click="Restart Now"
        )

        restart.assert_not_called()
        button = next(button for button in shown[0].buttons() if button.text() == "Restart Now")
        self.assertFalse(button.isEnabled())
        self.assertIn("update has finished", button.toolTip())

    def test_failed_restart_is_reported(self) -> None:
        restart = MagicMock(return_value=False)
        with patch.object(QMessageBox, "warning") as warning:
            self._run(self._coordinator(restart=restart), click="Restart Now")

        restart.assert_called_once_with()
        warning.assert_called_once()


if __name__ == "__main__":
    unittest.main()
