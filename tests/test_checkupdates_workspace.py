from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from archupdater.services.checkupdates_workspace import CheckupdatesDbWorkspace


class CheckupdatesDbWorkspaceTests(unittest.TestCase):
    def test_root_path_uses_current_xdg_cache_home_lazily(self) -> None:
        workspace = CheckupdatesDbWorkspace()

        with tempfile.TemporaryDirectory() as tmp:
            old_cache_home = os.environ.get("XDG_CACHE_HOME")
            os.environ["XDG_CACHE_HOME"] = tmp
            try:
                self.assertEqual(
                    workspace.root_path(),
                    Path(tmp) / "archupdater" / "pacman",
                )
            finally:
                if old_cache_home is None:
                    os.environ.pop("XDG_CACHE_HOME", None)
                else:
                    os.environ["XDG_CACHE_HOME"] = old_cache_home

    def test_reuse_lock_and_rebuild(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = CheckupdatesDbWorkspace(Path(tmp))
            with workspace.acquire("core") as db:
                (db / "sync").mkdir()
                archive = db / "sync/core.db"
                archive.write_bytes(b"index")
                with self.assertRaisesRegex(OSError, "already running"):
                    with workspace.acquire("other"):
                        self.fail("overlapping check")
            with workspace.acquire("core") as reused:
                self.assertEqual(reused, db)
                self.assertEqual(archive.read_bytes(), b"index")
            archive.write_bytes(b"broken")
            with workspace.acquire("core"):
                self.assertFalse(archive.exists())
                archive.parent.mkdir()
                archive.write_bytes(b"new")
            with workspace.acquire("other"):
                self.assertFalse(archive.exists())

    def test_failed_scan_and_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = CheckupdatesDbWorkspace(Path(tmp))
            outside = Path(tmp) / "outside"
            outside.mkdir()
            with self.assertRaisesRegex(RuntimeError, "offline"):
                with workspace.acquire("core") as db:
                    (db / "local").symlink_to(outside)
                    (db / "sync").mkdir()
                    raise RuntimeError("offline")
            with workspace.acquire("core") as db:
                self.assertFalse((db / "sync").exists())
                self.assertFalse((db / "local").is_symlink())
                self.assertTrue(outside.is_dir())


if __name__ == "__main__":
    unittest.main()
