from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtWidgets import QApplication, QDialog, QPlainTextEdit

from archupdater.domain.aur import (
    AurPkgbuildReview,
    AurPreviousFile,
    AurReviewAssessment,
    AurReviewFile,
    AurReviewFinding,
    AurReviewOutcome,
    AurRiskSignal,
)
from archupdater.presentation.aur_pkgbuild_review_dialog import AurPkgbuildReviewDialog


class AurPkgbuildReviewDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def tearDown(self) -> None:
        if hasattr(self, "dialog"):
            self.dialog.deleteLater()
            self._process_events()

    def test_shows_pkgbuild_content_in_read_only_scrollable_editor(self) -> None:
        self.dialog = AurPkgbuildReviewDialog(
            AurPkgbuildReview(
                package_name="spotify",
                package_base="spotify",
                pkgbuild="pkgname=spotify\nsource=(spotify.deb)",
                commit="a" * 40,
                digest="b" * 64,
                files=(
                    AurReviewFile(
                        "PKGBUILD",
                        "c" * 64,
                        38,
                        "pkgname=spotify\nsource=(spotify.deb)",
                    ),
                    AurReviewFile(
                        "spotify.install",
                        "d" * 64,
                        22,
                        "post_install() { :; }",
                    ),
                ),
            )
        )

        self.assertTrue(self.dialog.pkgbuild_text.isReadOnly())
        self.assertIn("pkgname=spotify", self.dialog.pkgbuild_text.toPlainText())
        self.assertIn("Commit: " + "a" * 40, self.dialog.pkgbuild_text.toPlainText())
        self.assertIn("spotify.install", self.dialog.pkgbuild_text.toPlainText())
        self.assertIn("post_install", self.dialog.pkgbuild_text.toPlainText())
        self.assertEqual(
            self.dialog.pkgbuild_text.lineWrapMode(),
            QPlainTextEdit.LineWrapMode.WidgetWidth,
        )

    def test_window_title_names_split_package_base(self) -> None:
        self.dialog = AurPkgbuildReviewDialog(
            AurPkgbuildReview("libbar", "bar", "pkgname=libbar")
        )

        self.assertIn("libbar (bar)", self.dialog.windowTitle())
        self.assertIn("pkgname=libbar", self.dialog.pkgbuild_text.toPlainText())

    def test_routine_update_can_be_accepted_without_extra_confirmation(self) -> None:
        self.dialog = AurPkgbuildReviewDialog(
            self._review(AurReviewAssessment(AurReviewOutcome.ROUTINE))
        )

        self.assertTrue(self.dialog.continue_button.isEnabled())
        self.assertTrue(self.dialog.continue_button.isDefault())
        self.assertTrue(self.dialog.risk_checkbox.isHidden())
        self.assertEqual(self.dialog.outcome_title_label.text(), "Routine update")
        self.dialog.accept()
        self.assertEqual(self.dialog.result(), QDialog.DialogCode.Accepted)

    def test_caution_requires_understanding_the_risks_and_defaults_to_skip(self) -> None:
        finding = AurReviewFinding(AurRiskSignal.PIPED_DOWNLOAD, "PKGBUILD", 2, "curl x | sh")
        self.dialog = AurPkgbuildReviewDialog(
            self._review(AurReviewAssessment(AurReviewOutcome.CAUTION, findings=(finding,)))
        )

        self.assertTrue(self.dialog.skip_button.isDefault())
        self.assertFalse(self.dialog.continue_button.isEnabled())
        self.assertIn(
            "downloads and runs more code from the Internet",
            self.dialog.findings_list.item(0).text(),
        )
        self.dialog.accept()
        self.assertNotEqual(self.dialog.result(), QDialog.DialogCode.Accepted)

        self.dialog.risk_checkbox.setChecked(True)
        self.assertTrue(self.dialog.continue_button.isEnabled())

    def test_selecting_a_signal_opens_the_file_at_its_line(self) -> None:
        finding = AurReviewFinding(AurRiskSignal.PIPED_DOWNLOAD, "PKGBUILD", 2, "curl x | sh")
        self.dialog = AurPkgbuildReviewDialog(
            self._review(AurReviewAssessment(AurReviewOutcome.CAUTION, findings=(finding,)))
        )

        self.dialog._show_finding(self.dialog.findings_list.item(0))

        self.assertTrue(self.dialog.details_toggle.isChecked())
        self.assertIs(self.dialog.details_tabs.currentWidget(), self.dialog.pkgbuild_text)
        self.assertEqual(
            self.dialog.pkgbuild_text.textCursor().block().text(),
            "package() { curl x | sh; }",
        )

    def test_shows_colored_diff_against_the_installed_version(self) -> None:
        self.dialog = AurPkgbuildReviewDialog(
            self._review(
                AurReviewAssessment(AurReviewOutcome.WORTH_A_LOOK),
                previous_files=(AurPreviousFile("PKGBUILD", "pkgname=foo\n"),),
            )
        )

        diff = self.dialog.diff_text.toPlainText()
        self.assertIn("+package() { curl x | sh; }", diff)
        self.assertTrue(self.dialog.details_tabs.isHidden())
        self.assertTrue(self.dialog.diff_text.extraSelections())

    def _review(self, assessment, previous_files=()):  # noqa: ANN001, ANN202
        content = "pkgname=foo\npackage() { curl x | sh; }"
        return AurPkgbuildReview(
            "foo",
            "foo",
            content,
            files=(AurReviewFile("PKGBUILD", "c" * 64, len(content), content),),
            previous_files=previous_files,
            assessment=assessment,
        )

    def _process_events(self) -> None:
        for _ in range(10):
            self._app.processEvents()


if __name__ == "__main__":
    unittest.main()
