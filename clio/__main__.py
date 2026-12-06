"""Der Companion im Live-Bild: Wegdrehen, Weggehen, Augen zu oder ein Handy machen die Companion-Augen böse,
ein mit zwei Händen gezeigtes Herz erfreut ihn, ein Daumen hoch beschwichtigt ihn.

Aufruf im Wurzelverzeichnis des Repos: python -m clio [--seconds 60] [--demo] [--phone-every 5] [--hand-every 3]
Alle Zeiten und Schwellen zeigt python -m clio --help.
Die Lerneinheit beginnt mit dem ersten Bild, Strg+C beendet sie. Die Companion-Augen erscheinen auf den Displays und als Text,
ab der dritten Eskalationsstufe leuchtet das rote Licht. Die Ansage spielt das Dashboard (clio.server);
Kamerabilder werden nie ausgegeben.
"""

import argparse
import os
import signal
import time

import mediapipe as mp

from clio import face, hands, phone, pose
from clio.camera import open_camera
from clio.companion import Companion
from clio.companion_eyes import CompanionEyes, EyePhase
from clio.console_companion_eyes import ConsoleCompanionEyes
from clio.dashboard_link import DashboardLink
from clio.display import SPI1, open_display
from clio.learning import Reason
from clio.learning_unit import Command, Phase
from clio.options import add_arguments, settings_from
from clio.presence import is_present
from clio.red_light import RedLight, open_red_light
from clio.roarm_flag import open_roarm_flag, validate_flag_angles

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
    parser.add_argument("--dashboard-url", default=os.environ.get("CLIO_DASHBOARD_URL"),
                        help="Dashboard-URL, z. B. http://127.0.0.1:8080")
    parser.add_argument("--roarm-flag-port", help="USB-Port des stationären RoArm-Fahnenhalters")
    parser.add_argument("--roarm-flag-rest-deg", type=float, help="Ellenbogenwinkel bei gesenkter Fahne")
    parser.add_argument("--roarm-flag-up-deg", type=float, help="Ellenbogenwinkel bei gehobener Fahne")
    parser.add_argument(
        "--phone-every",
        type=positive_int,
        default=phone.SEARCH_EVERY,
        help="Handy nur auf jedem so vielten Bild suchen (Standard: %(default)s)",
    )
    parser.add_argument(
        "--hand-every",
        type=positive_int,
        default=hands.SEARCH_EVERY,
        help="Gesten nur auf jedem so vielten Bild suchen (Standard: %(default)s)",
    )
    add_arguments(parser)
    args = parser.parse_args()
    try:
        settings = settings_from(args)
        if args.roarm_flag_port is not None:
            if not args.roarm_flag_port or not args.dashboard_url:
                parser.error("--roarm-flag-port benötigt einen Port und --dashboard-url.")
            validate_flag_angles(args.roarm_flag_rest_deg, args.roarm_flag_up_deg)
        elif args.roarm_flag_rest_deg is not None or args.roarm_flag_up_deg is not None:
            parser.error("RoArm-Fahnenwinkel benötigen --roarm-flag-port.")
    except ValueError as error:
        parser.error(str(error))
    with (
        face.create_landmarker() as face_model,
        pose.create_landmarker() as pose_model,
        phone.create_detector() as phone_detector,
        hands.open_landmarker() as hand_model,
    ):
        with (
            open_display() as show,
            open_camera() as camera,
            open_red_light() as red_light,
            open_roarm_flag(args.roarm_flag_port, rest_degrees=args.roarm_flag_rest_deg,
                            raised_degrees=args.roarm_flag_up_deg) as flag,
        ):
            print(f"Kamera offen, USB: {camera.usb_speed}", flush=True)
            if settings.working_direction_degrees is None:
                print("Zum Start in die Arbeitsrichtung schauen.", flush=True)
            displays = CompanionEyes(show, animated=SPI1.exists())
            outputs = AllOutputs(ConsoleCompanionEyes(), displays, red_light)
            if args.dashboard_url:
                companion = DashboardLink(args.dashboard_url, outputs, settings,
                                          args.closed_score, args.max_lowered, print_summary, flag=flag)
                print("Fokus im Dashboard starten.", flush=True)
            else:
                companion = Companion(outputs, settings, args.closed_score, args.max_lowered)
            run(
                camera,
                face_model,
                pose_model,
                phone_detector,
                hand_model,
                companion,
                args.seconds,
                args.phone_every,
                args.hand_every,
            )


def positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("muss mindestens 1 sein")
    return value


