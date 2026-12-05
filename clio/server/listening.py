"""Dauerhaftes Zuhören: auf „Hey Clio“ warten und die Frage danach aufnehmen.

Das Weckwort erkennt Vosk auf dem Gerät. Die Funktionen kennen nur ein read()
und einen Erkenner und laufen ohne Hardware und ohne Vosk.
Ton ist PCM mit 16 Bit, little-endian, mono, 24 kHz.
"""

import json
import os
import re
import select
import subprocess
from time import monotonic

SAMPLE_RATE = 24000
BYTES_PER_SECOND = SAMPLE_RATE * 2
POLL_INTERVAL = 0.1
WAKE_WORDS = ("hey", "clio")
WAKE_GRAMMAR = ("hey clio", "[unk]")  # [unk] fängt alles andere auf
WAKE_CONFIDENCE = 0.8
WAKE_FINISH_SECONDS = 0.7
KEPT_BYTES = 20 * BYTES_PER_SECOND  # so weit zurück kann eine Frage nach dem Weckwort beginnen
QUESTION_LIMIT = 15 * BYTES_PER_SECOND
START_SECONDS = 5.0
ECHO_CANCELLED_MIC = "clio_echo_source"
STOP_GRAMMAR = ("shut up", "stop talking", "stop speaking", "be quiet", "quiet down", "that is enough", "[unk]")
STOP_CONFIDENCE = 0.65
_STOP_REQUEST = re.compile(
    r"(?:stop (?:talking|speaking|reading|explaining|it)|shut up|be quiet|quiet down|"
    r"(?:that s|thats|that is) enough(?: talking)?|no more (?:talking|speaking)|"
    r"no need to (?:continue|keep talking)|don t (?:keep talking|say any more|talk anymore)|"
    r"(?:you can|you may|could you|can you|would you) (?:stop(?: talking| speaking)?|be quiet)|"
    r"end (?:the|your) (?:answer|reply)|"
    r"hör auf zu (?:reden|sprechen)|sei (?:still|leise)|halt den mund|"
    r"das reicht|schweig|aufhören)"
)


class Recorder:
    """Eine laufende Aufnahme mit arecord. Nur unter Linux."""

    def __init__(self, microphone: str, *, echo_cancelled=False):
        env = {**os.environ, "PIPEWIRE_NODE": ECHO_CANCELLED_MIC} if echo_cancelled else None
        device = "pipewire" if echo_cancelled else microphone
        self._process = subprocess.Popen(
            ["arecord", "--quiet", f"--device={device}", "--file-type=raw",
             "--format=S16_LE", f"--rate={SAMPLE_RATE}", "--channels=1"],
            stdout=subprocess.PIPE, bufsize=0, env=env)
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


def wait_for_wake_word(read, recognizer, listening, *, reply_ready=None) -> bytes | None:
    """Wartet, solange listening() gilt, auf das Weckwort.

    recognizer: neuer Vosk-Erkenner mit WAKE_GRAMMAR und SetWords(True).
    Liefert den Ton, der nach dem Weckwort schon da ist: bei einer in einem Atemzug
    gesprochenen Frage ihr Anfang. None, wenn listening() vorher False wird.
    Wenn eine Antwort bereit ist, darf ein bereits erkanntes „Hey“ noch fertig werden.
    """
    kept = bytearray()
    dropped = 0
    finish_until = None
    while listening():
        if reply_ready is not None and reply_ready():
            if finish_until is None:
                partial = tuple(json.loads(recognizer.PartialResult()).get("partial", "").split())
                if partial[-1:] != WAKE_WORDS[:1] and partial[-2:] != WAKE_WORDS:
                    return None
                finish_until = monotonic() + WAKE_FINISH_SECONDS
            elif monotonic() >= finish_until:
                return None
        chunk = read()
        if not chunk:
            continue
        kept += chunk
        if recognizer.AcceptWaveform(chunk):
            words = json.loads(recognizer.Result()).get("result", [])
            for first, second in zip(words, words[1:]):
                if ((first["word"], second["word"]) == WAKE_WORDS
                        and min(first["conf"], second["conf"]) >= WAKE_CONFIDENCE):
                    # Vosk zählt die Zeiten ab Beginn des Erkenners.
                    end = int(second["end"] * SAMPLE_RATE) * 2
                    return bytes(kept[max(0, end - dropped):])
        excess = len(kept) - KEPT_BYTES
        if excess > 0:
            excess += excess % 2
            del kept[:excess]
            dropped += excess
    return None


def record_question(read, recognizer, listening, start: bytes, *, wait_seconds=START_SECONDS) -> bytes:
    """Nimmt ab start auf, bis nach gesprochenen Worten eine Pause kommt, höchstens 15 s.

    recognizer: neuer Vosk-Erkenner ohne Wortliste; er findet nur das Satzende.
    Leer bei Abbruch oder wenn innerhalb von wait_seconds niemand spricht.
    """
    pcm = bytearray()
    chunk = start
    heard = False
    wait_until = monotonic() + wait_seconds
    start_limit = len(start) + int(wait_seconds * BYTES_PER_SECOND)
    while listening():
        if not heard and monotonic() >= wait_until:
            break
        if chunk:
            pcm += chunk
            if recognizer.AcceptWaveform(chunk):
                if json.loads(recognizer.Result()).get("text"):
                    return bytes(pcm[:QUESTION_LIMIT])
            elif not heard:
                heard = bool(json.loads(recognizer.PartialResult()).get("partial"))
            if len(pcm) >= QUESTION_LIMIT:
                return bytes(pcm[:QUESTION_LIMIT]) if heard else b""
            if not heard and len(pcm) >= start_limit:
                break
        chunk = read()
    return b""


def is_stop_request(text: str, *, complete: bool) -> bool:
    words = [word for word in re.findall(r"\w+", text.casefold())
             if word not in {"please", "bitte", "now", "jetzt"}]
    while words and words[0] in {"hey", "clio", "cleo", "ok", "okay"}:
        words.pop(0)
    phrase = " ".join(words)
    return bool(_STOP_REQUEST.fullmatch(phrase) or (complete and phrase in {
        "stop", "stopp", "enough", "no more", "quiet", "silence", "ruhe", "schluss", "genug", "reicht", "hör auf",
    }))


def stop_request_in_chunk(chunk: bytes, recognizers) -> bool:
    for recognizer in recognizers:
        complete = recognizer.AcceptWaveform(chunk)
        payload = json.loads(recognizer.Result() if complete else recognizer.PartialResult())
        text = payload.get("text" if complete else "partial", "")
        words = payload.get("result" if complete else "partial_result", ())
        if is_stop_request(text, complete=complete) and all(word.get("conf", 0) >= STOP_CONFIDENCE for word in words):
            return True
    return False


def wait_for_stop_request(read, recognizers, listening) -> bool:
    while listening():
        chunk = read()
        if chunk and stop_request_in_chunk(chunk, recognizers):
            return True
    return False
