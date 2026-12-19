from __future__ import annotations

import ctypes
import os
import signal
import sys
from pathlib import Path


PR_SET_PDEATHSIG = 1


def set_parent_death_signal(signum: int = signal.SIGTERM) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(PR_SET_PDEATHSIG, signum, 0, 0, 0) != 0:
        error_number = ctypes.get_errno()
        raise OSError(error_number, os.strerror(error_number))


def arm_parent_death_signal(signum: int = signal.SIGTERM) -> None:
    set_parent_death_signal(signum)
    if os.getppid() == 1:
        os._exit(127)


def supervised_command(command: list[str]) -> list[str]:
    """Arm Linux parent-death handling after exec, outside the threaded parent."""
    return [sys.executable, "-I", "-S", str(Path(__file__).resolve()), str(os.getpid()), *command]


if __name__ == "__main__":
    set_parent_death_signal()
    if os.getppid() != int(sys.argv[1]):
        sys.exit(127)
    try:
        os.execvp(sys.argv[2], sys.argv[2:])
    except OSError as exc:
        print(exc, file=sys.stderr)
        sys.exit(127 if isinstance(exc, FileNotFoundError) else 126)
