"""Spielt Ansagen und Antworten mit aplay auf dem Lautsprecher."""

import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path

ANSWER_RATE = 24000
ANSWER_TIMEOUT = 40.0
STOP_TIMEOUT = 0.25


class VoicePlayback:
    """Höchstens eine Wiedergabe zur Zeit; eine Frage hat Vorrang vor Ansagen.

    Ohne device ist alles ohne Wirkung. Thread-sicher.
    """

    def __init__(self, audio_directory, device: str | None):
        self._directory = Path(audio_directory)
        self._device = device
        self._lock = threading.Lock()
        self._player: subprocess.Popen | None = None
        self._question = False
        self._cancelled = False

    @property
    def enabled(self) -> bool:
        return self._device is not None

    def play(self, cue: str) -> None:
        if not self.enabled:
            return
        with self._lock:
            if not self._question and not self._playing():
                self._start(self._directory / f"{cue}.wav")

    def stop_reminder(self) -> None:
        with self._lock:
            if not self._question:
                self._stop()

    def begin_question(self) -> bool:
        if not self.enabled:
            return False
        with self._lock:
            if self._question:
                return False
            self._stop()
            if self._player:
                try:
                    self._player.wait(STOP_TIMEOUT)
                except subprocess.TimeoutExpired:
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

    def _start(self, file: Path, answer=None) -> bool:
        if not file.is_file():
            print(f"Clio voice clip is unavailable: {file}", file=sys.stderr, flush=True)
            return False
        command = ["aplay", "-q", "-D", self._device, "--", str(file)]
        try:
            self._player = subprocess.Popen(command + (["-"] if answer else []), stdin=answer)
        except OSError as error:
            print(f"Clio could not start aplay: {error}", file=sys.stderr, flush=True)
            return False
        return True
