"""Dynamic PipeWire microphone discovery and switching via wpctl."""

from __future__ import annotations

from dataclasses import dataclass
import re

from g9n9n_remote.system import CommandRunner

_SOURCES_HEADER_RE = re.compile(r"^[\s│├└─]*Sources:\s*$")
_BRANCH_HEADER_RE = re.compile(r"^[\s│]*[├└]─\s+\S")
_SOURCE_LINE_RE = re.compile(r"^[\s│]*(\*)?\s*(\d+)\.\s+(.+?)\s*$")
_VOL_SUFFIX_RE = re.compile(r"\s*\[vol:[^\]]*\]\s*$")


class MicSwitcherError(RuntimeError):
    """Raised when PipeWire sources cannot be queried or switched."""


@dataclass(frozen=True, slots=True)
class PipeWireSource:
    """Represents a PipeWire Audio/Source node parsed from wpctl status."""

    node_id: int
    name: str
    is_default: bool
    is_remote: bool


def _is_remote_source_name(name: str) -> bool:
    lowered = name.lower()
    return "chromecast remote" in lowered or "atvvoice" in lowered


def parse_wpctl_sources(output: str) -> list[PipeWireSource]:
    """Parse the Audio -> Sources section of `wpctl status` output."""
    sources: list[PipeWireSource] = []
    in_sources = False

    for line in output.splitlines():
        if not in_sources:
            if _SOURCES_HEADER_RE.match(line):
                in_sources = True
            continue

        if _BRANCH_HEADER_RE.match(line):
            break
        if line and not line[0].isspace() and line[0] != "│":
            break

        match = _SOURCE_LINE_RE.match(line)
        if not match:
            continue

        is_default = match.group(1) == "*"
        node_id = int(match.group(2))
        name = _VOL_SUFFIX_RE.sub("", match.group(3)).strip()
        sources.append(
            PipeWireSource(
                node_id=node_id,
                name=name,
                is_default=is_default,
                is_remote=_is_remote_source_name(name),
            )
        )

    return sources


def list_pipewire_sources(runner: CommandRunner) -> list[PipeWireSource]:
    """Query `wpctl status` and return all discovered Audio/Source nodes."""
    result = runner.run(["wpctl", "status"])
    if not result.ok:
        detail = result.stderr.strip() or f"exit code {result.returncode}"
        raise MicSwitcherError(f"Failed to list PipeWire sources: {detail}")
    return parse_wpctl_sources(result.stdout)


def set_default_source(runner: CommandRunner, node_id: int) -> None:
    """Set the default PipeWire audio source by node ID."""
    result = runner.run(["wpctl", "set-default", str(node_id)])
    if not result.ok:
        detail = result.stderr.strip() or f"exit code {result.returncode}"
        raise MicSwitcherError(f"Failed to set default source {node_id}: {detail}")


def _select_preferred_local_source(local_sources: list[PipeWireSource]) -> PipeWireSource:
    """Prefer built-in digital/internal microphones over analog/jack inputs."""
    preferred_tokens = ("digital microphone", "internal", "built-in", "array")
    for source in local_sources:
        lowered = source.name.lower()
        if any(token in lowered for token in preferred_tokens):
            return source
    return local_sources[0]


def toggle_microphone(runner: CommandRunner, notify: bool = True) -> PipeWireSource:
    """Toggle between the remote mic and primary non-remote PC mic."""
    sources = list_pipewire_sources(runner)
    if not sources:
        raise MicSwitcherError("No PipeWire audio sources found")

    remote_sources = [source for source in sources if source.is_remote]
    local_sources = [source for source in sources if not source.is_remote]
    current = next((source for source in sources if source.is_default), None)

    if current is not None and current.is_remote:
        if not local_sources:
            raise MicSwitcherError("No non-remote PC microphone available to switch to")
        target = _select_preferred_local_source(local_sources)
    else:
        if not remote_sources:
            raise MicSwitcherError("Chromecast Remote microphone not found in PipeWire sources")
        target = remote_sources[0]

    set_default_source(runner, target.node_id)
    updated = PipeWireSource(
        node_id=target.node_id,
        name=target.name,
        is_default=True,
        is_remote=target.is_remote,
    )
    if notify:
        runner.run(["notify-send", "G9N9N Mic Switcher", f"Active mic: {updated.name}"])
    return updated
