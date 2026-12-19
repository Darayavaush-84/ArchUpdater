from __future__ import annotations

import configparser

from archupdater.domain.flatpak_permissions import FlatpakPermission, FlatpakPermissionKind


_LIST_KEYS = {
    "shared": FlatpakPermissionKind.SHARED,
    "sockets": FlatpakPermissionKind.SOCKETS,
    "devices": FlatpakPermissionKind.DEVICES,
    "features": FlatpakPermissionKind.FEATURES,
}
_BUS_SECTIONS = {
    "Session Bus Policy": FlatpakPermissionKind.SESSION_BUS,
    "System Bus Policy": FlatpakPermissionKind.SYSTEM_BUS,
}
_BUS_ACCESS_LEVELS = {"see": 1, "talk": 2, "own": 3}
MAX_METADATA_CHARACTERS = 256 * 1024


def parse_permissions(metadata: str) -> set[FlatpakPermission] | None:
    """Parse the permissions of ``flatpak info --show-metadata`` output.

    Returns ``None`` when the metadata cannot be read, so callers never report
    every permission as new because of a parsing failure.
    """
    if not metadata.strip() or len(metadata) > MAX_METADATA_CHARACTERS:
        return None
    parser = configparser.RawConfigParser(
        delimiters=("=",),
        comment_prefixes=("#",),
        strict=True,
        interpolation=None,
    )
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    try:
        parser.read_string(metadata)
    except configparser.Error:
        return None
    if not any(parser.get(section, "name", fallback="").strip()
               for section in ("Application", "Runtime")):
        return None

    permissions: set[FlatpakPermission] = set()
    if parser.has_section("Context"):
        context = parser["Context"]
        for key, kind in _LIST_KEYS.items():
            for value in _list_values(context.get(key, "")):
                permissions.add(FlatpakPermission(kind, value))
        for value in context.get("filesystems", "").split(";"):
            value = value.strip()
            path, _separator, mode = value.partition(":")
            if path:
                permissions.add(
                    FlatpakPermission(
                        FlatpakPermissionKind.FILESYSTEMS,
                        path,
                        read_only=mode == "ro",
                    )
                )
    for section, kind in _BUS_SECTIONS.items():
        if not parser.has_section(section):
            continue
        for name, access in parser[section].items():
            level = access.strip().lower()
            if name and level in _BUS_ACCESS_LEVELS:
                permissions.add(FlatpakPermission(kind, f"{name}={level}"))
    return permissions


def added_permissions(installed: str, latest: str) -> list[FlatpakPermission] | None:
    """Permissions that the latest metadata grants beyond the installed one."""
    old = parse_permissions(installed)
    new = parse_permissions(latest)
    if old is None or new is None:
        return None
    added: list[FlatpakPermission] = []
    # An exclusion can disappear while the wider grant remains unchanged.
    filesystem = FlatpakPermissionKind.FILESYSTEMS
    grants = {p.value: p for p in new if p.kind is filesystem}
    for previous in old - new:
        if previous.kind is not filesystem or not previous.value.startswith("!"):
            continue
        path = previous.value[1:]
        if not path or path in grants:
            continue
        # Walk from the closest ancestor outwards. A remaining exclusion
        # on an ancestor still takes precedence over a broader grant.
        parents = []
        ancestor = path
        while "/" in ancestor:
            ancestor = ancestor.rpartition("/")[0]
            if ancestor:
                parents.append(ancestor)
        if path.startswith(("~/", "xdg-")):
            parents.append("home")
        parents.append("host")
        for parent in parents:
            if "!" + parent in grants:
                break
            if parent in grants:
                grant = grants[parent]
                if _already_granted(grant, old):
                    added.append(FlatpakPermission(filesystem, path, grant.read_only))
                break
    for permission in new:
        if permission.value.startswith("!"):
            continue
        if _already_granted(permission, old):
            continue
        added.append(permission)
    return sorted(added, key=_sort_key)


def _already_granted(permission: FlatpakPermission, old: set[FlatpakPermission]) -> bool:
    if permission in old:
        return True
    if permission.kind is FlatpakPermissionKind.FILESYSTEMS:
        # Read-write access covers read-only access to the same location.
        return permission.read_only and FlatpakPermission(
            permission.kind, permission.value, read_only=False
        ) in old
    if permission.kind in {FlatpakPermissionKind.SESSION_BUS, FlatpakPermissionKind.SYSTEM_BUS}:
        name, _separator, level = permission.value.rpartition("=")
        requested = _BUS_ACCESS_LEVELS[level]
        return any(
            granted.kind is permission.kind
            and granted.value.rpartition("=")[0] == name
            and _BUS_ACCESS_LEVELS[granted.value.rpartition("=")[2]] >= requested
            for granted in old
        )
    return False


def _list_values(raw: str) -> list[str]:
    return [
        value
        for value in (entry.strip() for entry in raw.split(";"))
        if value and not value.startswith("!")
    ]


def _sort_key(permission: FlatpakPermission) -> tuple[int, str, bool]:
    order = list(FlatpakPermissionKind)
    return (order.index(permission.kind), permission.value, permission.read_only)
