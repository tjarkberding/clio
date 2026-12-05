"""Erzeugt die Ansagen einmal vorab mit ElevenLabs; im Betrieb braucht es kein Internet.

Aufruf im Wurzelverzeichnis des Repos: python -m clio.generate_announcements
Der API-Schlüssel steht in der Umgebungsvariable ELEVENLABS_API_KEY und gehört
nicht ins Repo. Die erzeugten Dateien dagegen schon.
"""

import argparse
import json
import os
import urllib.error
import urllib.request
import wave
from collections.abc import Callable, Sequence
from pathlib import Path

DIRECTORY = Path(__file__).parent / "announcements"
TEXTS = (
    "Hey, hier spielt die Musik. Zurück zu deinen Sachen!",
    "Ich sehe dich. Oder eben nicht. Lern weiter!",
    "Na, abgeschweift? Komm zurück, du schaffst das.",
    "Das Lernen macht sich nicht von allein.",
    "Kurz die Augen auf mich, und dann weiter im Text.",
)
VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"  # George, eine der vorgefertigten Stimmen
MODEL_ID = "eleven_multilingual_v2"
SAMPLE_RATE = 22050
# Bluetooth-Lautsprecher verschlucken nach einer Ruhephase den Anfang.
LEAD_SILENCE_SECONDS = 0.5


def generate(
    texts: Sequence[str], directory: Path, synthesize: Callable[[str], bytes]
) -> list[Path]:
    """Schreibt je Text eine WAV-Datei; synthesize liefert 16 Bit mono mit SAMPLE_RATE."""
    directory.mkdir(parents=True, exist_ok=True)
    silence = bytes(2 * round(LEAD_SILENCE_SECONDS * SAMPLE_RATE))
    files = []
    for number, text in enumerate(texts, start=1):
        speech = synthesize(text)  # vor dem Öffnen, damit ein Fehler keine Datei zerstört
        file = directory / f"ansage-{number}.wav"
        with wave.open(str(file), "wb") as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(SAMPLE_RATE)
            audio.writeframes(silence + speech)
        files.append(file)
    return files


def elevenlabs(api_key: str, voice_id: str) -> Callable[[str], bytes]:
    def synthesize(text: str) -> bytes:
        request = urllib.request.Request(
            f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
            f"?output_format=pcm_{SAMPLE_RATE}",
            data=json.dumps({"text": text, "model_id": MODEL_ID}).encode(),
            headers={"xi-api-key": api_key, "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read()

    return synthesize


def main() -> None:
    parser = argparse.ArgumentParser(description="Ansagen mit ElevenLabs erzeugen")
    parser.add_argument("--voice", default=VOICE_ID, help="ID der ElevenLabs-Stimme")
    voice = parser.parse_args().voice
    api_key = os.environ.get("ELEVENLABS_API_KEY")
    if not api_key:
        raise SystemExit("ELEVENLABS_API_KEY ist nicht gesetzt.")
    try:
        files = generate(TEXTS, DIRECTORY, elevenlabs(api_key, voice))
    except urllib.error.HTTPError as error:
        raise SystemExit(f"ElevenLabs: {error.code} {error.read().decode(errors='replace')}")
    for file in files:
        print(file)


if __name__ == "__main__":
    main()
