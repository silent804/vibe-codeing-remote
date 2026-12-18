"""System command execution seam for testable external CLI integrations."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import subprocess
from typing import Protocol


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
        try:
            proc = subprocess.run(
                list(args),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            return CommandResult(
                args=args,
                returncode=proc.returncode,
                stdout=proc.stdout,
                stderr=proc.stderr,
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
