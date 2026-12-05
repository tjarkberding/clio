"""Wiedergabe von Audiodateien im Hintergrund, am Pi über den Bluetooth-Lautsprecher."""

import subprocess
from collections.abc import Sequence

# ALSA-Ausgabe von BlueALSA: der zuletzt verbundene Bluetooth-Lautsprecher.
BLUETOOTH_DEVICE = "bluealsa"
# So lange darf das Abbrechen die Erkennung höchstens aufhalten.
STOP_SECONDS = 0.2


def aplay_command(device: str = BLUETOOTH_DEVICE) -> tuple[str, ...]:
    """Befehl, der eine WAV-Datei auf der ALSA-Ausgabe device abspielt."""
    return ("aplay", "--quiet", f"--device={device}")


class Speaker:
    """Spielt Dateien mit dem Programm command in einem eigenen Prozess.

    So wartet die Erkennung nie auf den Lautsprecher. Fehler des Programms
    (etwa kein verbundener Lautsprecher) erscheinen in der Konsole.
    """

    def __init__(self, command: Sequence[str], report=lambda line: print(line, flush=True)):
        self._command = tuple(command)
        self._report = report
        self._process: subprocess.Popen | None = None

    @property
    def playing(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def play(self, file) -> None:
        self.stop()
        try:
            self._process = subprocess.Popen([*self._command, str(file)])
        except OSError as error:
            self._report(f"Keine Ansage: {self._command[0]} lässt sich nicht starten ({error})")

    def stop(self) -> None:
        if self.playing:
            self._process.terminate()
            try:
                self._process.wait(timeout=STOP_SECONDS)
            except subprocess.TimeoutExpired:
                self._process.kill()
        self._process = None

    def __enter__(self) -> "Speaker":
        return self

    def __exit__(self, *exception) -> None:
        self.stop()
