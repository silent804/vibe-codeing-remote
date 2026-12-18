"""G9N9N remote device discovery and matching logic."""

from collections.abc import Iterable
from dataclasses import dataclass

G9N9N_VENDOR_ID = 0x18D1
G9N9N_PRODUCT_ID = 0x9450
G9N9N_NAME_SUBSTRING = "chromecast remote"


@dataclass(frozen=True, slots=True)
class InputDeviceInfo:
    """Metadata describing an input device candidate."""

    path: str
    name: str
    vendor: int
    product: int


def is_g9n9n_device(device: InputDeviceInfo) -> bool:
    """Return True if the device matches G9N9N by VID/PID or name."""
    if device.vendor == G9N9N_VENDOR_ID and device.product == G9N9N_PRODUCT_ID:
        return True
    return G9N9N_NAME_SUBSTRING in device.name.lower()


def find_g9n9n_devices(devices: Iterable[InputDeviceInfo]) -> list[InputDeviceInfo]:
    """Filter an iterable of input devices to those matching G9N9N."""
    return [device for device in devices if is_g9n9n_device(device)]


def find_g9n9n_device(devices: Iterable[InputDeviceInfo]) -> InputDeviceInfo | None:
    """Return the first matching G9N9N device, or None if not found."""
    for device in devices:
        if is_g9n9n_device(device):
            return device
    return None
