from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class FlatpakPermissionKind(str, Enum):
    SHARED = "shared"
    SOCKETS = "sockets"
    DEVICES = "devices"
    FEATURES = "features"
    FILESYSTEMS = "filesystems"
    SESSION_BUS = "session-bus"
    SYSTEM_BUS = "system-bus"


@dataclass(frozen=True, slots=True)
class FlatpakPermission:
    """One sandbox permission, as written in the Flatpak metadata."""

    kind: FlatpakPermissionKind
    value: str
    read_only: bool = False

    @property
    def technical_name(self) -> str:
        if self.kind in {FlatpakPermissionKind.SESSION_BUS, FlatpakPermissionKind.SYSTEM_BUS}:
            return f"{self.kind.value}: {self.value}"
        suffix = ":ro" if self.read_only else ""
        return f"{self.kind.value}={self.value}{suffix}"


def flatpak_update_groups(refs: list[str]) -> list[list[str]]:
    """Review each app in its own transaction. Runtimes may share a call."""
    runtimes = [ref for ref in refs if ref.startswith("runtime/")]
    groups = [runtimes] if runtimes else []
    groups.extend([ref] for ref in refs if not ref.startswith("runtime/"))
    return groups
