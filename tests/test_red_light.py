import unittest
from unittest import mock

from clio.red_light import RedLight, open_red_light


class FakeLed:
    def __init__(self):
        self.lit = None  # noch nicht geschaltet

    def on(self):
        self.lit = True

    def off(self):
        self.lit = False


class RedLightTest(unittest.TestCase):
    def setUp(self):
        self.led = FakeLed()
        self.red_light = RedLight(self.led)

    def test_lights_up_only_at_the_third_escalation_level(self):
        for level in (0, 1, 2):
            self.red_light.update(level)
            self.assertFalse(self.led.lit)

        self.red_light.update(3)
        self.assertTrue(self.led.lit)

    def test_return_switches_the_light_off(self):
        self.red_light.update(3)
        self.red_light.update(0)

        self.assertFalse(self.led.lit)

    def test_a_busy_pin_is_reported_and_does_not_stop_the_companion(self):
        gpiozero = mock.Mock()
        gpiozero.LED.side_effect = OSError("GPIO busy")
        reported = []

        with mock.patch.dict("sys.modules", {"gpiozero": gpiozero}):
            with open_red_light(report=reported.append) as red_light:
                red_light.update(3)
                red_light.update(0)

        self.assertEqual(len(reported), 1)
        self.assertIn("GPIO busy", reported[0])


if __name__ == "__main__":
    unittest.main()
