"""Findet mit MediaPipe ein Handy im Live-Bild (EfficientDet-Lite0, COCO-Klasse "cell phone").

Aufruf im Wurzelverzeichnis des Repos: python -m clio.phone [--seconds 30]
Strg+C beendet. Damit lässt sich am Platz prüfen, ob ein Handy auf dem Tisch im
Bild liegt. Ausgegeben werden nur Zahlen, nie Bilder.
"""

import argparse
import sys
import time
from pathlib import Path

import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

from clio.camera import SIZE, open_camera

MODEL = Path(__file__).resolve().parents[1] / "models" / "efficientdet_lite0.tflite"
# Startwert aus der Vorarbeit; am Aufbau nachstellen.
SCORE_THRESHOLD = 0.35
# Im Zusammenspiel nur auf jedem so vielten Bild suchen, damit die Bildrate reicht.
SEARCH_EVERY = 5
REPORT_SECONDS = 1.0


def main() -> None:
    parser = argparse.ArgumentParser(description="Handy im Live-Bild erkennen")
    parser.add_argument("--seconds", type=float, help="Laufzeit, sonst bis Strg+C")
    seconds = parser.parse_args().seconds
    with create_detector() as detector:
        with open_camera() as camera:
            print(f"Kamera offen, USB: {camera.usb_speed}", flush=True)
            try:
                report_phones(camera, detector, seconds)
            except KeyboardInterrupt:
                pass


def create_detector() -> vision.ObjectDetector:
    """Der Objektdetektor, nur für Handys; beendet das Programm, wenn das Modell fehlt."""
    if not MODEL.is_file():
        sys.exit(f"Modell fehlt: {MODEL} (siehe docs/pi-einrichtung.md)")
    options = vision.ObjectDetectorOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO,
        category_allowlist=["cell phone"],
        score_threshold=SCORE_THRESHOLD,
    )
    return vision.ObjectDetector.create_from_options(options)


def report_phones(camera, detector, seconds: float | None) -> None:
    """Meldet etwa jede Sekunde Funde, Lage im Bild, Bildrate und Rechenzeit."""
    start = last_report = time.monotonic()
    timestamp_ms = -1
    frames = frames_with_phone = 0
    detection_time = 0.0
    while seconds is None or time.monotonic() - start < seconds:
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=camera.read())
        # MediaPipe verlangt im Videomodus streng wachsende Zeitstempel.
        timestamp_ms = max(timestamp_ms + 1, int((time.monotonic() - start) * 1000))
        before = time.monotonic()
        result = detector.detect_for_video(image, timestamp_ms)
        now = time.monotonic()
        detection_time += now - before
        frames += 1
        frames_with_phone += phone_found(result)
        if now - last_report >= REPORT_SECONDS:
            print(
                f"Handy in {frames_with_phone}/{frames} Bildern, "
                f"{frames / (now - last_report):.1f} Bilder/s, "
                f"Erkennung {1000 * detection_time / frames:.0f} ms je Bild"
            )
            print(describe(result), flush=True)
            last_report, frames, frames_with_phone, detection_time = now, 0, 0, 0.0


def phone_found(result) -> bool:
    return bool(result.detections)


def describe(result) -> str:
    """Je Fund die Sicherheit und die Mitte im Bild (0 bis 1 ab links oben)."""
    if not result.detections:
        return "  kein Handy"
    width, height = SIZE
    lines = []
    for detection in result.detections:
        box = detection.bounding_box
        lines.append(
            f"  Sicherheit {detection.categories[0].score:.2f}"
            f"  Mitte {(box.origin_x + box.width / 2) / width:.2f}"
            f" {(box.origin_y + box.height / 2) / height:.2f}"
            f"  Größe {box.width}x{box.height} Pixel"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    main()
