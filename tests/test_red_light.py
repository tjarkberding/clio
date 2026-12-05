import unittest

from clio.red_light import RedLight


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


if __name__ == "__main__":
    unittest.main()
