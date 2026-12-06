import json
import unittest
from unittest.mock import Mock, patch

from clio.roarm_flag import RoArmFlag, open_roarm_flag


class RoArmFlagTest(unittest.TestCase):
    def test_waits_for_controller_startup_before_moving(self):
        serial = Mock()
        connection = serial.Serial.return_value
        connection.write.side_effect = len
        with (
            patch.dict("sys.modules", {"serial": serial}),
            patch("clio.roarm_flag.time.monotonic", return_value=100),
            open_roarm_flag("mock-port", rest_degrees=90, raised_degrees=55) as flag,
        ):
            connection.open.assert_called_once_with()
            flag.update(107.9, annoyed=True)
            flag.update(108, annoyed=False)
            connection.write.assert_not_called()
            flag.update(108.1, annoyed=True)
            flag.update(109, annoyed=True)
            connection.write.assert_called_once()
            payload = connection.write.call_args.args[0]
            self.assertTrue(payload.endswith(b"\n"))
            self.assertEqual(json.loads(payload), {"T": 121, "joint": 3, "angle": 55, "spd": 20, "acc": 5})
        connection.close.assert_called_once_with()

    def test_skips_opening_unconfigured_or_invalid_ports(self):
        serial = Mock()
        with patch.dict("sys.modules", {"serial": serial}):
            with open_roarm_flag(None, rest_degrees=None, raised_degrees=None) as flag:
                self.assertIsNone(flag)
            for rest, raised in ((None, 90), (0, 0), (100, 161), (140, 181), (0, float("nan"))):
                with self.subTest(rest=rest, raised=raised), self.assertRaises(ValueError):
                    with open_roarm_flag("mock-port", rest_degrees=rest, raised_degrees=raised):
                        self.fail("Invalid configuration was accepted")
        serial.Serial.assert_not_called()

    def test_companion_can_keep_running_when_port_is_unavailable(self):
        serial = Mock()
        serial.Serial.return_value.open.side_effect = OSError("port busy")
        with patch.dict("sys.modules", {"serial": serial}), self.assertLogs("clio.roarm_flag", "ERROR"):
            with open_roarm_flag("mock-port", rest_degrees=90, raised_degrees=60) as flag:
                self.assertIsNone(flag)

    def test_does_not_retry_failed_serial_writes(self):
        for result in (OSError("device removed"), 0):
            with self.subTest(result=result), self.assertLogs("clio.roarm_flag", "ERROR"):
                connection = Mock()
                connection.write.side_effect = [result]
                flag = RoArmFlag(connection, rest_degrees=90, raised_degrees=60, ready_at=0)
                flag.update(10, annoyed=True)
                flag.update(11, annoyed=True)
                flag.update(12, annoyed=False)
                flag.update(20, annoyed=True)
                connection.write.assert_called_once()
