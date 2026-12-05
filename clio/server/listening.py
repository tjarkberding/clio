"""Dauerhaftes Zuhören: auf „Hey Clio“ warten und die Frage danach aufnehmen.

Das Weckwort erkennt Vosk auf dem Gerät. Die Funktionen kennen nur ein read()
und einen Erkenner und laufen ohne Hardware und ohne Vosk.
Ton ist PCM mit 16 Bit, little-endian, mono, 24 kHz.
"""

import json
import os
import select
import subprocess

SAMPLE_RATE = 24000
BYTES_PER_SECOND = SAMPLE_RATE * 2
POLL_INTERVAL = 0.1
DEFAULT_WAKE_PHRASE = "hey clio"
WAKE_CONFIDENCE = 0.8
KEPT_BYTES = 20 * BYTES_PER_SECOND  # so weit zurück kann eine Frage nach dem Weckwort beginnen
QUESTION_LIMIT = 15 * BYTES_PER_SECOND
START_LIMIT = 5 * BYTES_PER_SECOND  # ohne ein Wort bis dahin kommt keine Frage mehr


def wake_grammar(phrase: str) -> tuple[str, str]:
    """Die Wortliste des Weckwort-Erkenners; [unk] fängt alles andere auf."""
    return phrase, "[unk]"


class Recorder:
    """Eine laufende Aufnahme mit arecord. Nur unter Linux."""

    def __init__(self, microphone: str):
        self._process = subprocess.Popen(
            ["arecord", "--quiet", f"--device={microphone}", "--file-type=raw",
             "--format=S16_LE", f"--rate={SAMPLE_RATE}", "--channels=1"],
            stdout=subprocess.PIPE, bufsize=0)
        self._rest = b""

    def read(self) -> bytes:
        """Ganze Samples; leer, wenn gerade nichts da ist."""
        if not select.select([self._process.stdout], [], [], POLL_INTERVAL)[0]:
            return b""
        data = os.read(self._process.stdout.fileno(), 8192)
        if not data:
            raise RuntimeError("arecord closed the microphone")
        data = self._rest + data
        whole = len(data) - len(data) % 2
        self._rest = data[whole:]
        return data[:whole]

    def close(self) -> None:
        self._process.terminate()
        try:
            self._process.wait(0.5)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()
        self._process.stdout.close()


def wait_for_wake_word(read, recognizer, listening, phrase=DEFAULT_WAKE_PHRASE) -> bytes | None:
    """Wartet, solange listening() gilt, auf das Weckwort phrase.

    recognizer: neuer Vosk-Erkenner mit wake_grammar(phrase) und SetWords(True).
    Liefert den Ton, der nach dem Weckwort schon da ist: bei einer in einem Atemzug
    gesprochenen Frage ihr Anfang. None, wenn listening() vorher False wird.
    """
    wanted = phrase.split()
    kept = bytearray()
    dropped = 0
    while listening():
        chunk = read()
        if not chunk:
            continue
        kept += chunk
        if recognizer.AcceptWaveform(chunk):
            words = json.loads(recognizer.Result()).get("result", [])
            for start in range(len(words) - len(wanted) + 1):
                heard = words[start:start + len(wanted)]
                if ([word["word"] for word in heard] == wanted
                        and min(word["conf"] for word in heard) >= WAKE_CONFIDENCE):
                    # Vosk zählt die Zeiten ab Beginn des Erkenners.
                    end = int(heard[-1]["end"] * SAMPLE_RATE) * 2
                    return bytes(kept[max(0, end - dropped):])
        excess = len(kept) - KEPT_BYTES
        if excess > 0:
            excess += excess % 2
            del kept[:excess]
            dropped += excess
    return None


def record_question(read, recognizer, listening, start: bytes) -> bytes:
    """Nimmt ab start auf, bis nach gesprochenen Worten eine Pause kommt, höchstens 15 s.

    recognizer: neuer Vosk-Erkenner ohne Wortliste; er findet nur das Satzende.
    Leer bei Abbruch oder wenn in den ersten 5 s niemand spricht.
    """
    pcm = bytearray()
    chunk = start
    heard = False
    while listening():
        if chunk:
            pcm += chunk
            if recognizer.AcceptWaveform(chunk):
                if json.loads(recognizer.Result()).get("text"):
                    return bytes(pcm[:QUESTION_LIMIT])
            elif not heard:
                heard = bool(json.loads(recognizer.PartialResult()).get("partial"))
            if len(pcm) >= QUESTION_LIMIT:
                return bytes(pcm[:QUESTION_LIMIT]) if heard else b""
            if not heard and len(pcm) >= len(start) + START_LIMIT:
                break
        chunk = read()
    return b""
