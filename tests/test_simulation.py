import unittest

from clio.eyes import CompanionEyes
from clio.simulation import run_simulation


def shown_frame(escalation_level):
    frames = []
    CompanionEyes(frames.append).update(escalation_level)
    return frames[-1]


class FakeTime:
    def __init__(self):
        self.now = 1000.0  # beliebiger Anfang einer monotonen Uhr

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class SimulationTest(unittest.TestCase):
    def test_distraction_makes_the_eyes_angry_and_return_calms_them(self):
        time = FakeTime()
        shown = []
        eyes = CompanionEyes(lambda frame: shown.append((time.now - 1000, frame)))

        run_simulation(eyes, clock=time.clock, sleep=time.sleep)

        self.assertEqual(
            [frame for _, frame in shown], [shown_frame(0), shown_frame(1), shown_frame(0)]
        )
        # Ablenkung ab Sekunde 5, böse nach 10 s Toleranzschwelle, Rückkehr bei Sekunde 20.
        for (shown_at, _), expected in zip(shown, (0, 15, 20)):
            self.assertAlmostEqual(shown_at, expected, delta=0.25)


if __name__ == "__main__":
    unittest.main()
