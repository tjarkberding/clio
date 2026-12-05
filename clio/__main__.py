"""Der Companion im Live-Bild: Wegdrehen, Weggehen oder Augen zu machen die Companion-Augen böse.

Aufruf im Wurzelverzeichnis des Repos: python -m clio [--seconds 60] [--demo]
Alle Zeiten und Schwellen zeigt python -m clio --help.
Die Lerneinheit beginnt mit dem ersten Bild, Strg+C beendet sie. Die Companion-Augen erscheinen auf den Displays und als Text;
Kamerabilder werden nie ausgegeben.
"""

import argparse
import time

import mediapipe as mp

from clio import face, pose
from clio.camera import open_camera
from clio.companion import Companion
from clio.companion_eyes import CompanionEyes
from clio.console_companion_eyes import ConsoleCompanionEyes
from clio.display import open_display
from clio.learning import Reason
from clio.learning_unit import Command, Phase
from clio.options import add_arguments, settings_from
from clio.presence import is_present

REPORT_SECONDS = 1.0
PHASE_NAMES = {Phase.LEARNING_BLOCK: "Lernblock", Phase.PAUSE: "Pause", Phase.ENDED: "beendet"}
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
    add_arguments(parser)
    args = parser.parse_args()
    try:
        settings = settings_from(args)
    except ValueError as error:
        parser.error(str(error))
    with face.create_landmarker() as face_model, pose.create_landmarker() as pose_model:
        with open_display() as show, open_camera() as camera:
            print(f"Kamera offen, USB: {camera.usb_speed}", flush=True)
            if settings.working_direction_degrees is None:
                print("Zum Start in die Arbeitsrichtung schauen.", flush=True)
            companion_eyes = AllCompanionEyes(ConsoleCompanionEyes(), CompanionEyes(show))
            companion = Companion(companion_eyes, settings, args.closed_score, args.max_lowered)
            run(camera, face_model, pose_model, companion, args.seconds)


class AllCompanionEyes:
    """Gibt die Eskalationsstufe an mehrere Ausgaben der Companion-Augen weiter."""

    def __init__(self, *outputs) -> None:
        self._outputs = outputs

    def update(self, escalation_level: int) -> None:
        for output in self._outputs:
            output.update(escalation_level)


def run(camera, face_model, pose_model, companion: Companion, seconds: float | None) -> None:
    """Eine Lerneinheit ab dem ersten Bild; solange es keinen Button gibt, startet sie selbst."""
    pixels = camera.read()
    start = last_report = now = time.monotonic()
    companion.command(Command.START, start)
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
            status = companion.frame(now, present, yaw, closure, lowered)
            frames += 1
            if now - last_report >= REPORT_SECONDS:
                fps = frames / (now - last_report)
                lids = face.show_lids_and_tilt(closure, lowered)
                print(f"{describe(status, present, yaw, fps)}, {lids}", flush=True)
                last_report, frames = now, 0
            pixels = camera.read()
            now = time.monotonic()
    except KeyboardInterrupt:
        pass
    now = time.monotonic()
    status = companion.command(Command.END, now)
    for distraction in companion.timeline(now):
        print(
            f"Ablenkung von {distraction.start - start:.0f} s bis {distraction.end - start:.0f} s: "
            f"{REASON_NAMES[distraction.reason]}"
        )
    print(f"Lernzeit: {status.learning_time:.0f} s von {status.block_time:.0f} s")


def describe(status, present: bool, yaw: float | None, fps: float) -> str:
    """Zeile zum Einstellen am Aufbau ohne Lidschluss; die Kopfdrehung ist die rohe."""
    direction = status.working_direction_degrees
    return (
        f"{PHASE_NAMES[status.phase]}, "
        f"Arbeitsrichtung {'wird gemessen' if direction is None else f'{direction:+.0f} Grad'}, "
        f"Kopfdrehung {face.show(yaw)}, anwesend: {'ja' if present else 'nein'}, "
        f"Unterbrechung {status.interruption_time:.0f} s, Anlass: {REASON_NAMES.get(status.distraction, 'keiner')}, "
        f"Lernzeit {status.learning_time:.0f} s, {fps:.1f} Bilder/s"
    )


if __name__ == "__main__":
    main()
