from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from archupdater.services import aur_sources


_COMMIT_RE = re.compile(r"^[0-9a-f]{40,64}$")


@dataclass
class AurReviewStateStore:
    """Per-user AUR facts that the AUR itself does not keep.

    It remembers the maintainer seen for each package base, to notice a takeover,
    and the AUR commit each package was last built from by ArchUpdater, to find
    the previous build files of development packages.
    """

    state_path: Path | None = None
    SCHEMA_VERSION = 1
    MAX_BYTES = 1024 * 1024
    MAINTAINER_CHANGE_WINDOW_SECONDS = 30 * 24 * 3600

    def resolved_path(self) -> Path:
        if self.state_path is not None:
            return self.state_path
        state_home = os.environ.get("XDG_STATE_HOME")
        root = Path(state_home) if state_home else Path.home() / ".local" / "state"
        return root / "archupdater" / "aur-review.json"

    def observe_maintainer(self, package_base: str, maintainer: str | None, now: int) -> None:
        if not aur_sources.PACKAGE_NAME_RE.fullmatch(package_base):
            return
        current = (maintainer or "")[:255]
        state = self._load()
        maintainers = state["maintainers"]
        entry = maintainers.get(package_base)
        if isinstance(entry, dict) and entry.get("maintainer") == current:
            return
        if isinstance(entry, dict) and isinstance(entry.get("maintainer"), str):
            maintainers[package_base] = {
                "maintainer": current,
                "previous": entry["maintainer"],
                "changed_at": now,
            }
        else:
            maintainers[package_base] = {"maintainer": current}
        self._save(state)

    def recent_maintainer_change(self, package_base: str, now: int) -> str | None:
        """The previous maintainer, when the package changed hands recently."""
        entry = self._load()["maintainers"].get(package_base)
        if not isinstance(entry, dict):
            return None
        previous = entry.get("previous")
        changed_at = entry.get("changed_at")
        if not isinstance(previous, str) or isinstance(changed_at, bool) or not isinstance(changed_at, int):
            return None
        if now - changed_at > self.MAINTAINER_CHANGE_WINDOW_SECONDS:
            return None
        return previous

    def record_installed_commit(self, package_name: str, commit: str, version: str) -> None:
        if not aur_sources.PACKAGE_NAME_RE.fullmatch(package_name) or not _COMMIT_RE.fullmatch(commit):
            return
        if not version:
            return
        state = self._load()
        state["installed_commits"][package_name] = {"version": version, "commit": commit}
        self._save(state)

    def installed_commit(self, package_name: str, version: str) -> str:
        entry = self._load()["installed_commits"].get(package_name)
        # Old, unversioned receipts cannot establish which build is installed.
        if not version or not isinstance(entry, dict) or entry.get("version") != version:
            return ""
        commit = entry.get("commit")
        return commit if isinstance(commit, str) and _COMMIT_RE.fullmatch(commit) else ""

    def _load(self) -> dict[str, dict[str, object]]:
        empty: dict[str, dict[str, object]] = {"maintainers": {}, "installed_commits": {}}
        path = self.resolved_path()
        try:
            if path.stat().st_size > self.MAX_BYTES:
                return empty
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return empty
        if (
            not isinstance(payload, dict)
            or payload.get("schema_version") != self.SCHEMA_VERSION
            or not isinstance(payload.get("maintainers"), dict)
            or not isinstance(payload.get("installed_commits"), dict)
        ):
            return empty
        return {
            "maintainers": payload["maintainers"],
            "installed_commits": payload["installed_commits"],
        }

    def _save(self, state: dict[str, dict[str, object]]) -> None:
        path = self.resolved_path()
        payload = {"schema_version": self.SCHEMA_VERSION, **state}
        raw = (json.dumps(payload, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode()
        if len(raw) > self.MAX_BYTES:
            return
        temporary_path: Path | None = None
        try:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=path.parent,
                prefix=f".{path.name}.",
                delete=False,
            ) as handle:
                temporary_path = Path(handle.name)
                os.chmod(handle.name, 0o600)
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, path)
            temporary_path = None
        except OSError:
            return
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
