import tempfile
import unittest
import wave
from pathlib import Path

from clio.generate_announcements import generate

# Zwei Abtastwerte, die nicht still sind.
SPEECH = b"\x10\x20\x30\x40"


class GenerateAnnouncementsTest(unittest.TestCase):
    def test_writes_one_playable_wav_file_per_text(self):
        spoken = []

        def synthesize(text):
            spoken.append(text)
            return SPEECH

        with tempfile.TemporaryDirectory() as directory:
            files = generate(["Hallo.", "Zurück!"], Path(directory) / "neu", synthesize)

            self.assertEqual(spoken, ["Hallo.", "Zurück!"])
            self.assertEqual([file.name for file in files], ["ansage-1.wav", "ansage-2.wav"])
            with wave.open(str(files[0]), "rb") as audio:
                self.assertEqual(
                    (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()),
                    (1, 2, 22050),
                )
                frames = audio.readframes(audio.getnframes())

        # Eine halbe Sekunde Stille vorweg, damit der Lautsprecher aufwachen kann.
        self.assertEqual(frames, bytes(22050) + SPEECH)


if __name__ == "__main__":
    unittest.main()
