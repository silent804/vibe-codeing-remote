"""System command execution seam for testable external CLI integrations."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import os
import shutil
import subprocess
from typing import Protocol


def find_binary(name: str) -> str | None:
    """Locate an executable in PATH or ~/.local/bin/<name>."""
    found = shutil.which(name)
    if found:
        return found
    local_bin = os.path.expanduser(f"~/.local/bin/{name}")
    if os.path.isfile(local_bin) and os.access(local_bin, os.X_OK):
        return local_bin
    return None


@dataclass(frozen=True, slots=True)
class CommandResult:
    """Captured result of an external command invocation."""

    args: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        """Return True when the command exited with status 0."""
        return self.returncode == 0


class CommandRunner(Protocol):
    """Injectable protocol for running external commands."""

    def run(self, cmd: Sequence[str], timeout: float | None = 5.0) -> CommandResult:
        """Execute cmd with an optional timeout and return a CommandResult."""


class SubprocessCommandRunner:
    """Default CommandRunner backed by subprocess.run."""

    def run(self, cmd: Sequence[str], timeout: float | None = 5.0) -> CommandResult:
        args = tuple(cmd)
        # wl-copy forks a background clipboard holder inheriting stdout/stderr pipes;
        # capturing its output causes subprocess.run to hang until timeout.
        detach_stdio = bool(args) and os.path.basename(args[0]) == "wl-copy"
        try:
            proc = subprocess.run(
                list(args),
                stdin=subprocess.DEVNULL if detach_stdio else None,
                stdout=subprocess.DEVNULL if detach_stdio else None,
                stderr=subprocess.DEVNULL if detach_stdio else None,
                capture_output=not detach_stdio,
                text=True,
                timeout=timeout,
                check=False,
            )
            return CommandResult(
                args=args,
                returncode=proc.returncode,
                stdout=proc.stdout or "",
                stderr=proc.stderr or "",
            )
        except subprocess.TimeoutExpired as exc:
            stdout = exc.stdout if isinstance(exc.stdout, str) else ""
            return CommandResult(
                args=args,
                returncode=124,
                stdout=stdout,
                stderr=f"Command timed out after {timeout}s",
            )
        except OSError as exc:
            return CommandResult(
                args=args,
                returncode=127,
                stdout="",
                stderr=str(exc),
            )
