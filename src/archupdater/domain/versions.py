"""Pacman version comparison, ported from libalpm's ``alpm_pkg_vercmp``."""

from __future__ import annotations


def _is_digit(character: str) -> bool:
    return "0" <= character <= "9"


def _is_alpha(character: str) -> bool:
    return ("a" <= character <= "z") or ("A" <= character <= "Z")


def _is_alnum(character: str) -> bool:
    return _is_digit(character) or _is_alpha(character)


def _rpmvercmp(a: str, b: str) -> int:
    if a == b:
        return 0
    one = ptr1 = 0
    two = ptr2 = 0
    while one < len(a) and two < len(b):
        while one < len(a) and not _is_alnum(a[one]):
            one += 1
        while two < len(b) and not _is_alnum(b[two]):
            two += 1
        if one >= len(a) or two >= len(b):
            break
        if (one - ptr1) != (two - ptr2):
            return -1 if (one - ptr1) < (two - ptr2) else 1
        ptr1 = one
        ptr2 = two
        if _is_digit(a[ptr1]):
            while ptr1 < len(a) and _is_digit(a[ptr1]):
                ptr1 += 1
            while ptr2 < len(b) and _is_digit(b[ptr2]):
                ptr2 += 1
            is_number = True
        else:
            while ptr1 < len(a) and _is_alpha(a[ptr1]):
                ptr1 += 1
            while ptr2 < len(b) and _is_alpha(b[ptr2]):
                ptr2 += 1
            is_number = False
        if one == ptr1:
            return -1
        if two == ptr2:
            return 1 if is_number else -1
        segment1 = a[one:ptr1]
        segment2 = b[two:ptr2]
        if is_number:
            segment1 = segment1.lstrip("0")
            segment2 = segment2.lstrip("0")
            if len(segment1) != len(segment2):
                return 1 if len(segment1) > len(segment2) else -1
        if segment1 != segment2:
            return -1 if segment1 < segment2 else 1
        one = ptr1
        two = ptr2
    if one >= len(a) and two >= len(b):
        return 0
    rest1 = a[one] if one < len(a) else ""
    rest2 = b[two] if two < len(b) else ""
    if (not rest1 and not _is_alpha(rest2)) or (rest1 and _is_alpha(rest1)):
        return -1
    return 1


def _parse_evr(value: str) -> tuple[str, str, str | None]:
    index = 0
    while index < len(value) and _is_digit(value[index]):
        index += 1
    release_separator = value.rfind("-", index)
    end = release_separator if release_separator >= 0 else len(value)
    release = value[release_separator + 1 :] if release_separator >= 0 else None
    if index < len(value) and value[index] == ":":
        epoch = value[:index] or "0"
        version = value[index + 1 : end]
    else:
        epoch = "0"
        version = value[:end]
    return epoch, version, release


def compare_versions(a: str, b: str) -> int:
    """Return -1, 0 or 1 like ``vercmp a b``."""
    if a == b:
        return 0
    epoch1, version1, release1 = _parse_evr(a)
    epoch2, version2, release2 = _parse_evr(b)
    result = _rpmvercmp(epoch1, epoch2)
    if result == 0:
        result = _rpmvercmp(version1, version2)
        if result == 0 and release1 is not None and release2 is not None:
            result = _rpmvercmp(release1, release2)
    return result
