"""Findet mit MediaPipe eine Herz-Geste im Live-Bild (Hand Landmarker).

Aufruf im Wurzelverzeichnis des Repos: python -m clio.hands [--seconds 30]
Strg+C beendet. Damit lassen sich am Platz Erkennung, Maße und Rechenzeit
prüfen. Ausgegeben werden nur Zahlen, nie Bilder.
"""

import argparse
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

from clio.camera import open_camera
from clio.heart_gesture import heart_measures, is_heart
from clio.presence import wrists_visible

MODEL = Path(__file__).resolve().parents[1] / "models" / "hand_landmarker.task"
# Im Zusammenspiel nur auf jedem so vielten Bild suchen, damit die Bildrate reicht.
SEARCH_EVERY = 3
REPORT_SECONDS = 1.0


def main() -> None:
    parser = argparse.ArgumentParser(description="Herz-Geste im Live-Bild erkennen")
    parser.add_argument("--seconds", type=float, help="Laufzeit, sonst bis Strg+C")
    seconds = parser.parse_args().seconds
    with open_landmarker() as landmarker:
        if landmarker is None:
            sys.exit(1)
        with open_camera() as camera:
            print(f"Kamera offen, USB: {camera.usb_speed}", flush=True)
            try:
                report_hands(camera, landmarker, seconds)
            except KeyboardInterrupt:
                pass


@contextmanager
def open_landmarker() -> Iterator[vision.HandLandmarker | None]:
    """Das Hand-Modell; None, wenn es fehlt. Dann läuft Clio ohne die Herz-Geste."""
    if not MODEL.is_file():
        print(f"Ohne Herz-Geste, Modell fehlt: {MODEL} (siehe docs/pi-einrichtung.md)", flush=True)
        yield None
        return
    options = vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO,
        num_hands=2,
    )
    with vision.HandLandmarker.create_from_options(options) as landmarker:
        yield landmarker


def heart_found(landmarker, image, timestamp_ms: int, poses) -> bool:
    """Ob das Bild ein Herz zeigt; ohne beide Handgelenke in der Pose wird nicht gesucht."""
    if not wrists_visible(poses):
        return False
    return is_heart(pixel_hands(landmarker.detect_for_video(image, timestamp_ms), image))


def pixel_hands(result, image) -> list:
    return [[(p.x * image.width, p.y * image.height) for p in hand] for hand in result.hand_landmarks]


def report_hands(camera, landmarker, seconds: float | None) -> None:
    """Meldet etwa jede Sekunde Hände, Maße, Bildrate und Rechenzeit; sucht auf jedem Bild."""
    start = last_report = time.monotonic()
    timestamp_ms = -1
    frames = frames_with_heart = 0
    detection_time = 0.0
    while seconds is None or time.monotonic() - start < seconds:
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=camera.read())
        # MediaPipe verlangt im Videomodus streng wachsende Zeitstempel.
        timestamp_ms = max(timestamp_ms + 1, int((time.monotonic() - start) * 1000))
        before = time.monotonic()
        found_hands = pixel_hands(landmarker.detect_for_video(image, timestamp_ms), image)
        now = time.monotonic()
        detection_time += now - before
        frames += 1
        frames_with_heart += is_heart(found_hands)
        if now - last_report >= REPORT_SECONDS:
            measures = heart_measures(found_hands) or {}
            print(
                f"Herz in {frames_with_heart}/{frames} Bildern, "
                f"{frames / (now - last_report):.1f} Bilder/s, "
                f"Erkennung {1000 * detection_time / frames:.0f} ms je Bild, Hände {len(found_hands)}  "
                + "  ".join(f"{name} {value:.2f}" for name, value in measures.items()),
                flush=True,
            )
            last_report, frames, frames_with_heart, detection_time = now, 0, 0, 0.0


if __name__ == "__main__":
    main()
