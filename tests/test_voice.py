"""Sprachausgabe und Push-to-Talk mit simuliertem Button, Mikrofon, Netz und aplay."""

import base64
import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock, patch

from clio.server.push_to_talk import answer_one_question, read_api_key
from clio.server.push_to_talk_input import PushToTalkInput
from clio.server.realtime_voice import VoiceAnswer, request_voice_answer
from clio.server.voice_playback import VoicePlayback

SECOND = 48000  # Bytes je Sekunde Ton


class Hardware:
    """Button und Mikrofon mit simulierter Zeit; gedrückt in den Abschnitten pressed_during."""

    def __init__(self, *pressed_during):
        self.now = 0.0
        self.pressed_during = pressed_during
        self.recorder_closed_at = None

    def pressed(self):
        return any(start <= self.now < end for start, end in self.pressed_during)

    def edges(self, timeout=0.0):
        before = self.pressed()
        self.now += timeout
        changed = before != self.pressed()
        return changed, changed and before

    def read(self, timeout):
        self.now += timeout
        return b"\1" * round(SECOND * timeout)

    def close(self):
        self.recorder_closed_at = self.now

    def input(self):
        return PushToTalkInput(self, lambda: self, clock=lambda: self.now)


class PushToTalkInputTest(unittest.TestCase):
    def record(self, hardware):
        input = hardware.input()
        self.assertTrue(input.wait_for_press(lambda: hardware.now < 60))
        return input.record(lambda: True)

    def test_records_from_press_to_release(self):
        pcm = self.record(Hardware((1.0, 3.0)))

        self.assertAlmostEqual(len(pcm) / SECOND, 2.0, delta=0.1)

    def test_a_button_held_from_the_start_does_not_count(self):
        hardware = Hardware((0.0, 1.0), (2.0, 3.0))
        self.record(hardware)

        self.assertGreater(hardware.now, 2.0)

    def test_a_very_short_press_gives_nothing(self):
        self.assertEqual(self.record(Hardware((1.0, 1.15))), b"")

    def test_stops_the_microphone_after_15_seconds_and_waits_for_release(self):
        hardware = Hardware((1.0, 30.0))
        pcm = self.record(hardware)

        self.assertAlmostEqual(len(pcm) / SECOND, 15.0, delta=0.1)
        self.assertLess(hardware.recorder_closed_at, 17)
        self.assertGreaterEqual(hardware.now, 30)


class Connection:
    def __init__(self, events):
        self.events = list(events)
        self.sent = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def send(self, message):
        self.sent.append(json.loads(message))

    def recv(self, timeout):
        if not self.events:
            raise TimeoutError
        return json.dumps(self.events.pop(0))


def events(status="completed"):
    return [
        {"type": "session.created"},
        {"type": "input_audio_buffer.committed"},
        {"type": "conversation.item.input_audio_transcription.completed", "transcript": "Wie lange?"},
        {"type": "response.output_audio.delta", "delta": base64.b64encode(b"ab" * 4).decode()},
        {"type": "response.output_audio_transcript.done", "transcript": "Zehn Minuten."},
        {"type": "response.done", "response": {"status": status}},
    ]


class RealtimeVoiceTest(unittest.TestCase):
    def ask(self, connection, token="abc.def", allowed=lambda: True):
        self.protocols = None

        def connect(url, subprotocols, timeout):
            self.protocols = subprotocols
            return connection

        return request_voice_answer("key", "voice", b"\0" * 9600, "be Clio", allowed,
                                    post=lambda *_: json.dumps({"value": token}).encode(),
                                    connect=connect)

    def test_sends_the_question_in_chunks_and_collects_the_answer(self):
        connection = Connection(events())
        answer = self.ask(connection)

        self.assertEqual(answer, VoiceAnswer(b"ab" * 4, "Wie lange?", "Zehn Minuten."))
        self.assertEqual([event["type"] for event in connection.sent],
                         ["input_audio_buffer.append"] * 2
                         + ["input_audio_buffer.commit", "response.create"])
        self.assertEqual(self.protocols, ["realtime", "openai-insecure-api-key.abc.def"])

    def test_failures_raise(self):
        for connection, extra in ((Connection(events("failed")), {}),
                                  (Connection([{"type": "error"}]), {}),
                                  (Connection(events()), {"token": "a b\r\n"}),
                                  (Connection(events()), {"allowed": lambda: False})):
            with self.assertRaises(RuntimeError):
                self.ask(connection, **extra)


class VoicePlaybackTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        for name in ("refocus", "meow"):
            (self.directory / f"{name}.wav").write_bytes(b"")
        patcher = patch("clio.server.voice_playback.subprocess.Popen")
        self.popen = patcher.start()
        self.addCleanup(patcher.stop)
        self.popen.return_value.poll.return_value = None
        self.popen.return_value.wait.return_value = 0
        self.playback = VoicePlayback(self.directory, "default")

    def test_without_a_device_nothing_plays(self):
        silent = VoicePlayback(self.directory, None)
        silent.play("refocus")

        self.assertFalse(silent.begin_question())
        self.popen.assert_not_called()

    def test_one_reminder_at_a_time_and_a_question_stops_it(self):
        self.playback.play("refocus")
        self.playback.play("refocus")
        self.assertEqual(self.popen.call_count, 1)

        self.assertTrue(self.playback.begin_question())
        self.popen.return_value.terminate.assert_called_once()
        self.playback.play("refocus")
        self.assertEqual(self.popen.call_count, 1)

    def test_the_answer_follows_the_meow_as_a_wave_file(self):
        played = []

        def start(command, stdin):
            with wave.open(stdin, "rb") as answer:
                played.append((command[-2:], answer.getframerate(), answer.readframes(10)))
            return self.popen.return_value

        self.popen.side_effect = start
        self.playback.begin_question()
        self.playback.speak_answer(b"ab" * 4)

        self.assertEqual(played, [([str(self.directory / "meow.wav"), "-"], 24000, b"ab" * 4)])


class AnswerTest(unittest.TestCase):
    def test_one_question_from_recording_to_playback(self):
        dashboard = Mock()
        dashboard.state.return_value = {
            "timer": {"phase": "focus", "remainingSeconds": 60},
            "stats": {"demo": True, "todaySeconds": 5, "weekSeconds": 5}}
        input = Mock()
        input.record.return_value = b"\0\0"
        ask = Mock(return_value=VoiceAnswer(b"ab", "Frage", "Antwort"))

        previous = answer_one_question(dashboard, input, ask, None, lambda: True)

        self.assertIn('"focus_seconds_today": 0', ask.call_args.args[1])
        dashboard.speak_voice_answer.assert_called_once_with(b"ab")
        dashboard.end_voice_question.assert_called_once_with(False)
        self.assertEqual((previous.question, previous.answer), ("Frage", "Antwort"))

    def test_reads_only_a_plain_key(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "key"
            path.write_text("  sk_abc-123 \n")
            self.assertEqual(read_api_key(path), "sk_abc-123")
            for bad in ("", "\n", "key: value\n"):
                path.write_text(bad)
                with self.assertRaises(RuntimeError):
                    read_api_key(path)


if __name__ == "__main__":
    unittest.main()
