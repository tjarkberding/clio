"""Gibt Nase, Ohren und Schultern aus dem Live-Bild der Kamera aus (pose_landmarker Lite).

Aufruf im Wurzelverzeichnis des Repos: python -m clio.pose [--seconds 30]
Strg+C beendet. Ausgegeben werden nur Zahlen, nie Bilder.
"""

import argparse
import sys
import time
from pathlib import Path

import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

from clio.camera import open_camera
from clio.presence import is_present

MODEL = Path(__file__).resolve().parents[1] / "models" / "pose_landmarker_lite.task"
REPORT_SECONDS = 1.0
# Nummern der Punkte im Pose-Modell; links und rechts aus Sicht der Person.
POINTS = {
    "Nase": 0,
    "Ohr links": 7,
    "Ohr rechts": 8,
    "Schulter links": 11,
    "Schulter rechts": 12,
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Pose-Punkte im Live-Bild ausgeben")
    parser.add_argument("--seconds", type=float, help="Laufzeit, sonst bis Strg+C")
    seconds = parser.parse_args().seconds
    with create_landmarker() as landmarker:
        with open_camera() as camera:
            print(f"Kamera offen, USB: {camera.usb_speed}", flush=True)
            try:
                report_pose(camera, landmarker, seconds)
            except KeyboardInterrupt:
                pass


def create_landmarker() -> vision.PoseLandmarker:
    """Das Pose-Modell für das Live-Bild; beendet das Programm, wenn es fehlt."""
    if not MODEL.is_file():
        sys.exit(f"Modell fehlt: {MODEL} (siehe docs/pi-einrichtung.md)")
    options = vision.PoseLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO,
    )
    return vision.PoseLandmarker.create_from_options(options)


def report_pose(camera, landmarker, seconds: float | None) -> None:
    """Meldet etwa jede Sekunde die Punkte des letzten Bildes und die Bildrate."""
    start = last_report = time.monotonic()
    timestamp_ms = -1
    frames = frames_with_pose = total_frames = 0
    detection_time = 0.0
    while seconds is None or time.monotonic() - start < seconds:
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=camera.read())
        # MediaPipe verlangt im Videomodus streng wachsende Zeitstempel.
        timestamp_ms = max(timestamp_ms + 1, int((time.monotonic() - start) * 1000))
        before = time.monotonic()
        result = landmarker.detect_for_video(image, timestamp_ms)
        now = time.monotonic()
        detection_time += now - before
        frames += 1
        total_frames += 1
        frames_with_pose += bool(result.pose_landmarks)
        if now - last_report >= REPORT_SECONDS:
            print(
                f"Pose in {frames_with_pose}/{frames} Bildern, "
                f"{frames / (now - last_report):.1f} Bilder/s, "
                f"Erkennung {1000 * detection_time / frames:.0f} ms je Bild"
            )
            print(f"  anwesend: {'ja' if is_present(result.pose_landmarks) else 'nein'}")
            print(describe(result), flush=True)
            last_report, frames, frames_with_pose, detection_time = now, 0, 0, 0.0
    elapsed = time.monotonic() - start
    if total_frames:
        print(f"Im Mittel {total_frames / elapsed:.1f} Bilder/s über {elapsed:.0f} s")


def describe(result) -> str:
    """Je Punkt die Lage im Bild, die World-Koordinaten und die Sichtbarkeit.

    Bild: 0 bis 1 ab links oben. World: Meter ab der Hüftmitte; sie braucht die
    Kopfdrehung (Vorversuch #17).
    """
    if not result.pose_landmarks:
        return "  keine Person erkannt"
    image_points = result.pose_landmarks[0]
    world_points = result.pose_world_landmarks[0]
    lines = []
    for name, index in POINTS.items():
        image, world = image_points[index], world_points[index]
        lines.append(
            f"  {name:15}  Bild {image.x:5.2f} {image.y:5.2f}"
            f"  World {world.x:+.2f} {world.y:+.2f} {world.z:+.2f}"
            f"  Sicht {image.visibility:.2f}"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    main()
