"""Der Companion im Live-Bild: Wegdrehen, Weggehen oder Augen zu machen die Companion-Augen böse.

Aufruf im Wurzelverzeichnis des Repos: python -m clio [--seconds 60]
Strg+C beendet. Die Companion-Augen erscheinen auf den Displays und als Text;
Kamerabilder werden nie ausgegeben.
"""

import argparse
import os
import time

import mediapipe as mp

from clio import face, pose
from clio.camera import open_camera
from clio.companion import Companion
from clio.companion_eyes import CompanionEyes
from clio.console_companion_eyes import ConsoleCompanionEyes
from clio.dashboard_link import DashboardLink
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
    parser.add_argument("--dashboard-url", default=os.environ.get("CLIO_DASHBOARD_URL"),
                        help="Dashboard-URL, z. B. http://127.0.0.1:8080")
    args = parser.parse_args()
    with face.create_landmarker() as face_model, pose.create_landmarker() as pose_model:
        with open_display() as show, open_camera() as camera:
            print(f"Kamera offen, USB: {camera.usb_speed}", flush=True)
            print("Zum Start in die Arbeitsrichtung schauen.", flush=True)
            companion_eyes = AllCompanionEyes(ConsoleCompanionEyes(), CompanionEyes(show))
            run(camera, face_model, pose_model, companion_eyes, args.seconds, args.dashboard_url)


class AllCompanionEyes:
    """Gibt die Eskalationsstufe an mehrere Ausgaben der Companion-Augen weiter."""

    def __init__(self, console, displays: CompanionEyes) -> None:
        self._console = console
        self._displays = displays

    def update(self, escalation_level: int) -> None:
        self._console.update(escalation_level)
        self._displays.update(escalation_level)

    def set_face_art(self, face_art: str) -> None:
        self._displays.set_face_art(face_art)


def run(camera, face_model, pose_model, companion_eyes, seconds: float | None,
        dashboard_url: str | None = None) -> None:
    """Eigenständiger Lernblock oder Pomodoro-Blöcke vom Dashboard."""
    pixels = camera.read()
    start = last_report = now = time.monotonic()
    if dashboard_url:
        companion = DashboardLink(dashboard_url, companion_eyes)
        print("Fokus im Dashboard starten.", flush=True)
    else:
        companion = Companion(start, companion_eyes)
    timestamp_ms = -1
    frames = 0
    try:
        while seconds is None or now - start < seconds:
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=pixels)
            # MediaPipe verlangt im Videomodus streng wachsende Zeitstempel.
            timestamp_ms = max(timestamp_ms + 1, int((now - start) * 1000))
            present = is_present(pose_model.detect_for_video(image, timestamp_ms).pose_landmarks)
            found = face_model.detect_for_video(image, timestamp_ms)
            yaw = face.head_yaw(found)
            closure, lowered = face.eye_closure(found), face.head_lowered(found)
            if dashboard_url:
                status = companion.frame(now, present, yaw, closure, lowered, face.position(found))
            else:
                status = companion.frame(now, present, yaw, closure, lowered)
            frames += 1
            if now - last_report >= REPORT_SECONDS:
                fps = frames / (now - last_report)
                lids = face.show_lids_and_tilt(closure, lowered)
                if status:
                    print(f"{describe(status, present, yaw, fps)}, {lids}", flush=True)
                last_report, frames = now, 0
            pixels = camera.read()
            now = time.monotonic()
    except KeyboardInterrupt:
        pass
    now = time.monotonic()
    status = companion.finish(now)
    if status:
        print(f"Lernzeit: {status.learning_time:.0f} s von {now - start:.0f} s")


def describe(status, present: bool, yaw: float | None, fps: float) -> str:
    """Zeile zum Einstellen am Aufbau ohne Lidschluss; die Kopfdrehung ist die rohe."""
    direction = status.working_direction_degrees
    return (
        f"Arbeitsrichtung {'wird gemessen' if direction is None else f'{direction:+.0f} Grad'}, "
        f"Kopfdrehung {face.show(yaw)}, anwesend: {'ja' if present else 'nein'}, "
        f"Unterbrechung {status.interruption_time:.0f} s, Anlass: {REASON_NAMES.get(status.distraction, 'keiner')}, "
        f"Lernzeit {status.learning_time:.0f} s, {fps:.1f} Bilder/s"
    )


if __name__ == "__main__":
    main()
