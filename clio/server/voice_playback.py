"""Spielt Ansagen und Antworten mit aplay auf dem Lautsprecher."""

import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import wave
from array import array
from pathlib import Path
from uuid import uuid4
from statistics import median

ANSWER_RATE = 24000
ANSWER_TIMEOUT = 40.0
STOP_TIMEOUT = 0.25
EXPRESSION_SECONDS = 1.1
ECHO_CANCELLED_SPEAKER = "clio_echo_sink"
_GENTLE_WORDS = re.compile(r"\b(i.m sorry|take your time|that.s hard|tut mir leid|lass dir zeit)\b", re.I)
_BRIGHT_WORDS = re.compile(r"\b(great job|well done|fantastic|wonderful|wunderbar|gut gemacht)\b", re.I)


def speech_expressions(pcm: bytes, text: str) -> tuple[str, ...]:
    samples = array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    window = int(ANSWER_RATE * EXPRESSION_SECONDS)
    levels = []
    for offset in range(0, len(samples), window):
        chunk = samples[offset:offset + window]
        levels.append((sum(sample * sample for sample in chunk) / len(chunk)) ** 0.5)
    reference = median(level for level in levels if level >= 400) if any(level >= 400 for level in levels) else 400
    gentle = bool(_GENTLE_WORDS.search(text))
    bright = "!" in text or bool(_BRIGHT_WORDS.search(text))
    return tuple("gentle" if level < 0.64 * reference or (gentle and level < 1.2 * reference)
                 else "bright" if level > 1.3 * reference or (bright and level >= 0.9 * reference)
                 else "neutral" for level in levels)


def _clip_duration(path: Path) -> float:
    try:
        with wave.open(str(path), "rb") as clip:
            return clip.getnframes() / clip.getframerate()
    except (OSError, EOFError, wave.Error):
        return 0