class AllOutputs:
    """Gibt die Eskalationsstufe an Companion-Augen und rotes Licht weiter."""

    def __init__(self, console, displays: CompanionEyes, red_light: RedLight) -> None:
        self._console = console
        self._displays = displays
        self._red_light = red_light
        self._phase: EyePhase | None = None

    def update(self, escalation_level: int, joyful: bool = False) -> None:
        self._console.update(escalation_level, joyful)
        self._displays.update(escalation_level, joyful)
        self._red_light.update(escalation_level)

    def report_level(self, escalation_level: int) -> None:
        """Wie update, aber ohne die Displays: im Dashboard-Modus zeigen sie Phasen."""
        self._console.update(escalation_level)
        self._red_light.update(escalation_level)

    def set_face_art(self, face_art: str) -> None:
        self._displays.set_face_art(face_art)

    def show_phase(self, phase: EyePhase | None, position=None, *, immediate=False) -> None:
        self._displays.show_phase(phase, position, immediate=immediate)
        if phase != self._phase:
            print(f"Companion-Augen: Phase {phase.name.lower() if phase else 'off'}", flush=True)
            self._phase = phase

    def close(self) -> None:
        self._displays.close()


def run(
    camera,
    face_model,
    pose_model,
    phone_detector,
    hand_model,
    companion: Companion | DashboardLink,
    seconds: float | None,
    phone_every: int,
    hand_every: int,
) -> None:
    """Eine Lerneinheit ab dem ersten Bild; solange es keinen Button gibt, startet sie selbst."""
    pixels = camera.read()
    start = last_report = now = time.monotonic()
    if isinstance(companion, Companion):
        companion.command(Command.START, start)
    timestamp_ms = -1
    frames = total_frames = 0
    last_found = False  # ob die letzte Suche ein Handy fand, für die Ausgabe
    stopping = False

    def request_stop(_signal, _frame):
        nonlocal stopping
        stopping = True

    previous_handler = signal.signal(signal.SIGTERM, request_stop)
    try:
        while not stopping and (seconds is None or now - start < seconds):
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=pixels)
            # MediaPipe verlangt im Videomodus streng wachsende Zeitstempel.
            timestamp_ms = max(timestamp_ms + 1, int((now - start) * 1000))
            poses = pose_model.detect_for_video(image, timestamp_ms).pose_landmarks
            present = is_present(poses)
            face_result = face_model.detect_for_video(image, timestamp_ms)
            yaw = face.head_yaw(face_result)
            closure, lowered = face.eye_closure(face_result), face.head_lowered(face_result)
            phone_found_now = None  # auf diesem Bild nicht gesucht
            if total_frames % phone_every == 0:
                result = phone_detector.detect_for_video(image, timestamp_ms)
                phone_found_now = last_found = phone.phone_found(result)
            heart_found = thumb_found = None  # auf diesem Bild nicht gesucht
            if hand_model and total_frames % hand_every == 0:
                heart_found, thumb_found = hands.search(hand_model, image, timestamp_ms, poses,
                                                        companion.is_angry)
            if isinstance(companion, DashboardLink):
                status = companion.frame(now, present, yaw, closure, lowered,
                                         face.position(face_result), phone_found_now, heart_found,
                                         thumb_found)
            else:
                status = companion.frame(now, present, yaw, closure, lowered, phone_found_now,
                                         heart_found, thumb_found=thumb_found)
            frames += 1
            total_frames += 1
            if now - last_report >= REPORT_SECONDS:
                fps = frames / (now - last_report)
                lids = face.show_lids_and_tilt(closure, lowered)
                if status:
                    print(f"{describe(status, present, yaw, last_found, fps)}, {lids}", flush=True)
                last_report, frames = now, 0
            pixels = camera.read()
            now = time.monotonic()
    except KeyboardInterrupt:
        pass
    finally:
        signal.signal(signal.SIGTERM, previous_handler)
    now = time.monotonic()
    if isinstance(companion, DashboardLink):
        companion.finish(now)
        return
    status = companion.command(Command.END, now)
    print_summary(start, companion.timeline(now), status)


def print_summary(start: float, timeline, status) -> None:
    """Zeitleiste und Lernzeit, die Zeiten relativ zu start."""
    for distraction in timeline:
        print(
            f"Ablenkung von {distraction.start - start:.0f} s bis {distraction.end - start:.0f} s: "
            f"{REASON_NAMES[distraction.reason]}"
        )
    print(f"Lernzeit: {status.learning_time:.0f} s von {status.block_time:.0f} s", flush=True)


def describe(status, present: bool, yaw: float | None, found: bool, fps: float) -> str:
    """Zeile zum Einstellen am Aufbau ohne Lidschluss; Kopfdrehung und Handyfund sind die rohen."""
    direction = status.working_direction_degrees
    return (
        f"{PHASE_NAMES[status.phase]}, "
        f"Arbeitsrichtung {'wird gemessen' if direction is None else f'{direction:+.0f} Grad'}, "
        f"Kopfdrehung {face.show(yaw)}, anwesend: {'ja' if present else 'nein'}, "
        f"Handy: {'ja' if found else 'nein'}, "
        f"Unterbrechung {status.interruption_time:.0f} s, Anlass: {REASON_NAMES.get(status.distraction, 'keiner')}, "
        f"Lernzeit {status.learning_time:.0f} s, {fps:.1f} Bilder/s"
    )


if __name__ == "__main__":
    main()
