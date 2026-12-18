"""Local AI CLI skill/command discovery and fuzzy matching."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import os
from pathlib import Path
import re
from typing import Any

_SEP_RE = re.compile(r"[\s\-_/:$.,?!。，、;\"'`]+")
_PUNCT_TO_SPACE_RE = re.compile(r"[\-_/:$.,?!。，、;\"'`]+")
_MULTISPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class DiscoveredCommand:
    """A command or skill discovered from built-ins or local AI CLI directories."""

    id: str
    label: str
    command: str
    prefix: str
    source: str
    description: str = ""
    aliases: tuple[str, ...] = ()
    auto_enter: bool = True


def serialize_command(
    cmd: DiscoveredCommand,
    *,
    pinned: bool | None = None,
) -> dict[str, Any]:
    """Serialize a DiscoveredCommand to a JSON-compatible dictionary."""
    data: dict[str, Any] = {
        "id": cmd.id,
        "label": cmd.label,
        "command": cmd.command,
        "prefix": cmd.prefix,
        "source": cmd.source,
        "description": cmd.description,
        "aliases": list(cmd.aliases),
        "auto_enter": cmd.auto_enter,
    }
    if pinned is not None:
        data["pinned"] = pinned
    return data


BUILTIN_COMMANDS: tuple[DiscoveredCommand, ...] = (
    DiscoveredCommand(
        id="builtin:/usage",
        label="/usage",
        command="usage",
        prefix="/",
        source="builtin",
        description="Show current session token and cost usage",
        aliases=("usage",),
        auto_enter=True,
    ),
    DiscoveredCommand(
        id="builtin:/compact",
        label="/compact",
        command="compact",
        prefix="/",
        source="builtin",
        description="Compact conversation context",
        aliases=("compact",),
        auto_enter=True,
    ),
    DiscoveredCommand(
        id="builtin:/clear",
        label="/clear",
        command="clear",
        prefix="/",
        source="builtin",
        description="Clear conversation history",
        aliases=("clear",),
        auto_enter=True,
    ),
    DiscoveredCommand(
        id="builtin:/help",
        label="/help",
        command="help",
        prefix="/",
        source="builtin",
        description="Show available CLI help",
        aliases=("help",),
        auto_enter=True,
    ),
    DiscoveredCommand(
        id="builtin:/status",
        label="/status",
        command="status",
        prefix="/",
        source="builtin",
        description="Show current CLI status",
        aliases=("status",),
        auto_enter=True,
    ),
)


@dataclass(frozen=True, slots=True)
class _ScanTarget:
    source: str
    base_dir: Path
    pattern: str
    prefix: str
    name_from_parent: bool


def _strip_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def _parse_frontmatter(text: str) -> dict[str, str]:
    """Extract simple string fields (name, description) from YAML frontmatter."""
    cleaned = text.lstrip("\ufeff")
    lines = cleaned.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}

    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}

    result: dict[str, str] = {}
    fm_lines = lines[1:end_idx]
    idx = 0
    while idx < len(fm_lines):
        raw_line = fm_lines[idx]
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#") or ":" not in raw_line:
            idx += 1
            continue

        key, raw_val = raw_line.split(":", 1)
        key = key.strip().lower()
        val = raw_val.strip()

        if val in ("|", ">", "|-", ">-"):
            block_lines: list[str] = []
            idx += 1
            while idx < len(fm_lines):
                next_line = fm_lines[idx]
                if next_line.startswith((" ", "\t")):
                    block_lines.append(next_line.strip())
                    idx += 1
                elif not next_line.strip():
                    idx += 1
                else:
                    break
            result[key] = " ".join(part for part in block_lines if part)
            continue

        result[key] = _strip_quotes(val)
        idx += 1

    return result


def _generate_aliases(command: str) -> tuple[str, ...]:
    """Generate spoken-friendly aliases for a command name."""
    candidates: list[str] = []
    spaced = _MULTISPACE_RE.sub(" ", _PUNCT_TO_SPACE_RE.sub(" ", command)).strip().lower()
    compact = _SEP_RE.sub("", command).lower()

    for item in (spaced, compact):
        if item and item != command.lower() and item not in candidates:
            candidates.append(item)

    return tuple(candidates)


def _build_scan_targets(home: Path, workspace: Path) -> tuple[_ScanTarget, ...]:
    return (
        # Home-level directories first, workspace-level second so workspace overrides home.
        _ScanTarget("claude", home / ".claude" / "skills", "**/SKILL.md", "/", True),
        _ScanTarget("claude", home / ".claude" / "commands", "**/*.md", "/", False),
        _ScanTarget("codex", home / ".codex" / "skills", "**/SKILL.md", "$", True),
        _ScanTarget("opencode", home / ".config" / "opencode" / "commands", "**/*.md", "/", False),
        _ScanTarget("opencode", home / ".config" / "opencode" / "skills", "**/SKILL.md", "", True),
        _ScanTarget(
            "antigravity",
            home / ".gemini" / "antigravity-cli" / "builtin" / "skills",
            "**/SKILL.md",
            "/",
            True,
        ),
        _ScanTarget("antigravity", home / ".gemini" / "config" / "skills", "**/SKILL.md", "/", True),
        _ScanTarget("claude", workspace / ".claude" / "skills", "**/SKILL.md", "/", True),
        _ScanTarget("claude", workspace / ".claude" / "commands", "**/*.md", "/", False),
        _ScanTarget("codex", workspace / ".codex" / "skills", "**/SKILL.md", "$", True),
        _ScanTarget("opencode", workspace / ".opencode" / "commands", "**/*.md", "/", False),
        _ScanTarget("opencode", workspace / ".opencode" / "skills", "**/SKILL.md", "", True),
    )


def _parse_command_file(path: Path, target: _ScanTarget) -> DiscoveredCommand | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    fm = _parse_frontmatter(text)
    fallback_name = path.parent.name if target.name_from_parent else path.stem
    raw_name = fm.get("name", "").strip() or fallback_name
    command = raw_name.lstrip("/$")
    if not command:
        return None

    description = fm.get("description", "").strip()
    label = f"{target.prefix}{command}"
    cmd_id = f"{target.source}:{label}"

    return DiscoveredCommand(
        id=cmd_id,
        label=label,
        command=command,
        prefix=target.prefix,
        source=target.source,
        description=description,
        aliases=_generate_aliases(command),
        auto_enter=True,
    )


def _iter_target_files(base_dir: Path, pattern: str) -> list[Path]:
    """Walk base_dir following symlinks (cycle-safe) and return matching Markdown files."""
    want_skill_md = pattern == "**/SKILL.md"
    matches: list[Path] = []
    seen_dirs: set[tuple[int, int]] = set()
    for root, dirnames, filenames in os.walk(base_dir, followlinks=True):
        try:
            st = os.stat(root)
            dir_key = (st.st_dev, st.st_ino)
        except OSError:
            dirnames[:] = []
            continue
        if dir_key in seen_dirs:
            dirnames[:] = []
            continue
        seen_dirs.add(dir_key)

        for filename in sorted(filenames):
            if want_skill_md:
                if filename == "SKILL.md":
                    matches.append(Path(root) / filename)
            elif filename.endswith(".md"):
                matches.append(Path(root) / filename)
    matches.sort()
    return matches


def discover_commands(
    *,
    home_dir: Path | str | None = None,
    workspace_dir: Path | str | None = None,
    include_builtins: bool = True,
) -> list[DiscoveredCommand]:
    """Scan local AI CLI skill/command directories and merge built-in commands."""
    home = Path(home_dir) if home_dir is not None else Path.home()
    workspace = Path(workspace_dir) if workspace_dir is not None else Path.cwd()

    by_id: dict[str, DiscoveredCommand] = {}
    if include_builtins:
        for cmd in BUILTIN_COMMANDS:
            by_id[cmd.id] = cmd

    for target in _build_scan_targets(home, workspace):
        if not target.base_dir.is_dir():
            continue
        for md_path in _iter_target_files(target.base_dir, target.pattern):
            if not md_path.is_file():
                continue
            parsed = _parse_command_file(md_path, target)
            if parsed is not None:
                by_id[parsed.id] = parsed

    return list(by_id.values())


def _normalize_spaced(text: str) -> str:
    return _MULTISPACE_RE.sub(" ", _PUNCT_TO_SPACE_RE.sub(" ", text.strip().lower())).strip()


def _subsequence_score(query_norm: str, cand_norm: str) -> float:
    if not query_norm or not cand_norm:
        return 0.0
    pos = 0
    first_idx = -1
    last_idx = -1
    consecutive = 0
    prev_idx = -2

    for ch in query_norm:
        found = cand_norm.find(ch, pos)
        if found == -1:
            return 0.0
        if first_idx == -1:
            first_idx = found
        if found == prev_idx + 1:
            consecutive += 1
        prev_idx = found
        last_idx = found
        pos = found + 1

    span = last_idx - first_idx + 1
    score = 300.0 - span * 1.5 - len(cand_norm) * 0.1 + consecutive * 10.0
    return max(1.0, min(480.0, score))


def fuzzy_score(query: str, candidate: str) -> float:
    """Return a relevance score (> 0 for match, 0.0 for no match)."""
    q = query.strip().lower()
    c = candidate.strip().lower()
    if not q or not c:
        return 0.0

    if q == c:
        return 1000.0
    if c.startswith(q):
        return max(801.0, 850.0 - len(c) * 0.1)

    q_spaced = _normalize_spaced(q)
    c_spaced = _normalize_spaced(c)
    q_norm = _SEP_RE.sub("", q)
    c_norm = _SEP_RE.sub("", c)

    if (q_spaced and q_spaced == c_spaced) or (q_norm and q_norm == c_norm):
        return 800.0
    if (q_spaced and c_spaced.startswith(q_spaced)) or (q_norm and c_norm.startswith(q_norm)):
        return max(601.0, 700.0 - len(c) * 0.1)

    if q in c:
        idx = c.index(q)
        return max(501.0, 600.0 - idx * 2.0 - len(c) * 0.1)
    if q_spaced and q_spaced in c_spaced:
        idx = c_spaced.index(q_spaced)
        return max(481.0, 550.0 - idx * 2.0 - len(c) * 0.1)
    if q_norm and q_norm in c_norm:
        idx = c_norm.index(q_norm)
        return max(481.0, 520.0 - idx * 2.0 - len(c) * 0.1)

    return _subsequence_score(q_norm, c_norm)


def filter_commands(
    commands: Iterable[DiscoveredCommand],
    query: str,
) -> list[DiscoveredCommand]:
    """Filter and rank commands by fuzzy match against name, label, aliases, and description."""
    command_list = list(commands)
    if not query.strip():
        return command_list

    scored: list[tuple[float, DiscoveredCommand]] = []
    for cmd in command_list:
        best = max(
            fuzzy_score(query, cmd.command),
            fuzzy_score(query, cmd.label) * 0.99,
            max((fuzzy_score(query, alias) * 0.95 for alias in cmd.aliases), default=0.0),
            fuzzy_score(query, cmd.description) * 0.5,
        )
        if best > 0.0:
            scored.append((best, cmd))

    scored.sort(key=lambda item: (-item[0], item[1].command, item[1].source, item[1].id))
    return [item[1] for item in scored]
