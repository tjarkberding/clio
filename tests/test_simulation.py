import unittest

from clio.companion_eyes import CompanionEyes
from clio.simulation import run_simulation
from tests.frames import shown_frames


START = 1000.0  # beliebiger Anfang einer monotonen Uhr


class FakeTime:
    def __init__(self):
        self.now = START

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class SimulationTest(unittest.TestCase):
    def test_distraction_makes_the_companion_eyes_angry_and_return_calms_them(self):
        fake_time = FakeTime()
        shown = []
        companion_eyes = CompanionEyes(
            lambda *frames: shown.append((fake_time.now - START, frames))
        )

        run_simulation(companion_eyes, clock=fake_time.clock, sleep=fake_time.sleep)

        self.assertEqual(
            [frames for _, frames in shown], [shown_frames(0), shown_frames(1), shown_frames(0)]
        )
        # Ablenkung ab Sekunde 5, böse nach 10 s Toleranzschwelle, Rückkehr bei Sekunde 20.
        for (shown_at, _), expected in zip(shown, (0, 15, 20)):
            self.assertAlmostEqual(shown_at, expected, delta=0.25)


if __name__ == "__main__":
    unittest.main()
