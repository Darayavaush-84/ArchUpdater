from __future__ import annotations

import difflib
import json

from PySide6.QtCore import QT_TRANSLATE_NOOP, Qt
from PySide6.QtGui import QColor, QFontDatabase, QPalette, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QStyle,
    QTabWidget,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from archupdater.domain.aur import (
    AurPkgbuildReview,
    AurReviewAssessment,
    AurReviewChange,
    AurReviewFinding,
    AurReviewOutcome,
    AurRiskSignal,
)


_SIGNAL_TEXT = {
    AurRiskSignal.SOURCE_DOMAIN_CHANGED: QT_TRANSLATE_NOOP(
        "AurPkgbuildReviewDialog", "The program is now downloaded from a different site"
    ),
    AurRiskSignal.UNVERIFIED_DOWNLOAD: QT_TRANSLATE_NOOP(
        "AurPkgbuildReviewDialog", "The downloaded file is not verified"
    ),
    AurRiskSignal.PIPED_DOWNLOAD: QT_TRANSLATE_NOOP(
        "AurPkgbuildReviewDialog",
        "During installation it downloads and runs more code from the Internet",
    ),
    AurRiskSignal.MAINTAINER_CHANGED: QT_TRANSLATE_NOOP(
        "AurPkgbuildReviewDialog", "Someone else has recently taken over this package"
    ),
    AurRiskSignal.NO_PREVIOUS_VERSION: QT_TRANSLATE_NOOP(
        "AurPkgbuildReviewDialog", "There is no previous version to compare with"
    ),
}
_SIGNAL_ADVICE = {
    AurRiskSignal.SOURCE_DOMAIN_CHANGED: QT_TRANSLATE_NOOP(
        "AurPkgbuildReviewDialog",
        "If you do not know why this changed, skip the update and try again in a few days.",
    ),
    AurRiskSignal.UNVERIFIED_DOWNLOAD: QT_TRANSLATE_NOOP(
        "AurPkgbuildReviewDialog",
        "Whoever controls that site could change the file without anyone noticing.",
    ),
    AurRiskSignal.PIPED_DOWNLOAD: QT_TRANSLATE_NOOP(
        "AurPkgbuildReviewDialog",
        "That code is not part of these build files and can change at any time. If you do not know why it is needed, skip the update.",
    ),
    AurRiskSignal.MAINTAINER_CHANGED: QT_TRANSLATE_NOOP(
        "AurPkgbuildReviewDialog",
        "This is usually fine, but it is also how harmful updates get in. If you are unsure, skip the update and try again in a few days.",
    ),
    AurRiskSignal.NO_PREVIOUS_VERSION: QT_TRANSLATE_NOOP(
        "AurPkgbuildReviewDialog",
        "ArchUpdater cannot tell what changed, so it cannot recognize a routine update.",
    ),
}
_CHANGE_TEXT = {
    AurReviewChange.NEW_DEPENDENCIES: QT_TRANSLATE_NOOP(
        "AurPkgbuildReviewDialog", "It now needs other packages: {packages}"
    ),
    AurReviewChange.INSTALL_SCRIPT_CHANGED: QT_TRANSLATE_NOOP(
        "AurPkgbuildReviewDialog", "The script that runs during installation changed."
    ),
    AurReviewChange.BUILD_STEPS_CHANGED: QT_TRANSLATE_NOOP(
        "AurPkgbuildReviewDialog", "The build instructions changed."
    ),
    AurReviewChange.FILES_ADDED_OR_REMOVED: QT_TRANSLATE_NOOP(
        "AurPkgbuildReviewDialog", "Build files were added or removed."
    ),
}


