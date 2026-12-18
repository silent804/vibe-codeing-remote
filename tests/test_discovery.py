import unittest

from g9n9n_remote.discovery import (
    G9N9N_PRODUCT_ID,
    G9N9N_VENDOR_ID,
    InputDeviceInfo,
    find_g9n9n_device,
    find_g9n9n_devices,
    is_g9n9n_device,
)


class TestDeviceDiscovery(unittest.TestCase):
    def test_matches_by_vendor_and_product_id(self) -> None:
        device = InputDeviceInfo(
            path="/dev/input/event12",
            name="Unknown BLE HID",
            vendor=G9N9N_VENDOR_ID,
            product=G9N9N_PRODUCT_ID,
        )
        self.assertTrue(is_g9n9n_device(device))

    def test_matches_by_chromecast_remote_name(self) -> None:
        device = InputDeviceInfo(
            path="/dev/input/event15",
            name="Chromecast Remote Keyboard",
            vendor=0x0000,
            product=0x0000,
        )
        self.assertTrue(is_g9n9n_device(device))

    def test_rejects_unrelated_devices(self) -> None:
        keyboard = InputDeviceInfo(
            path="/dev/input/event3",
            name="AT Translated Set 2 keyboard",
            vendor=0x0001,
            product=0x0001,
        )
        same_vendor_other_product = InputDeviceInfo(
            path="/dev/input/event4",
            name="Google Stadia Controller",
            vendor=G9N9N_VENDOR_ID,
            product=0x9400,
        )
        self.assertFalse(is_g9n9n_device(keyboard))
        self.assertFalse(is_g9n9n_device(same_vendor_other_product))

    def test_find_g9n9n_devices_filters_list(self) -> None:
        other = InputDeviceInfo("/dev/input/event1", "Logitech Mouse", 0x046D, 0xC52B)
        remote_1 = InputDeviceInfo("/dev/input/event7", "Chromecast Remote", 0x18D1, 0x9450)
        remote_2 = InputDeviceInfo("/dev/input/event8", "Chromecast Remote", 0x18D1, 0x9450)

        matches = find_g9n9n_devices([other, remote_1, remote_2])
        self.assertEqual(matches, [remote_1, remote_2])
        self.assertEqual(find_g9n9n_device([other, remote_1, remote_2]), remote_1)
        self.assertIsNone(find_g9n9n_device([other]))


if __name__ == "__main__":
    unittest.main()
