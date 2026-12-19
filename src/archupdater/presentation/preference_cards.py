"""Preference cards shared by the Preferences dialog and the first-run setup."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QT_TRANSLATE_NOOP, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from archupdater.domain.aur_release_age import AUR_RELEASE_DELAY_OPTIONS_HOURS
from archupdater.i18n.manager import TranslationManager
from archupdater.infrastructure.settings import AUTO_CHECK_INTERVAL_OPTIONS, AppSettings


def _card_frame(title: str, description: str) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(16, 16, 16, 16)
    layout.setSpacing(12)
    caption = QLabel(title)
    caption.setObjectName("sectionCaption")
    layout.addWidget(caption)
    if description:
        text = QLabel(description)
        text.setObjectName("mutedText")
        text.setWordWrap(True)
        layout.addWidget(text)
    return card, layout


def _form() -> QFormLayout:
    form = QFormLayout()
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    form.setHorizontalSpacing(18)
    form.setVerticalSpacing(12)
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    return form


def _combo() -> QComboBox:
    combo = QComboBox()
    combo.setSizePolicy(QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed))
    combo.setMinimumHeight(36)
    return combo


def _select_data(combo: QComboBox, value: object) -> None:
    index = combo.findData(value)
    if index >= 0:
        combo.setCurrentIndex(index)


class LanguageCard(QWidget):
    language_changed = Signal(str)

    def __init__(
        self,
        app_settings: AppSettings,
        translation_manager: TranslationManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        card, card_layout = _card_frame(
            self.tr("Language"),
            self.tr("Use the system language or choose a language manually for ArchUpdater."),
        )
        form = _form()
        self.language_combo = _combo()
        for option in translation_manager.available_language_options():
            self.language_combo.addItem(option.label, option.code)
        _select_data(self.language_combo, app_settings.language_preference)
        self.language_combo.currentIndexChanged.connect(self._emit_language_changed)
        form.addRow(self.tr("Application language"), self.language_combo)
        card_layout.addLayout(form)
        layout.addWidget(card)

    def _emit_language_changed(self, _index: int) -> None:
        self.language_changed.emit(self.selected_language())

    def selected_language(self) -> str:
        return str(self.language_combo.currentData())

    def apply_to(self, settings: AppSettings) -> AppSettings:
        return replace(settings, language_preference=self.selected_language())


class StartupCard(QWidget):
    def __init__(self, app_settings: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        card, card_layout = _card_frame(
            self.tr("Startup and Background"),
            self.tr(
                "Choose how ArchUpdater starts, stays available in the system tray, and checks for updates automatically while it is running."
            ),
        )
        form = _form()
        self.start_on_login_checkbox = QCheckBox(
            self.tr("Start ArchUpdater automatically when you sign in")
        )
        self.start_on_login_checkbox.setChecked(app_settings.start_on_login)
        form.addRow(self.tr("Startup"), self.start_on_login_checkbox)

        self.systray_enabled_checkbox = QCheckBox(
            self.tr("Keep ArchUpdater available in the system tray")
        )
        self.systray_enabled_checkbox.setChecked(app_settings.systray_enabled)
        form.addRow(self.tr("System tray"), self.systray_enabled_checkbox)

        self.systray_notifications_checkbox = QCheckBox(
            self.tr("Show tray notifications for background events")
        )
        self.systray_notifications_checkbox.setChecked(app_settings.systray_notifications_enabled)
        form.addRow(self.tr("Notifications"), self.systray_notifications_checkbox)

        self.auto_check_checkbox = QCheckBox(self.tr("Check for updates automatically"))
        self.auto_check_checkbox.setChecked(app_settings.auto_check_enabled)
        form.addRow(self.tr("Automatic checks"), self.auto_check_checkbox)

        self.auto_check_interval_combo = _combo()
        for hours in sorted(AUTO_CHECK_INTERVAL_OPTIONS):
            self.auto_check_interval_combo.addItem(self._interval_label(hours), hours)
        _select_data(self.auto_check_interval_combo, app_settings.auto_check_interval_hours)
        self.auto_check_interval_combo.setEnabled(app_settings.auto_check_enabled)
        self.auto_check_checkbox.toggled.connect(self.auto_check_interval_combo.setEnabled)
        form.addRow(self.tr("Check interval"), self.auto_check_interval_combo)
        card_layout.addLayout(form)

        self.no_tray_note = QLabel(
            self.tr(
                "Without the tray icon, starting on sign-in opens the ArchUpdater window, "
                "and automatic checks run only while it stays open."
            )
        )
        self.no_tray_note.setObjectName("mutedText")
        self.no_tray_note.setWordWrap(True)
        card_layout.addWidget(self.no_tray_note)
        self.systray_enabled_checkbox.toggled.connect(self._sync_no_tray_note)
        self._sync_no_tray_note()
        layout.addWidget(card)

    def _sync_no_tray_note(self, *_args: object) -> None:
        self.no_tray_note.setVisible(not self.systray_enabled_checkbox.isChecked())

    def _interval_label(self, hours: int) -> str:
        if hours == 6:
            return self.tr("Every 6 hours")
        if hours == 12:
            return self.tr("Every 12 hours")
        if hours == 24:
            return self.tr("Every 24 hours")
        if hours == 72:
            return self.tr("Every 3 days")
        if hours == 168:
            return self.tr("Every week")
        return self.tr("Every {hours} hours").format(hours=hours)

    def apply_to(self, settings: AppSettings) -> AppSettings:
        return replace(
            settings,
            start_on_login=self.start_on_login_checkbox.isChecked(),
            systray_enabled=self.systray_enabled_checkbox.isChecked(),
            systray_notifications_enabled=self.systray_notifications_checkbox.isChecked(),
            auto_check_enabled=self.auto_check_checkbox.isChecked(),
            auto_check_interval_hours=int(self.auto_check_interval_combo.currentData()),
        )


class UpdatesCard(QWidget):
    PLASMA_RESTART_OPTIONS = (
        ("ask", QT_TRANSLATE_NOOP("UpdatesCard", "Ask every time")),
        ("auto", QT_TRANSLATE_NOOP("UpdatesCard", "Restart automatically")),
        ("never", QT_TRANSLATE_NOOP("UpdatesCard", "Do not restart automatically")),
    )

    def __init__(self, app_settings: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        card, card_layout = _card_frame(
            self.tr("Installing Updates"),
            self.tr("Choose how ArchUpdater handles AUR, Flatpak and KDE Store updates."),
        )
        form = _form()
        self.aur_release_delay_combo = _combo()
        for hours in AUR_RELEASE_DELAY_OPTIONS_HOURS:
            self.aur_release_delay_combo.addItem(self._delay_label(hours), hours)
        _select_data(self.aur_release_delay_combo, app_settings.aur_release_delay_hours)
        delay_label = QLabel(self.tr("Wait before installing newly published AUR updates"))
        delay_label.setWordWrap(True)
        delay_label.setBuddy(self.aur_release_delay_combo)
        card_layout.addWidget(delay_label)
        card_layout.addWidget(self.aur_release_delay_combo)

        self.cleanup_unused_flatpak_checkbox = QCheckBox(
            self.tr("Remove unused Flatpak runtimes after Flatpak updates")
        )
        self.cleanup_unused_flatpak_checkbox.setChecked(
            app_settings.cleanup_unused_flatpak_runtimes
        )
        form.addRow(self.tr("Flatpak cleanup"), self.cleanup_unused_flatpak_checkbox)

        self.plasma_restart_combo = _combo()
        for mode, label in self.PLASMA_RESTART_OPTIONS:
            self.plasma_restart_combo.addItem(self.tr(label), mode)
        _select_data(self.plasma_restart_combo, app_settings.plasma_restart_mode)
        form.addRow(self.tr("Add-on restart"), self.plasma_restart_combo)
        card_layout.addLayout(form)

        delay_note = QLabel(
            self.tr(
                "Waiting gives other people time to notice and remove harmful AUR uploads before ArchUpdater builds them."
            )
        )
        delay_note.setObjectName("mutedText")
        delay_note.setWordWrap(True)
        card_layout.addWidget(delay_note)
        plasma_restart_note = QLabel(
            self.tr(
                "Some KDE Store add-ons require restarting plasmashell before their updates are fully applied."
            )
        )
        plasma_restart_note.setObjectName("mutedText")
        plasma_restart_note.setWordWrap(True)
        card_layout.addWidget(plasma_restart_note)
        layout.addWidget(card)

    def _delay_label(self, hours: int) -> str:
        if hours <= 0:
            return self.tr("Do not wait")
        if hours == 24:
            return self.tr("1 day")
        return self.tr("{days} days").format(days=hours // 24)

    def apply_to(self, settings: AppSettings) -> AppSettings:
        return replace(
            settings,
            aur_release_delay_hours=int(self.aur_release_delay_combo.currentData()),
            cleanup_unused_flatpak_runtimes=self.cleanup_unused_flatpak_checkbox.isChecked(),
            plasma_restart_mode=str(self.plasma_restart_combo.currentData()),
        )
