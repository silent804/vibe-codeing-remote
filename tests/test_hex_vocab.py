"""Tests for Hex vocabulary extraction and CLI synchronization."""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from g9n9n_remote.hex_vocab import (
    VocabEntry,
    VocabSyncResult,
    build_vocab_entries,
    list_hex_vocabulary,
    sync_hex_vocabulary,
)
from g9n9n_remote.system import CommandResult


class FakeHexRunner:
    """Fake CommandRunner recording invocations and returning scripted results."""

    def __init__(
        self,
        list_result: CommandResult | Exception | None = None,
        add_results: dict[str, CommandResult | Exception] | None = None,
    ) -> None:
        self._list_result = list_result or CommandResult(
            args=("hex", "vocabulary", "list"),
            returncode=0,
            stdout="",
            stderr="",
        )
        self._add_results = add_results or {}
        self.calls: list[tuple[str, ...]] = []

    def run(self, cmd: list[str] | tuple[str, ...], timeout: float | None = 5.0) -> CommandResult:
        args = tuple(cmd)
        self.calls.append(args)
        if len(args) >= 3 and args[1:3] == ("vocabulary", "list"):
            if isinstance(self._list_result, Exception):
                raise self._list_result
            return self._list_result
        if len(args) >= 4 and args[1:3] == ("vocabulary", "add"):
            term = args[-1]
            scripted = self._add_results.get(term)
            if isinstance(scripted, Exception):
                raise scripted
            if scripted is not None:
                return scripted
            return CommandResult(args=args, returncode=0, stdout=f"Added {term}\n", stderr="")
        return CommandResult(args=args, returncode=1, stdout="", stderr="unexpected command")


class TestBuildVocabEntries(unittest.TestCase):
    def test_extracts_pinned_and_custom_macros_and_strips_prefixes(self) -> None:
        macros = [
            SimpleNamespace(
                command="/grill-me",
                prefix="/",
                aliases=["grill me"],
                pinned=True,
                source="claude",
            ),
            {
                "command": "$tdd-workflow",
                "prefix": "$",
                "aliases": [],
                "pinned": False,
                "source": "custom",
            },
            {
                "command": "/compact",
                "prefix": "/",
                "aliases": ["compact"],
                "pinned": False,
                "source": "builtin",
            },
        ]

        entries = build_vocab_entries(macros)
        self.assertEqual(
            entries,
            [
                VocabEntry(term="grill-me", spellings=("grill me",)),
                VocabEntry(term="tdd-workflow", spellings=("tdd workflow",)),
            ],
        )

    def test_deduplicates_terms_and_merges_unique_spellings(self) -> None:
        macros = [
            {
                "command": "/grill-me",
                "prefix": "/",
                "aliases": ["grill me"],
                "pinned": True,
                "source": "claude",
            },
            {
                "command": "grill-me",
                "prefix": "",
                "aliases": ["grill me", "grillme"],
                "pinned": False,
                "source": "custom",
            },
            {
                "command": "/usage",
                "prefix": "/",
                "aliases": [],
                "pinned": True,
                "source": "builtin",
            },
        ]

        entries = build_vocab_entries(macros)
        self.assertEqual(
            entries,
            [
                VocabEntry(term="grill-me", spellings=("grill me", "grillme")),
                VocabEntry(term="usage", spellings=()),
            ],
        )


class TestListHexVocabulary(unittest.TestCase):
    def test_parses_plain_text_and_structured_lines(self) -> None:
        runner = FakeHexRunner(
            list_result=CommandResult(
                args=("hex", "vocabulary", "list"),
                returncode=0,
                stdout=(
                    "# Hex Vocabulary\n"
                    "usage\n"
                    "grill-me (grill me)\n"
                    "- compact: compact\n"
                    "tdd-workflow -> tdd workflow\n"
                ),
                stderr="",
            )
        )

        vocab = list_hex_vocabulary(runner)
        self.assertEqual(vocab, {"usage", "grill-me", "compact", "tdd-workflow"})
        self.assertEqual(runner.calls, [("hex", "vocabulary", "list")])

    def test_parses_json_output_if_returned(self) -> None:
        runner = FakeHexRunner(
            list_result=CommandResult(
                args=("hex", "vocabulary", "list"),
                returncode=0,
                stdout='[{"term": "grill-me", "spellings": ["grill me"]}, "usage"]',
                stderr="",
            )
        )

        vocab = list_hex_vocabulary(runner, hex_bin="/usr/local/bin/hex")
        self.assertEqual(vocab, {"grill-me", "usage"})
        self.assertEqual(runner.calls, [("/usr/local/bin/hex", "vocabulary", "list")])


