"""Findet mit MediaPipe ein Gesicht im Live-Bild und meldet Kopflage und Lidschluss.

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
from clio.eyes import closure_score
from clio.head_yaw import YawSmoother, matrix_lowered_degrees, matrix_yaw_degrees

MODEL = Path(__file__).resolve().parents[1] / "models" / "face_landmarker.task"
REPORT_SECONDS = 0.5


def main() -> None:
    parser = argparse.ArgumentParser(description="Gesicht im Live-Bild erkennen")
    parser.add_argument("--seconds", type=float, help="Laufzeit, sonst bis Strg+C")
    seconds = parser.parse_args().seconds
    with create_landmarker() as landmarker:
        with open_camera() as camera:
            print(f"Kamera offen, USB: {camera.usb_speed}", flush=True)
            try:
                report_faces(camera, landmarker, seconds)
            except KeyboardInterrupt:
                pass


def create_landmarker() -> vision.FaceLandmarker:
    """Das Gesichtsmodell für das Live-Bild; beendet das Programm, wenn es fehlt."""
    if not MODEL.is_file():
        sys.exit(f"Modell fehlt: {MODEL} (siehe docs/pi-einrichtung.md)")
    options = vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO,
        output_facial_transformation_matrixes=True,
        output_face_blendshapes=True,
    )
    return vision.FaceLandmarker.create_from_options(options)


def report_faces(camera, landmarker, seconds: float | None) -> None:
    """Meldet etwa jede halbe Sekunde Gesicht, Kopflage, Lidschluss und Bildrate."""
    smoother = YawSmoother()
    start = last_report = time.monotonic()
    timestamp_ms = -1
    frames = frames_with_face = 0
    while seconds is None or time.monotonic() - start < seconds:
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=camera.read())
        # MediaPipe verlangt im Videomodus streng wachsende Zeitstempel.
        timestamp_ms = max(timestamp_ms + 1, int((time.monotonic() - start) * 1000))
        result = landmarker.detect_for_video(image, timestamp_ms)
        frames += 1
        frames_with_face += bool(result.face_landmarks)
        now = time.monotonic()
        raw = head_yaw(result)
        smoothed = smoother.add(now, raw)
        if now - last_report >= REPORT_SECONDS:
            answer = "ja" if result.face_landmarks else "nein"
            print(
                f"Gesicht: {answer:4}  ({frames_with_face}/{frames} Bildern, "
                f"{frames / (now - last_report):.1f} Bilder/s)  "
                f"Kopfdrehung {show(smoothed)} (roh {show(raw)}), "
                f"{show_lids_and_tilt(eye_closure(result), head_lowered(result))}",
                flush=True,
            )
            last_report, frames, frames_with_face = now, 0, 0


def head_yaw(result) -> float | None:
    """Ungeglättete Kopfdrehung eines Bildes; None ohne erkanntes Gesicht."""
    if not result.facial_transformation_matrixes:
        return None
    return matrix_yaw_degrees(result.facial_transformation_matrixes[0])


def position(result) -> tuple[float, float] | None:
    """Position der Nase in Dashboard-Koordinaten von −1 bis +1."""
    if not result.face_landmarks:
        return None
    nose = result.face_landmarks[0][1]
    return tuple(max(-1.0, min(1.0, 2 * value - 1)) for value in (nose.x, nose.y))


def head_lowered(result) -> float | None:
    """Ungeglättete Neigung eines Bildes; None ohne erkanntes Gesicht."""
    if not result.facial_transformation_matrixes:
        return None
    return matrix_lowered_degrees(result.facial_transformation_matrixes[0])


def eye_closure(result) -> float | None:
    """Ungeglätteter Lidschlusswert eines Bildes; None ohne erkanntes Gesicht."""
    if not result.face_blendshapes:
        return None
    return closure_score(result.face_blendshapes[0])


def show_lids_and_tilt(closure: float | None, lowered: float | None) -> str:
    """Die Rohwerte hinter "Augen geschlossen" und "Kopf aufrecht"."""
    return (
        f"Lidschluss {'unbekannt' if closure is None else f'{closure:.2f}'}, "
        f"gesenkt {show(lowered)}"
    )


def show(yaw: float | None) -> str:
    return "unbekannt" if yaw is None else f"{yaw:+6.1f} Grad"


if __name__ == "__main__":
    main()
