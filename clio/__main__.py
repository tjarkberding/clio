"""Der Companion im Live-Bild: Kopf wegdrehen macht die Companion-Augen böse.

Aufruf im Wurzelverzeichnis des Repos: python -m clio [--seconds 60]
Strg+C beendet. Ausgegeben werden nur Text und Zahlen, nie Bilder.
"""

import argparse
import time

import mediapipe as mp

from clio import face, pose
from clio.camera import open_camera
from clio.companion import Companion
from clio.console_companion_eyes import ConsoleCompanionEyes
from clio.presence import is_present

REPORT_SECONDS = 1.0


def main() -> None:
    parser = argparse.ArgumentParser(description="Companion im Live-Bild")
    parser.add_argument("--seconds", type=float, help="Laufzeit, sonst bis Strg+C")
    seconds = parser.parse_args().seconds
    with face.create_landmarker() as face_model, pose.create_landmarker() as pose_model:
        with open_camera() as camera:
            print(f"Kamera offen, USB: {camera.usb_speed}", flush=True)
            print("Zum Start in die Arbeitsrichtung schauen.", flush=True)
            run(camera, face_model, pose_model, seconds)


def run(camera, face_model, pose_model, seconds: float | None) -> None:
    """Ein Lernblock ab dem ersten Bild."""
    pixels = camera.read()
    start = last_report = now = time.monotonic()
    companion = Companion(start, ConsoleCompanionEyes())
    timestamp_ms = -1
    frames = 0
    try:
        while seconds is None or now - start < seconds:
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=pixels)
            # MediaPipe verlangt im Videomodus streng wachsende Zeitstempel.
            timestamp_ms = max(timestamp_ms + 1, int((now - start) * 1000))
            present = is_present(pose_model.detect_for_video(image, timestamp_ms).pose_landmarks)
            yaw = face.head_yaw(face_model.detect_for_video(image, timestamp_ms))
            status = companion.frame(now, present, yaw)
            frames += 1
            if now - last_report >= REPORT_SECONDS:
                print(describe(status, present, yaw, frames / (now - last_report)), flush=True)
                last_report, frames = now, 0
            pixels = camera.read()
            now = time.monotonic()
    except KeyboardInterrupt:
        pass
    now = time.monotonic()
    status = companion.finish(now)
    print(f"Lernzeit: {status.learning_time:.0f} s von {now - start:.0f} s")


def describe(status, present: bool, yaw: float | None, fps: float) -> str:
    """Eine Zeile zum Einstellen am Aufbau; die Kopfdrehung ist die rohe."""
    direction = status.working_direction_degrees
    return (
        f"Arbeitsrichtung {'wird gemessen' if direction is None else f'{direction:+.0f} Grad'}, "
        f"Kopfdrehung {face.show(yaw)}, anwesend: {'ja' if present else 'nein'}, "
        f"Unterbrechung {status.interruption_time:.0f} s, {fps:.1f} Bilder/s"
    )


if __name__ == "__main__":
    main()