class VoicePlayback:
    """Höchstens eine Wiedergabe zur Zeit; eine Frage hat Vorrang vor Ansagen.

    Ohne device ist alles ohne Wirkung. Thread-sicher.

    switch_seconds: so lange nach dem Schließen des Mikrofons wartet die Wiedergabe,
    damit ein Bluetooth-Lautsprecher aus dem Telefonmodus zurück ist.
    """

    def __init__(self, audio_directory, device: str | None, switch_seconds: float = 0.0, *,
                 clip_path=None, duplex=False):
        self._clip_path = clip_path or (lambda clip: Path(audio_directory) / f"{clip}.wav")
        self._device = device
        self._switch_seconds = switch_seconds
        self._duplex = duplex
        self._microphone_open = False
        self._microphone_closed = float("-inf")
        self._lock = threading.Lock()
        self._player: subprocess.Popen | None = None
        self._preview_id: str | None = None
        self._question = False
        self._cancelled = False
        self._expressions: tuple[str, ...] = ()
        self._answer_started = 0.0

    @property
    def enabled(self) -> bool:
        return self._device is not None

    def playing(self) -> bool:
        with self._lock:
            return self._playing()

    def asking(self) -> bool:
        """Ob gerade eine gesprochene Frage läuft."""
        with self._lock:
            return self._question

    def set_microphone_open(self, is_open: bool) -> None:
        with self._lock:
            if self._microphone_open and not is_open:
                self._microphone_closed = time.monotonic()
            self._microphone_open = is_open

    def play(self, cue: str) -> bool:
        """Accept a reminder unless another reminder or voice question is active."""
        if not self.enabled:
            return True
        with self._lock:
            if self._question or self._playing():
                return False
            self._start(self._clip_path(cue), duplex=self._duplex)
            return True

    def stop_reminder(self) -> None:
        """Beendet die Ansage; danach kann sofort die nächste beginnen."""
        with self._lock:
            if not self._question and self._preview_id is None:
                self._stop()
                self._wait_for_stop()

    def play_preview(self, audio: bytes) -> str | None:
        if not self.enabled:
            return None
        with tempfile.TemporaryFile() as preview:
            preview.write(audio)
            preview.seek(0)
            with self._lock:
                if self._question or self._playing():
                    return None
                if not self._start(None, preview, duplex=self._duplex):
                    return None
                self._preview_id = uuid4().hex
                return self._preview_id

    def preview_id(self) -> str | None:
        with self._lock:
            return self._preview_id if self._playing() else None

    def stop_preview(self, preview_id: str | None = None) -> None:
        with self._lock:
            if self._preview_id and (preview_id is None or preview_id == self._preview_id):
                self._stop()
                if self._player is not None:
                    try:
                        self._player.wait(STOP_TIMEOUT)
                    except subprocess.TimeoutExpired:
                        self._player.kill()
                        self._player.wait()
                    self._player = None
                self._preview_id = None

    def begin_question(self) -> bool:
        if not self.enabled:
            return False
        with self._lock:
            if self._question:
                return False
            self._stop()
            if not self._wait_for_stop():
                return False
            self._question, self._cancelled = True, False
            return True

    def question_allowed(self) -> bool:
        with self._lock:
            return self._question and not self._cancelled

    def speak_answer(self, pcm: bytes, *, text="", duplex=False) -> None:
        """Miaut und spricht die Antwort (PCM, 16 Bit, mono, 24 kHz); kehrt am Ende zurück."""
        if not self.enabled or not pcm:
            return
        expressions = speech_expressions(pcm, text)
        meow = self._clip_path("meow")
        meow_seconds = _clip_duration(meow)
        with tempfile.TemporaryFile() as answer:
            with wave.open(answer, "wb") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(ANSWER_RATE)
                out.writeframes(pcm)
            answer.seek(0)
            with self._lock:
                if not self._question or self._cancelled:
                    return
                # aplay liest nach dem Miauen die Antwort von der Standardeingabe.
                delay = 0 if duplex else self._switch_delay()
                if not self._start(meow, answer, duplex=duplex):
                    raise RuntimeError("Could not start Clio's answer playback.")
                player = self._player
                self._expressions = expressions
                self._answer_started = time.monotonic() + delay + meow_seconds
            try:
                result = player.wait(ANSWER_TIMEOUT)
            except subprocess.TimeoutExpired:
                player.kill()
                raise RuntimeError("Clio's answer playback timed out.") from None
            with self._lock:
                if not self._cancelled and result != 0:
                    raise RuntimeError("The speaker could not play Clio's answer.")

    def cancel_question(self) -> None:
        with self._lock:
            if self._question:
                self._cancelled = True
                self._stop()

    def end_question(self) -> None:
        with self._lock:
            self._question = False
            self._expressions = ()

    def speaking_expression(self) -> str:
        with self._lock:
            elapsed = time.monotonic() - self._answer_started
            if self._cancelled or not self._expressions or elapsed < 0:
                return "neutral"
            return self._expressions[min(len(self._expressions) - 1, int(elapsed / EXPRESSION_SECONDS))]

    def close(self) -> None:
        with self._lock:
            if self._playing():
                self._player.kill()
                self._player.wait()

    def _playing(self) -> bool:
        if self._player and self._player.poll() is not None:
            self._player = None
            self._preview_id = None
        return self._player is not None

    def _stop(self) -> None:
        if self._playing():
            self._player.terminate()

    def _wait_for_stop(self) -> bool:
        if self._player:
            try:
                self._player.wait(STOP_TIMEOUT)
            except subprocess.TimeoutExpired:
                return False
            self._player = None
            self._preview_id = None
        return True

    def _start(self, file: Path | None, answer=None, *, duplex=False) -> bool:
        if file is not None and not file.is_file():
            print(f"Clio voice clip is unavailable: {file}", file=sys.stderr, flush=True)
            return False
        device = "pipewire" if duplex else self._device
        inputs = [str(file)] if file is not None else []
        if answer is not None:
            inputs.append("-")
        command = ["aplay", "-q", "-D", device, "--", *inputs]
        options = {}
        if duplex:
            command.insert(2, "--buffer-time=80000")
            options["env"] = {**os.environ, "PIPEWIRE_NODE": ECHO_CANCELLED_SPEAKER}
        delay = 0 if duplex else self._switch_delay()
        if delay:
            # Gilt ab sofort als Wiedergabe, damit der Zuhörer das Mikrofon schließt.
            command = ["sh", "-c", 'sleep "$0" && exec "$@"', f"{delay:.1f}"] + command
        try:
            self._player = subprocess.Popen(command, stdin=answer, **options)
        except OSError as error:
            print(f"Clio could not start aplay: {error}", file=sys.stderr, flush=True)
            return False
        return True

    def _switch_delay(self) -> float:
        if self._microphone_open:
            return self._switch_seconds
        since = time.monotonic() - self._microphone_closed
        return round(max(0.0, self._switch_seconds - since), 1)
