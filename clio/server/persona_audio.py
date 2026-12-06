"""Generate and store a complete set of Clio's reminder clips."""

import io
import json
import re
import sys
import threading
import wave
from collections import OrderedDict
from pathlib import Path
from struct import iter_unpack, pack
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, build_opener
from uuid import uuid4

from .realtime_voice import _NoRedirect
from .voice_playback import ANSWER_RATE

REMINDER_CLIPS = ("refocus", "return-to-desk", "meow")
TIMER_PHRASES = {
    "focus-start": "Start.",
    "focus-complete": "Focus block complete.",
    "focus-resume": "Break’s over.",
}
CLIPS = (*REMINDER_CLIPS, *TIMER_PHRASES)
LEGACY_PACK_VERSIONS = (9, 10)
PACK_VERSION = 11
DEFAULT_SPEECH_VOICE = "jade"
SPEECH_VOICES = {"jade": "g7LVvkPWALzPxOQbF6OE", "darian": "gOupLcAkjEnguROwi4oS"}
MAX_AUDIO_FRAMES = ANSWER_RATE * 15
MAX_WAV_BYTES = MAX_AUDIO_FRAMES * 4 + 4096


class ElevenLabsPhrases:
    def __init__(self, read_key):
        self._read_key = read_key

    def __call__(self, persona: str, speech_voice: str) -> dict[str, bytes]:
        key = self._read_key()
        voice_id = SPEECH_VOICES[speech_voice]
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
        speed = 1.0
        if re.search(r"slow|long pause|langsam", persona, re.I):
            speed = 0.85
        elif re.search(r"quick|rapid|fast.paced|schnell", persona, re.I):
            speed = 1.15
        meow = self._generate("sound-generation", {
            "text": f"One short, cute, high-pitched kitten meow, {mood}. "
                    "Clean close-up recording, no speech or music.",
            "model_id": "eleven_text_to_sound_v2", "duration_seconds": 0.9,
        }, key)
        clips = {"meow": meow}
        lines = {
            "refocus": "Back to the task.",
            "return-to-desk": "Come back. Your focus block is still running.",
            **TIMER_PHRASES,
        }
        for name, line in lines.items():
            pcm = self._generate(f"text-to-speech/{quote(voice_id, safe='')}", {
                "text": cue + line, "model_id": "eleven_v4",
                "voice_settings": {"stability": 0.3, "speed": speed},
                **({"language_code": "en"} if name in TIMER_PHRASES else {}),
            }, key)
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


class PersonaAudio:
    """One worker publishes a completed pack, keeping the previous clips on failure."""

    def __init__(self, directory, bundled, generator):
        self._directory = Path(directory) / "persona-audio"
        self._bundled = Path(bundled)
        self._generate = generator
        self._lock = threading.Lock()
        self._draft_lock = threading.Lock()
        self._drafts: OrderedDict[tuple[str, str], dict[str, bytes]] = OrderedDict()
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
            version = active.get("version")
            required = CLIPS if version == PACK_VERSION else REMINDER_CLIPS
            if (version in (*LEGACY_PACK_VERSIONS, PACK_VERSION) and re.fullmatch(r"[a-f0-9]{32}", revision)
                    and isinstance(active["persona"], str) and active["speechVoice"] in SPEECH_VOICES
                    and all((self._directory / revision / f"{clip}.wav").is_file() for clip in required)):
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
            return self._generated_clip(self._active, name) or self._bundled / f"{name}.wav"

    def _generated_clip(self, active, name: str) -> Path | None:
        if active is not None:
            # Earlier packs can contain German timer audio. Keep only their reminders.
            eligible = CLIPS if active["version"] == PACK_VERSION else REMINDER_CLIPS
            if name in eligible:
                generated = self._directory / active["revision"] / f"{name}.wav"
                if generated.is_file():
                    return generated
        return None

    def preview(self, name: str, persona: str, speech_voice: str) -> bytes:
        with self._lock:
            active = self._active
        if active and (active["persona"], active["speechVoice"]) == (persona, speech_voice):
            generated = self._generated_clip(active, name)
            if generated is not None:
                return generated.read_bytes()
        if not persona and speech_voice == DEFAULT_SPEECH_VOICE:
            return (self._bundled / f"{name}.wav").read_bytes()
        if self._generate is None:
            raise RuntimeError("Configure the ElevenLabs API key on this dashboard to generate this preview.")
        audio = self._generate_draft(persona, speech_voice)[name]
        output = io.BytesIO()
        with wave.open(output, "wb") as file:
            file.setparams((1, 2, ANSWER_RATE, 0, "NONE", "not compressed"))
            file.writeframes(audio)
        return output.getvalue()

    def _generate_draft(self, persona: str, speech_voice: str) -> dict[str, bytes]:
        key = (persona, speech_voice)
        with self._draft_lock:
            if key not in self._drafts:
                self._drafts[key] = self._generate(persona, speech_voice)
                if len(self._drafts) > 4:
                    self._drafts.popitem(last=False)
            self._drafts.move_to_end(key)
            return self._drafts[key]

    def update(self, persona: str, speech_voice: str, *, resume=False) -> None:
        with self._lock:
            if self._closed:
                return
            if resume and not self._active and not persona and speech_voice == DEFAULT_SPEECH_VOICE:
                return
            if (resume and self._active and self._active["version"] == PACK_VERSION
                    and (self._active["persona"], self._active["speechVoice"]) == (persona, speech_voice)):
                return
            if self._generate is None:
                self._status = "unavailable"
                self._message = "Configure the ElevenLabs API key on this dashboard, then save again."
                return
            self._pending = (uuid4().hex, persona, speech_voice)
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
                clips = self._generate_draft(job[1], job[2])
                self._publish(job, clips)
            except Exception as error:
                print(f"Clio could not generate persona audio: {type(error).__name__}", file=sys.stderr, flush=True)
                with self._lock:
                    if job == self._pending:
                        self._pending = None
                        self._status = "error"
                        self._message = str(error) if isinstance(error, RuntimeError) else "Could not save the audio. Save again to retry."

    def _publish(self, job, clips) -> None:
        revision, persona, speech_voice = job
        self._directory.mkdir(exist_ok=True)
        with TemporaryDirectory(prefix="generating-", dir=self._directory) as temporary:
            stage = Path(temporary)
            pack = stage / "clips"
            pack.mkdir()
            for name in CLIPS:
                with wave.open(str(pack / f"{name}.wav"), "wb") as file:
                    file.setparams((1, 2, ANSWER_RATE, 0, "NONE", "not compressed"))
                    file.writeframes(clips[name])
            active = {"revision": revision, "persona": persona, "speechVoice": speech_voice, "version": PACK_VERSION}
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

