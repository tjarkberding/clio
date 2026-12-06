"""Generate and store a complete set of Clio's reminder clips."""

import io
import json
import math
import re
import sys
import threading
import wave
from array import array
from pathlib import Path
from struct import iter_unpack, pack
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, build_opener
from uuid import uuid4

from .realtime_voice import _NoRedirect
from .voice_playback import ANSWER_RATE

CLIPS = ("refocus", "return-to-desk", "meow")
PACK_VERSION = 5
MAX_AUDIO_FRAMES = ANSWER_RATE * 15
MAX_WAV_BYTES = MAX_AUDIO_FRAMES * 4 + 4096


class ElevenLabsPhrases:
    def __init__(self, read_key, voice_id):
        self._read_key = read_key
        self._voice_id = voice_id

    def __call__(self, persona: str) -> dict[str, bytes]:
        key = self._read_key()
        # A long audio tag can be read aloud. Only send brief, known cues to speech synthesis.
        cue, mood = "", "cheerful and gentle"
        for pattern, direction, meow_mood in (
            (r"whisper|flüster|very soft", "whispers", "soft and sleepy"),
            (r"sarcas|sarkas|deadpan|dry wit", "sarcastic", "droll and short"),
            (r"cheeky|teas|mischiev|sassy|frech|neckisch", "mischievously", "playfully insistent"),
            (r"announcer|excit|cheer|enthusias|shout|begeistert|lebhaft", "excited", "bright and bouncy"),
            (r"calm|gentle|sooth|ruhig|sanft", "softly", "gentle and soft"),
        ):
            if re.search(pattern, persona, re.I):
                cue, mood = f"[{direction}] ", meow_mood
                break
        speed = 0.85 if re.search(r"slow|long pause|langsam", persona, re.I) else (
            1.15 if re.search(r"quick|rapid|fast.paced|schnell", persona, re.I) else 1.0)
        pitch = 1.14 if re.search(r"high[ -]pitch|hohe stimme|hoch sprechen", persona, re.I) else (
            0.88 if re.search(r"low[ -]pitch|deep voice|tiefe stimme", persona, re.I) else 1.0)
        robot = bool(re.search(r"\brobo\w*|spaceship computer|robotisch", persona, re.I))
        meow = self._generate("sound-generation", {
            "text": f"One short, cute, high-pitched kitten meow, {mood}. "
                    "Clean close-up recording, no speech or music.",
            "model_id": "eleven_text_to_sound_v2", "duration_seconds": 0.9,
        }, key)
        clips = {"meow": meow}
        for name, line in zip(CLIPS, (
            "Hey. Back to the task. You've got this.",
            "Come back. Your focus block is still running.",
        )):
            pcm = self._generate(f"text-to-speech/{quote(self._voice_id, safe='')}", {
                "text": cue + line, "model_id": "eleven_v4",
                "voice_settings": {"stability": 0.3, "speed": speed},
            }, key)
            pcm = _apply_voice_effects(pcm, pitch, robot)
            clips[name] = meow + bytes(ANSWER_RATE // 5) + pcm if name == "refocus" else pcm
        return clips

    @staticmethod
    def _generate(endpoint, payload, key) -> bytes:
        request = Request(f"https://api.elevenlabs.io/v1/{endpoint}?output_format=wav_{ANSWER_RATE}",
                          data=json.dumps(payload).encode(),
                          headers={"xi-api-key": key, "Content-Type": "application/json"},
                          method="POST")
        try:
            with build_opener(_NoRedirect).open(request, timeout=15) as response:
                audio = response.read(MAX_WAV_BYTES + 1)
        except HTTPError as error:
            with error:
                if error.code in (401, 403):
                    raise RuntimeError("ElevenLabs needs Text to Speech and Sound Effects access.") from None
                if error.code == 429:
                    raise RuntimeError("ElevenLabs reached its usage limit. Save again to retry.") from None
                raise RuntimeError(f"ElevenLabs returned HTTP {error.code}. Save again to retry.") from None
        except OSError:
            raise RuntimeError("Could not reach ElevenLabs. Save again to retry.") from None
        try:
            return _mono_pcm(audio)
        except (ValueError, wave.Error, EOFError):
            raise RuntimeError("ElevenLabs returned invalid audio. Save again to retry.") from None


def _mono_pcm(audio: bytes) -> bytes:
    if len(audio) > MAX_WAV_BYTES:
        raise ValueError("WAV exceeds the size limit.")
    with wave.open(io.BytesIO(audio), "rb") as wav:
        channels, width, rate, frames, _, _ = wav.getparams()
        if channels not in (1, 2) or width != 2 or rate != ANSWER_RATE or not 0 < frames <= MAX_AUDIO_FRAMES:
            raise ValueError("Unexpected WAV format.")
        pcm = wav.readframes(frames)
    if len(pcm) != frames * channels * width:
        raise ValueError("Incomplete WAV data.")
    if channels == 1:
        return pcm
    # ElevenLabs Sound Effects returns stereo, while speech and aplay use one channel.
    return b"".join(pack("<h", (left + right) // 2) for left, right in iter_unpack("<hh", pcm))


def _apply_voice_effects(pcm: bytes, pitch: float, robot: bool) -> bytes:
    if pitch == 1 and not robot:
        return pcm
    samples = array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    result = array("h")
    for frame in range(int(len(samples) / pitch)):
        position = frame * pitch
        index = int(position)
        fraction = position - index
        value = samples[index] * (1 - fraction) + samples[min(index + 1, len(samples) - 1)] * fraction
        if robot:
            value *= 0.76 + 0.24 * math.sin(math.tau * 80 * frame / ANSWER_RATE)
        result.append(round(value))
    if sys.byteorder != "little":
        result.byteswap()
    return result.tobytes()


class PersonaAudio:
    """One worker publishes a completed pack, keeping the previous clips on failure."""

    def __init__(self, directory, bundled, generator):
        self._directory = Path(directory) / "persona-audio"
        self._bundled = Path(bundled)
        self._generate = generator
        self._lock = threading.Lock()
        self._draft_lock = threading.Lock()
        self._draft: tuple[str, dict[str, bytes]] | None = None
        self._active = self._load()
        self._pending = None
        self._worker = None
        self._closed = False
        self._status = "ready" if self._active else "bundled"
        self._message = ""

    def _load(self):
        try:
            active = json.loads((self._directory / "current.json").read_text(encoding="utf-8"))
            revision = active["revision"]
            if (active.get("version") == PACK_VERSION and re.fullmatch(r"[a-f0-9]{32}", revision)
                    and isinstance(active["persona"], str)
                    and all((self._directory / revision / f"{clip}.wav").is_file() for clip in CLIPS)):
                return active
        except (OSError, ValueError, TypeError, KeyError):
            pass
        return None

    def state(self) -> dict:
        with self._lock:
            return {"status": self._status, "message": self._message,
                    "revision": self._active["revision"] if self._active else "bundled"}

    def clip(self, name: str) -> Path:
        with self._lock:
            if self._active and name in CLIPS:
                generated = self._directory / self._active["revision"] / f"{name}.wav"
                if generated.is_file():
                    return generated
        return self._bundled / f"{name}.wav"

    def preview(self, name: str, persona: str) -> bytes:
        with self._lock:
            active = self._active
            generating = self._pending and self._pending[1] == persona
        if active and active["persona"] == persona and active.get("version") == PACK_VERSION:
            return (self._directory / active["revision"] / f"{name}.wav").read_bytes()
        if not active and not persona and not generating:
            return (self._bundled / f"{name}.wav").read_bytes()
        if self._generate is None:
            raise RuntimeError("Configure the ElevenLabs API key on this dashboard to preview a new persona.")
        with self._draft_lock:
            if self._draft is None or self._draft[0] != persona:
                self._draft = (persona, self._generate(persona))
            output = io.BytesIO()
            with wave.open(output, "wb") as file:
                file.setparams((1, 2, ANSWER_RATE, 0, "NONE", "not compressed"))
                file.writeframes(self._draft[1][name])
            return output.getvalue()

    def update(self, persona: str, *, resume=False) -> None:
        with self._lock:
            if self._closed:
                return
            if resume and not self._active and not persona:
                return
            if resume and self._active and self._active["persona"] == persona and (
                    self._active.get("version") == PACK_VERSION or self._generate is None):
                return
            if self._generate is None:
                self._status = "unavailable"
                self._message = "Configure the ElevenLabs API key on this dashboard, then save again."
                return
            self._pending = (uuid4().hex, persona)
            self._status, self._message = "generating", ""
            if self._worker is None:
                self._worker = threading.Thread(target=self._work, daemon=True)
                self._worker.start()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._pending = None

    def _work(self) -> None:
        while True:
            with self._lock:
                if self._pending is None:
                    self._worker = None
                    return
                job = self._pending
            try:
                with self._draft_lock:
                    clips = self._draft[1] if self._draft and self._draft[0] == job[1] else self._generate(job[1])
                self._publish(job, clips)
            except Exception as error:
                print(f"Clio could not generate persona audio: {type(error).__name__}", file=sys.stderr, flush=True)
                with self._lock:
                    if job == self._pending:
                        self._pending = None
                        self._status = "error"
                        self._message = str(error) if isinstance(error, RuntimeError) else "Could not save the audio. Save again to retry."

    def _publish(self, job, clips) -> None:
        revision, persona = job
        self._directory.mkdir(exist_ok=True)
        with TemporaryDirectory(prefix="generating-", dir=self._directory) as temporary:
            stage = Path(temporary)
            pack = stage / "clips"
            pack.mkdir()
            for name in CLIPS:
                with wave.open(str(pack / f"{name}.wav"), "wb") as file:
                    file.setparams((1, 2, ANSWER_RATE, 0, "NONE", "not compressed"))
                    file.writeframes(clips[name])
            active = {"revision": revision, "persona": persona, "version": PACK_VERSION}
            manifest = stage / "current.json"
            manifest.write_text(json.dumps(active), encoding="utf-8")
            with self._lock:
                if self._pending != job:
                    return
                pack.rename(self._directory / revision)
                manifest.replace(self._directory / "current.json")
                self._active = active
                self._pending = None
                self._status, self._message = "ready", ""

