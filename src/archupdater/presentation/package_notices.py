"""Plain-language wording for security, permission and release-age notices."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from PySide6.QtCore import QCoreApplication, QLocale, QT_TRANSLATE_NOOP

from archupdater.domain.aur_release_age import AurReleaseHold, AurReleaseHoldReason
from archupdater.domain.flatpak_permissions import FlatpakPermission, FlatpakPermissionKind
from archupdater.domain.packages import PackageUpdate
from archupdater.domain.security_advisories import has_urgent_advisory


CONTEXT = "PackageNotices"


def _t(text: str) -> str:
    return QCoreApplication.translate(CONTEXT, text)


_SIMPLE_PERMISSIONS: dict[tuple[FlatpakPermissionKind, str], str] = {
    (FlatpakPermissionKind.SHARED, "network"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to connect to the Internet and your local network."
    ),
    (FlatpakPermissionKind.SHARED, "ipc"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to share memory with other programs."
    ),
    (FlatpakPermissionKind.SOCKETS, "x11"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to see and control other windows on an X11 desktop."
    ),
    (FlatpakPermissionKind.SOCKETS, "fallback-x11"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to see and control other windows on an X11 desktop."
    ),
    (FlatpakPermissionKind.SOCKETS, "wayland"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to show windows on your desktop."
    ),
    (FlatpakPermissionKind.SOCKETS, "pulseaudio"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to play sound and use the microphone."
    ),
    (FlatpakPermissionKind.SOCKETS, "session-bus"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to talk to every program in your desktop session."
    ),
    (FlatpakPermissionKind.SOCKETS, "system-bus"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to talk to every system service."
    ),
    (FlatpakPermissionKind.SOCKETS, "ssh-auth"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to use your SSH keys."
    ),
    (FlatpakPermissionKind.SOCKETS, "gpg-agent"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to use your GPG keys."
    ),
    (FlatpakPermissionKind.SOCKETS, "pcsc"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to use smart cards."
    ),
    (FlatpakPermissionKind.SOCKETS, "cups"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to use your printers."
    ),
    (FlatpakPermissionKind.DEVICES, "all"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to use the camera and other devices."
    ),
    (FlatpakPermissionKind.DEVICES, "dri"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to use the graphics card."
    ),
    (FlatpakPermissionKind.DEVICES, "kvm"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to run virtual machines."
    ),
    (FlatpakPermissionKind.DEVICES, "input"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to read input devices such as game controllers."
    ),
    (FlatpakPermissionKind.DEVICES, "usb"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to use USB devices."
    ),
    (FlatpakPermissionKind.FEATURES, "devel"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to use debugging tools that can inspect other programs."
    ),
    (FlatpakPermissionKind.FEATURES, "bluetooth"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to use Bluetooth."
    ),
    (FlatpakPermissionKind.SESSION_BUS, "org.freedesktop.Flatpak"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to run commands outside its sandbox."
    ),
    (FlatpakPermissionKind.SESSION_BUS, "org.freedesktop.secrets"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to read your saved passwords."
    ),
    (FlatpakPermissionKind.SESSION_BUS, "org.freedesktop.Notifications"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to show notifications."
    ),
    (FlatpakPermissionKind.SESSION_BUS, "org.kde.StatusNotifierWatcher"): QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to show an icon in the system tray."
    ),
}

_FILESYSTEMS_READ_WRITE: dict[str, str] = {
    "host": QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to read and change all your files and the system files."
    ),
    "home": QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to read and change the files in your home folder."
    ),
    "host-os": QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to read the programs and libraries of your system."
    ),
    "host-etc": QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to read the configuration of your system."
    ),
}
_FILESYSTEMS_READ_ONLY: dict[str, str] = {
    "host": QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to read all your files and the system files."
    ),
    "home": QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to read the files in your home folder."
    ),
    "host-os": QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to read the programs and libraries of your system."
    ),
    "host-etc": QT_TRANSLATE_NOOP(
        "PackageNotices", "It will be able to read the configuration of your system."
    ),
}
_XDG_FOLDERS: dict[str, str] = {
    "xdg-desktop": QT_TRANSLATE_NOOP("PackageNotices", "Desktop"),
    "xdg-documents": QT_TRANSLATE_NOOP("PackageNotices", "Documents"),
    "xdg-download": QT_TRANSLATE_NOOP("PackageNotices", "Downloads"),
    "xdg-music": QT_TRANSLATE_NOOP("PackageNotices", "Music"),
    "xdg-pictures": QT_TRANSLATE_NOOP("PackageNotices", "Pictures"),
    "xdg-public-share": QT_TRANSLATE_NOOP("PackageNotices", "Public"),
    "xdg-videos": QT_TRANSLATE_NOOP("PackageNotices", "Videos"),
    "xdg-templates": QT_TRANSLATE_NOOP("PackageNotices", "Templates"),
}


def permission_sentence(permission: FlatpakPermission) -> str | None:
    """Return a plain sentence for a permission, or ``None`` when none is known."""
    if permission.kind in {FlatpakPermissionKind.SESSION_BUS, FlatpakPermissionKind.SYSTEM_BUS}:
        name = permission.value.rpartition("=")[0]
        sentence = _SIMPLE_PERMISSIONS.get((permission.kind, name))
        return _t(sentence) if sentence else None
    if permission.kind is FlatpakPermissionKind.FILESYSTEMS:
        return _filesystem_sentence(permission)
    sentence = _SIMPLE_PERMISSIONS.get((permission.kind, permission.value))
    return _t(sentence) if sentence else None


def _filesystem_sentence(permission: FlatpakPermission) -> str | None:
    table = _FILESYSTEMS_READ_ONLY if permission.read_only else _FILESYSTEMS_READ_WRITE
    if permission.value in table:
        return _t(table[permission.value])
    folder = permission.value.split("/", 1)[0]
    if folder in _XDG_FOLDERS and "/" not in permission.value:
        name = _t(_XDG_FOLDERS[folder])
        if permission.read_only:
            return QCoreApplication.translate("PackageNotices", "It will be able to read your {folder} folder.").format(folder=name)
        return QCoreApplication.translate("PackageNotices", "It will be able to read and change your {folder} folder.").format(folder=name)
    if permission.value.startswith(("/", "~/")):
        if permission.read_only:
            return QCoreApplication.translate("PackageNotices", "It will be able to read {path}.").format(path=permission.value)
        return QCoreApplication.translate("PackageNotices", "It will be able to read and change {path}.").format(path=permission.value)
    return None


@dataclass(frozen=True, slots=True)
class PermissionSummary:
    sentences: list[str] = field(default_factory=list)
    unexplained: list[str] = field(default_factory=list)


def permission_summary(permissions: list[FlatpakPermission]) -> PermissionSummary:
    sentences: list[str] = []
    unexplained: list[str] = []
    for permission in permissions:
        sentence = permission_sentence(permission)
        if sentence is None:
            unexplained.append(permission.technical_name)
        elif sentence not in sentences:
            sentences.append(sentence)
    return PermissionSummary(sentences=sentences, unexplained=unexplained)


def format_hold_date(value: datetime) -> str:
    local = value.astimezone()
    return QLocale().toString(local, QLocale.FormatType.ShortFormat)


def release_hold_text(hold: AurReleaseHold) -> str:
    if hold.reason is AurReleaseHoldReason.RECENTLY_PUBLISHED and hold.held_until is not None:
        return QCoreApplication.translate(
"PackageNotices", "Published recently: for safety, ArchUpdater waits until {date} before installing it."
        ).format(date=format_hold_date(hold.held_until))
    if hold.reason is AurReleaseHoldReason.CHANGED_SINCE_CHECK:
        return QCoreApplication.translate(
"PackageNotices", "This package changed on the AUR after the last check. Check for updates again before installing it."
        )
    return QCoreApplication.translate("PackageNotices", "ArchUpdater could not find out when this update was published.")


@dataclass(frozen=True, slots=True)
class PackageNotice:
    kind: str
    text: str


def package_notices(package: PackageUpdate) -> list[PackageNotice]:
    notices: list[PackageNotice] = []
    if package.security_advisories:
        if has_urgent_advisory(package.security_advisories):
            text = QCoreApplication.translate("PackageNotices", "This update fixes serious security problems. Updating soon is recommended.")
        else:
            text = QCoreApplication.translate("PackageNotices", "This update fixes security problems.")
        notices.append(PackageNotice("security", text))
    if package.added_permissions:
        summary = permission_summary(package.added_permissions)
        lines = [QCoreApplication.translate("PackageNotices", "This update asks for new permissions:"), *summary.sentences]
        if summary.unexplained:
            lines.append(QCoreApplication.translate("PackageNotices", "Other new permissions: {names}").format(
                names=", ".join(summary.unexplained)
            ))
        notices.append(PackageNotice("permissions", "\n".join(lines)))
    if package.release_hold is not None:
        text = release_hold_text(package.release_hold)
        if package.release_hold_overridden:
            text = "\n".join((text, QCoreApplication.translate("PackageNotices", "You chose to install it now.")))
        notices.append(PackageNotice("waiting", text))
    return notices


def security_technical_details(package: PackageUpdate) -> list[str]:
    details: list[str] = []
    for advisory in package.security_advisories:
        identifiers = ", ".join((*advisory.advisories, *advisory.issues)) or "-"
        severity = advisory.severity.value
        head = f"{advisory.group_id} · {severity}"
        if advisory.issue_type:
            head = f"{head} · {advisory.issue_type}"
        details.append(
            "\n".join(
                (
                    head,
                    QCoreApplication.translate("PackageNotices", "Fixed in {version}").format(version=advisory.fixed_version),
                    identifiers,
                    advisory.url,
                )
            )
        )
    return details


def permission_technical_details(package: PackageUpdate) -> list[str]:
    return [permission.technical_name for permission in package.added_permissions]
