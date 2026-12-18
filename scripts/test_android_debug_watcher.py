import unittest
from unittest.mock import patch
from subprocess import CompletedProcess

from scripts.android_debug_watcher import handle_snapshot, parse_device_snapshot, selected_authorized_devices


class DeviceSnapshotTests(unittest.TestCase):
    def test_parses_authorized_unauthorized_and_offline_devices(self):
        devices = parse_device_snapshot([
            "List of devices attached",
            "Vivo123 device usb:1-1 product:phone model:I2219",
            "emulator-5554 device product:sdk model:emu",
            "old-device unauthorized usb:1-2",
            "sleeping-device offline usb:1-3",
        ])

        self.assertEqual("device", devices["Vivo123"])
        self.assertEqual("unauthorized", devices["old-device"])
        self.assertEqual("offline", devices["sleeping-device"])
        self.assertEqual(["Vivo123", "emulator-5554"], selected_authorized_devices(devices))

    @patch("scripts.android_debug_watcher.subprocess.run", return_value=CompletedProcess([], 0))
    def test_authorized_connect_event_runs_setup_once_and_state_only_change_does_not(self, run_setup):
        first = handle_snapshot("/sdk/adb", {"Vivo123": "device", "emulator-5554": "device"}, None)
        second = handle_snapshot("/sdk/adb", {"Vivo123": "device", "emulator-5554": "device"}, first)

        self.assertEqual(first, second)
        run_setup.assert_called_once()
        command = run_setup.call_args.args[0]
        self.assertIn("Vivo123", command)
        self.assertIn("emulator-5554", command)

    @patch("scripts.android_debug_watcher.subprocess.run", return_value=CompletedProcess([], 0))
    def test_periodic_verification_repairs_mapping_removed_while_device_stays_online(self, run_setup):
        devices = {"Vivo123": "device", "emulator-5554": "device"}
        signature = handle_snapshot("/sdk/adb", devices, None)
        run_setup.reset_mock()

        handle_snapshot("/sdk/adb", devices, signature, force_verify=True)

        run_setup.assert_called_once()
        command = run_setup.call_args.args[0]
        self.assertIn("Vivo123", command)
        self.assertIn("emulator-5554", command)

    @patch("scripts.android_debug_watcher.subprocess.run")
    def test_unauthorized_device_does_not_run_forwarding_setup(self, run_setup):
        state = handle_snapshot("/sdk/adb", {"Vivo123": "unauthorized"}, None)

        self.assertEqual(("Vivo123\tunauthorized",), state)
        run_setup.assert_not_called()


if __name__ == "__main__":
    unittest.main()
