"""Gesprochene Fragen: auf „Hey Clio“ warten, an ElevenLabs schicken, Antwort abspielen."""

import json
import os
import re
import sys
import threading
import time
from dataclasses import dataclass

from .listening import (SAMPLE_RATE, START_SECONDS, WAKE_GRAMMAR, Recorder, record_question,
                        wait_for_wake_word)
from .realtime_voice import request_agent_answer, request_voice_answer

FOLLOW_UP_SECONDS = 8.0
HISTORY_TURNS = 4
RETRY_SECONDS = 5
REALTIME_INSTRUCTIONS = (
    "You are Clio, a little desktop productivity cat. "
    "Answer the question directly in the user's language in one or two short sentences. "
    "Use a gentle, playful tone. The device plays a kitten sound before you speak. "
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


@dataclass(frozen=True)
class PreviousTurn:
    question: str
    answer: str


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


def answer_context(dashboard, history: tuple[PreviousTurn, ...]) -> str:
    state = dashboard.state(int(time.time()))
    timer, stats = state["timer"], state["stats"]
    context = {
        "phase": timer["phase"],
        "remaining_seconds": timer["remainingSeconds"],
        "focus_seconds_today": 0 if stats["demo"] else stats["todaySeconds"],
        "focus_seconds_this_week": 0 if stats["demo"] else stats["weekSeconds"],
    }
    snapshot = "Clio snapshot when the question ended: " + json.dumps(context)
    if history:
        dialogue = [{"question": turn.question, "answer": turn.answer} for turn in history]
        snapshot += "\nEarlier dialogue for context only: " + json.dumps(dialogue)
    return snapshot


def answer_question(dashboard, question: bytes, ask, history, allowed) -> PreviousTurn | None:
    """Beantwortet eine begonnene Frage; ask(question, context) holt die Antwort.

    Liefert den Wortwechsel, an den eine Nachfrage anknüpfen kann.
    """
    failed = False
    turn = None
    try:
        if question and allowed():
            dashboard.set_voice_question_status("thinking")
            answer = ask(question, answer_context(dashboard, history))
            if allowed():
                dashboard.speak_voice_answer(answer.pcm)
            if allowed():
                turn = PreviousTurn(answer.question_text, answer.answer_text)
    except Exception as error:
        failed = allowed()
        if failed:
            print(f"Clio voice question failed: {error}", file=sys.stderr, flush=True)
    dashboard.end_voice_question(failed)
    return turn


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

        def wake_recognizer():
            recognizer = vosk.KaldiRecognizer(model, SAMPLE_RATE, json.dumps(WAKE_GRAMMAR))
            recognizer.SetWords(True)
            return recognizer

        def ask(question, context):
            if config.agent_id:
                return request_agent_answer(key, config.agent_id, question, context, self._allowed)
            return request_voice_answer(key, config.voice, question, REALTIME_INSTRUCTIONS + context, self._allowed)

        failing = False
        idle = "ready" if key else "wakeOnly"
        self._dashboard.set_voice_question_status(idle)
        while self._running():
            if not self._dashboard.may_listen():
                self._stopping.wait(0.1)
                continue
            try:
                speech_recognizer = None
                if key:
                    speech_recognizer = lambda: vosk.KaldiRecognizer(model, SAMPLE_RATE)
                question = self._hear(config.microphone, wake_recognizer, speech_recognizer)
                if failing:
                    failing = False
                    if question is None:
                        self._dashboard.set_voice_question_status(idle)
                if question is not None:
                    self._conversation(config.microphone, speech_recognizer, question, ask)
            except Exception as error:
                # Etwa ein ausgeschalteter Lautsprecher: später erneut versuchen.
                if not failing:
                    self._unavailable(error)
                failing = True
                self._stopping.wait(RETRY_SECONDS)
                continue

    def _conversation(self, microphone, speech_recognizer, question: bytes, ask) -> None:
        history: tuple[PreviousTurn, ...] = ()
        while question is not None:
            turn = answer_question(self._dashboard, question, ask, history, self._allowed)
            if turn is None or not self._listening():
                return
            if turn.question or turn.answer:
                history = (*history, turn)[-HISTORY_TURNS:]
            question = self._hear(microphone, None, speech_recognizer)

    def _hear(self, microphone, wake_recognizer, speech_recognizer) -> bytes | None:
        """Eine Aufnahme lang. Ohne wake_recognizer wird direkt auf eine Nachfrage gewartet.

        Kein erkannter Satz liefert eine leere Aufnahme. None startet keine Frage.
        """
        recorder = Recorder(microphone)
        self._dashboard.set_microphone_open(True)
        try:
            follow_up = wake_recognizer is None
            tail = b""
            if not follow_up:
                tail = wait_for_wake_word(recorder.read, wake_recognizer(), self._listening)
                if tail is None:
                    return None
                print("Clio heard “Hey Clio”.", flush=True)
            if not speech_recognizer or not self._dashboard.begin_voice_question(follow_up=follow_up):
                return None
            try:
                wait = FOLLOW_UP_SECONDS if follow_up else START_SECONDS
                return record_question(recorder.read, speech_recognizer(), self._allowed, tail, wait_seconds=wait)
            except Exception:
                self._dashboard.end_voice_question(True)
                raise
        finally:
            recorder.close()
            self._dashboard.set_microphone_open(False)

    def _unavailable(self, error) -> None:
        if self._running():
            self._dashboard.set_voice_question_status("unavailable")
            print(f"Clio voice questions are unavailable: {error}", file=sys.stderr, flush=True)
