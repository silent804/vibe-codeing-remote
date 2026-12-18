import unittest
from collections.abc import Iterable

from g9n9n_remote.daemon import run_session
from g9n9n_remote.events import KeyEvent
from g9n9n_remote.keycodes import (
    KEY_DOWN,
    KEY_ENTER,
    KEY_SELECT,
    KEY_STATE_PRESS,
    KEY_STATE_RELEASE,
    KEY_UP,
)
from tests.test_key_mapper import FakeUInputSink


class FakeInputSource:
    def __init__(
        self,
        events: list[KeyEvent],
        raise_after: BaseException | None = None,
        ungrab_error: OSError | None = None,
    ) -> None:
        self._events = events
        self._raise_after = raise_after
        self._ungrab_error = ungrab_error
        self.grabbed = False
        self.ungrabbed = False
        self.closed = False

    def grab(self) -> None:
        self.grabbed = True

    def ungrab(self) -> None:
        if self._ungrab_error is not None:
            raise self._ungrab_error
        self.ungrabbed = True

    def read_events(self) -> Iterable[KeyEvent]:
        for event in self._events:
            yield event
        if self._raise_after is not None:
            raise self._raise_after

    def close(self) -> None:
        self.closed = True


class TestDaemonSession(unittest.TestCase):
    def test_session_grabs_maps_events_and_ungrabs_on_exit(self) -> None:
        source = FakeInputSource(
            events=[
                KeyEvent(code=KEY_UP, value=KEY_STATE_PRESS),
                KeyEvent(code=KEY_UP, value=KEY_STATE_RELEASE),
                KeyEvent(code=KEY_SELECT, value=KEY_STATE_PRESS),
                KeyEvent(code=KEY_SELECT, value=KEY_STATE_RELEASE),
            ]
        )
        sink = FakeUInputSink()

        run_session(source, sink)

        self.assertTrue(source.grabbed)
        self.assertTrue(source.ungrabbed)
        self.assertEqual(
            sink.writes,
            [
                (KEY_UP, KEY_STATE_PRESS),
                (KEY_UP, KEY_STATE_RELEASE),
                (KEY_ENTER, KEY_STATE_PRESS),
                (KEY_ENTER, KEY_STATE_RELEASE),
            ],
        )
        self.assertEqual(sink.syn_calls, 4)

    def test_session_releases_held_keys_and_ungrabs_on_keyboard_interrupt(self) -> None:
        source = FakeInputSource(
            events=[KeyEvent(code=KEY_DOWN, value=KEY_STATE_PRESS)],
            raise_after=KeyboardInterrupt(),
        )
        sink = FakeUInputSink()

        with self.assertRaises(KeyboardInterrupt):
            run_session(source, sink)

        self.assertTrue(source.grabbed)
        self.assertTrue(source.ungrabbed)
        self.assertEqual(
            sink.writes,
            [
                (KEY_DOWN, KEY_STATE_PRESS),
                (KEY_DOWN, KEY_STATE_RELEASE),
            ],
        )
        self.assertEqual(sink.syn_calls, 2)

    def test_session_releases_held_keys_even_if_ungrab_raises_oserror(self) -> None:
        source = FakeInputSource(
            events=[KeyEvent(code=KEY_SELECT, value=KEY_STATE_PRESS)],
            raise_after=OSError("No such device"),
            ungrab_error=OSError("No such device"),
        )
        sink = FakeUInputSink()

        with self.assertRaises(OSError):
            run_session(source, sink)

        self.assertEqual(
            sink.writes,
            [
                (KEY_ENTER, KEY_STATE_PRESS),
                (KEY_ENTER, KEY_STATE_RELEASE),
            ],
        )


if __name__ == "__main__":
    unittest.main()
