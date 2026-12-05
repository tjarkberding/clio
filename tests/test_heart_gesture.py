import unittest

from clio.heart_gesture import HeartGesture, is_heart


def hand(wrist, middle_base, thumb_tip, index_tip):
    """21 Punkte in Pixeln; die Regel braucht nur diese vier."""
    points = [(0, 0)] * 21
    points[0], points[9], points[4], points[8] = wrist, middle_base, thumb_tip, index_tip
    return points


HEART = [
    hand((200, 300), (230, 210), (315, 320), (315, 220)),
    hand((440, 300), (410, 210), (325, 320), (325, 220)),
]
# Beide Hände flach auf der Tastatur.
TYPING = [
    hand((200, 400), (200, 300), (250, 350), (210, 230)),
    hand((440, 400), (440, 300), (390, 350), (430, 230)),
]
FPS = 15


class IsHeartTest(unittest.TestCase):
    def test_two_hands_forming_a_heart(self):
        self.assertTrue(is_heart(HEART))
        self.assertTrue(is_heart(HEART[::-1]))

    def test_anything_else(self):
        self.assertFalse(is_heart(TYPING))
        self.assertFalse(is_heart(HEART[:1]))
        self.assertFalse(is_heart([]))


class Scene:
    def __init__(self):
        self.gesture = HeartGesture()
        self.now = 0.0
        self.joy_started = []  # Zeitpunkte
        self.joyful = False
        self.shown = False

    def play(self, seconds, found, blocked=False, every=1):
        for index in range(round(seconds * FPS)):
            self.shown = self.gesture.see(self.now, found if index % every == 0 else None)
            joyful = self.gesture.react(self.now, blocked)
            if joyful and not self.joyful:
                self.joy_started.append(self.now)
            self.joyful = joyful
            self.now += 1 / FPS


class HeartGestureTest(unittest.TestCase):
    def setUp(self):
        self.scene = Scene()

    def test_a_heart_held_for_a_second_brings_joy_for_a_few_seconds(self):
        self.scene.play(0.9, True)
        self.assertFalse(self.scene.joyful)
        self.scene.play(0.3, True)
        self.assertTrue(self.scene.joyful)
        self.scene.play(2.5, False)
        self.assertTrue(self.scene.joyful)
        self.scene.play(1, False)
        self.assertFalse(self.scene.joyful)

    def test_a_short_heart_does_nothing(self):
        self.scene.play(0.7, True)
        self.scene.play(2, False)
        self.scene.play(0.7, True)

        self.assertEqual(self.scene.joy_started, [])

    def test_searching_only_every_third_frame_and_one_miss_keep_the_heart(self):
        self.scene.play(0.6, True, every=3)
        self.scene.play(0.2, False, every=3)
        self.scene.play(0.6, True, every=3)

        self.assertEqual(len(self.scene.joy_started), 1)

    def test_a_slow_frame_rate_does_not_lose_the_heart_between_searches(self):
        gesture = HeartGesture()
        for frame in range(10):  # 3 Bilder/s, Suche auf jedem 3. Bild
            now = frame / 3
            self.assertTrue(gesture.see(now, True if frame % 3 == 0 else None), now)
            joyful = gesture.react(now, blocked=False)

        self.assertTrue(joyful)

    def test_an_old_unfinished_heart_does_not_count_after_a_break_in_watching(self):
        self.scene.play(0.5, True)
        self.scene.now += 300  # nicht beobachtet, z. B. Timer aus
        self.scene.play(0.1, True)

        self.assertEqual(self.scene.joy_started, [])

    def test_shown_while_the_heart_is_seen(self):
        self.scene.play(0.2, True)
        self.assertTrue(self.scene.shown)
        self.scene.play(1, False)
        self.assertFalse(self.scene.shown)

    def test_every_new_heart_brings_joy_again(self):
        for _ in range(3):
            self.scene.play(1.5, True)
            self.scene.play(4, False)  # bis die Freude vorbei ist

        self.assertEqual(len(self.scene.joy_started), 3)

    def test_a_heart_held_on_and_on_brings_joy_only_once(self):
        self.scene.play(20, True)

        self.assertEqual(len(self.scene.joy_started), 1)
        self.assertFalse(self.scene.joyful)

    def test_a_blocked_heart_does_nothing_until_it_is_shown_again(self):
        self.scene.play(2, True, blocked=True)
        self.scene.play(1, True)  # weiter gehalten: bleibt wirkungslos
        self.assertEqual(self.scene.joy_started, [])

        self.scene.play(1, False)
        self.scene.play(2, True)
        self.assertEqual(len(self.scene.joy_started), 1)

    def test_blocking_ends_running_joy(self):
        self.scene.play(1.5, True)
        self.scene.play(0.1, False, blocked=True)
        self.assertFalse(self.scene.joyful)
        self.scene.play(0.1, False)
        self.assertFalse(self.scene.joyful)


if __name__ == "__main__":
    unittest.main()
