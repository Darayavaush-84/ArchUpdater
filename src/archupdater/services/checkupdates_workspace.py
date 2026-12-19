from __future__ import annotations

import fcntl
import hashlib
import os
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class CheckupdatesDbWorkspace:
    """One private sync cache. Only a complete, unchanged scan can be reused."""

    cache_home: Path | None = None

    def root_path(self) -> Path:
        home = self.cache_home or Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
        if not home.is_absolute():
            home = Path.home() / ".cache"
        return home / "archupdater" / "pacman"

    @staticmethod
    def _digest(database: Path, configuration: str) -> bytes:
        digest = hashlib.sha256(configuration.encode())
        sync = database / "sync"
        if sync.is_symlink() or not sync.is_dir():
            return b""
        for path in sorted(sync.iterdir()):
            if path.is_symlink() or not path.is_file():
                return b""
            digest.update(os.fsencode(path.name) + b"\0")
            with path.open("rb") as stream:
                digest.update(hashlib.file_digest(stream, "sha256").digest())
        return digest.digest()

    @contextmanager
    def acquire(self, configuration: str) -> Iterator[Path]:
        root = self.root_path()
        root.mkdir(parents=True, mode=0o700, exist_ok=True)
        if root.is_symlink() or root.stat().st_uid != os.getuid():
            raise OSError("Invalid pacman cache directory.")
        root.chmod(0o700)
        descriptor = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise OSError("Another package check is already running.") from exc

            database = root / "db"
            stamp = root / "complete"
            expected = b""
            if not stamp.is_symlink() and stamp.is_file() and stamp.stat().st_size == 32:
                expected = stamp.read_bytes()
            stamp.unlink(missing_ok=True)
            if database.is_symlink() or database.is_file():
                database.unlink()
            if database.exists():
                local = database / "local"
                # checkupdates recreates the link to pacman's installed packages.
                if local.is_symlink():
                    local.unlink()
                if (
                    not expected
                    or local.exists()
                    or (database / "db.lck").exists()
                    or self._digest(database, configuration) != expected
                ):
                    shutil.rmtree(database)
            database.mkdir(mode=0o700, exist_ok=True)
            try:
                yield database
            finally:
                # The sync cache never needs a live link to installed packages at rest.
                local = database / "local"
                if local.is_symlink():
                    local.unlink()
            # Interrupted or failed scans leave no stamp. Never reuse a partial sync.
            digest = self._digest(database, configuration)
            if digest:
                with stamp.open("xb") as stream:
                    stream.write(digest)
        finally:
            os.close(descriptor)
