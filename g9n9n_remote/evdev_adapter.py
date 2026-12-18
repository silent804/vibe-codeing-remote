"""Hardware evdev/UInput adapters with lazy evdev imports."""

from collections.abc import Iterable

from g9n9n_remote.discovery import InputDeviceInfo
from g9n9n_remote.events import KeyEvent
from g9n9n_remote.keycodes import (
    EV_KEY,
    KEY_DOWN,
    KEY_ENTER,
    KEY_LEFT,
    KEY_LEFTALT,
    KEY_LEFTCTRL,
    KEY_RIGHT,
    KEY_SPACE,
    KEY_UP,
)

UINPUT_KEY_CAPABILITIES: tuple[int, ...] = (
    KEY_UP,
    KEY_DOWN,
    KEY_LEFT,
    KEY_RIGHT,
    KEY_ENTER,
    KEY_LEFTCTRL,
    KEY_LEFTALT,
    KEY_SPACE,
)


class EvdevInputSource:
    """Wraps an evdev.InputDevice as an InputDeviceSource."""

    def __init__(self, device_path: str) -> None:
        import evdev

        self._device = evdev.InputDevice(device_path)

    def grab(self) -> None:
        self._device.grab()

    def ungrab(self) -> None:
        self._device.ungrab()

    def read_events(self) -> Iterable[KeyEvent]:
        for event in self._device.read_loop():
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
    return devices
