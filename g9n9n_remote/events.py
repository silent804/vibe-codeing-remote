"""Pure input/output seams and event models decoupled from evdev."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class KeyEvent:
    """Normalized key event emitted by an input device source."""

    code: int
    value: int
    timestamp: float = 0.0


class VirtualKeyboardSink(Protocol):
    """Abstract virtual keyboard sink (implemented by UInput in production)."""

    def write_key(self, code: int, value: int) -> None:
        """Write a key event (press=1, release=0, repeat=2)."""

    def syn(self) -> None:
        """Flush queued events to the virtual keyboard."""

    def close(self) -> None:
        """Release resources associated with the sink."""


class InputDeviceSource(Protocol):
    """Abstract input device source (implemented by evdev.InputDevice in production)."""

    def grab(self) -> None:
        """Exclusively grab the input device."""

    def ungrab(self) -> None:
        """Release exclusive grab on the input device."""

    def read_events(self) -> Iterator[KeyEvent | None]:
        """Yield normalized KeyEvent instances from the device, or None on idle tick."""

    def close(self) -> None:
        """Close the input device handle."""
