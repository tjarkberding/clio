"""Startet das Dashboard: python -m clio.server

Eingestellt wird über Umgebungsvariablen (siehe README.md).
"""

import os
import sys
from pathlib import Path

from .dashboard import Dashboard
from .persona_audio import ElevenLabsPhrases
from .voice_questions import read_api_key
from .web import create_server


def environment(key: str, fallback: str) -> str:
    return os.environ.get(key) or fallback


def enabled(key: str) -> bool:
    return environment(key, "0") in ("1", "true")


def number(key: str, fallback: str, low: int, high: int, message: str) -> int:
    text = environment(key, fallback)
    if not (text.isdigit() and low <= int(text) <= high):
        raise ValueError(message)
    return int(text)



DEFAULT_VOICE_ID = "rBkiq5ZQ43ogwd6i4uIQ"
KEY_FILE = "/run/secrets/elevenlabs_api_key"


def start_voice_questions(dashboard: Dashboard):
    """None, wenn gesprochene Fragen nicht gewünscht oder nicht möglich sind."""
    if not enabled("CLIO_WAKE_WORD"):
        return None
    if not enabled("CLIO_LOCAL_AUDIO"):
        dashboard.set_voice_question_status("unavailable")
        print("Clio voice questions are unavailable: Enable CLIO_LOCAL_AUDIO for playback.",
              file=sys.stderr, flush=True)
        return None
    from .voice_questions import VoiceConfig, VoiceQuestions

    return VoiceQuestions(dashboard, VoiceConfig(
        environment("CLIO_VOSK_MODEL", "models/vosk-model-small-en-us-0.15"),
        environment("CLIO_ALSA_MIC", "default"),
        environment("CLIO_ELEVENLABS_KEY_FILE", KEY_FILE),
        environment("CLIO_ELEVENLABS_VOICE_ID", DEFAULT_VOICE_ID),
        environment("CLIO_ELEVENLABS_AGENT_ID", ""),
        enabled("CLIO_VOICE_DUPLEX"),
        environment("CLIO_VOSK_GERMAN_STOP_MODEL", "models/vosk-model-small-de-0.15"),
    ))


def main() -> None:
    try:
        host = environment("CLIO_HOST", "0.0.0.0")
        port = number("CLIO_PORT", "8080", 1, 65535, "CLIO_PORT must be a port number from 1 to 65535.")
        public = Path(environment("CLIO_PUBLIC_DIR", "public"))
        if not public.is_dir():
            raise ValueError(f"Could not serve the public directory: {public}")
        tracking = environment("CLIO_TRACKING", "timer")
        if tracking not in ("timer", "companion"):
            raise ValueError("CLIO_TRACKING must be companion or timer.")
        device = None
        if enabled("CLIO_LOCAL_AUDIO") and sys.platform == "linux":
            device = environment("CLIO_ALSA_DEVICE", "default")
        switch_seconds = 0.0
        if enabled("CLIO_WAKE_WORD"):
            switch_seconds = float(environment("CLIO_SPEAKER_SWITCH_SECONDS", "2.5"))
        key_file = environment("CLIO_ELEVENLABS_KEY_FILE", KEY_FILE)
        voice_id = environment("CLIO_ELEVENLABS_VOICE_ID", DEFAULT_VOICE_ID)
        phrases = ElevenLabsPhrases(lambda: read_api_key(key_file), voice_id) if Path(key_file).is_file() else None
        dashboard = Dashboard(environment("CLIO_DATA_DIR", "data"), enabled("CLIO_DEMO"),
                              public / "audio", device, tracking == "companion", switch_seconds,
                              enabled("CLIO_DEMO_TIMES"),
                              phrase_generator=phrases, duplex=enabled("CLIO_VOICE_DUPLEX"))
        server = create_server(dashboard, public, host, port)
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        sys.exit(str(error))
    voice_questions = start_voice_questions(dashboard)
    print(f"Clio dashboard listening on {host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if voice_questions:
            voice_questions.close()
        dashboard.close()


if __name__ == "__main__":
    main()
