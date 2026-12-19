from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from archupdater.flatpak_transaction import REVIEW_CHANGED, app_update_command, run_update


REF = "app/org.example.Test/x86_64/stable"
COMMIT = "a" * 64


class FlatpakTransactionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.flatpak = Mock()
        self.kind = self.flatpak.TransactionOperationType
        self.transaction = self.flatpak.Transaction.new_for_installation.return_value
        self.transaction.add_update.return_value = True
        self.handlers = {}
        self.transaction.connect.side_effect = self.handlers.__setitem__
        self.transaction.run.side_effect = self.resolve

    def resolve(self):
        if not self.handlers["ready"](self.transaction):
            raise RuntimeError("Transaction aborted")
        return True

    def operation(self, ref=REF, commit=COMMIT, kind=None):
        op = Mock()
        op.get_ref.return_value = ref
        op.get_operation_type.return_value = kind or self.kind.UPDATE
        op.get_commit.return_value = commit
        return op

    def test_normal_system_update_allows_runtime_dependencies(self) -> None:
        self.transaction.get_operations.return_value = [
            self.operation("runtime/org.example.Platform/x86_64/stable", kind=self.kind.INSTALL),
            self.operation(),
        ]
        self.assertEqual(run_update(self.flatpak, "system", REF, COMMIT), 0)
        self.flatpak.Installation.new_system.assert_called_once_with()
        self.transaction.add_update.assert_called_once_with(REF, None, None)
        self.transaction.run.assert_called_once_with()

    def test_ready_rejects_mismatched_missing_or_unexpected_operations(self) -> None:
        for ops in (
            [],
            [self.operation(commit=COMMIT[:12] + "b" * 52)],
            [self.operation(commit=None)],
            [self.operation(kind=self.kind.UNINSTALL)],
            [self.operation(), self.operation("app/org.example.Other/x86_64/stable")],
            [
                self.operation(),
                self.operation("runtime/org.example.Old/x86_64/stable", kind=self.kind.UNINSTALL),
            ],
        ):
            with self.subTest(ops=ops):
                self.transaction.get_operations.return_value = ops
                self.assertEqual(run_update(self.flatpak, "user", REF, COMMIT), REVIEW_CHANGED)
        self.flatpak.Installation.new_system.assert_not_called()

    def test_unreadable_operations_do_not_proceed(self) -> None:
        self.transaction.get_operations.side_effect = RuntimeError("No metadata")
        self.assertEqual(run_update(self.flatpak, "system", REF, COMMIT), REVIEW_CHANGED)

    def test_preparation_failure_is_not_a_review_change(self) -> None:
        self.transaction.run.side_effect = RuntimeError("Unavailable remote")
        with self.assertRaisesRegex(RuntimeError, "Unavailable remote"):
            run_update(self.flatpak, "system", REF, COMMIT)


@unittest.skipUnless(shutil.which("flatpak"), "Flatpak is unavailable")
class LocalFlatpakTests(unittest.TestCase):
    def test_user_update_in_isolated_file_repository(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = {
                "PATH": os.environ["PATH"],
                "HOME": directory,
                "FLATPAK_USER_DIR": str(root / "flatpak"),
                "XDG_RUNTIME_DIR": str(root / "run"),
            }
            (root / "run").mkdir(mode=0o700)

            def execute(*args, expected=0):
                result = subprocess.run(
                    args, env=env, cwd=root, capture_output=True, text=True, timeout=30
                )
                self.assertEqual(result.returncode, expected, result.stderr)
                return result.stdout.strip()

            for subdir in ("app/files", "app/export", "platform/files", "platform/usr"):
                (root / subdir).mkdir(parents=True)
            (root / "platform/metadata").write_text("[Runtime]\nname=org.example.Platform\n")
            (root / "app/metadata").write_text(
                "[Application]\nname=org.example.Test\nruntime=org.example.Platform/x86_64/stable\n"
            )
            execute("flatpak", "build-export", "--runtime", "repo", "platform", "stable")
            version = root / "app/files/version"
            version.write_text("first")
            execute("flatpak", "build-export", "repo", "app", "stable")
            execute(
                "flatpak",
                "remote-add",
                "--user",
                "--no-gpg-verify",
                "local",
                (root / "repo").as_uri(),
            )
            execute(
                "flatpak",
                "install",
                "--noninteractive",
                "--user",
                "local",
                "org.example.Platform",
                REF,
            )
            info = ("flatpak", "info", "--user", "--show-commit", REF)
            before = execute(*info)
            version.write_text("second")
            execute("flatpak", "build-export", "repo", "app", "stable")
            reviewed = execute("flatpak", "remote-info", "--user", "--show-commit", "local", REF)
            self.assertNotEqual(before, reviewed)
            execute(*app_update_command("user", REF, before), expected=REVIEW_CHANGED)
            self.assertEqual(execute(*info), before)
            execute(*app_update_command("user", REF, reviewed))
            self.assertEqual(execute(*info), reviewed)
