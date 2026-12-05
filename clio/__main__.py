"""Der Companion im Live-Bild: Kopf wegdrehen oder Weggehen steigt die Eskalationsleiter hoch.

Aufruf im Wurzelverzeichnis des Repos: python -m clio [--seconds 60] [--audio-device bluealsa]
Strg+C beendet. Die Companion-Augen erscheinen auf den Displays und als Text,
dazu kommen die Ansage über den Bluetooth-Lautsprecher und das rote Licht;
Kamerabilder werden nie ausgegeben.
"""

import argparse
import time

import mediapipe as mp

from clio import face, pose
from clio.announcement import Announcement
from clio.camera import open_camera
from clio.companion import Companion
from clio.companion_eyes import CompanionEyes
from clio.console_companion_eyes import ConsoleCompanionEyes
from clio.display import open_display
from clio.generate_announcements import DIRECTORY as ANNOUNCEMENTS
from clio.learning import Reason
from clio.presence import is_present
from clio.red_light import open_red_light
from clio.speaker import BLUETOOTH_DEVICE, Speaker, bluetooth_player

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
        "--audio-device",
        default=BLUETOOTH_DEVICE,
        help="ALSA-Ausgabe der Ansage (Vorgabe: Bluetooth-Lautsprecher)",
    )
    arguments = parser.parse_args()
    announcements = sorted(ANNOUNCEMENTS.glob("*.wav"))
    if not announcements:
        print(f"Keine Ansagen in {ANNOUNCEMENTS}, siehe docs/pi-einrichtung.md.", flush=True)
    with face.create_landmarker() as face_model, pose.create_landmarker() as pose_model:
        with open_display() as show, open_camera() as camera:
            with Speaker(bluetooth_player(arguments.audio_device)) as speaker:
                with open_red_light() as red_light:
                    print(f"Kamera offen, USB: {camera.usb_speed}", flush=True)
                    print("Zum Start in die Arbeitsrichtung schauen.", flush=True)
                    outputs = AllOutputs(
                        ConsoleCompanionEyes(),
                        CompanionEyes(show),
                        Announcement(speaker, announcements),
                        red_light,
                    )
                    run(camera, face_model, pose_model, outputs, arguments.seconds)


class AllOutputs:
    """Gibt die Eskalationsstufe an alle Ausgaben weiter."""

    def __init__(self, *outputs) -> None:
        self._outputs = outputs

    def update(self, escalation_level: int) -> None:
        for output in self._outputs:
            output.update(escalation_level)


def run(camera, face_model, pose_model, outputs, seconds: float | None) -> None:
    """Ein Lernblock ab dem ersten Bild."""
    pixels = camera.read()
    start = last_report = now = time.monotonic()
    companion = Companion(start, outputs)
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
        f"Unterbrechung {status.interruption_time:.0f} s, Anlass: {REASON_NAMES.get(status.distraction, 'keiner')}, "
        f"Lernzeit {status.learning_time:.0f} s, {fps:.1f} Bilder/s"
    )


if __name__ == "__main__":
    main()
