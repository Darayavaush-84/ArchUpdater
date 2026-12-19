from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from archupdater.domain.packages import PackageUpdate
from archupdater.presentation.package_notices import permission_summary


class FlatpakPermissionsDialog(QDialog):
    """Summary of the new permissions requested by the selected Flatpak apps."""

    def __init__(self, packages: list[PackageUpdate], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("New Permissions"))
        self.setModal(True)
        self.setMinimumWidth(620)
        self._checkboxes: dict[str, QCheckBox] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        title = QLabel(self.tr("Some apps ask for new permissions"))
        title.setObjectName("sectionTitle")
        layout.addWidget(title)

        intro = QLabel(
            self.tr(
                "After this update, these apps can do more than before. "
                "Clear an app to skip its update; the other updates still run."
            )
        )
        intro.setObjectName("mutedText")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(10)
        for package in packages:
            content_layout.addWidget(self._package_card(package))
        content_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        scroll.setMinimumHeight(min(420, 140 * len(packages)))
        layout.addWidget(scroll, 1)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.continue_button = self.buttons.addButton(
            self.tr("Continue"),
            QDialogButtonBox.ButtonRole.AcceptRole,
        )
        self.continue_button.setProperty("actionKind", "primary")
        self.continue_button.setProperty("density", "compact")
        cancel_button = self.buttons.button(QDialogButtonBox.StandardButton.Cancel)
        if cancel_button is not None:
            cancel_button.setProperty("actionKind", "neutral")
            cancel_button.setProperty("density", "compact")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def _package_card(self, package: PackageUpdate) -> QFrame:
        card = QFrame()
        card.setObjectName("packageDetailsNotice")
        card.setProperty("noticeKind", "permissions")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        checkbox = QCheckBox(self.tr("Update {app}").format(app=package.name))
        checkbox.setChecked(True)
        layout.addWidget(checkbox)
        self._checkboxes[package.id] = checkbox
        summary = permission_summary(package.added_permissions)
        for sentence in summary.sentences:
            label = QLabel(f"• {sentence}")
            label.setObjectName("packageDetailsNoticeText")
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
            layout.addWidget(label)
        if summary.unexplained:
            heading = QLabel(self.tr("Other new permissions:"))
            heading.setObjectName("mutedText")
            layout.addWidget(heading)
            names = QLabel(", ".join(summary.unexplained))
            names.setObjectName("packageDetailsNoticeText")
            names.setWordWrap(True)
            names.setTextFormat(Qt.TextFormat.PlainText)
            names.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(names)
        return card

    def skipped_package_ids(self) -> set[str]:
        return {
            package_id
            for package_id, checkbox in self._checkboxes.items()
            if not checkbox.isChecked()
        }


def confirm_flatpak_permissions(
    parent: QWidget,
    packages: list[PackageUpdate],
) -> set[str] | None:
    """Return the ids of the apps to skip, or ``None`` when the update is cancelled."""
    dialog = FlatpakPermissionsDialog(packages, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.skipped_package_ids()
