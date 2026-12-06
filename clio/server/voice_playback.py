"""Spielt Ansagen und Antworten mit aplay auf dem Lautsprecher."""

import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

ANSWER_RATE = 24000
ANSWER_TIMEOUT = 40.0
STOP_TIMEOUT = 0.25


class VoicePlayback:
    """Höchstens eine Wiedergabe zur Zeit; eine Frage hat Vorrang vor Ansagen.

    Ohne device ist alles ohne Wirkung. Thread-sicher.

    switch_seconds: so lange nach dem Schließen des Mikrofons wartet die Wiedergabe,
    damit ein Bluetooth-Lautsprecher aus dem Telefonmodus zurück ist.
    """

    def __init__(self, audio_directory, device: str | None, switch_seconds: float = 0.0):
        self._directory = Path(audio_directory)
        self._device = device
        self._switch_seconds = switch_seconds
        self._microphone_open = False
        self._microphone_closed = float("-inf")
        self._lock = threading.Lock()
        self._player: subprocess.Popen | None = None
        self._question = False
        self._cancelled = False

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

    def play(self, cue: str) -> None:
        if not self.enabled:
            return
        with self._lock:
            if not self._question and not self._playing():
                self._start(self._directory / f"{cue}.wav")

    def stop_reminder(self) -> None:
        """Beendet die Ansage; danach kann sofort die nächste beginnen."""
        with self._lock:
            if not self._question:
                self._stop()
                self._wait_for_stop()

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

    def speak_answer(self, pcm: bytes) -> None:
        """Miaut und spricht die Antwort (PCM, 16 Bit, mono, 24 kHz); kehrt am Ende zurück."""
        if not self.enabled or not pcm:
            return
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
                if not self._start(self._directory / "meow.wav", answer):
                    raise RuntimeError("Could not start Clio's answer playback.")
                player = self._player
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

    def close(self) -> None:
        with self._lock:
            if self._playing():
                self._player.kill()
                self._player.wait()

    def _playing(self) -> bool:
        if self._player and self._player.poll() is not None:
            self._player = None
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
        return True

    def _start(self, file: Path, answer=None) -> bool:
        if not file.is_file():
            print(f"Clio voice clip is unavailable: {file}", file=sys.stderr, flush=True)
            return False
        command = ["aplay", "-q", "-D", self._device, "--", str(file)] + (["-"] if answer else [])
        delay = self._switch_delay()
        if delay:
            # Gilt ab sofort als Wiedergabe, damit der Zuhörer das Mikrofon schließt.
            command = ["sh", "-c", 'sleep "$0" && exec "$@"', f"{delay:.1f}"] + command
        try:
            self._player = subprocess.Popen(command, stdin=answer)
        except OSError as error:
            print(f"Clio could not start aplay: {error}", file=sys.stderr, flush=True)
            return False
        return True

    def _switch_delay(self) -> float:
        if self._microphone_open:
            return self._switch_seconds
        since = time.monotonic() - self._microphone_closed
        return round(max(0.0, self._switch_seconds - since), 1)
