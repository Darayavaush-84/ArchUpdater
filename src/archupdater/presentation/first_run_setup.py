"""First-run setup: the default preferences, explained, before the first launch."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import shiboken6
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from archupdater.i18n.manager import SYSTEM_LANGUAGE, TranslationManager
from archupdater.infrastructure.settings import AppSettings
from archupdater.presentation.preference_cards import LanguageCard, StartupCard, UpdatesCard


def setup_defaults() -> AppSettings:
    """Defaults preselected in the setup window only.

    Automatic checks run inside ArchUpdater, so they need it to start on login.
    The stored defaults stay off, so upgrades keep their current behavior.
    """
    return replace(
        AppSettings(),
        language_preference=SYSTEM_LANGUAGE,
        start_on_login=True,
        auto_check_enabled=True,
        auto_check_interval_hours=24,
    )


class FirstRunSetupDialog(QDialog):
    PAGE_COUNT = 3

    def __init__(
        self,
        translation_manager: TranslationManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._translation_manager = translation_manager
        self._settings = setup_defaults()
        self._page_index = 0
        self.setModal(True)
        self.setMinimumSize(720, 600)
        self.resize(780, 720)
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(20, 20, 20, 20)
        self._content: QWidget | None = None
        self._build()

    def selected_app_settings(self) -> AppSettings:
        return self._collect()

    def _collect(self) -> AppSettings:
        settings = self._settings
        if self._content is None:
            return settings
        for card in (self.language_card, self.startup_card, self.updates_card):
            settings = card.apply_to(settings)
        return replace(settings, aur_updates_enabled=self.aur_checkbox.isChecked())

    def _build(self) -> None:
        if self._content is not None:
            self._settings = self._collect()
            self._root.removeWidget(self._content)
            self._content.deleteLater()
        self.setWindowTitle(self.tr("Welcome to ArchUpdater"))
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        title = QLabel(self.tr("Welcome to ArchUpdater"))
        title.setObjectName("sectionTitle")
        layout.addWidget(title)
        intro = QLabel(
            self.tr(
                "These are the recommended settings. Keep them or change them; "
                "everything stays available later in Preferences."
            )
        )
        intro.setObjectName("mutedText")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.step_label = QLabel()
        self.step_label.setObjectName("mutedText")
        layout.addWidget(self.step_label)

        self.pages = QStackedWidget()
        for page in (self._language_page(), self._sources_page(), self._behavior_page()):
            scroll = QScrollArea()
            scroll.setObjectName("preferencesScroll")
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setWidget(page)
            self.pages.addWidget(scroll)
        layout.addWidget(self.pages, 1)

        buttons = QHBoxLayout()
        self.defaults_button = QPushButton(self.tr("Use Default Settings"))
        self.defaults_button.setProperty("actionKind", "neutral")
        self.defaults_button.setProperty("density", "compact")
        self.defaults_button.clicked.connect(self._reset_page)
        buttons.addWidget(self.defaults_button)
        buttons.addStretch(1)
        self.back_button = QPushButton(self.tr("Back"))
        self.back_button.setProperty("actionKind", "neutral")
        self.back_button.setProperty("density", "compact")
        self.back_button.clicked.connect(self._back)
        buttons.addWidget(self.back_button)
        self.next_button = QPushButton()
        self.next_button.setProperty("actionKind", "primary")
        self.next_button.setProperty("density", "compact")
        self.next_button.setDefault(True)
        self.next_button.clicked.connect(self._next)
        buttons.addWidget(self.next_button)
        layout.addLayout(buttons)

        self._root.addWidget(content)
        self._content = content
        self._show_page(self._page_index)

    def _language_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self.language_card = LanguageCard(self._settings, self._translation_manager)
        self.language_card.language_changed.connect(self._apply_language)
        layout.addWidget(self.language_card)
        layout.addStretch(1)
        return page

    def _sources_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 16, 16, 16)
        card_layout.setSpacing(10)
        caption = QLabel(self.tr("AUR"))
        caption.setObjectName("sectionCaption")
        card_layout.addWidget(caption)
        self.aur_checkbox = QCheckBox(self.tr("Check for AUR updates"))
        self.aur_checkbox.setChecked(self._settings.aur_updates_enabled)
        card_layout.addWidget(self.aur_checkbox)
        for text in (
            self.tr(
                "The AUR has programs published by the community and not checked by Arch; "
                "turn it on only if you use them."
            ),
            self.tr(
                "Before an AUR update is built, ArchUpdater compares its build files with the "
                "installed version and tells you in plain words if anything looks unusual."
            ),
            self.tr(
                "AUR updates also need an AUR helper such as paru or yay. You can install one "
                "later from Preferences, under Manage Update Sources."
            ),
        ):
            label = QLabel(text)
            label.setObjectName("mutedText")
            label.setWordWrap(True)
            card_layout.addWidget(label)
        layout.addWidget(card)
        self.updates_card = UpdatesCard(self._settings)
        layout.addWidget(self.updates_card)
        self.aur_checkbox.toggled.connect(self.updates_card.aur_release_delay_combo.setEnabled)
        self.updates_card.aur_release_delay_combo.setEnabled(self.aur_checkbox.isChecked())
        layout.addStretch(1)
        return page

    def _behavior_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self.startup_card = StartupCard(self._settings)
        layout.addWidget(self.startup_card)
        note = QLabel(
            self.tr(
                "Starting on sign-in keeps ArchUpdater hidden in the system tray, "
                "so it can check for updates every day without opening its window."
            )
        )
        note.setObjectName("mutedText")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)
        return page

    def _apply_language(self, preference: str) -> None:
        self._translation_manager.install(preference)
        self._build()

    def _reset_page(self) -> None:
        defaults = setup_defaults()
        current = self._collect()
        if self._page_index == 0:
            self._settings = replace(current, language_preference=defaults.language_preference)
            if current.language_preference != defaults.language_preference:
                self._translation_manager.install(defaults.language_preference)
        elif self._page_index == 1:
            self._settings = replace(
                current,
                aur_updates_enabled=defaults.aur_updates_enabled,
                aur_release_delay_hours=defaults.aur_release_delay_hours,
                cleanup_unused_flatpak_runtimes=defaults.cleanup_unused_flatpak_runtimes,
                plasma_restart_mode=defaults.plasma_restart_mode,
            )
        else:
            self._settings = replace(
                current,
                start_on_login=defaults.start_on_login,
                systray_enabled=defaults.systray_enabled,
                systray_notifications_enabled=defaults.systray_notifications_enabled,
                auto_check_enabled=defaults.auto_check_enabled,
                auto_check_interval_hours=defaults.auto_check_interval_hours,
            )
        content, self._content = self._content, None
        if content is not None:
            self._root.removeWidget(content)
            content.deleteLater()
        self._build()

    def _show_page(self, index: int) -> None:
        self._page_index = max(0, min(self.PAGE_COUNT - 1, index))
        self.pages.setCurrentIndex(self._page_index)
        self.step_label.setText(
            self.tr("Step {current} of {total}").format(
                current=self._page_index + 1, total=self.PAGE_COUNT
            )
        )
        self.back_button.setEnabled(self._page_index > 0)
        last = self._page_index == self.PAGE_COUNT - 1
        self.next_button.setText(self.tr("Finish") if last else self.tr("Next"))

    def _back(self) -> None:
        self._show_page(self._page_index - 1)

    def _next(self) -> None:
        if self._page_index < self.PAGE_COUNT - 1:
            self._show_page(self._page_index + 1)
            return
        self._settings = self._collect()
        self.accept()

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        if event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter}:
            self._next()
            return
        super().keyPressEvent(event)


def run_first_run_setup(
    *,
    translation_manager: TranslationManager,
    save_settings: Callable[[AppSettings], None],
    set_autostart: Callable[[bool], None],
    mark_completed: Callable[[], None],
) -> AppSettings | None:
    """Show the setup window; return the saved settings, or ``None`` when closed."""
    dialog = FirstRunSetupDialog(translation_manager)
    try:
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        settings = dialog.selected_app_settings()
    finally:
        # Destroy it now: it is not needed again and must not outlive the application.
        shiboken6.delete(dialog)
    mark_completed()
    if not accepted:
        translation_manager.install(AppSettings().language_preference)
        return None
    try:
        set_autostart(settings.start_on_login)
    except OSError:
        settings = replace(settings, start_on_login=False)
    save_settings(settings)
    return settings
