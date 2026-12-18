"""Tests for g9n9n_remote.skill_discovery."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from g9n9n_remote.skill_discovery import (
    BUILTIN_COMMANDS,
    DiscoveredCommand,
    discover_commands,
    filter_commands,
    fuzzy_score,
)


def _write_markdown(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


class TestSkillDiscovery(unittest.TestCase):
    """Tests for scanning AI CLI skill and command directories."""

    def test_discovers_all_four_tools_with_expected_prefixes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            workspace = root / "workspace"

            # Claude Code: ~/.claude/skills/**/SKILL.md & commands/**/*.md -> /
            _write_markdown(
                home / ".claude" / "skills" / "grill-me" / "SKILL.md",
                "---\nname: grill-me\ndescription: Stress test a plan\n---\nBody\n",
            )
            _write_markdown(
                workspace / ".claude" / "commands" / "review.md",
                "---\ndescription: Review current diff\n---\nBody\n",
            )

            # Codex CLI: ~/.codex/skills/**/SKILL.md -> $
            _write_markdown(
                home / ".codex" / "skills" / "tdd-loop" / "SKILL.md",
                "---\nname: \"tdd-loop\"\ndescription: 'Red green refactor'\n---\n",
            )
            _write_markdown(
                workspace / ".codex" / "skills" / "fix-bug" / "SKILL.md",
                "# Fix Bug\nNo frontmatter here.\n",
            )

            # OpenCode: commands -> /, skills -> ""
            _write_markdown(
                home / ".config" / "opencode" / "commands" / "init-repo.md",
                "---\nname: init-repo\ndescription: Initialize repo\n---\n",
            )
            _write_markdown(
                workspace / ".opencode" / "skills" / "domain-model" / "SKILL.md",
                "---\nname: domain-model\ndescription: Build domain glossary\n---\n",
            )

            # Antigravity: ~/.gemini/antigravity-cli/builtin/skills & ~/.gemini/config/skills -> /
            _write_markdown(
                home / ".gemini" / "antigravity-cli" / "builtin" / "skills" / "research" / "SKILL.md",
                "---\nname: research\ndescription: Research primary sources\n---\n",
            )
            _write_markdown(
                home / ".gemini" / "config" / "skills" / "code-review" / "SKILL.md",
                "---\nname: code-review\ndescription: Review changes\n---\n",
            )

            discovered = discover_commands(home_dir=home, workspace_dir=workspace)
            by_key = {(cmd.source, cmd.command): cmd for cmd in discovered}

            self.assertEqual(by_key[("claude", "grill-me")].prefix, "/")
            self.assertEqual(by_key[("claude", "grill-me")].description, "Stress test a plan")
            self.assertIn("grill me", by_key[("claude", "grill-me")].aliases)

            self.assertEqual(by_key[("claude", "review")].prefix, "/")
            self.assertEqual(by_key[("claude", "review")].description, "Review current diff")

            self.assertEqual(by_key[("codex", "tdd-loop")].prefix, "$")
            self.assertEqual(by_key[("codex", "tdd-loop")].description, "Red green refactor")

            self.assertEqual(by_key[("codex", "fix-bug")].prefix, "$")
            self.assertEqual(by_key[("codex", "fix-bug")].description, "")

            self.assertEqual(by_key[("opencode", "init-repo")].prefix, "/")
            self.assertEqual(by_key[("opencode", "domain-model")].prefix, "")

            self.assertEqual(by_key[("antigravity", "research")].prefix, "/")
            self.assertEqual(by_key[("antigravity", "code-review")].prefix, "/")

    def test_includes_builtin_commands_without_duplicate_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            workspace = root / "workspace"

            # Even if a user directory has a "usage" command, builtins remain intact and unduplicated.
            _write_markdown(
                home / ".claude" / "commands" / "usage.md",
                "---\nname: usage\ndescription: Custom usage\n---\n",
            )
            # Duplicate same-source command across home and workspace should not create duplicates.
            _write_markdown(
                home / ".claude" / "skills" / "tdd" / "SKILL.md",
                "---\nname: tdd\ndescription: Home TDD\n---\n",
            )
            _write_markdown(
                workspace / ".claude" / "skills" / "tdd" / "SKILL.md",
                "---\nname: tdd\ndescription: Workspace TDD\n---\n",
            )

            discovered = discover_commands(home_dir=home, workspace_dir=workspace)
            builtin_cmds = [cmd for cmd in discovered if cmd.source == "builtin"]
            builtin_names = {cmd.command for cmd in builtin_cmds}

            self.assertTrue({"usage", "compact", "clear", "help", "status"}.issubset(builtin_names))
            self.assertEqual(len(builtin_cmds), len(BUILTIN_COMMANDS))
            for cmd in builtin_cmds:
                self.assertEqual(cmd.prefix, "/")
                self.assertTrue(cmd.auto_enter)

            ids = [cmd.id for cmd in discovered]
            self.assertEqual(len(ids), len(set(ids)))

            claude_tdd = [cmd for cmd in discovered if cmd.source == "claude" and cmd.command == "tdd"]
            self.assertEqual(len(claude_tdd), 1)
            self.assertEqual(claude_tdd[0].description, "Workspace TDD")

    def test_handles_missing_directories_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing_home = Path(tmp) / "does-not-exist-home"
            missing_ws = Path(tmp) / "does-not-exist-ws"

            discovered = discover_commands(home_dir=missing_home, workspace_dir=missing_ws)
            self.assertEqual(len(discovered), len(BUILTIN_COMMANDS))


class TestFuzzyMatcher(unittest.TestCase):
    """Tests for fuzzy_score and filter_commands."""

    def test_fuzzy_score_ranking_order(self) -> None:
        exact = fuzzy_score("grill", "grill")
        prefix = fuzzy_score("grill", "grill-me")
        substring = fuzzy_score("grill", "my-grill-plan")
        subseq = fuzzy_score("grl", "grill-me")
        none_match = fuzzy_score("zzz", "grill-me")

        self.assertGreater(exact, prefix)
        self.assertGreater(prefix, substring)
        self.assertGreater(substring, 0.0)
        self.assertGreater(subseq, 0.0)
        self.assertLess(subseq, substring)
        self.assertEqual(none_match, 0.0)

    def test_voice_query_without_hyphens_matches_kebab_case(self) -> None:
        score_exact = fuzzy_score("grill me", "grill-me")
        score_prefix = fuzzy_score("grill me", "grill-me-now")
        score_sub = fuzzy_score("grill me", "always-grill-me")

        self.assertGreater(score_exact, score_prefix)
        self.assertGreater(score_prefix, score_sub)
        self.assertGreater(score_sub, 0.0)

    def test_filter_commands_returns_all_on_empty_query_and_ranks_matches(self) -> None:
        commands = [
            DiscoveredCommand(
                id="builtin:usage",
                label="/usage",
                command="usage",
                prefix="/",
                source="builtin",
                description="Show token usage",
                aliases=(),
                auto_enter=True,
            ),
            DiscoveredCommand(
                id="claude:grill-me",
                label="/grill-me",
                command="grill-me",
                prefix="/",
                source="claude",
                description="Stress test a plan",
                aliases=("grill me", "grillme"),
                auto_enter=True,
            ),
            DiscoveredCommand(
                id="claude:grill-me-now",
                label="/grill-me-now",
                command="grill-me-now",
                prefix="/",
                source="claude",
                description="Immediate grill",
                aliases=("grill me now", "grillmenow"),
                auto_enter=True,
            ),
            DiscoveredCommand(
                id="codex:plan-review",
                label="$plan-review",
                command="plan-review",
                prefix="$",
                source="codex",
                description="Review plan using grill style",
                aliases=("plan review", "planreview"),
                auto_enter=True,
            ),
        ]

        self.assertEqual(filter_commands(commands, "   "), commands)

        ranked = filter_commands(commands, "grill me")
        self.assertEqual(
            [cmd.id for cmd in ranked],
            ["claude:grill-me", "claude:grill-me-now"],
        )

        ranked_slash = filter_commands(commands, "/usage")
        self.assertEqual(ranked_slash[0].id, "builtin:usage")

        ranked_punct = filter_commands(commands, "grill me.")
        self.assertEqual(ranked_punct[0].id, "claude:grill-me")

    def test_follows_symlinked_skill_directories(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            workspace = root / "workspace"
            workspace.mkdir()

            agents_skill = home / ".agents" / "skills" / "grill-me"
            agents_skill.mkdir(parents=True)
            (agents_skill / "SKILL.md").write_text(
                "---\nname: grill-me\ndescription: Stress test plan\n---\n",
                encoding="utf-8",
            )
            claude_skills = home / ".claude" / "skills"
            claude_skills.mkdir(parents=True)
            (claude_skills / "grill-me").symlink_to(agents_skill, target_is_directory=True)

            discovered = discover_commands(
                home_dir=home,
                workspace_dir=workspace,
                include_builtins=False,
            )
            self.assertEqual([c.id for c in discovered], ["claude:/grill-me"])


if __name__ == "__main__":
    unittest.main()
