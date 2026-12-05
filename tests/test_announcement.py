import unittest

from clio.announcement import Announcement


class FakeSpeaker:
    """Merkt sich, was gespielt wird; eine Wiedergabe läuft bis zum Abbruch."""

    def __init__(self):
        self.played = []
        self.playing = None

    def play(self, file):
        self.played.append(file)
        self.playing = file

    def stop(self):
        self.playing = None


class AnnouncementTest(unittest.TestCase):
    def setUp(self):
        self.speaker = FakeSpeaker()
        self.announcement = Announcement(self.speaker, ["eins.wav", "zwei.wav"])

    def update(self, *levels):
        for level in levels:
            self.announcement.update(level)

    def test_plays_nothing_below_the_second_escalation_level(self):
        self.update(0, 1, 1)

        self.assertEqual(self.speaker.played, [])

    def test_plays_one_announcement_per_interruption(self):
        self.update(1, 2, 2, 3, 3)

        self.assertEqual(self.speaker.played, ["eins.wav"])

    def test_return_stops_the_announcement(self):
        self.update(2, 0)

        self.assertIsNone(self.speaker.playing)

    def test_the_next_interruptions_take_turns_through_the_announcements(self):
        self.update(2, 0, 2, 0, 2)

        self.assertEqual(self.speaker.played, ["eins.wav", "zwei.wav", "eins.wav"])

    def test_without_any_announcement_nothing_is_played(self):
        announcement = Announcement(self.speaker, [])
        announcement.update(2)

        self.assertEqual(self.speaker.played, [])


if __name__ == "__main__":
    unittest.main()
