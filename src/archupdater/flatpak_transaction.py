"""Run one reviewed app update in a supervised, unprivileged Python process."""

from __future__ import annotations

import re
import sys
from pathlib import Path


REVIEW_CHANGED = 42


def app_update_command(scope: str, ref: str, commit: str) -> list[str]:
    # Arch ships the GI bindings with system Python, outside pip environments.
    return ["/usr/bin/python3", "-I", str(Path(__file__).resolve()), scope, ref, commit]


def _matches_review(transaction, ref: str, commit: str, operation_type) -> bool:
    found = False
    for operation in transaction.get_operations():
        target = operation.get_ref()
        kind = operation.get_operation_type()
        if target.startswith("runtime/") and kind in (
            operation_type.INSTALL,
            operation_type.UPDATE,
        ):
            continue
        if (
            found
            or kind != operation_type.UPDATE
            or target != ref
            or operation.get_commit() != commit
        ):
            return False
        found = True
    return found


def run_update(flatpak, scope: str, ref: str, commit: str) -> int:
    if (
        scope not in {"system", "user"}
        or not ref.startswith("app/")
        or not re.fullmatch(r"[0-9a-f]{64}", commit)
    ):
        raise ValueError("Invalid Flatpak app update request")
    installation = (
        flatpak.Installation.new_system() if scope == "system" else flatpak.Installation.new_user()
    )
    transaction = flatpak.Transaction.new_for_installation(installation)
    transaction.set_no_interaction(True)
    # Let Flatpak resolve the latest revision. Passing an explicit commit here
    # would require root for system installations, even for the latest revision.
    if not transaction.add_update(ref, None, None):
        raise RuntimeError(f"Could not prepare the update for {ref}")
    rejected = False

    def ready(resolved) -> bool:
        nonlocal rejected
        rejected = True
        try:
            rejected = not _matches_review(resolved, ref, commit, flatpak.TransactionOperationType)
        except Exception as exc:
            # Exceptions in GI signal handlers do not propagate to run().
            print(f"Error: {exc}", file=sys.stderr)
        return not rejected

    def operation_error(_transaction, operation, error, _details) -> bool:
        print(f"Error: {operation.get_ref()}: {error}", file=sys.stderr)
        return False

    transaction.connect("ready", ready)
    transaction.connect("operation-error", operation_error)
    try:
        if transaction.run() and not rejected:
            return 0
    except Exception:
        if not rejected:
            raise
    if rejected:
        print(f"Error: Flatpak transaction differs from the review for {ref}", file=sys.stderr)
        return REVIEW_CHANGED
    return 1


def main() -> int:
    try:
        import gi

        gi.require_version("Flatpak", "1.0")
        from gi.repository import Flatpak
    except (ImportError, ValueError) as exc:
        print(f"Error: Flatpak requires python-gobject and flatpak ({exc})", file=sys.stderr)
        return 1
    try:
        return run_update(Flatpak, *sys.argv[1:])
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
