"""Findet mit MediaPipe die Gesten im Live-Bild (Hand Landmarker): Herz und Daumen hoch.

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
from clio.presence import a_wrist_visible, wrists_visible
from clio.thumbs_up import is_thumbs_up

MODEL = Path(__file__).resolve().parents[1] / "models" / "hand_landmarker.task"
# Im Zusammenspiel nur auf jedem so vielten Bild suchen, damit die Bildrate reicht.
SEARCH_EVERY = 3
REPORT_SECONDS = 1.0


def main() -> None:
    parser = argparse.ArgumentParser(description="Gesten im Live-Bild erkennen")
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
    """Das Hand-Modell; None, wenn es fehlt. Dann läuft Clio ohne Gesten."""
    if not MODEL.is_file():
        print(f"Ohne Gesten, Modell fehlt: {MODEL} (siehe docs/pi-einrichtung.md)", flush=True)
        yield None
        return
    options = vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO,
        num_hands=2,
    )
    with vision.HandLandmarker.create_from_options(options) as landmarker:
        yield landmarker


def search(landmarker, image, timestamp_ms: int, poses, angry: bool) -> tuple[bool, bool]:
    """Ob das Bild ein Herz und ob es einen Daumen hoch zeigt.

    Gesucht wird nur, wenn die Pose beide Handgelenke sieht, oder, solange der
    Companion meckert (angry), wenigstens eines.
    """
    both = wrists_visible(poses)
    if not (both or angry and a_wrist_visible(poses)):
        return False, False
    hands = pixel_hands(landmarker.detect_for_video(image, timestamp_ms), image)
    return both and is_heart(hands), any(map(is_thumbs_up, hands))


def pixel_hands(result, image) -> list:
    return [[(p.x * image.width, p.y * image.height) for p in hand] for hand in result.hand_landmarks]


def report_hands(camera, landmarker, seconds: float | None) -> None:
    """Meldet etwa jede Sekunde Hände, Maße, Bildrate und Rechenzeit; sucht auf jedem Bild."""
    start = last_report = time.monotonic()
    timestamp_ms = -1
    frames = frames_with_heart = frames_with_thumb = 0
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
        frames_with_thumb += any(map(is_thumbs_up, found_hands))
        if now - last_report >= REPORT_SECONDS:
            measures = heart_measures(found_hands) or {}
            print(
                f"Herz in {frames_with_heart}/{frames} Bildern, Daumen hoch in {frames_with_thumb}, "
                f"{frames / (now - last_report):.1f} Bilder/s, "
                f"Erkennung {1000 * detection_time / frames:.0f} ms je Bild, Hände {len(found_hands)}  "
                + "  ".join(f"{name} {value:.2f}" for name, value in measures.items()),
                flush=True,
            )
            last_report, detection_time = now, 0.0
            frames = frames_with_heart = frames_with_thumb = 0


if __name__ == "__main__":
    main()