class AurPkgbuildReviewDialog(QDialog):
    FINDING_ROLE = Qt.ItemDataRole.UserRole + 1

    def __init__(
        self,
        review: AurPkgbuildReview,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._review = review
        self._assessment = review.assessment or AurReviewAssessment(AurReviewOutcome.WORTH_A_LOOK)
        self.outcome = self._assessment.outcome
        self.setWindowTitle(
            self.tr("Review AUR Update: {package}").format(package=self._review_label(review))
        )
        self.setModal(True)
        self.setMinimumSize(860, 520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        title = QLabel(
            self.tr("Review AUR Update: {package}").format(package=self._review_label(review))
        )
        title.setObjectName("sectionTitle")
        layout.addWidget(title)
        layout.addWidget(self._build_outcome_banner())

        self.findings_list = QListWidget()
        self.findings_list.setObjectName("aurReviewFindings")
        self.findings_list.setWordWrap(True)
        self.findings_list.itemActivated.connect(self._show_finding)
        self.findings_list.itemClicked.connect(self._show_finding)
        for finding in self._assessment.findings:
            item = QListWidgetItem(self._finding_text(finding))
            item.setData(self.FINDING_ROLE, finding)
            item.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxWarning))
            self.findings_list.addItem(item)
        self.findings_list.setVisible(bool(self._assessment.findings))
        self.findings_list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        rows_height = sum(
            self.findings_list.sizeHintForRow(row) for row in range(self.findings_list.count())
        )
        self.findings_list.setFixedHeight(
            min(220, rows_height + 2 * self.findings_list.frameWidth() + 8)
        )
        layout.addWidget(self.findings_list)

        changes_text = self._changes_text()
        self.changes_label = QLabel(changes_text)
        self.changes_label.setObjectName("mutedText")
        self.changes_label.setWordWrap(True)
        self.changes_label.setVisible(bool(changes_text))
        layout.addWidget(self.changes_label)

        self.details_toggle = QToolButton()
        self.details_toggle.setObjectName("packageDetailsExpanderButton")
        self.details_toggle.setText(self.tr("Technical details"))
        self.details_toggle.setCheckable(True)
        self.details_toggle.setAutoRaise(True)
        self.details_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.details_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.details_toggle.toggled.connect(self._set_details_visible)
        layout.addWidget(self.details_toggle)

        self.details_tabs = QTabWidget()
        self.diff_text = self._code_view()
        self.pkgbuild_text = self._code_view()
        if review.previous_files:
            self.details_tabs.addTab(self.diff_text, self.tr("Changes"))
        self.details_tabs.addTab(self.pkgbuild_text, self.tr("Full files"))
        self.details_tabs.hide()
        layout.addWidget(self.details_tabs, 1)
        self._details_spacer = QWidget()
        layout.addWidget(self._details_spacer, 1)

        self.risk_checkbox = QCheckBox(self.tr("I understand the risks"))
        self.risk_checkbox.setVisible(self.outcome is AurReviewOutcome.CAUTION)
        self.risk_checkbox.toggled.connect(self._update_continue_button)
        layout.addWidget(self.risk_checkbox)

        self.buttons = QDialogButtonBox()
        self.skip_button = self.buttons.addButton(
            self.tr("Skip"),
            QDialogButtonBox.ButtonRole.RejectRole,
        )
        self.continue_button = self.buttons.addButton(
            self.tr("Update"),
            QDialogButtonBox.ButtonRole.AcceptRole,
        )
        self.skip_button.setProperty("actionKind", "neutral")
        self.skip_button.setProperty("density", "compact")
        self.continue_button.setProperty(
            "actionKind",
            "neutral" if self.outcome is AurReviewOutcome.CAUTION else "primary",
        )
        self.continue_button.setProperty("density", "compact")
        default_button = (
            self.skip_button if self.outcome is AurReviewOutcome.CAUTION else self.continue_button
        )
        default_button.setDefault(True)
        default_button.setAutoDefault(True)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self.pkgbuild_text.setPlainText(review.rendered_content())
        self.pkgbuild_text.moveCursor(QTextCursor.MoveOperation.Start)
        self._render_diff()
        self._update_continue_button()

    def _build_outcome_banner(self) -> QFrame:
        banner = QFrame()
        banner.setObjectName("aurReviewOutcome")
        banner.setProperty("outcome", self.outcome.value)
        banner_layout = QHBoxLayout(banner)
        banner_layout.setContentsMargins(14, 12, 14, 12)
        banner_layout.setSpacing(12)
        icon = QLabel()
        pixmap = {
            AurReviewOutcome.ROUTINE: QStyle.StandardPixmap.SP_DialogApplyButton,
            AurReviewOutcome.WORTH_A_LOOK: QStyle.StandardPixmap.SP_MessageBoxInformation,
            AurReviewOutcome.CAUTION: QStyle.StandardPixmap.SP_MessageBoxWarning,
        }[self.outcome]
        icon.setPixmap(self.style().standardIcon(pixmap).pixmap(32, 32))
        banner_layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        text_layout = QVBoxLayout()
        text_layout.setSpacing(4)
        headline = QLabel(self._outcome_title())
        headline.setObjectName("aurReviewOutcomeTitle")
        explanation = QLabel(self._outcome_explanation())
        explanation.setObjectName("aurReviewOutcomeText")
        explanation.setWordWrap(True)
        text_layout.addWidget(headline)
        text_layout.addWidget(explanation)
        banner_layout.addLayout(text_layout, 1)
        self.outcome_title_label = headline
        return banner

    def _outcome_title(self) -> str:
        if self.outcome is AurReviewOutcome.ROUTINE:
            return self.tr("Routine update")
        if self.outcome is AurReviewOutcome.CAUTION:
            return self.tr("Caution")
        return self.tr("Worth a look")

    def _outcome_explanation(self) -> str:
        if self.outcome is AurReviewOutcome.ROUTINE:
            return self.tr(
                "Only the version and the checksums changed since the installed version. "
                "This is the most common kind of update."
            )
        if self.outcome is AurReviewOutcome.CAUTION:
            return self.tr(
                "ArchUpdater found signs that need attention. AUR packages are published by the "
                "community and are not checked by Arch. If you do not know why something "
                "changed, skip the update and try again in a few days."
            )
        return self.tr(
            "The build files changed more than usual, but ArchUpdater found no risk signals."
        )

    def _finding_text(self, finding: AurReviewFinding) -> str:
        text = self.tr(_SIGNAL_TEXT[finding.signal])
        if finding.signal is AurRiskSignal.SOURCE_DOMAIN_CHANGED and finding.detail:
            text = f"{text} ({finding.detail})"
        if finding.signal is AurRiskSignal.MAINTAINER_CHANGED and finding.detail:
            text = self.tr("{text} (previously: {maintainer})").format(
                text=text, maintainer=finding.detail
            )
        return f"{text}\n{self.tr(_SIGNAL_ADVICE[finding.signal])}"

    def _changes_text(self) -> str:
        lines: list[str] = []
        for change in self._assessment.changes:
            text = self.tr(_CHANGE_TEXT[change])
            if change is AurReviewChange.NEW_DEPENDENCIES:
                text = text.format(packages=", ".join(self._assessment.new_dependencies))
            lines.append(f"• {text}")
        return "\n".join(lines)

    def _code_view(self) -> QPlainTextEdit:
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        view.setMinimumHeight(260)
        return view

    def _render_diff(self) -> None:
        if not self._review.previous_files:
            return
        old = {item.path: item.content for item in self._review.previous_files}
        new = {item.path: item.content for item in self._review.files}
        lines: list[str] = []
        for path in sorted(set(old) | set(new)):
            if old.get(path) == new.get(path):
                continue
            lines.extend(
                line.rstrip("\n")
                for line in difflib.unified_diff(
                    old.get(path, "").splitlines(),
                    new.get(path, "").splitlines(),
                    fromfile=f"a/{path}" if path in old else "/dev/null",
                    tofile=f"b/{path}" if path in new else "/dev/null",
                    lineterm="",
                )
            )
        if not lines:
            lines.append(self.tr("The build files are identical to the installed version."))
        self.diff_text.setPlainText("\n".join(lines))
        dark = self.palette().color(QPalette.ColorRole.Base).lightness() < 128
        colors = {
            "+": QColor("#1f4d2b" if dark else "#dcfce7"),
            "-": QColor("#5a1f1f" if dark else "#fee2e2"),
            "@": QColor("#1e3a5f" if dark else "#dbeafe"),
        }
        selections: list[QTextEdit.ExtraSelection] = []
        block = self.diff_text.document().firstBlock()
        while block.isValid():
            text = block.text()
            marker = "" if text.startswith(("+++", "---")) else text[:1]
            if marker in colors:
                selection = QTextEdit.ExtraSelection()
                selection.format = QTextCharFormat()
                selection.format.setBackground(colors[marker])
                selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
                selection.cursor = QTextCursor(block)
                selections.append(selection)
            block = block.next()
        self.diff_text.setExtraSelections(selections)
        self.diff_text.moveCursor(QTextCursor.MoveOperation.Start)

    def _set_details_visible(self, visible: bool) -> None:
        self.details_tabs.setVisible(visible)
        self._details_spacer.setVisible(not visible)
        self.details_toggle.setArrowType(
            Qt.ArrowType.DownArrow if visible else Qt.ArrowType.RightArrow
        )

    def _show_finding(self, item: QListWidgetItem) -> None:
        finding = item.data(self.FINDING_ROLE)
        if not isinstance(finding, AurReviewFinding) or not finding.path:
            return
        self.details_toggle.setChecked(True)
        self.details_tabs.setCurrentWidget(self.pkgbuild_text)
        header = f"===== PATH {json.dumps(finding.path, ensure_ascii=True)} ====="
        document = self.pkgbuild_text.document()
        cursor = document.find(header)
        if cursor.isNull():
            return
        block = cursor.block()
        for _ in range(max(1, finding.line)):
            if block.next().isValid():
                block = block.next()
        line_cursor = QTextCursor(block)
        self.pkgbuild_text.setTextCursor(line_cursor)
        self.pkgbuild_text.centerCursor()
        selection = QTextEdit.ExtraSelection()
        selection.format = QTextCharFormat()
        selection.format.setBackground(self.palette().color(QPalette.ColorRole.Highlight).lighter(160))
        selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        selection.cursor = line_cursor
        self.pkgbuild_text.setExtraSelections([selection])

    def _update_continue_button(self, *_args: object) -> None:
        self.continue_button.setEnabled(
            self.outcome is not AurReviewOutcome.CAUTION or self.risk_checkbox.isChecked()
        )

    def _review_label(self, review: AurPkgbuildReview) -> str:
        if review.package_name == review.package_base:
            return review.package_name
        return f"{review.package_name} ({review.package_base})"

    def accept(self) -> None:
        if not self.continue_button.isEnabled():
            return
        super().accept()


def confirm_aur_pkgbuild_review(parent: QWidget, review: AurPkgbuildReview) -> bool:
    dialog = AurPkgbuildReviewDialog(review, parent)
    return dialog.exec() == QDialog.DialogCode.Accepted
