"""Hardware evdev/UInput adapters with lazy evdev imports."""

from collections.abc import Iterable, Iterator
import select

from g9n9n_remote.discovery import InputDeviceInfo
from g9n9n_remote.events import KeyEvent
from g9n9n_remote.keycodes import EMITTED_KEYCODES, EV_KEY

UINPUT_KEY_CAPABILITIES: tuple[int, ...] = EMITTED_KEYCODES


class EvdevInputSource:
    """Wraps an evdev.InputDevice as an InputDeviceSource."""

    def __init__(self, device_path: str) -> None:
        import evdev

        self._device = evdev.InputDevice(device_path)

    def grab(self) -> None:
        self._device.grab()

    def ungrab(self) -> None:
        self._device.ungrab()

    def read_events(self) -> Iterator[KeyEvent | None]:
        while True:
            readable, _, _ = select.select([self._device.fd], [], [], 0.05)
            if not readable:
                yield None
                continue
            try:
                events = self._device.read()
            except BlockingIOError:
                continue
            for event in events:
                if event.type == EV_KEY:
                    yield KeyEvent(
                        code=event.code,
                        value=event.value,
                        timestamp=event.timestamp(),
                    )

    def close(self) -> None:
        self._device.close()


class EvdevUInputSink:
    """Wraps evdev.UInput as a VirtualKeyboardSink."""

    def __init__(
        self,
        name: str = "G9N9N Vibe Coding Remote",
        capabilities: Iterable[int] = UINPUT_KEY_CAPABILITIES,
    ) -> None:
        import evdev

        self._ui = evdev.UInput(
            events={EV_KEY: list(capabilities)},
            name=name,
        )

    def write_key(self, code: int, value: int) -> None:
        self._ui.write(EV_KEY, code, value)

    def syn(self) -> None:
        self._ui.syn()

    def close(self) -> None:
        self._ui.close()


def list_evdev_devices() -> list[InputDeviceInfo]:
    """Enumerate available /dev/input/event* devices using evdev."""
    import evdev

    devices: list[InputDeviceInfo] = []
    for path in evdev.list_devices():
        try:
            dev = evdev.InputDevice(path)
            try:
                devices.append(
                    InputDeviceInfo(
                        path=path,
                        name=dev.name or "",
                        vendor=dev.info.vendor,
                        product=dev.info.product,
                    )
                )
            finally:
                dev.close()
        except OSError:
            continue
    return devices
