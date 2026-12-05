"""Der Companion im Live-Bild: Wegdrehen, Weggehen, Augen zu oder ein Handy machen die Companion-Augen böse.

Aufruf im Wurzelverzeichnis des Repos: python -m clio [--seconds 60] [--phone-every 5]
Strg+C beendet. Die Companion-Augen erscheinen auf den Displays und als Text;
Kamerabilder werden nie ausgegeben.
"""

import argparse
import time

import mediapipe as mp

from clio import face, phone, pose
from clio.camera import open_camera
from clio.companion import Companion
from clio.companion_eyes import CompanionEyes
from clio.console_companion_eyes import ConsoleCompanionEyes
from clio.display import open_display
from clio.learning import Reason
from clio.presence import is_present

REPORT_SECONDS = 1.0
REASON_NAMES = {
    Reason.ABSENT: "Abwesenheit",
    Reason.HEAD_TURNED: "Kopf weggedreht",
    Reason.PHONE: "Handy",
    Reason.EYES_CLOSED: "Augen geschlossen",
    Reason.GAZE_AWAY: "Blick abgewandt",
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Companion im Live-Bild")
    parser.add_argument("--seconds", type=float, help="Laufzeit, sonst bis Strg+C")
    parser.add_argument(
        "--phone-every",
        type=positive_int,
        default=phone.SEARCH_EVERY,
        help="Handy nur auf jedem so vielten Bild suchen (Standard: %(default)s)",
    )
    args = parser.parse_args()
    with (
        face.create_landmarker() as face_model,
        pose.create_landmarker() as pose_model,
        phone.create_detector() as phone_detector,
    ):
        with open_display() as show, open_camera() as camera:
            print(f"Kamera offen, USB: {camera.usb_speed}", flush=True)
            print("Zum Start in die Arbeitsrichtung schauen.", flush=True)
            companion_eyes = AllCompanionEyes(ConsoleCompanionEyes(), CompanionEyes(show))
            run(
                camera,
                face_model,
                pose_model,
                phone_detector,
                companion_eyes,
                args.seconds,
                args.phone_every,
            )


def positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("muss mindestens 1 sein")
    return value


class AllCompanionEyes:
    """Gibt die Eskalationsstufe an mehrere Ausgaben der Companion-Augen weiter."""

    def __init__(self, *outputs) -> None:
        self._outputs = outputs

    def update(self, escalation_level: int) -> None:
        for output in self._outputs:
            output.update(escalation_level)


def run(
    camera,
    face_model,
    pose_model,
    phone_detector,
    companion_eyes,
    seconds: float | None,
    phone_every: int,
) -> None:
    """Ein Lernblock ab dem ersten Bild."""
    pixels = camera.read()
    start = last_report = now = time.monotonic()
    companion = Companion(start, companion_eyes)
    timestamp_ms = -1
    frames = total_frames = 0
    last_found = False  # ob die letzte Suche ein Handy fand, für die Ausgabe
    try:
        while seconds is None or now - start < seconds:
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=pixels)
            # MediaPipe verlangt im Videomodus streng wachsende Zeitstempel.
            timestamp_ms = max(timestamp_ms + 1, int((now - start) * 1000))
            present = is_present(pose_model.detect_for_video(image, timestamp_ms).pose_landmarks)
            face_result = face_model.detect_for_video(image, timestamp_ms)
            yaw = face.head_yaw(face_result)
            closure, lowered = face.eye_closure(face_result), face.head_lowered(face_result)
            phone_found_now = None  # auf diesem Bild nicht gesucht
            if total_frames % phone_every == 0:
                result = phone_detector.detect_for_video(image, timestamp_ms)
                phone_found_now = last_found = phone.phone_found(result)
            status = companion.frame(now, present, yaw, closure, lowered, phone_found_now)
            frames += 1
            total_frames += 1
            if now - last_report >= REPORT_SECONDS:
                fps = frames / (now - last_report)
                lids = face.show_lids_and_tilt(closure, lowered)
                print(f"{describe(status, present, yaw, last_found, fps)}, {lids}", flush=True)
                last_report, frames = now, 0
            pixels = camera.read()
            now = time.monotonic()
    except KeyboardInterrupt:
        pass
    now = time.monotonic()
    status = companion.finish(now)
    print(f"Lernzeit: {status.learning_time:.0f} s von {now - start:.0f} s")


def describe(status, present: bool, yaw: float | None, found: bool, fps: float) -> str:
    """Zeile zum Einstellen am Aufbau ohne Lidschluss; Kopfdrehung und Handyfund sind die rohen."""
    direction = status.working_direction_degrees
    return (
        f"Arbeitsrichtung {'wird gemessen' if direction is None else f'{direction:+.0f} Grad'}, "
        f"Kopfdrehung {face.show(yaw)}, anwesend: {'ja' if present else 'nein'}, "
        f"Handy: {'ja' if found else 'nein'}, "
        f"Unterbrechung {status.interruption_time:.0f} s, Anlass: {REASON_NAMES.get(status.distraction, 'keiner')}, "
        f"Lernzeit {status.learning_time:.0f} s, {fps:.1f} Bilder/s"
    )


if __name__ == "__main__":
    main()
