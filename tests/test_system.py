"""Tests for the CommandRunner system backend seam."""

import sys
import unittest

from g9n9n_remote.system import CommandResult, CommandRunner, SubprocessCommandRunner


class FakeCommandRunner:
    def __init__(self, result: CommandResult) -> None:
        self._result = result
        self.calls: list[tuple[tuple[str, ...], float | None]] = []

    def run(self, cmd: list[str] | tuple[str, ...], timeout: float | None = 5.0) -> CommandResult:
        self.calls.append((tuple(cmd), timeout))
        return self._result


class TestSystemCommandRunner(unittest.TestCase):
    def test_command_result_ok_property(self) -> None:
        ok_res = CommandResult(args=("echo", "hi"), returncode=0, stdout="hi\n", stderr="")
        fail_res = CommandResult(args=("false",), returncode=1, stdout="", stderr="err")
        self.assertTrue(ok_res.ok)
        self.assertFalse(fail_res.ok)

    def test_subprocess_runner_executes_command_and_captures_output(self) -> None:
        runner: CommandRunner = SubprocessCommandRunner()
        result = runner.run([sys.executable, "-c", "print('hello')"])
        self.assertTrue(result.ok)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "hello")
        self.assertEqual(result.stderr, "")

    def test_subprocess_runner_handles_nonzero_exit(self) -> None:
        runner = SubprocessCommandRunner()
        result = runner.run([sys.executable, "-c", "import sys; sys.stderr.write('boom'); sys.exit(3)"])
        self.assertFalse(result.ok)
        self.assertEqual(result.returncode, 3)
        self.assertEqual(result.stderr, "boom")

    def test_subprocess_runner_handles_missing_binary(self) -> None:
        runner = SubprocessCommandRunner()
        result = runner.run(["definitely-not-a-real-command-g9n9n"])
        self.assertFalse(result.ok)
        self.assertEqual(result.returncode, 127)
        self.assertNotEqual(result.stderr, "")

    def test_subprocess_runner_handles_timeout(self) -> None:
        runner = SubprocessCommandRunner()
        result = runner.run([sys.executable, "-c", "import time; time.sleep(2)"], timeout=0.05)
        self.assertFalse(result.ok)
        self.assertEqual(result.returncode, 124)
        self.assertIn("timed out", result.stderr.lower())

    def test_fake_runner_satisfies_protocol(self) -> None:
        expected = CommandResult(args=("wpctl", "status"), returncode=0, stdout="ok", stderr="")
        runner: CommandRunner = FakeCommandRunner(expected)
        res = runner.run(["wpctl", "status"], timeout=2.5)
        self.assertEqual(res, expected)


if __name__ == "__main__":
    unittest.main()
