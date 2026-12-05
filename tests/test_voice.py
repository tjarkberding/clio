"""Sprachausgabe und gesprochene Fragen mit simuliertem Mikrofon, Erkenner, Netz und aplay."""

import base64
import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock, patch

from clio.server.listening import record_question, wait_for_wake_word
from clio.server.realtime_voice import VoiceAnswer, request_agent_answer, request_voice_answer
from clio.server.voice_playback import VoicePlayback
from clio.server.voice_questions import VoiceQuestions, answer_question, read_api_key

SECOND = 48000  # Bytes je Sekunde Ton


def result(*words, text=None):
    return json.dumps({"text": text if text is not None else " ".join(w[0] for w in words),
                       "result": [{"word": w, "end": end, "conf": conf} for w, end, conf in words]})


class Recognizer:
    """Liefert nach dem n-ten Stück das vorgegebene Ergebnis oder Teilergebnis."""

    def __init__(self, results=None, partial_from=None):
        self.results = results or {}
        self.partial_from = partial_from
        self.fed = 0

    def AcceptWaveform(self, _):
        self.fed += 1
        return self.fed in self.results

    def Result(self):
        return self.results[self.fed]

    def PartialResult(self):
        heard = self.partial_from is not None and self.fed >= self.partial_from
        return json.dumps({"partial": "wie" if heard else ""})


def seconds(count):
    """read(), das je Aufruf eine Sekunde Ton liefert, durchnummeriert."""
    chunks = (bytes([number]) * SECOND for number in range(1, count + 1))
    return lambda: next(chunks)


class WakeWordTest(unittest.TestCase):
    def hear(self, *words, count=4):
        left = iter([True] * count)
        return wait_for_wake_word(seconds(count), Recognizer({3: result(*words)}),
                                  lambda: next(left, False))

    def test_returns_the_audio_after_the_wake_word(self):
        tail = self.hear(("hey", 1.5, 1.0), ("clio", 2.0, 1.0))

        self.assertEqual(tail, b"\3" * SECOND)

    def test_ignores_other_speech_and_unsure_matches(self):
        self.assertIsNone(self.hear(("[unk]", 1.0, 1.0), ("clio", 2.0, 1.0)))
        self.assertIsNone(self.hear(("hey", 1.0, 1.0), ("clio", 2.0, 0.5)))


class QuestionTest(unittest.TestCase):
    def record(self, recognizer, count=20, start=b""):
        return record_question(seconds(count), recognizer, lambda: True, start)

    def test_keeps_recording_a_question_begun_with_the_wake_word(self):
        pcm = self.record(Recognizer({3: result(text="wie lange")}, 1), start=b"\0" * SECOND)

        self.assertEqual(len(pcm), 3 * SECOND)

    def test_ends_at_the_pause_after_speech(self):
        pcm = self.record(Recognizer({2: result(text=""), 4: result(text="wie lange")}, 3))

        self.assertEqual(len(pcm), 4 * SECOND)

    def test_nobody_speaking_gives_nothing(self):
        self.assertEqual(self.record(Recognizer(), count=5), b"")

    @patch("clio.server.listening.monotonic", side_effect=[0, 0, 4, 8])
    def test_follow_up_wait_expires_even_when_the_microphone_supplies_no_frames(self, _):
        read = Mock(return_value=b"")
        self.assertEqual(record_question(read, Recognizer(), lambda: True, b"", wait_seconds=8), b"")
        self.assertEqual(read.call_count, 2)

    def test_follow_up_can_begin_after_the_original_wake_word_window(self):
        pcm = record_question(seconds(9), Recognizer({9: result(text="and its population")}, partial_from=7),
                              lambda: True, b"", wait_seconds=8)
        self.assertEqual(len(pcm), 9 * SECOND)

    def test_stops_after_15_seconds(self):
        self.assertEqual(len(self.record(Recognizer(partial_from=1))), 15 * SECOND)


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


