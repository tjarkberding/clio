"""Der Button (GPIO) und das Mikrofon (arecord) für Push-to-Talk. Nur unter Linux.

PushToTalkInput kennt nur die beiden Schnittstellen und läuft ohne Hardware.
"""

import os
import select
import subprocess
import time

DEBOUNCE = 0.03
POLL_INTERVAL = 0.01
CAPTURE_LIMIT = 15.0
SAMPLE_RATE = 24000
SAMPLE_BYTES = 2
MINIMUM_BYTES = SAMPLE_RATE * SAMPLE_BYTES // 4
MAXIMUM_BYTES = int(SAMPLE_RATE * SAMPLE_BYTES * CAPTURE_LIMIT)


class GpioButton:
    """Ein Taster zwischen GPIO und Masse, mit internem Pull-up."""

    def __init__(self, chip: str, pin: int):
        import gpiod  # nur auf dem Pi installiert
        from gpiod.line import Bias, Direction, Edge, Value

        self._pin = pin
        self._active = Value.ACTIVE
        self._release = gpiod.EdgeEvent.Type.FALLING_EDGE
        settings = gpiod.LineSettings(direction=Direction.INPUT, bias=Bias.PULL_UP,
                                      edge_detection=Edge.BOTH, active_low=True)
        self._request = gpiod.request_lines(chip, consumer="clio-push-to-talk",
                                            config={pin: settings})

    def pressed(self) -> bool:
        return self._request.get_value(self._pin) == self._active

    def edges(self, timeout: float = 0.0) -> tuple[bool, bool]:
        """Wartet höchstens timeout: (hat sich etwas geändert, wurde losgelassen)."""
        if not self._request.wait_edge_events(timeout):
            return False, False
        events = self._request.read_edge_events()
        return bool(events), any(event.event_type == self._release for event in events)

    def close(self) -> None:
        self._request.release()


class Recorder:
    """Eine Aufnahme mit arecord, rohes PCM16LE, mono, 24 kHz."""

    def __init__(self, microphone: str):
        self._process = subprocess.Popen(
            ["arecord", "--quiet", f"--device={microphone}", "--file-type=raw",
             "--format=S16_LE", f"--rate={SAMPLE_RATE}", "--channels=1",
             f"--duration={int(CAPTURE_LIMIT)}", "--period-time=20000"],
            stdout=subprocess.PIPE, bufsize=0)

    def read(self, timeout: float) -> bytes | None:
        """None: noch nichts da; leer: arecord hat die Aufnahme geschlossen."""
        if not select.select([self._process.stdout], [], [], timeout)[0]:
            return None
        return os.read(self._process.stdout.fileno(), 4096)

    def close(self) -> None:
        self._process.terminate()
        try:
            self._process.wait(0.1)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()
        self._process.stdout.close()


class PushToTalkInput:
    """Nacheinander aus einem Thread: wait_for_press, dann record.

    Vor jedem Druck muss der Button stabil losgelassen gewesen sein.
    """

    def __init__(self, button, open_recorder, clock=time.monotonic):
        self._button = button
        self._open_recorder = open_recorder
        self._clock = clock
        self._press_ready = False

    def wait_for_press(self, running) -> bool:
        self._press_ready = False
        armed = False
        held = self._button.pressed()
        stable_since = self._clock()
        while running():
            down = self._button.pressed()
            now = self._clock()
            if down != held:
                held, stable_since = down, now
            if now - stable_since >= DEBOUNCE:
                if not held:
                    armed = True
                elif armed:
                    self._press_ready = True
                    return True
            if self._button.edges(POLL_INTERVAL)[0]:
                stable_since = self._clock()
        return False

    def record(self, allowed) -> bytes:
        """Nimmt bis zum Loslassen auf, höchstens 15 s, und liefert erst danach.

        Leer bei Abbruch oder weniger als 250 ms Ton.
        """
        ready, self._press_ready = self._press_ready, False
        if not ready or not allowed() or self._released():
            return b""
        pcm = self._capture(allowed)
        # Auch nach dem Zeitlimit schickt erst das Loslassen ab; das Mikrofon ist schon zu.
        if not pcm or not self._wait_for_release(allowed):
            return b""
        return pcm

    def _released(self) -> bool:
        return self._button.edges()[1] or not self._button.pressed()

    def _capture(self, allowed) -> bytes:
        recorder = self._open_recorder()
        try:
            deadline = self._clock() + CAPTURE_LIMIT
            pcm = bytearray()
            while self._clock() < deadline and len(pcm) < MAXIMUM_BYTES:
                if not allowed():
                    return b""
                # Die erste Flanke zum Loslassen beendet die Aufnahme, auch beim Prellen.
                if self._released():
                    break
                chunk = recorder.read(POLL_INTERVAL)
                if chunk is None:
                    continue
                if not chunk:
                    raise RuntimeError("arecord closed the microphone before the capture completed")
                pcm += chunk[:MAXIMUM_BYTES - len(pcm)]
        finally:
            recorder.close()
        if not allowed() or len(pcm) < MINIMUM_BYTES:
            return b""
        return bytes(pcm[:len(pcm) - len(pcm) % SAMPLE_BYTES])

    def _wait_for_release(self, allowed) -> bool:
        stable_since = self._clock()
        while allowed():
            changed = self._button.edges()[0]
            held = self._button.pressed()
            now = self._clock()
            if changed or held:
                stable_since = now
            if not held and now - stable_since >= DEBOUNCE:
                return allowed()
            if self._button.edges(POLL_INTERVAL)[0]:
                stable_since = self._clock()
        return False
