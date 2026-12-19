"""Read the transaction printed by the running pacman, without another DB refresh."""
from __future__ import annotations

import re

from archupdater.domain.pacman_transaction import HEADER, parse_transaction


_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


class PacmanTransactionPreview:
    MAX_CHARACTERS = 128 * 1024

    def __init__(self) -> None:
        self.lines: list[str] = []
        self._characters = 0
        self._collecting = False
        self.truncated = False

    def observe(self, line: str) -> None:
        line = _ANSI.sub("", line).rstrip()
        if HEADER.match(line):
            self.lines.clear()
            self._characters = 0
            self.truncated = False
            self._collecting = True
        if line.startswith(("Total Download Size:", "Total Installed Size:",
                            "Total Removed Size:", "Net Upgrade Size:")):
            self._collecting = False
        if not self._collecting:
            return
        self._characters += len(line) + 1
        if self._characters > self.MAX_CHARACTERS:
            self.truncated = True
            return
        self.lines.append(line)

    def versions(self) -> dict[str, str] | None:
        if not self.lines or self.truncated:
            return None
        rows = parse_transaction(self.lines)
        if not rows or any(row.removed for row in rows):
            return None
        return {row.name: row.version for row in rows}

    def details(self) -> str:
        return "\n".join(self.lines)
