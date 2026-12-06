"""Gesprochene Fragen: auf „Hey Clio“ warten, an ElevenLabs schicken, Antwort abspielen."""

import json
import os
import re
import sys
import threading
import time
from concurrent.futures import Future
from contextlib import contextmanager
from dataclasses import dataclass

from .listening import (SAMPLE_RATE, START_SECONDS, STOP_GRAMMAR, Recorder, record_question,
                        stop_request_in_chunk, wait_for_stop_request, wait_for_wake_word, wake_grammar)
from .realtime_voice import request_agent_answer, request_voice_answer

FOLLOW_UP_SECONDS = 8.0
HISTORY_TURNS = 4
RETRY_SECONDS = 5
REALTIME_INSTRUCTIONS = (
    "You are Clio, a little desktop productivity cat. "
    "Answer the question directly in the user's language in one or two short sentences. "
    "Use a gentle, playful tone by default. When a persona is set, make the wording and delivery reflect it. "
    "The device plays a kitten sound before you speak. "
    "For questions about Clio's timer or productivity, use the device snapshot below. "
    "Convert seconds to minutes and seconds when helpful. Idle means no timer is running. "
    "You have read-only access to the snapshot and cannot change the timer or settings. "
)


@dataclass(frozen=True)
class VoiceConfig:
    model: str  # Ordner des Vosk-Modells
    microphone: str
    api_key_file: str
    voice: str
    agent_id: str = ""
    duplex: bool = False
    german_stop_model: str = ""


@dataclass(frozen=True)
class PreviousTurn:
    question: str
    answer: str


@dataclass(frozen=True)
class AnswerContext:
    snapshot: str
    persona: str


