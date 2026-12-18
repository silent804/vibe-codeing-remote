"""Hex voice engine CLI adapter: binary discovery, dictation control, and vocabulary sync."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
import json
import logging
import re
import subprocess
import threading
from typing import Any

from g9n9n_remote.system import CommandRunner, SubprocessCommandRunner, find_binary

_LOGGER = logging.getLogger(__name__)


def find_hex_binary() -> str | None:
    """Locate the Hex CLI binary if installed on this machine."""
    return find_binary("hex")


def make_hex_voice_handler(
    hex_bin: str,
    runner: CommandRunner | None = None,
    *,
    print_mode_fn: Callable[[], bool] | None = None,
    on_transcript: Callable[[str], None] | None = None,
) -> Callable[[bool], None]:
    """Return a callback that starts/stops Hex dictation directly via CLI."""
    active_runner = runner if runner is not None else SubprocessCommandRunner()

    def _stop_and_print() -> None:
        result = active_runner.run([hex_bin, "dictation", "stop", "--print"], timeout=15.0)
        transcript = result.stdout.strip().strip(" \t\r\n.,?!。，、;:\"'`")
        if result.ok and transcript and on_transcript is not None:
            on_transcript(transcript)
        elif not result.ok and result.returncode != 4:
            _LOGGER.warning(
                "Hex dictation stop --print failed (rc=%s): %s",
                result.returncode,
                result.stderr.strip(),
            )

    def _on_voice_active(active: bool) -> None:
        if not active and print_mode_fn is not None and print_mode_fn():
            threading.Thread(target=_stop_and_print, daemon=True).start()
            return
        action = "start" if active else "stop"
        try:
            subprocess.Popen(
                [hex_bin, "dictation", action],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            _LOGGER.warning("Failed to invoke %s dictation %s: %s", hex_bin, action, exc)

    return _on_voice_active

_LINE_TERM_SPLIT_RE = re.compile(r"\s*(?:->|:|\(|\t|\s{2,})\s*")


class HexVocabularyError(RuntimeError):
    """Raised when querying Hex vocabulary via the CLI fails."""


@dataclass(frozen=True, slots=True)
class VocabEntry:
    """Normalized Hex vocabulary term and its 'sounds like' spellings."""

    term: str
    spellings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class VocabSyncResult:
    """Summary of a Hex vocabulary synchronization run."""

    added: tuple[str, ...]
    skipped: tuple[str, ...]
    errors: tuple[str, ...]
    total_candidates: int


def _read_macro_field(macro: Any, name: str, default: Any = None) -> Any:
    if isinstance(macro, Mapping):
        return macro.get(name, default)
    return getattr(macro, name, default)


def _strip_command_prefix(command: str, prefix: str) -> str:
    text = command.strip()
    if prefix and text.startswith(prefix):
        text = text[len(prefix) :].strip()
    return text.lstrip("/$").strip()


def _dedupe_strings(items: Iterable[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    ordered: list[str] = []
    for raw in items:
        item = str(raw).strip()
        if not item or item in seen:
            continue
        seen.add(item)
        ordered.append(item)
    return tuple(ordered)


def build_vocab_entries(macros: Iterable[Any]) -> list[VocabEntry]:
    """Extract normalized vocabulary entries from pinned or custom macros."""
    entries_by_key: dict[str, VocabEntry] = {}

    for macro in macros:
        pinned = bool(_read_macro_field(macro, "pinned", False))
        source = str(_read_macro_field(macro, "source", "") or "").strip().lower()
        if not pinned and source != "custom":
            continue

        raw_command = str(_read_macro_field(macro, "command", "") or "")
        raw_prefix = str(_read_macro_field(macro, "prefix", "") or "")
        term = _strip_command_prefix(raw_command, raw_prefix)
        if not term:
            continue

        raw_aliases = _read_macro_field(macro, "aliases", ()) or ()
        spellings = _dedupe_strings(raw_aliases)
        if not spellings and "-" in term:
            auto_spelling = " ".join(term.replace("-", " ").split())
            if auto_spelling and auto_spelling != term:
                spellings = (auto_spelling,)

        key = term.lower()
        existing = entries_by_key.get(key)
        if existing is None:
            entries_by_key[key] = VocabEntry(term=term, spellings=spellings)
        else:
            merged = _dedupe_strings((*existing.spellings, *spellings))
            entries_by_key[key] = VocabEntry(term=existing.term, spellings=merged)

    return list(entries_by_key.values())


def _parse_json_vocab(stdout: str) -> set[str] | None:
    stripped = stdout.lstrip()
    if not stripped.startswith(("[", "{")):
        return None
    try:
        payload = json.loads(stripped)
    except json.JSONDecodeError:
        return None

    items = payload.get("entries", []) if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        return None

    terms: set[str] = set()
    for item in items:
        if isinstance(item, str):
            val = item.strip()
            if val:
                terms.add(val)
        elif isinstance(item, Mapping):
            val = str(item.get("term") or item.get("word") or item.get("name") or "").strip()
            if val:
                terms.add(val)
    return terms


def _parse_vocab_list(stdout: str) -> set[str]:
    json_terms = _parse_json_vocab(stdout)
    if json_terms is not None:
        return json_terms

    terms: set[str] = set()
    for raw_line in stdout.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if set(line) <= {"-", "="}:
            continue
        if line.startswith(("- ", "* ")):
            line = line[2:].strip()
        term = _LINE_TERM_SPLIT_RE.split(line, maxsplit=1)[0].strip()
        if term:
            terms.add(term)
    return terms


def list_hex_vocabulary(
    runner: CommandRunner | None = None,
    hex_bin: str = "hex",
) -> set[str]:
    """Run `hex vocabulary list` and return the parsed set of existing terms."""
    active_runner = runner or SubprocessCommandRunner()
    try:
        result = active_runner.run([hex_bin, "vocabulary", "list"])
    except OSError as exc:
        raise HexVocabularyError(str(exc)) from exc

    if not result.ok:
        detail = result.stderr.strip() or result.stdout.strip() or f"exit code {result.returncode}"
        raise HexVocabularyError(detail)

    return _parse_vocab_list(result.stdout)


def sync_hex_vocabulary(
    macros: Iterable[Any],
    runner: CommandRunner | None = None,
    hex_bin: str = "hex",
) -> VocabSyncResult:
    """Sync missing pinned/custom macro terms and spellings to Hex vocabulary."""
    entries = build_vocab_entries(macros)
    total_candidates = len(entries)
    if total_candidates == 0:
        return VocabSyncResult(added=(), skipped=(), errors=(), total_candidates=0)

    active_runner = runner or SubprocessCommandRunner()
    try:
        existing_terms = list_hex_vocabulary(active_runner, hex_bin=hex_bin)
    except HexVocabularyError as exc:
        return VocabSyncResult(
            added=(),
            skipped=(),
            errors=(f"Failed to list Hex vocabulary: {exc}",),
            total_candidates=total_candidates,
        )

    existing_lower = {term.lower() for term in existing_terms}
    added: list[str] = []
    skipped: list[str] = []
    errors: list[str] = []

    for entry in entries:
        if entry.term.lower() in existing_lower:
            skipped.append(entry.term)
            continue

        cmd = [hex_bin, "vocabulary", "add"]
        if entry.spellings:
            cmd.extend(["--sounds-like", ",".join(entry.spellings)])
        cmd.append(entry.term)
        try:
            result = active_runner.run(cmd)
        except OSError as exc:
            errors.append(f"Failed to add '{entry.term}': {exc}")
            continue

        if result.ok:
            added.append(entry.term)
            existing_lower.add(entry.term.lower())
        else:
            detail = result.stderr.strip() or result.stdout.strip() or f"exit code {result.returncode}"
            errors.append(f"Failed to add '{entry.term}': {detail}")

    return VocabSyncResult(
        added=tuple(added),
        skipped=tuple(skipped),
        errors=tuple(errors),
        total_candidates=total_candidates,
    )
