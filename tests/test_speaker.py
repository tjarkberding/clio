import sys
import time
import unittest

from clio.speaker import Speaker

# Ein Abspielprogramm, das so lange läuft wie eine sehr lange Ansage.
LONG_PLAYER = (sys.executable, "-c", "import time; time.sleep(60)")


class SpeakerTest(unittest.TestCase):
    def test_playing_returns_at_once_while_the_announcement_runs(self):
        with Speaker(LONG_PLAYER) as speaker:
            before = time.monotonic()
            speaker.play("ansage.wav")

            self.assertLess(time.monotonic() - before, 5)
            self.assertTrue(speaker.playing)

    def test_stop_ends_the_playback(self):
        with Speaker(LONG_PLAYER) as speaker:
            speaker.play("ansage.wav")
            speaker.stop()

            self.assertFalse(speaker.playing)

    def test_leaving_ends_the_playback(self):
        with Speaker(LONG_PLAYER) as speaker:
            speaker.play("ansage.wav")

        self.assertFalse(speaker.playing)

    def test_a_missing_player_is_reported_and_does_not_stop_the_companion(self):
        reported = []
        speaker = Speaker(("gibt-es-nicht-clio",), report=reported.append)
        speaker.play("ansage.wav")
        speaker.stop()

        self.assertFalse(speaker.playing)
        self.assertEqual(len(reported), 1)


if __name__ == "__main__":
    unittest.main()
