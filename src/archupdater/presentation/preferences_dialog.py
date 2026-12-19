from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from archupdater.i18n.manager import TranslationManager
from archupdater.domain.optional_sources import OptionalSourcesSnapshot
from archupdater.presentation.optional_sources_dialog import OptionalSourcesDialog
from archupdater.presentation.preference_cards import LanguageCard, StartupCard, UpdatesCard
from archupdater.infrastructure.settings import AppSettings
from archupdater.application.updates import UpdateApplication


class PreferencesDialog(QDialog):
    optional_sources_snapshot_changed = Signal(object)

    def __init__(
        self,
        app_settings: AppSettings,
        translation_manager: TranslationManager,
        update_service: UpdateApplication | None = None,
        optional_sources_snapshot: OptionalSourcesSnapshot | None = None,
        parent: QDialog | None = None,
    ) -> None:
        super().__init__(parent)
        self._app_settings = app_settings
        self._translation_manager = translation_manager
        self._update_service = update_service
        self._optional_sources_modified = False
        self._optional_sources_snapshot = optional_sources_snapshot
        self.setWindowTitle(self.tr("Preferences"))
        self.setModal(True)
        self.setMinimumWidth(720)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(16)

        title = QLabel(self.tr("Preferences"))
        title.setObjectName("sectionTitle")
        layout.addWidget(title)

        description = QLabel(
            self.tr("Adjust language, startup behavior, tray integration, and automatic checks.")
        )
        description.setWordWrap(True)
        description.setObjectName("mutedText")
        layout.addWidget(description)

        scroll = QScrollArea()
        scroll.setObjectName("preferencesScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = self._build_general_page()
        scroll.setWidget(page)
        layout.addWidget(scroll, 1)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save
        )
        save_button = self.buttons.button(QDialogButtonBox.StandardButton.Save)
        cancel_button = self.buttons.button(QDialogButtonBox.StandardButton.Cancel)
        if save_button is not None:
            save_button.setText(self.tr("Save"))
            save_button.setProperty("actionKind", "primary")
            save_button.setProperty("uiRole", "dialogFooter")
            save_button.setProperty("density", "compact")
        if cancel_button is not None:
            cancel_button.setText(self.tr("Cancel"))
            cancel_button.setProperty("actionKind", "neutral")
            cancel_button.setProperty("uiRole", "dialogFooter")
            cancel_button.setProperty("density", "compact")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.adjustSize()
        screen = self.screen()
        available_height = screen.availableGeometry().height() if screen is not None else 900
        content_height = page.sizeHint().height() + 220
        self.resize(max(self.width(), 760), min(content_height, available_height - 80))

    def _build_general_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        self.language_card = LanguageCard(self._app_settings, self._translation_manager)
        self.startup_card = StartupCard(self._app_settings)
        self.updates_card = UpdatesCard(self._app_settings)
        layout.addWidget(self.language_card)
        layout.addWidget(self.startup_card)
        layout.addWidget(self.updates_card)
        if self._update_service is not None and self._optional_sources_snapshot is not None:
            layout.addWidget(self._build_update_sources_card())
        layout.addStretch(1)

        self.language_combo = self.language_card.language_combo
        self.start_on_login_checkbox = self.startup_card.start_on_login_checkbox
        self.systray_enabled_checkbox = self.startup_card.systray_enabled_checkbox
        self.systray_notifications_checkbox = self.startup_card.systray_notifications_checkbox
        self.auto_check_checkbox = self.startup_card.auto_check_checkbox
        self.auto_check_interval_combo = self.startup_card.auto_check_interval_combo
        self.cleanup_unused_flatpak_checkbox = self.updates_card.cleanup_unused_flatpak_checkbox
        self.plasma_restart_combo = self.updates_card.plasma_restart_combo
        self.aur_release_delay_combo = self.updates_card.aur_release_delay_combo
        return page

    def _build_update_sources_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        caption = QLabel(self.tr("Update Sources"))
        caption.setObjectName("sectionCaption")
        layout.addWidget(caption)

        description = QLabel(
            self.tr(
                "Manage installed AUR helpers, Flatpak support, and firmware tools used by ArchUpdater."
            )
        )
        description.setObjectName("mutedText")
        description.setWordWrap(True)
        layout.addWidget(description)

        self.manage_sources_button = QPushButton(self.tr("Manage Update Sources"))
        self.manage_sources_button.setProperty("actionKind", "neutral")
        self.manage_sources_button.setProperty("density", "compact")
        self.manage_sources_button.clicked.connect(self._open_optional_sources_dialog)
        layout.addWidget(self.manage_sources_button, 0)
        return card

    def selected_language_preference(self) -> str:
        return self.language_card.selected_language()

    def selected_app_settings(self) -> AppSettings:
        settings = self._app_settings
        for card in (self.language_card, self.startup_card, self.updates_card):
            settings = card.apply_to(settings)
        return replace(settings, aur_updates_enabled=self._app_settings.aur_updates_enabled)

    def optional_sources_modified(self) -> bool:
        return self._optional_sources_modified

    def optional_sources_snapshot(self) -> OptionalSourcesSnapshot | None:
        return self._optional_sources_snapshot

    def _open_optional_sources_dialog(self) -> None:
        if self._update_service is None or self._optional_sources_snapshot is None:
            return
        dialog = OptionalSourcesDialog(
            self._update_service,
            self._optional_sources_snapshot,
            self,
        )
        dialog.exec()
        if not dialog.modified():
            return
        self._optional_sources_modified = True
        self._optional_sources_snapshot = dialog.snapshot()
        self.optional_sources_snapshot_changed.emit(self._optional_sources_snapshot)
