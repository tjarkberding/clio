"""Sprachausgabe und gesprochene Fragen mit simuliertem Mikrofon, Erkenner, Netz und aplay."""

import base64
import json
import tempfile
import threading
import unittest
import wave
from array import array
from pathlib import Path
from unittest.mock import Mock, patch

from clio.server.listening import (is_stop_request, record_question, stop_request_in_chunk,
                                   wait_for_stop_request, wait_for_wake_word)
from clio.server.realtime_voice import VoiceAnswer, request_agent_answer, request_voice_answer
from clio.server.voice_playback import ANSWER_RATE, EXPRESSION_SECONDS, VoicePlayback, speech_expressions
from clio.server.voice_questions import PreviousTurn, VoiceQuestions, answer_context, read_api_key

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
    def hear(self, *words, count=4, phrase="hey clio"):
        left = iter([True] * count)
        return wait_for_wake_word(seconds(count), Recognizer({3: result(*words)}),
                                  lambda: next(left, False), phrase)

    def test_returns_the_audio_after_the_wake_word(self):
        tail = self.hear(("hey", 1.5, 1.0), ("clio", 2.0, 1.0))

        self.assertEqual(tail, b"\3" * SECOND)

    def test_listens_for_a_custom_phrase_of_any_length(self):
        self.assertEqual(self.hear(("whats", 1.5, 1.0), ("up", 1.8, 1.0), ("clio", 2.0, 1.0),
                                   phrase="whats up clio"), b"" * SECOND)
        self.assertEqual(self.hear(("listen", 2.0, 1.0), phrase="listen"), b"" * SECOND)
        self.assertIsNone(self.hear(("hey", 1.5, 1.0), ("clio", 2.0, 1.0), phrase="listen"))
        self.assertIsNone(self.hear(("whats", 1.5, 1.0), ("up", 2.0, 1.0), phrase="whats up clio"))

    def test_ignores_other_speech_and_unsure_matches(self):
        self.assertIsNone(self.hear(("[unk]", 1.0, 1.0), ("clio", 2.0, 1.0)))
        self.assertIsNone(self.hear(("hey", 1.0, 1.0), ("clio", 2.0, 0.5)))

    def test_finishes_a_wake_word_that_started_before_the_reply_was_ready(self):
        recognizer = Recognizer({2: result(("hey", 0.6, 1.0), ("clio", 1.6, 1.0))})
        recognizer.PartialResult = lambda: '{"partial":"hey"}'
        self.assertIsNotNone(wait_for_wake_word(seconds(2), recognizer, lambda: True,
                                               reply_ready=lambda: recognizer.fed >= 1))

    def test_does_not_wait_after_a_ready_reply_during_silence(self):
        read = Mock()
        self.assertIsNone(wait_for_wake_word(read, Recognizer(), lambda: True, reply_ready=lambda: True))
        read.assert_not_called()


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


