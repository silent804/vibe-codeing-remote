import errno
import threading
import unittest
from collections.abc import Iterable

from g9n9n_remote.daemon import run_daemon
from g9n9n_remote.discovery import InputDeviceInfo
from g9n9n_remote.events import KeyEvent
from g9n9n_remote.keycodes import (
    KEY_DOWN,
    KEY_ENTER,
    KEY_SELECT,
    KEY_STATE_PRESS,
    KEY_STATE_RELEASE,
    KEY_UP,
)

G9N9N_INFO = InputDeviceInfo(
    path="/dev/input/event5",
    name="Chromecast Remote",
    vendor=0x18D1,
    product=0x9450,
)
OTHER_INFO = InputDeviceInfo(
    path="/dev/input/event0",
    name="AT Translated Set 2 keyboard",
    vendor=0x0001,
    product=0x0001,
)


class _FakeSink:
    def __init__(self) -> None:
        self.writes: list[tuple[int, int]] = []
        self.syn_calls = 0
        self.closed = False

    def write_key(self, code: int, value: int) -> None:
        self.writes.append((code, value))

    def syn(self) -> None:
        self.syn_calls += 1

    def close(self) -> None:
        self.closed = True


class _FakeSource:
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


class TestDaemonReconnect(unittest.TestCase):
    def test_reconnects_after_enodev_and_releases_held_keys(self) -> None:
        source1 = _FakeSource(
            events=[KeyEvent(code=KEY_SELECT, value=KEY_STATE_PRESS)],
            raise_after=OSError(errno.ENODEV, "No such device"),
            ungrab_error=OSError(errno.ENODEV, "No such device"),
        )
        source2 = _FakeSource(
            events=[
                KeyEvent(code=KEY_UP, value=KEY_STATE_PRESS),
                KeyEvent(code=KEY_UP, value=KEY_STATE_RELEASE),
            ]
        )
        device_snapshots = [
            [OTHER_INFO, G9N9N_INFO],
            [OTHER_INFO],
            [OTHER_INFO, G9N9N_INFO],
        ]
        sources = iter([source1, source2])
        opened_paths: list[str] = []
        sleeps: list[float] = []
        sink = _FakeSink()

        def list_devices() -> list[InputDeviceInfo]:
            return device_snapshots.pop(0)

        def open_source(path: str) -> _FakeSource:
            opened_paths.append(path)
            return next(sources)

        run_daemon(
            list_devices=list_devices,
            open_source=open_source,
            sink=sink,
            poll_interval=0.5,
            sleep_fn=sleeps.append,
            max_cycles=3,
        )

        self.assertEqual(opened_paths, [G9N9N_INFO.path, G9N9N_INFO.path])
        self.assertTrue(source1.grabbed)
        self.assertTrue(source1.closed)
        self.assertTrue(source2.grabbed)
        self.assertTrue(source2.ungrabbed)
        self.assertTrue(source2.closed)
        self.assertEqual(sleeps, [0.5, 0.5])
        self.assertEqual(
            sink.writes,
            [
                (KEY_ENTER, KEY_STATE_PRESS),
                (KEY_ENTER, KEY_STATE_RELEASE),
                (KEY_UP, KEY_STATE_PRESS),
                (KEY_UP, KEY_STATE_RELEASE),
            ],
        )

    def test_polls_with_sleep_until_device_appears(self) -> None:
        source = _FakeSource(
            events=[
                KeyEvent(code=KEY_DOWN, value=KEY_STATE_PRESS),
                KeyEvent(code=KEY_DOWN, value=KEY_STATE_RELEASE),
            ]
        )
        device_snapshots = [[], [], [G9N9N_INFO]]
        sleeps: list[float] = []
        sink = _FakeSink()

        run_daemon(
            list_devices=lambda: device_snapshots.pop(0),
            open_source=lambda _path: source,
            sink=sink,
            poll_interval=1.25,
            sleep_fn=sleeps.append,
            max_cycles=3,
        )

        self.assertEqual(sleeps, [1.25, 1.25])
        self.assertEqual(
            sink.writes,
            [
                (KEY_DOWN, KEY_STATE_PRESS),
                (KEY_DOWN, KEY_STATE_RELEASE),
            ],
        )

    def test_handles_oserror_when_opening_device_and_retries(self) -> None:
        source2 = _FakeSource(
            events=[
                KeyEvent(code=KEY_UP, value=KEY_STATE_PRESS),
                KeyEvent(code=KEY_UP, value=KEY_STATE_RELEASE),
            ]
        )
        attempts = 0
        sleeps: list[float] = []
        sink = _FakeSink()

        def open_source(_path: str) -> _FakeSource:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise OSError(errno.ENODEV, "Device disappeared during open")
            return source2

        run_daemon(
            list_devices=lambda: [G9N9N_INFO],
            open_source=open_source,
            sink=sink,
            poll_interval=0.25,
            sleep_fn=sleeps.append,
            max_cycles=2,
        )

        self.assertEqual(attempts, 2)
        self.assertEqual(sleeps, [0.25])
        self.assertEqual(
            sink.writes,
            [
                (KEY_UP, KEY_STATE_PRESS),
                (KEY_UP, KEY_STATE_RELEASE),
            ],
        )

    def test_exits_gracefully_on_keyboard_interrupt(self) -> None:
        source = _FakeSource(
            events=[KeyEvent(code=KEY_SELECT, value=KEY_STATE_PRESS)],
            raise_after=KeyboardInterrupt(),
        )
        sink = _FakeSink()

        run_daemon(
            list_devices=lambda: [G9N9N_INFO],
            open_source=lambda _path: source,
            sink=sink,
        )

        self.assertTrue(source.grabbed)
        self.assertTrue(source.ungrabbed)
        self.assertTrue(source.closed)
        self.assertEqual(
            sink.writes,
            [
                (KEY_ENTER, KEY_STATE_PRESS),
                (KEY_ENTER, KEY_STATE_RELEASE),
            ],
        )

    def test_exits_gracefully_on_stop_event(self) -> None:
        stop_event = threading.Event()
        sleeps: list[float] = []
        sink = _FakeSink()

        def sleep_and_stop(delay: float) -> None:
            sleeps.append(delay)
            stop_event.set()

        run_daemon(
            list_devices=lambda: [],
            open_source=lambda _path: _FakeSource(events=[]),
            sink=sink,
            poll_interval=0.5,
            sleep_fn=sleep_and_stop,
            stop_event=stop_event,
        )

        self.assertEqual(sleeps, [0.5])


if __name__ == "__main__":
    unittest.main()