class AgentVoiceTest(unittest.TestCase):
    signed_url = "wss://api.elevenlabs.io/v1/convai/conversation?agent_id=agent_example&token=signed"

    def test_authenticates_and_sends_only_the_recorded_question_and_context(self):
        connection = Connection([
            {"type": "ping", "ping_event": {"event_id": 6}},
            {"type": "conversation_initiation_metadata", "conversation_initiation_metadata_event": {
                "user_input_audio_format": "pcm_24000", "agent_output_audio_format": "pcm_24000"}},
            {"type": "user_transcript", "user_transcription_event": {"user_transcript": "Wie lange?"}},
            {"type": "audio", "audio_event": {"audio_base_64": "YWI="}},
            {"type": "agent_response", "agent_response_event": {"agent_response": "Noch eine Minute."}},
            {"type": "audio", "audio_event": {"audio_base_64": "Y2Q="}},
            {"type": "agent_response_complete"},
        ])
        request = Mock(return_value=json.dumps({"signed_url": self.signed_url}).encode())
        connect = Mock(return_value=connection)
        question = b"ab" * 2400

        answer = request_agent_answer("test_key", "agent_example", question, "remaining_seconds: 60",
                                     lambda: True, request=request, connect=connect)

        http = request.call_args.args[0]
        self.assertEqual(http.full_url, "https://api.elevenlabs.io/v1/convai/conversation/get-signed-url?agent_id=agent_example")
        self.assertEqual(http.get_header("Xi-api-key"), "test_key")
        self.assertEqual(connect.call_args.args[:2], (self.signed_url, None))
        self.assertEqual(connection.sent[:3], [
            {"type": "conversation_initiation_client_data"}, {"type": "pong", "event_id": 6},
            {"type": "contextual_update", "text": "remaining_seconds: 60"},
        ])
        sent = b"".join(base64.b64decode(event["user_audio_chunk"]) for event in connection.sent[3:])
        self.assertEqual(sent, question + bytes(96000))
        self.assertEqual(answer, VoiceAnswer(b"abcd", "Wie lange?", "Noch eine Minute."))

    @patch("clio.server.realtime_voice.AGENT_AUDIO_TAIL", 0)
    @patch("clio.server.realtime_voice.AGENT_REPLY_QUIET", 0.01)
    def test_returns_audio_when_the_final_transcript_arrives_without_a_completion_event(self):
        connection = Connection([
            {"type": "conversation_initiation_metadata", "conversation_initiation_metadata_event": {
                "user_input_audio_format": "pcm_24000", "agent_output_audio_format": "pcm_24000"}},
            {"type": "agent_response", "agent_response_event": {"agent_response": "Mrrp."}},
            {"type": "audio", "audio_event": {"audio_base_64": "YWI="}},
        ])
        answer = request_agent_answer("test_key", "agent_example", bytes(4800), "context", lambda: True,
                                     request=lambda *_: json.dumps({"signed_url": self.signed_url}).encode(),
                                     connect=lambda *_: connection)
        self.assertEqual(answer, VoiceAnswer(b"ab", "", "Mrrp."))

    def test_rejects_signed_urls_outside_elevenlabs_before_opening_a_socket(self):
        connect = Mock()
        with self.assertRaisesRegex(RuntimeError, "Invalid ElevenLabs signed conversation URL"):
            request_agent_answer("test_key", "agent_example", b"ab", "context", lambda: True,
                                 request=lambda *_: b'{"signed_url":"wss://other.invalid/?token=x"}',
                                 connect=connect)
        connect.assert_not_called()

    def test_refuses_a_mismatched_format_before_sending_question_audio(self):
        connection = Connection([
            {"type": "conversation_initiation_metadata", "conversation_initiation_metadata_event": {
                "user_input_audio_format": "pcm_16000", "agent_output_audio_format": "pcm_24000"}},
        ])
        with self.assertRaisesRegex(RuntimeError, "PCM 24 kHz"):
            request_agent_answer("test_key", "agent_example", b"ab", "context", lambda: True,
                                 request=lambda *_: json.dumps({"signed_url": self.signed_url}).encode(),
                                 connect=lambda *_: connection)
        self.assertEqual(connection.sent, [{"type": "conversation_initiation_client_data"}])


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

    def test_waits_for_the_speaker_while_the_microphone_is_open(self):
        playback = VoicePlayback(self.directory, "default", 2.5)
        playback.set_microphone_open(True)
        playback.play("refocus")

        command = self.popen.call_args.args[0]
        self.assertEqual((command[0], command[3], command[4]), ("sh", "2.5", "aplay"))
        self.assertTrue(playback.playing())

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