class StopRequestTest(unittest.TestCase):
    def test_equivalent_stop_commands_are_recognized_locally(self):
        for phrase in ("Clio, shut up please", "Would you stop speaking?", "that's enough",
                       "No need to continue", "Hör auf zu reden", "Bitte sei leise", "das reicht jetzt"):
            self.assertTrue(is_stop_request(phrase, complete=False), phrase)
        self.assertTrue(is_stop_request("Stop", complete=True))
        self.assertFalse(is_stop_request("Stop", complete=False))
        for phrase in ("don't stop", "tell me about stop signs", "he said stop talking", "stop the timer"):
            self.assertFalse(is_stop_request(phrase, complete=True), phrase)

    def test_stop_request_from_routed_audio(self):
        recognizer = Recognizer({2: result(text="please be quiet")})
        self.assertTrue(wait_for_stop_request(seconds(2), [recognizer], lambda: True))

    def test_exact_focused_phrase_requires_confident_words(self):
        weak = Recognizer({1: result(("shut", 0.2, 0.25), ("up", 0.35, 1.0))})
        strong = Recognizer({1: result(("shut", 0.2, 0.92), ("up", 0.35, 0.9))})
        self.assertFalse(stop_request_in_chunk(b"ab", (weak,)))
        self.assertTrue(stop_request_in_chunk(b"ab", (strong,)))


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
                                     lambda: True, request=request, connect=connect,
                                     persona="A patient librarian with a dry wit")

        http = request.call_args.args[0]
        self.assertEqual(http.full_url, "https://api.elevenlabs.io/v1/convai/conversation/get-signed-url?agent_id=agent_example")
        self.assertEqual(http.get_header("Xi-api-key"), "test_key")
        self.assertEqual(connect.call_args.args[:2], (self.signed_url, None))
        self.assertEqual(connection.sent[:3], [
            {"type": "conversation_initiation_client_data",
             "dynamic_variables": {"clio_persona": "A patient librarian with a dry wit"}},
            {"type": "pong", "event_id": 6},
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
        self.assertEqual(connection.sent, [{"type": "conversation_initiation_client_data",
                                            "dynamic_variables": {"clio_persona": "Default desk cat"}}])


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

    def test_a_new_clip_follows_a_stopped_one_at_once(self):
        player = self.popen.return_value

        def ended(timeout):
            player.poll.return_value = -15

        player.wait.side_effect = ended
        self.playback.play("refocus")
        self.playback.stop_reminder()
        self.playback.play("meow")

        self.assertEqual(self.popen.call_count, 2)

    def test_waits_for_the_speaker_while_the_microphone_is_open(self):
        playback = VoicePlayback(self.directory, "default", 2.5)
        playback.set_microphone_open(True)
        playback.play("refocus")

        command = self.popen.call_args.args[0]
        self.assertEqual((command[0], command[3], command[4]), ("sh", "2.5", "aplay"))
        self.assertTrue(playback.playing())

    def test_duplex_reminders_play_immediately_with_the_microphone_open(self):
        playback = VoicePlayback(self.directory, "default", 2.5, duplex=True)
        playback.set_microphone_open(True)
        self.assertTrue(playback.play("refocus"))
        self.assertFalse(playback.play("refocus"))

        self.assertEqual(self.popen.call_args.args[0][:5], ["aplay", "-q", "--buffer-time=80000", "-D", "pipewire"])
        self.assertEqual(self.popen.call_args.kwargs["env"]["PIPEWIRE_NODE"], "clio_echo_sink")

    def test_speaker_preview_reads_the_selected_wav_and_stops_independently_of_reminders(self):
        def start(command, stdin):
            self.assertEqual(command[-1], "-")
            self.assertEqual(stdin.read(), b"preview wav")
            return self.popen.return_value

        self.popen.side_effect = start
        preview_id = self.playback.play_preview(b"preview wav")
        self.assertEqual(self.playback.preview_id(), preview_id)
        self.playback.stop_reminder()
        self.popen.return_value.terminate.assert_not_called()
        self.playback.stop_preview(preview_id)
        self.popen.return_value.terminate.assert_called_once()
        self.assertIsNone(self.playback.preview_id())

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

    def test_full_duplex_answer_targets_the_echo_cancelled_sink_without_waiting(self):
        self.playback.begin_question()
        self.playback.set_microphone_open(True)
        self.playback.speak_answer(b"ab" * 4, duplex=True)
        self.assertEqual(self.popen.call_args.args[0][:5], ["aplay", "-q", "--buffer-time=80000", "-D", "pipewire"])
        self.assertEqual(self.popen.call_args.kwargs["env"]["PIPEWIRE_NODE"], "clio_echo_sink")

    def test_speaking_expressions_follow_reply_energy_and_wording(self):
        window = int(ANSWER_RATE * EXPRESSION_SECONDS)
        pcm = b"".join((array("h", [level]) * window).tobytes() for level in (500, 1000, 2500))
        self.assertEqual(speech_expressions(pcm, "Here is how it works."), ("gentle", "neutral", "bright"))
        steady = (array("h", [1000]) * window).tobytes()
        self.assertEqual(speech_expressions(steady, "Great job!"), ("bright",))
        self.assertEqual(speech_expressions(steady, "Take your time."), ("gentle",))


class WakeOnlyTest(unittest.TestCase):
    @patch("clio.server.voice_questions.wait_for_wake_word", return_value=b"")
    @patch("clio.server.voice_questions.Recorder")
    def test_without_elevenlabs_the_wake_word_starts_nothing(self, recorder, _):
        questions = VoiceQuestions.__new__(VoiceQuestions)  # ohne eigenen Thread
        questions._dashboard = Mock()
        questions._stopping = Mock()

        with patch("builtins.print"):
            self.assertIsNone(questions._turn("default", Mock(), None, Mock(), (), False))

        questions._dashboard.begin_voice_question.assert_not_called()
        recorder.return_value.close.assert_called_once()


class AnswerTest(unittest.TestCase):
    def setUp(self):
        self.questions = VoiceQuestions.__new__(VoiceQuestions)
        self.questions._dashboard = self.dashboard = Mock()
        self.questions._stopping = threading.Event()
        self.dashboard.wake_phrase.return_value = "hey clio"
        self.dashboard.state.return_value = {
            "timer": {"phase": "idle", "remainingSeconds": 0, "totalSeconds": 0,
                      "round": 0, "learningSeconds": None},
            "stats": {"demo": False, "todaySeconds": 60, "weekSeconds": 60, "sessions": 0, "days": []},
            "settings": {"persona": ""},
        }

    @patch("clio.server.voice_questions.wait_for_wake_word", return_value=b"")
    @patch("clio.server.voice_questions.record_question")
    @patch("clio.server.voice_questions.Recorder")
    def test_conversation_listens_after_playback_and_retains_context_until_silence(self, recorder, record, wake):
        audio = [b"ab", b"cd", b"ef", b""]

        def listen(*args, **kwargs):
            self.assertEqual(self.dashboard.speak_voice_answer.call_count, 4 - len(audio))
            return audio.pop(0)

        record.side_effect = listen
        ask = Mock(side_effect=[VoiceAnswer(b"12", "First question", "First answer"),
                                VoiceAnswer(b"34", "Second question", "Second answer"),
                                VoiceAnswer(b"56", "Third question", "Third answer")])
        with patch.object(self.questions, "_wait_for_answer",
                          side_effect=lambda read, recognizer, fetch, question, context, stop_listeners:
                          (fetch(question, context, self.questions._allowed), None)):
            self.questions._conversation("default", Mock(), Mock(), ask)

        wake.assert_called_once()
        self.assertEqual([call.kwargs["wait_seconds"] for call in record.call_args_list], [5, 8, 8, 8])
        self.assertEqual([call.args[0] for call in ask.call_args_list], [b"ab", b"cd", b"ef"])
        self.assertNotIn("Earlier dialogue", ask.call_args_list[0].args[1].snapshot)
        self.assertIn("First answer", ask.call_args_list[1].args[1].snapshot)
        self.assertIn("First answer", ask.call_args_list[2].args[1].snapshot)
        self.assertIn("Second answer", ask.call_args_list[2].args[1].snapshot)
        self.assertEqual(self.dashboard.end_voice_question.call_count, 4)
        self.assertEqual(recorder.return_value.close.call_count, 4)

    @patch("clio.server.voice_questions.wait_for_wake_word")
    @patch("clio.server.voice_questions.record_question", side_effect=[b"old question", b"new question"])
    @patch("clio.server.voice_questions.Recorder")
    def test_wake_during_thinking_cancels_the_previous_request_and_plays_only_the_new_reply(self, recorder, record, wake):
        old_started, old_cancelled, new_done = threading.Event(), threading.Event(), threading.Event()
        requests = []

        def ask(question, context, allowed):
            requests.append((question, context))
            if question == b"old question":
                old_started.set()
                for _ in range(100):
                    if not allowed():
                        old_cancelled.set()
                        break
                    old_cancelled.wait(0.01)
                return VoiceAnswer(b"stale")
            new_done.set()
            return VoiceAnswer(b"reply", "New question", "New reply")

        def interrupt(read, recognizer, listening, phrase, *, reply_ready):
            if wake.call_count == 1:
                self.assertTrue(old_started.wait(1))
                self.assertFalse(reply_ready())
                return b"audio after second wake word"
            self.assertTrue(new_done.wait(1))
            return None

        wake.side_effect = interrupt
        self.dashboard.speak_voice_answer.side_effect = lambda *_, **__: recorder.return_value.close.assert_called_once()
        turn = self.questions._turn("default", Mock(), Mock(), ask, (PreviousTurn("prior", "history"),), True)

        self.assertEqual(turn, (VoiceAnswer(b"reply", "New question", "New reply"), ()))
        self.assertTrue(old_cancelled.wait(1))
        self.assertEqual(record.call_args_list[1].args[3], b"audio after second wake word")
        self.assertIn("prior", requests[0][1].snapshot)
        self.assertNotIn("prior", requests[1][1].snapshot)
        self.dashboard.speak_voice_answer.assert_called_once_with(b"reply", text="New reply")
        self.dashboard.end_voice_question.assert_called_once_with(False)
        self.assertEqual([c.args[0] for c in self.dashboard.set_voice_question_status.call_args_list],
                         ["thinking", "listening", "thinking"])
        recorder.return_value.close.assert_called_once()

    def test_stop_words_cancel_current_playback_without_a_spoken_acknowledgement(self):
        stopped = threading.Event()
        playing = threading.Event()

        def speak(*_, **__):
            playing.set()
            self.assertTrue(stopped.wait(1))

        def microphone():
            self.assertTrue(playing.wait(1))
            return bytes(4800)

        self.dashboard.speak_voice_answer.side_effect = speak
        self.dashboard.cancel_voice_question.side_effect = stopped.set
        recognizer = Recognizer({1: result(text="shut up")})
        self.questions._speak_interruptibly(microphone, VoiceAnswer(b"audio", "", "old speech"), (recognizer,))

        self.dashboard.cancel_voice_question.assert_called_once()
        self.dashboard.speak_voice_answer.assert_called_once_with(b"audio", text="old speech", duplex=True)

    def test_stop_words_during_loading_cancel_the_pending_request(self):
        started = threading.Event()
        cancelled = threading.Event()

        def fetch(question, context, allowed):
            started.set()
            for _ in range(100):
                if not allowed():
                    cancelled.set()
                    return VoiceAnswer(b"stale")
                cancelled.wait(0.01)

        def microphone():
            self.assertTrue(started.wait(1))
            return bytes(4800)

        def cancel():
            self.dashboard.voice_question_allowed.return_value = False

        self.dashboard.cancel_voice_question.side_effect = cancel
        recognizer = Recognizer({1: result(text="shut up")})
        self.assertEqual(self.questions._wait_for_answer(microphone, lambda _: Recognizer(), fetch,
                                                        b"question", "context", (recognizer,)), (None, None))
        self.assertTrue(cancelled.wait(1))
        self.dashboard.cancel_voice_question.assert_called_once()
        self.dashboard.speak_voice_answer.assert_not_called()

    def test_the_persona_goes_to_the_voice_as_style_guidance(self):
        dashboard = Mock()
        dashboard.state.return_value = {
            "timer": {"phase": "idle", "remainingSeconds": 0, "totalSeconds": 0,
                      "round": 0, "learningSeconds": None},
            "stats": {"demo": False, "todaySeconds": 0, "weekSeconds": 0, "sessions": 0, "days": []},
            "settings": {"persona": "cheeky \"cat\""}}

        context = answer_context(dashboard, ())

        self.assertEqual(context.persona, 'cheeky "cat"')
        self.assertNotIn('cheeky', context.snapshot)

    def test_the_snapshot_holds_the_block_round_sessions_and_days(self):
        dashboard = Mock()
        dashboard.state.return_value = {
            "timer": {"phase": "focus", "remainingSeconds": 60, "totalSeconds": 1500,
                      "round": 2, "learningSeconds": 840},
            "stats": {"demo": False, "todaySeconds": 900, "weekSeconds": 4000, "sessions": 5,
                      "days": [{"date": "2026-11-30", "seconds": 3100},
                               {"date": "2026-12-01", "seconds": 900}]},
            "settings": {"persona": ""}}

        text = answer_context(dashboard, ()).snapshot
        snapshot = json.loads(text.split("Clio snapshot when the question ended: ")[1])

        self.assertEqual(snapshot["focus_seconds_this_block"], 840)
        self.assertEqual(snapshot["timer_total_seconds"], 1500)
        self.assertEqual(snapshot["round"], 2)
        self.assertEqual(snapshot["sessions_this_week"], 5)
        self.assertEqual(snapshot["focus_seconds_by_day_this_week"],
                         {"2026-11-30": 3100, "2026-12-01": 900})

    def test_demo_numbers_stay_out_of_the_snapshot(self):
        dashboard = Mock()
        dashboard.state.return_value = {
            "timer": {"phase": "idle", "remainingSeconds": 0, "totalSeconds": 0,
                      "round": 0, "learningSeconds": None},
            "stats": {"demo": True, "todaySeconds": 5, "weekSeconds": 5, "sessions": 3,
                      "days": [{"date": "2026-11-30", "seconds": 5}]},
            "settings": {"persona": ""}}

        text = answer_context(dashboard, ()).snapshot
        snapshot = json.loads(text.split("Clio snapshot when the question ended: ")[1])

        self.assertIsNone(snapshot["focus_seconds_this_block"])
        self.assertEqual(snapshot["sessions_this_week"], 0)
        self.assertEqual(snapshot["focus_seconds_by_day_this_week"], {"2026-11-30": 0})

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
