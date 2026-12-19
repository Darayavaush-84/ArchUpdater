"""Parse the English pacman summary shared by the helper and confirmation dialog."""
from __future__ import annotations

import re
from dataclasses import dataclass

HEADER = re.compile(r"^Packages? \((\d+)\)")
_NAME = re.compile(r"[A-Za-z0-9@._+-]+")
_SIZE = re.compile(r"\s*([+-]?\d+(?:\.\d+)?)\s+([KMGT]?i?B|bytes?)\b")


@dataclass(frozen=True, slots=True)
class TransactionRow:
    name: str
    version: str
    repository: str = ""
    new_install: bool = False
    removed: bool = False
    net_size: str = ""


def parse_transaction(lines: list[str]) -> list[TransactionRow] | None:
    if not lines or not (match := HEADER.match(lines[0])) or len(match[1]) > 8:
        return None
    header = lines[0]
    rows: list[TransactionRow] = []
    if header.startswith("Packages ("):
        tokens = " ".join([header[match.end():], *lines[1:]]).split()
        for token in tokens:
            if token == "[removal]" and rows and not rows[-1].removed:
                last = rows[-1]
                rows[-1] = TransactionRow(last.name, last.version, removed=True)
                continue
            parts = token.rsplit("-", 2)
            if len(parts) != 3 or not parts[1] or not parts[2]:
                return None
            rows.append(TransactionRow(parts[0], f"{parts[1]}-{parts[2]}"))
    else:
        old = header.find("Old Version")
        new = header.find("New Version")
        size = header.find("Net Change")
        if not 0 < old < new < size:
            return None
        for line in lines[1:]:
            if not line.strip():
                continue
            repo, _, name = line[:old].strip().rpartition("/")
            previous = line[old:new].strip()
            version = line[new:size].strip()
            net = _SIZE.match(line[size:])
            rows.append(TransactionRow(
                name, version or previous, repo, new_install=not previous,
                removed=not version, net_size=" ".join(net.groups()) if net else "",
            ))
    if not rows or len(rows) != int(match[1]) or len({row.name for row in rows}) != len(rows):
        return None
    if any(not _NAME.fullmatch(row.name) or not re.fullmatch(r"\S+", row.version) for row in rows):
        return None
    return rows
