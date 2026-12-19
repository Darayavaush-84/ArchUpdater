"""Explain the differences without making any authorization decisions."""
from __future__ import annotations

import re

from PySide6.QtCore import QCoreApplication, QLocale, Qt
from PySide6.QtWidgets import QMessageBox, QWidget

from archupdater.domain.enums import UpdateSource
from archupdater.domain.packages import PackageUpdate
from archupdater.domain.pacman_transaction import TransactionRow, parse_transaction


def removal_question(message: str) -> str | None:
    # Preserve unrecognized prompts verbatim, including any extra context.
    name = r"[A-Za-z0-9@._+:-]+"
    replace = re.fullmatch(rf"Replace ({name}) with ((?:{name}/)?{name})\?", message)
    if replace:
        return QCoreApplication.translate(
            "PacmanConfirmation", "Replace {old} with {new}?"
        ).format(old=replace[1], new=replace[2])
    conflict = re.fullmatch(
        rf"({name}) and ({name}) are in conflict\. Remove ({name})\?", message
    )
    if conflict:
        return QCoreApplication.translate(
            "PacmanConfirmation", "{first} and {second} conflict. Remove {package}?"
        ).format(first=conflict[1], second=conflict[2], package=conflict[3])
    return message if re.search(r"\b(Remove|Replace) ", message) else None


def _dependencies(
    rows: list[TransactionRow], reviewed: dict[str, PackageUpdate],
) -> dict[str, list[str]]:
    parents: dict[str, list[str]] = {}
    for row in rows:
        package = reviewed.get(row.name)
        if not package or row.removed or row.version != package.new_version:
            continue
        if row.repository and row.repository != package.repository_label:
            continue
        for dependency in package.dependencies:
            name = re.split(r"[<>=]", dependency, maxsplit=1)[0].strip()
            parents.setdefault(name, []).append(row.name)
    return parents


def transaction_summary(
    details: str, packages: list[PackageUpdate],
) -> tuple[QMessageBox.Icon, str, str]:
    reviewed = {p.target_id: p for p in packages if p.source is UpdateSource.SYSTEM}
    rows = parse_transaction(details.splitlines())
    unknown = QCoreApplication.translate(
        "PacmanConfirmation", "The changes could not be verified. Review the full package list before continuing."
    )
    if not reviewed or not rows:
        return QMessageBox.Icon.Warning, unknown, ""

    parents = _dependencies(rows, reviewed)
    removals: list[str] = []
    changes: list[str] = []
    additions: list[str] = []
    dependencies: list[str] = []
    for row in rows:
        package = reviewed.get(row.name)
        if row.removed:
            removals.append(QCoreApplication.translate(
                "PacmanConfirmation", "Remove {package} {version}"
            ).format(package=row.name, version=row.version))
        elif package:
            if row.version != package.new_version:
                changes.append(f"{row.name}    {package.new_version} → {row.version}")
        else:
            label = f"{row.name} {row.version}"
            space = ""
            if row.new_install and row.net_size:
                size = row.net_size.replace(".", QLocale().decimalPoint())
                space = "\n" + QCoreApplication.translate(
                    "PacmanConfirmation", "{size} of additional disk space"
                ).format(size=size)
            if row.new_install and row.name in parents:
                required = QCoreApplication.translate(
                    "PacmanConfirmation", "Required by {packages}"
                ).format(packages=", ".join(parents[row.name]))
                dependencies.append(f"{label}\n{required}{space}")
            else:
                additions.append(QCoreApplication.translate(
                    "PacmanConfirmation", "Pacman also includes {package}"
                ).format(package=label) + space)

    # A missing update is not evidence that the installed package will be removed.
    for name in sorted(reviewed.keys() - {row.name for row in rows}):
        changes.append(QCoreApplication.translate(
            "PacmanConfirmation", "{package} is no longer in the update list"
        ).format(package=name))

    lines = removals + changes + additions + dependencies
    if not lines:
        return QMessageBox.Icon.Warning, unknown, ""
    icon = QMessageBox.Icon.Warning
    if removals:
        text = QCoreApplication.translate("PacmanConfirmation", "Pacman will remove packages")
    elif changes or additions:
        text = QCoreApplication.translate("PacmanConfirmation", "Review the changes to your update")
    else:
        icon = QMessageBox.Icon.Information
        if len(dependencies) == 1:
            text = QCoreApplication.translate("PacmanConfirmation", "One new dependency is required")
        else:
            text = QCoreApplication.translate(
                "PacmanConfirmation", "{count} new dependencies are required"
            ).format(count=len(dependencies))
    if len(lines) > 5:
        lines = lines[:5] + [QCoreApplication.translate(
            "PacmanConfirmation", "See details for the full list ({count} changes)."
        ).format(count=len(lines))]
    return icon, text, "\n\n".join(lines)


def confirm_transaction(
    parent: QWidget | None, title: str, details: str, packages: list[PackageUpdate],
) -> bool:
    icon, text, summary = transaction_summary(details, packages)
    buttons = QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
    dialog = QMessageBox(icon, title, text, buttons, parent)
    dialog.setTextFormat(Qt.TextFormat.PlainText)
    dialog.setInformativeText(summary)
    dialog.setDetailedText(details)
    dialog.button(QMessageBox.StandardButton.Yes).setText(
        QCoreApplication.translate("PacmanConfirmation", "Continue")
    )
    dialog.button(QMessageBox.StandardButton.No).setText(
        QCoreApplication.translate("PacmanConfirmation", "Cancel")
    )
    dialog.setDefaultButton(QMessageBox.StandardButton.No)
    return dialog.exec() == QMessageBox.StandardButton.Yes