class WakeOnlyTest(unittest.TestCase):
    @patch("clio.server.voice_questions.wait_for_wake_word", return_value=b"")
    @patch("clio.server.voice_questions.Recorder")
    def test_without_elevenlabs_the_wake_word_starts_nothing(self, recorder, _):
        questions = VoiceQuestions.__new__(VoiceQuestions)  # ohne eigenen Thread
        questions._dashboard = Mock()
        questions._stopping = Mock()

        with patch("builtins.print"):
            self.assertIsNone(questions._hear("default", Mock(), None))

        questions._dashboard.begin_voice_question.assert_not_called()
        recorder.return_value.close.assert_called_once()


class AnswerTest(unittest.TestCase):
    def test_one_question_from_audio_to_playback(self):
        dashboard = Mock()
        dashboard.state.return_value = {
            "timer": {"phase": "focus", "remainingSeconds": 60},
            "stats": {"demo": True, "todaySeconds": 5, "weekSeconds": 5}}
        ask = Mock(return_value=VoiceAnswer(b"ab", "Frage", "Antwort"))

        previous = answer_question(dashboard, b"\0\0", ask, (), lambda: True)

        self.assertIn('"focus_seconds_today": 0', ask.call_args.args[1])
        dashboard.speak_voice_answer.assert_called_once_with(b"ab")
        dashboard.end_voice_question.assert_called_once_with(False)
        self.assertEqual((previous.question, previous.answer), ("Frage", "Antwort"))

    def test_conversation_listens_after_playback_and_retains_context_until_silence(self):
        questions = VoiceQuestions.__new__(VoiceQuestions)
        questions._dashboard = dashboard = Mock()
        questions._allowed = lambda: True
        questions._listening = lambda: True
        dashboard.state.return_value = {
            "timer": {"phase": "idle", "remainingSeconds": 0},
            "stats": {"demo": False, "todaySeconds": 60, "weekSeconds": 60},
        }
        audio = [b"cd", b"ef", b""]

        def listen(mic, wake, recognizer):
            self.assertEqual(dashboard.speak_voice_answer.call_count, 4 - len(audio))
            self.assertIsNone(wake)
            return audio.pop(0)

        questions._hear = Mock(side_effect=listen)
        ask = Mock(side_effect=[VoiceAnswer(b"12", "First question", "First answer"),
                                VoiceAnswer(b"34", "Second question", "Second answer"),
                                VoiceAnswer(b"56", "Third question", "Third answer")])
        questions._conversation("default", Mock(), b"ab", ask)

        self.assertEqual([call.args[0] for call in ask.call_args_list], [b"ab", b"cd", b"ef"])
        self.assertNotIn("Earlier dialogue", ask.call_args_list[0].args[1])
        self.assertIn("First answer", ask.call_args_list[1].args[1])
        self.assertIn("First answer", ask.call_args_list[2].args[1])
        self.assertIn("Second answer", ask.call_args_list[2].args[1])
        self.assertEqual(dashboard.end_voice_question.call_count, 4)

    @patch("clio.server.voice_questions.record_question", return_value=b"")
    @patch("clio.server.voice_questions.Recorder")
    def test_follow_up_passes_the_eight_second_window_and_closes_the_mic(self, recorder, record):
        questions = VoiceQuestions.__new__(VoiceQuestions)
        questions._dashboard = Mock()
        recognizer = Mock()

        self.assertEqual(questions._hear("default", None, recognizer), b"")

        questions._dashboard.begin_voice_question.assert_called_once_with(follow_up=True)
        self.assertEqual(record.call_args.kwargs["wait_seconds"], 8)
        recorder.return_value.close.assert_called_once()
        questions._dashboard.set_microphone_open.assert_called_with(False)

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