def read_api_key(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as file:
            line = file.readline(1024)
    except (OSError, UnicodeDecodeError):
        line = ""
    if not line or (len(line) == 1024 and not line.endswith("\n")):
        raise RuntimeError("Could not read the ElevenLabs API key file.")
    key = line.strip(" \t\r\n")
    if not key:
        raise RuntimeError("The ElevenLabs API key file is empty.")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
        raise RuntimeError("The ElevenLabs API key file must contain only the key.")
    return key


def answer_context(dashboard, history: tuple[PreviousTurn, ...]) -> AnswerContext:
    state = dashboard.state(int(time.time()))
    timer, stats = state["timer"], state["stats"]
    demo = stats["demo"]
    context = {
        "phase": timer["phase"],
        "round": timer["round"],
        "remaining_seconds": timer["remainingSeconds"],
        "timer_total_seconds": timer["totalSeconds"],
        "focus_seconds_this_block": timer["learningSeconds"],
        "focus_seconds_today": 0 if demo else stats["todaySeconds"],
        "focus_seconds_this_week": 0 if demo else stats["weekSeconds"],
        "sessions_this_week": 0 if demo else stats["sessions"],
        "focus_seconds_by_day_this_week": {
            day["date"]: 0 if demo else day["seconds"] for day in stats["days"]},
        "today": stats.get("todayDate"),
    }
    snapshot = ("focus_seconds_this_block is the time the user was present in the current "
                "focus block; null means it is not being measured.\n"
                "Clio snapshot when the question ended: " + json.dumps(context))
    persona = state["settings"]["persona"]
    if history:
        dialogue = [{"question": turn.question, "answer": turn.answer} for turn in history]
        snapshot += "\nEarlier dialogue for context only: " + json.dumps(dialogue)
    return AnswerContext(snapshot, persona)


class VoiceQuestions:
    """Hört in einem eigenen Thread zu, bis close().

    Ohne Datei mit API-Key folgt auf das Weckwort nichts außer einer Zeile im Log.

    Das Mikrofon ist zu, solange der Lautsprecher spielt: Ein Bluetooth-Lautsprecher
    schaltet dann vom Telefon- in den normalen Wiedergabemodus.
    """

    def __init__(self, dashboard, config: VoiceConfig):
        self._dashboard = dashboard
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(config,), daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stopping.set()
        self._dashboard.cancel_voice_question()
        self._thread.join(timeout=10)

    def _running(self) -> bool:
        return not self._stopping.is_set()

    def _listening(self) -> bool:
        return self._running() and self._dashboard.may_listen()

    def _allowed(self) -> bool:
        return self._running() and self._dashboard.voice_question_allowed()

    def _run(self, config: VoiceConfig) -> None:
        try:
            self._dashboard.set_voice_question_status("starting")
            key = None
            if os.path.exists(config.api_key_file):
                key = read_api_key(config.api_key_file)
                import websockets  # noqa: F401  fehlt es, gleich "unavailable" melden
            import vosk

            vosk.SetLogLevel(-1)
            model = vosk.Model(config.model)
        except Exception as error:
            self._unavailable(error)
            return

        def wake_recognizer(phrase):
            recognizer = vosk.KaldiRecognizer(model, SAMPLE_RATE, json.dumps(wake_grammar(phrase)))
            recognizer.SetWords(True)
            return recognizer

        def ask(question, context, allowed):
            if config.agent_id:
                return request_agent_answer(key, config.agent_id, question, context.snapshot, allowed,
                                            persona=context.persona)
            instructions = REALTIME_INSTRUCTIONS
            if context.persona:
                instructions += "\nUse this persona for your wording and delivery only: " + json.dumps(context.persona)
            return request_voice_answer(key, config.voice, question, instructions + "\n" + context.snapshot, allowed)

        stop_recognizers = None
        if key and config.duplex:
            stop_models = [model]
            if os.path.isdir(config.german_stop_model):
                try:
                    stop_models.append(vosk.Model(config.german_stop_model))
                except Exception as error:
                    print(f"Clio's German stop commands are unavailable: {error}", file=sys.stderr, flush=True)
            def stop_recognizers():
                focused = vosk.KaldiRecognizer(model, SAMPLE_RATE, json.dumps(STOP_GRAMMAR))
                focused.SetWords(True)
                focused.SetPartialWords(True)
                return (focused, *(vosk.KaldiRecognizer(m, SAMPLE_RATE) for m in stop_models))

        failing = False
        idle = "ready" if key else "wakeOnly"
        speech_recognizer = (lambda: vosk.KaldiRecognizer(model, SAMPLE_RATE)) if key else None
        self._dashboard.set_voice_question_status(idle)
        while self._running():
            if not self._dashboard.may_listen():
                self._stopping.wait(0.1)
                continue
            try:
                self._conversation(config.microphone, wake_recognizer, speech_recognizer, ask,
                                   stop_recognizers=stop_recognizers)
                if failing:
                    failing = False
                    self._dashboard.set_voice_question_status(idle)
            except Exception as error:
                # Etwa ein ausgeschalteter Lautsprecher: später erneut versuchen.
                if not failing:
                    self._unavailable(error)
                failing = True
                self._stopping.wait(RETRY_SECONDS)
                continue

    def _conversation(self, microphone, wake_recognizer, speech_recognizer, ask, *, stop_recognizers=None) -> None:
        history: tuple[PreviousTurn, ...] = ()
        follow_up = False
        while self._listening():
            result = self._turn(microphone, wake_recognizer, speech_recognizer, ask, history, follow_up,
                                stop_recognizers=stop_recognizers)
            if result is None:
                return
            answer, history = result
            if answer.question_text or answer.answer_text:
                history = (*history, PreviousTurn(answer.question_text, answer.answer_text))[-HISTORY_TURNS:]
            follow_up = True

    @contextmanager
    def _microphone(self, microphone, *, echo_cancelled=False):
        recorder = Recorder(microphone, echo_cancelled=echo_cancelled)
        self._dashboard.set_microphone_open(True)
        try:
            yield recorder.read
        finally:
            try:
                recorder.close()
            finally:
                self._dashboard.set_microphone_open(False)

    def _turn(self, microphone, wake_recognizer, speech_recognizer, ask, history, follow_up, *, stop_recognizers=None):
        started = failed = False
        try:
            with self._microphone(microphone, echo_cancelled=stop_recognizers is not None) as read:
                phrase = self._dashboard.wake_phrase()
                tail = b"" if follow_up else wait_for_wake_word(
                    read, wake_recognizer(phrase),
                    lambda: self._listening() and self._dashboard.wake_phrase() == phrase, phrase)
                if tail is None:
                    return None
                if not follow_up:
                    print(f"Clio heard “{phrase}”.", flush=True)
                if not speech_recognizer or not self._dashboard.begin_voice_question(follow_up=follow_up):
                    return None
                started = True
                wait = FOLLOW_UP_SECONDS if follow_up else START_SECONDS
                while True:
                    question = record_question(read, speech_recognizer(), self._allowed, tail, wait_seconds=wait)
                    if not question or not self._allowed():
                        return None
                    self._dashboard.set_voice_question_status("thinking")
                    stop_listeners = stop_recognizers() if stop_recognizers is not None else ()
                    answer, tail = self._wait_for_answer(read, wake_recognizer, ask, question,
                                                         answer_context(self._dashboard, history), stop_listeners)
                    if tail is None:
                        break
                    print("Clio heard the wake phrase and replaced the pending question.", flush=True)
                    self._dashboard.set_voice_question_status("listening")
                    history = ()
                    wait = START_SECONDS
                if answer is not None and stop_listeners and self._allowed():
                    self._speak_interruptibly(read, answer, stop_listeners)
            if answer is None or not self._allowed():
                return None
            if stop_recognizers is None:
                self._dashboard.speak_voice_answer(answer.pcm, text=answer.answer_text)
            if self._allowed():
                return answer, history
        except Exception as error:
            if not started:
                raise
            failed = self._allowed()
            if failed:
                print(f"Clio voice question failed: {error}", file=sys.stderr, flush=True)
        finally:
            if started:
                self._dashboard.end_voice_question(failed)

    def _speak_interruptibly(self, read, answer, recognizers) -> None:
        playback = Future()

        def play():
            try:
                playback.set_result(self._dashboard.speak_voice_answer(answer.pcm, text=answer.answer_text, duplex=True))
            except Exception as error:
                playback.set_exception(error)

        threading.Thread(target=play, daemon=True).start()
        try:
            if wait_for_stop_request(read, recognizers, lambda: self._allowed() and not playback.done()):
                self._stop_on_request()
        except Exception:
            self._dashboard.cancel_voice_question()
            playback.result()
            raise
        playback.result()

    def _stop_on_request(self) -> None:
        self._dashboard.cancel_voice_question()
        print("Clio stopped on request.", flush=True)

    def _wait_for_answer(self, read, wake_recognizer, ask, question, context, stop_listeners=()):
        """Replies have no side effects until this thread has finished listening for a restart."""
        reply = Future()
        cancelled = threading.Event()

        def fetch():
            try:
                reply.set_result(ask(question, context, lambda: not cancelled.is_set() and self._allowed()))
            except Exception as error:
                reply.set_exception(error)

        def watch_stop():
            chunk = read()
            if chunk and stop_request_in_chunk(chunk, stop_listeners):
                self._stop_on_request()
            return chunk

        phrase = self._dashboard.wake_phrase()
        recognizer = wake_recognizer(phrase)
        threading.Thread(target=fetch, daemon=True).start()
        try:
            reader = watch_stop if stop_listeners else read
            tail = wait_for_wake_word(reader, recognizer, self._allowed, phrase, reply_ready=reply.done)
            if not self._allowed():
                return None, None
            if tail is not None:
                return None, tail
            return reply.result(), None
        finally:
            cancelled.set()

    def _unavailable(self, error) -> None:
        if self._running():
            self._dashboard.set_voice_question_status("unavailable")
            print(f"Clio voice questions are unavailable: {error}", file=sys.stderr, flush=True)
