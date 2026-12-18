"""Tests for CommandMacroRunner and Wayland clipboard paste macro execution."""

import threading
import time
import unittest

from g9n9n_remote.config import CommandMacro
from g9n9n_remote.keycodes import (
    EMITTED_KEYCODES,
    KEY_ENTER,
    KEY_LEFTCTRL,
    KEY_LEFTSHIFT,
    KEY_STATE_PRESS,
    KEY_STATE_RELEASE,
    KEY_V,
)
from g9n9n_remote.macro_runner import CommandMacroRunner, format_macro_text
from g9n9n_remote.system import CommandResult


class FakeCommandRunner:
    def __init__(self, returncode: int = 0, stderr: str = "") -> None:
        self.calls: list[tuple[str, ...]] = []
        self.returncode = returncode
        self.stderr = stderr

    def run(self, cmd, timeout: float | None = 5.0) -> CommandResult:
        args = tuple(cmd)
        self.calls.append(args)
        return CommandResult(
            args=args,
            returncode=self.returncode,
            stdout="",
            stderr=self.stderr,
        )


class FakeUInputSink:
    def __init__(self) -> None:
        self.events_by_syn: list[list[tuple[int, int]]] = []
        self._pending: list[tuple[int, int]] = []

    def write_key(self, code: int, value: int) -> None:
        self._pending.append((code, value))

    def syn(self) -> None:
        self.events_by_syn.append(list(self._pending))
        self._pending.clear()

    def close(self) -> None:
        pass


class TestCommandMacroRunner(unittest.TestCase):
    def test_key_v_in_emitted_keycodes(self) -> None:
        self.assertEqual(KEY_V, 47)
        self.assertIn(KEY_V, EMITTED_KEYCODES)

    def test_execute_copies_prefixed_command_and_pastes_with_enter(self) -> None:
        runner = FakeCommandRunner()
        sink = FakeUInputSink()
        recent: list[str] = []
        macro_runner = CommandMacroRunner(runner=runner, sink=sink, recent_macro_ids=recent)
        macro = CommandMacro(
            id="usage",
            label="Usage",
            command="usage",
            prefix="/",
            auto_enter=True,
            pinned=True,
        )

        macro_runner.execute(macro)

        self.assertEqual(runner.calls, [("wl-copy", "--", "/usage")])
        self.assertEqual(
            sink.events_by_syn,
            [
                [
                    (KEY_LEFTCTRL, KEY_STATE_PRESS),
                    (KEY_LEFTSHIFT, KEY_STATE_PRESS),
                    (KEY_V, KEY_STATE_PRESS),
                ],
                [
                    (KEY_V, KEY_STATE_RELEASE),
                    (KEY_LEFTSHIFT, KEY_STATE_RELEASE),
                    (KEY_LEFTCTRL, KEY_STATE_RELEASE),
                ],
                [(KEY_ENTER, KEY_STATE_PRESS)],
                [(KEY_ENTER, KEY_STATE_RELEASE)],
            ],
        )
        self.assertEqual(recent, ["usage"])

    def test_execute_without_auto_enter_omits_enter_key(self) -> None:
        runner = FakeCommandRunner()
        sink = FakeUInputSink()
        macro_runner = CommandMacroRunner(runner=runner, sink=sink)
        macro = CommandMacro(
            id="codex-skill",
            label="Codex Skill",
            command="$my-skill ",
            prefix="$",
            auto_enter=False,
        )

        macro_runner.execute(macro)

        self.assertEqual(runner.calls, [("wl-copy", "--", "$my-skill ")])
        self.assertEqual(
            sink.events_by_syn,
            [
                [
                    (KEY_LEFTCTRL, KEY_STATE_PRESS),
                    (KEY_LEFTSHIFT, KEY_STATE_PRESS),
                    (KEY_V, KEY_STATE_PRESS),
                ],
                [
                    (KEY_V, KEY_STATE_RELEASE),
                    (KEY_LEFTSHIFT, KEY_STATE_RELEASE),
                    (KEY_LEFTCTRL, KEY_STATE_RELEASE),
                ],
            ],
        )

    def test_execute_updates_mru_deduplicates_and_caps_at_15(self) -> None:
        runner = FakeCommandRunner()
        sink = FakeUInputSink()
        recent = [f"m{i}" for i in range(15)]
        macro_runner = CommandMacroRunner(runner=runner, sink=sink, recent_macro_ids=recent)

        # Executing existing item moves it to front without growing beyond 15
        macro_runner.execute(CommandMacro(id="m5", label="M5", command="m5"))
        self.assertEqual(len(recent), 15)
        self.assertEqual(recent[0], "m5")
        self.assertEqual(recent.count("m5"), 1)

        # Executing new item inserts at front and drops oldest
        macro_runner.execute(CommandMacro(id="brand_new", label="New", command="new"))
        self.assertEqual(len(recent), 15)
        self.assertEqual(recent[0], "brand_new")
        self.assertNotIn("m14", recent)

    def test_execute_raises_and_skips_paste_when_wl_copy_fails(self) -> None:
        runner = FakeCommandRunner(returncode=1, stderr="wl-copy error")
        sink = FakeUInputSink()
        recent = ["compact"]
        macro_runner = CommandMacroRunner(runner=runner, sink=sink, recent_macro_ids=recent)

        with self.assertRaises(RuntimeError):
            macro_runner.execute(CommandMacro(id="usage", label="Usage", command="usage"))

        self.assertEqual(sink.events_by_syn, [])
        self.assertEqual(recent, ["compact"])

    def test_execute_serializes_concurrent_calls_without_interleaving_keystrokes(self) -> None:
        class SlowRunner:
            def __init__(self) -> None:
                self.in_flight = 0
                self.overlap_detected = False

            def run(self, cmd, timeout: float | None = 5.0) -> CommandResult:
                self.in_flight += 1
                if self.in_flight > 1:
                    self.overlap_detected = True
                time.sleep(0.02)
                self.in_flight -= 1
                return CommandResult(args=tuple(cmd), returncode=0, stdout="", stderr="")

        runner = SlowRunner()
        sink = FakeUInputSink()
        macro_runner = CommandMacroRunner(runner=runner, sink=sink)
        m1 = CommandMacro(id="m1", label="M1", command="one", auto_enter=False)
        m2 = CommandMacro(id="m2", label="M2", command="two", auto_enter=False)

        t1 = threading.Thread(target=macro_runner.execute, args=(m1,))
        t2 = threading.Thread(target=macro_runner.execute, args=(m2,))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        self.assertFalse(runner.overlap_detected)
        self.assertEqual(len(sink.events_by_syn), 4)

    def test_global_skill_prefix_overrides_non_builtin_macros_only(self) -> None:
        builtin = CommandMacro(id="usage", label="Usage", command="usage", prefix="/", source="builtin")
        skill = CommandMacro(id="grill", label="Grill", command="grill-me", prefix="/", source="claude")

        self.assertEqual(format_macro_text(builtin, global_skill_prefix="$"), "/usage")
        self.assertEqual(format_macro_text(skill, global_skill_prefix="$"), "$grill-me")
        self.assertEqual(format_macro_text(skill, global_skill_prefix=""), "grill-me")
        self.assertEqual(format_macro_text(skill, global_skill_prefix="auto"), "/grill-me")


if __name__ == "__main__":
    unittest.main()