class TestSyncHexVocabulary(unittest.TestCase):
    def test_skips_existing_terms_and_adds_missing_with_spellings(self) -> None:
        macros = [
            SimpleNamespace(
                command="/usage",
                prefix="/",
                aliases=["usage"],
                pinned=True,
                source="builtin",
            ),
            SimpleNamespace(
                command="/grill-me",
                prefix="/",
                aliases=["grill me"],
                pinned=True,
                source="claude",
            ),
        ]
        runner = FakeHexRunner(
            list_result=CommandResult(
                args=("hex", "vocabulary", "list"),
                returncode=0,
                stdout="usage\n",
                stderr="",
            )
        )

        result = sync_hex_vocabulary(macros, runner=runner, hex_bin="hex")
        self.assertEqual(
            result,
            VocabSyncResult(
                added=("grill-me",),
                skipped=("usage",),
                errors=(),
                total_candidates=2,
            ),
        )
        self.assertEqual(
            runner.calls,
            [
                ("hex", "vocabulary", "list"),
                ("hex", "vocabulary", "add", "--sounds-like", "grill me", "grill-me"),
            ],
        )

    def test_returns_errors_safely_when_hex_missing_or_list_fails(self) -> None:
        macros = [
            {
                "command": "/grill-me",
                "prefix": "/",
                "aliases": ["grill me"],
                "pinned": True,
                "source": "claude",
            }
        ]
        runner = FakeHexRunner(
            list_result=CommandResult(
                args=("hex", "vocabulary", "list"),
                returncode=127,
                stdout="",
                stderr="[Errno 2] No such file or directory: 'hex'",
            )
        )

        result = sync_hex_vocabulary(macros, runner=runner)
        self.assertEqual(result.added, ())
        self.assertEqual(result.skipped, ())
        self.assertEqual(result.total_candidates, 1)
        self.assertEqual(len(result.errors), 1)
        self.assertIn("No such file or directory", result.errors[0])

    def test_returns_errors_safely_when_runner_raises_oserror_or_add_fails(self) -> None:
        macros = [
            {
                "command": "/grill-me",
                "prefix": "/",
                "aliases": ["grill me"],
                "pinned": True,
                "source": "claude",
            },
            {
                "command": "$tdd-workflow",
                "prefix": "$",
                "aliases": [],
                "pinned": False,
                "source": "custom",
            },
        ]
        runner = FakeHexRunner(
            list_result=CommandResult(
                args=("hex", "vocabulary", "list"),
                returncode=0,
                stdout="",
                stderr="",
            ),
            add_results={
                "grill-me": FileNotFoundError("hex not found"),
                "tdd-workflow": CommandResult(
                    args=("hex", "vocabulary", "add", "tdd-workflow", "tdd workflow"),
                    returncode=1,
                    stdout="",
                    stderr="database locked",
                ),
            },
        )

        result = sync_hex_vocabulary(macros, runner=runner)
        self.assertEqual(result.added, ())
        self.assertEqual(result.skipped, ())
        self.assertEqual(result.total_candidates, 2)
        self.assertEqual(len(result.errors), 2)
        self.assertIn("grill-me", result.errors[0])
        self.assertIn("database locked", result.errors[1])

    def test_empty_candidates_returns_empty_result_without_calling_hex(self) -> None:
        runner = FakeHexRunner()
        result = sync_hex_vocabulary([], runner=runner)
        self.assertEqual(
            result,
            VocabSyncResult(added=(), skipped=(), errors=(), total_candidates=0),
        )
        self.assertEqual(runner.calls, [])


if __name__ == "__main__":
    unittest.main()
