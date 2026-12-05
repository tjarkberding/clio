"""Findet mit MediaPipe ein Gesicht im Live-Bild der Kamera.

Aufruf im Wurzelverzeichnis des Repos: python -m clio.face [--seconds 30]
Strg+C beendet. Ausgegeben werden nur Zahlen, nie Bilder.
"""

import argparse
import sys
import time
from pathlib import Path

import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

from clio.camera import open_camera

MODEL = Path(__file__).resolve().parents[1] / "models" / "face_landmarker.task"
REPORT_SECONDS = 1.0


def main() -> None:
    parser = argparse.ArgumentParser(description="Gesicht im Live-Bild erkennen")
    parser.add_argument("--seconds", type=float, help="Laufzeit, sonst bis Strg+C")
    seconds = parser.parse_args().seconds
    if not MODEL.is_file():
        sys.exit(f"Modell fehlt: {MODEL} (siehe docs/pi-einrichtung.md)")
    options = vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO,
    )
    with vision.FaceLandmarker.create_from_options(options) as landmarker:
        with open_camera() as camera:
            print(f"Kamera offen, USB: {camera.usb_speed}", flush=True)
            try:
                watch(camera, landmarker, seconds)
            except KeyboardInterrupt:
                pass


def watch(camera, landmarker, seconds: float | None) -> None:
    """Meldet etwa jede Sekunde, in wie vielen Bildern ein Gesicht war."""
    start = report = time.monotonic()
    timestamp_ms = -1
    frames = faces = 0
    while seconds is None or time.monotonic() - start < seconds:
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=camera.read())
        # MediaPipe verlangt im Videomodus streng wachsende Zeitstempel.
        timestamp_ms = max(timestamp_ms + 1, int((time.monotonic() - start) * 1000))
        result = landmarker.detect_for_video(image, timestamp_ms)
        frames += 1
        faces += bool(result.face_landmarks)
        now = time.monotonic()
        if now - report >= REPORT_SECONDS:
            answer = "ja" if result.face_landmarks else "nein"
            print(
                f"Gesicht: {answer:4}  ({faces}/{frames} Bildern, "
                f"{frames / (now - report):.1f} Bilder/s)",
                flush=True,
            )
            report, frames, faces = now, 0, 0


if __name__ == "__main__":
    main()
