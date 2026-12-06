#!/usr/bin/env python3
"""Track the active green cheek overlay with a Waveshare RoArm M2."""

from __future__ import annotations

import argparse
import math
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Protocol

import serial

from roarm_usb_tests.roarm_keyboard import (
    JOINT_LIMITS_DEG,
    RoArmController,
)
from roarm_usb_tests.roarm_usb_test import discover_port

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FACE_SAFETY_PYTHON = PROJECT_ROOT / "face_safety" / ".venv" / "bin" / "python"
MAX_TRACK_SPEED_DEG_S = 100.0
MAX_TRACK_DEVIATION_DEG = 180.0
TRACKING_SENSITIVITY = 10.0
TRACK_UPDATE_INTERVAL_S = 0.5
TRACK_DEAD_BAND_DEG = 0.01
START_SHOULDER_DEG = -75.0
MANUAL_OFFSET_STEP_DEG = 15.0
ELBOW_STEP_DEG = 60.0
ELBOW_SPEED_MULTIPLIER = 20.0
TRACKER_KEYS = {
    "left",
    "right",
    "up",
    "down",
    "elbow_step",
    "elbow_reset",
}


@dataclass(frozen=True)
class GreenCenter:
    x: int
    y: int
    width: int
    height: int


class JointTargetSender(Protocol):
    def send_joint_targets(
        self, targets: dict[int, float], speed_deg_s: float
    ) -> None: ...

    def step_elbow(self, delta_deg: float, speed_deg_s: float) -> float: ...


def camera_python_path(path: Path) -> Path:
    expanded = path.expanduser()
    if expanded.is_absolute():
        return expanded
    return Path.cwd() / expanded


def parse_green_center(line: str) -> GreenCenter | None:
    parts = line.split()
    if not parts:
        return None
    if parts[0] != "GREEN_CENTER":
        raise ValueError(f"Unerwartete Ausgabe des Face-Trackers: {line.rstrip()!r}")

    fields: dict[str, str] = {}
    for part in parts[1:]:
        key, separator, value = part.partition("=")
        if not separator or not key or key in fields:
            raise ValueError(f"Ungültiges GREEN_CENTER-Feld: {part!r}")
        fields[key] = value
    if fields.keys() != {"x", "y", "width", "height"}:
        raise ValueError(
            "GREEN_CENTER benötigt genau die Felder x, y, width und height."
        )

    try:
        x, y, width, height = (
            int(fields[key]) for key in ("x", "y", "width", "height")
        )
    except ValueError as error:
        raise ValueError("GREEN_CENTER-Koordinaten müssen ganze Pixelwerte sein.") from error

    if width <= 1 or height <= 1:
        raise ValueError("GREEN_CENTER-Bildabmessungen müssen größer als 1 Pixel sein.")
    if not 0 <= x < width or not 0 <= y < height:
        raise ValueError("GREEN_CENTER liegt außerhalb des Kamerabildes.")
    return GreenCenter(x=x, y=y, width=width, height=height)


def parse_tracker_key(line: str) -> str | None:
    parts = line.split()
    if not parts or parts[0] != "TRACK_KEY":
        return None
    if len(parts) != 2 or not parts[1].startswith("key="):
        raise ValueError(f"Ungültiges TRACK_KEY-Ereignis: {line.rstrip()!r}")
    key = parts[1].partition("=")[2]
    if key not in TRACKER_KEYS:
        raise ValueError(f"Unbekannte TRACK_KEY-Taste: {key!r}")
    return key


def update_manual_offsets(
    key: str,
    base_offset_deg: float,
    shoulder_offset_deg: float,
    max_deviation_deg: float,
) -> tuple[float, float, float, float]:
    steps = {
        "left": (MANUAL_OFFSET_STEP_DEG, 0.0),
        "right": (-MANUAL_OFFSET_STEP_DEG, 0.0),
        "up": (0.0, -MANUAL_OFFSET_STEP_DEG),
        "down": (0.0, MANUAL_OFFSET_STEP_DEG),
    }
    if key not in steps:
        raise ValueError(f"Keine Offset-Taste: {key!r}")
    base_delta, shoulder_delta = steps[key]
    next_base_offset = clamp_to_start_window(
        base_offset_deg + base_delta, 0.0, 1, max_deviation_deg
    )
    next_shoulder_offset = clamp_to_start_window(
        shoulder_offset_deg + shoulder_delta, 0.0, 2, max_deviation_deg
    )
    return (
        next_base_offset,
        next_shoulder_offset,
        next_base_offset - base_offset_deg,
        next_shoulder_offset - shoulder_offset_deg,
    )


def image_center_to_joint_targets(
    center: GreenCenter,
    horizontal_fov_deg: float,
    base_center_deg: float,
    shoulder_center_deg: float,
) -> tuple[float, float]:
    values = (horizontal_fov_deg, base_center_deg, shoulder_center_deg)
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Kamerawinkel und Kalibrierwinkel müssen endlich sein.")
    if not 0 < horizontal_fov_deg < 179:
        raise ValueError("Horizontaler Kamerabildwinkel muss zwischen 0° und 179° liegen.")

    half_width = (center.width - 1) / 2
    half_height = (center.height - 1) / 2
    horizontal_ratio = (center.x - half_width) / half_width
    vertical_ratio = (half_height - center.y) / half_height
    tangent_half_horizontal_fov = math.tan(math.radians(horizontal_fov_deg) / 2)
    horizontal_angle = math.degrees(
        math.atan(horizontal_ratio * tangent_half_horizontal_fov)
    )
    tangent_half_vertical_fov = (
        tangent_half_horizontal_fov * center.height / center.width
    )
    vertical_angle = math.degrees(
        math.atan(vertical_ratio * tangent_half_vertical_fov)
    )

    horizontal_angle *= TRACKING_SENSITIVITY
    vertical_angle *= TRACKING_SENSITIVITY

    # Positive base angles point left; upward cheek movement increases the shoulder angle.
    return base_center_deg - horizontal_angle, shoulder_center_deg + vertical_angle


def clamp_to_start_window(
    target_deg: float,
    start_deg: float,
    joint: int,
    max_deviation_deg: float = MAX_TRACK_DEVIATION_DEG,
) -> float:
    if not all(math.isfinite(value) for value in (target_deg, start_deg, max_deviation_deg)):
        raise ValueError("Ziel, Startwinkel und Bewegungsgrenze müssen endlich sein.")
    if not 0 < max_deviation_deg <= MAX_TRACK_DEVIATION_DEG:
        raise ValueError(
            f"Bewegungsgrenze muss größer als 0° und höchstens "
            f"{MAX_TRACK_DEVIATION_DEG:.0f}° sein."
        )
    if joint not in JOINT_LIMITS_DEG:
        raise ValueError(f"Nicht unterstütztes Gelenk: {joint}")
    lower_limit, upper_limit = JOINT_LIMITS_DEG[joint]
    if not lower_limit <= start_deg <= upper_limit:
        raise ValueError(f"Startwinkel {start_deg:.1f}° für Gelenk {joint} ist ungültig.")

    lower = max(lower_limit, start_deg - max_deviation_deg)
    upper = min(upper_limit, start_deg + max_deviation_deg)
    return min(max(target_deg, lower), upper)


def rate_limited_target(
    current_deg: float,
    requested_deg: float,
    speed_deg_s: float,
    elapsed_s: float,
) -> float:
    values = (current_deg, requested_deg, speed_deg_s, elapsed_s)
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Nachführwerte müssen endlich sein.")
    if not 0 < speed_deg_s <= MAX_TRACK_SPEED_DEG_S:
        raise ValueError(
            f"Nachführgeschwindigkeit muss größer als 0°/s und höchstens "
            f"{MAX_TRACK_SPEED_DEG_S:.0f}°/s sein."
        )
    if elapsed_s < 0:
        raise ValueError("Zeitintervall darf nicht negativ sein.")

    max_step = speed_deg_s * min(elapsed_s, TRACK_UPDATE_INTERVAL_S)
    difference = requested_deg - current_deg
    return current_deg + min(max(difference, -max_step), max_step)


def elbow_command_speed_deg_s(speed_deg_s: float) -> float:
    if not math.isfinite(speed_deg_s) or not 0 < speed_deg_s <= MAX_TRACK_SPEED_DEG_S:
        raise ValueError(
            f"Geschwindigkeit muss größer als 0°/s und höchstens "
            f"{MAX_TRACK_SPEED_DEG_S:.0f}°/s sein."
        )
    return min(
        speed_deg_s * ELBOW_SPEED_MULTIPLIER,
        MAX_TRACK_SPEED_DEG_S,
    )


def track_centers(
    lines: Iterable[str],
    controller: JointTargetSender,
    start_base_deg: float,
    start_shoulder_deg: float,
    start_elbow_deg: float,
    horizontal_fov_deg: float,
    base_center_deg: float,
    shoulder_center_deg: float,
    speed_deg_s: float,
    max_deviation_deg: float,
) -> None:
    commanded_base_deg = start_base_deg
    commanded_shoulder_deg = start_shoulder_deg
    commanded_elbow_deg = start_elbow_deg
    manual_base_offset_deg = 0.0
    manual_shoulder_offset_deg = 0.0
    last_update = time.monotonic() - TRACK_UPDATE_INTERVAL_S

    for line in lines:
        key = parse_tracker_key(line)
        if key in {"elbow_step", "elbow_reset"}:
            elbow_delta_deg = (
                ELBOW_STEP_DEG
                if key == "elbow_step"
                else start_elbow_deg - commanded_elbow_deg
            )
            if not elbow_delta_deg:
                print(
                    f"Ellenbogen bereits auf Startposition: {start_elbow_deg:.1f}°",
                    file=sys.stderr,
                    flush=True,
                )
                continue
            try:
                elbow_speed_deg_s = elbow_command_speed_deg_s(speed_deg_s)
                elbow_target_deg = controller.step_elbow(
                    elbow_delta_deg, elbow_speed_deg_s
                )
            except ValueError as error:
                print(
                    f"Ellenbogen-Bewegung abgelehnt: {error}",
                    file=sys.stderr,
                    flush=True,
                )
            else:
                commanded_elbow_deg = elbow_target_deg
                action = "Startposition" if key == "elbow_reset" else "Ziel"
                print(
                    f"Ellenbogen-{action}: {elbow_target_deg:.1f}°",
                    file=sys.stderr,
                    flush=True,
                )
            continue
        if key is not None:
            (
                manual_base_offset_deg,
                manual_shoulder_offset_deg,
                base_delta,
                shoulder_delta,
            ) = update_manual_offsets(
                key,
                manual_base_offset_deg,
                manual_shoulder_offset_deg,
                max_deviation_deg,
            )
            manual_targets: dict[int, float] = {}
            if base_delta:
                manual_targets[1] = clamp_to_start_window(
                    commanded_base_deg + base_delta,
                    start_base_deg,
                    1,
                    max_deviation_deg,
                )
            if shoulder_delta:
                manual_targets[2] = clamp_to_start_window(
                    commanded_shoulder_deg + shoulder_delta,
                    start_shoulder_deg,
                    2,
                    max_deviation_deg,
                )
            if manual_targets:
                controller.send_joint_targets(manual_targets, speed_deg_s)
                commanded_base_deg = manual_targets.get(1, commanded_base_deg)
                commanded_shoulder_deg = manual_targets.get(2, commanded_shoulder_deg)
            print(
                f"Tracking-Offset: Basis {manual_base_offset_deg:+.1f}°, "
                f"Schulter {manual_shoulder_offset_deg:+.1f}°",
                file=sys.stderr,
                flush=True,
            )
            continue

        center = parse_green_center(line)
        if center is None:
            continue
        now = time.monotonic()
        elapsed = now - last_update
        if elapsed < TRACK_UPDATE_INTERVAL_S:
            continue
        requested_base, requested_shoulder = image_center_to_joint_targets(
            center,
            horizontal_fov_deg,
            base_center_deg + manual_base_offset_deg,
            shoulder_center_deg + manual_shoulder_offset_deg,
        )
        requested_base = clamp_to_start_window(
            requested_base, start_base_deg, 1, max_deviation_deg
        )
        requested_shoulder = clamp_to_start_window(
            requested_shoulder, start_shoulder_deg, 2, max_deviation_deg
        )

        next_base = rate_limited_target(
            commanded_base_deg, requested_base, speed_deg_s, elapsed
        )
        next_shoulder = rate_limited_target(
            commanded_shoulder_deg, requested_shoulder, speed_deg_s, elapsed
        )
        targets = {}
        if abs(next_base - commanded_base_deg) >= TRACK_DEAD_BAND_DEG:
            targets[1] = next_base
        if abs(next_shoulder - commanded_shoulder_deg) >= TRACK_DEAD_BAND_DEG:
            targets[2] = next_shoulder
        if targets:
            controller.send_joint_targets(targets, speed_deg_s)
            if 1 in targets:
                commanded_base_deg = next_base
            if 2 in targets:
                commanded_shoulder_deg = next_shoulder
        last_update = now


def start_face_safety_camera(
    python_executable: Path,
    camera_index: int,
) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [
            str(python_executable),
            "-m",
            "face_safety.app",
            "--camera-index",
            str(camera_index),
        ],
        cwd=PROJECT_ROOT,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        bufsize=1,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Führt Basis und Schulter anhand der grünen Wangenmarkierung nach."
    )
    parser.add_argument("--port", help="Serieller Port, z. B. /dev/ttyUSB0")
    parser.add_argument("--baudrate", type=int, default=115200)
    parser.add_argument("--startup-delay", type=float, default=8.0)
    parser.add_argument(
        "--camera-python",
        type=Path,
        default=DEFAULT_FACE_SAFETY_PYTHON,
        help="Python-Interpreter der separaten face_safety-Umgebung",
    )
    parser.add_argument("--camera-index", type=int, default=0)
    parser.add_argument(
        "--camera-hfov-deg",
        type=float,
        required=True,
        help="Horizontaler Sichtwinkel der Laptop-Kamera; muss kalibriert sein",
    )
    parser.add_argument(
        "--camera-center-base-deg",
        type=float,
        required=True,
        help="Basiswinkel, bei dem die Action-Cam auf die Bildmitte der Laptop-Kamera zeigt",
    )
    parser.add_argument(
        "--camera-center-shoulder-deg",
        type=float,
        help="Schulterwinkel für die Bildmitte; Standard ist die Startposition",
    )
    parser.add_argument(
        "--speed-deg-s",
        type=float,
        default=20.0,
        help="Maximale Nachführgeschwindigkeit (Standard 20, harte Obergrenze 100°/s)",
    )
    parser.add_argument(
        "--max-deviation-deg",
        type=float,
        default=180.0,
        help="Maximale Abweichung von der Startpose (höchstens 180°)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    connection: serial.Serial | None = None
    camera_process: subprocess.Popen[str] | None = None
    try:
        if args.baudrate <= 0:
            raise ValueError("--baudrate muss größer als 0 sein.")
        if args.startup_delay < 0 or not math.isfinite(args.startup_delay):
            raise ValueError("--startup-delay muss endlich und nicht negativ sein.")
        if args.camera_index < 0:
            raise ValueError("--camera-index darf nicht negativ sein.")
        if not 0 < args.camera_hfov_deg < 179:
            raise ValueError("--camera-hfov-deg muss zwischen 0° und 179° liegen.")
        if not JOINT_LIMITS_DEG[1][0] <= args.camera_center_base_deg <= JOINT_LIMITS_DEG[1][1]:
            raise ValueError("--camera-center-base-deg liegt außerhalb des Basisbereichs.")
        if args.camera_center_shoulder_deg is not None and not (
            JOINT_LIMITS_DEG[2][0]
            <= args.camera_center_shoulder_deg
            <= JOINT_LIMITS_DEG[2][1]
        ):
            raise ValueError(
                "--camera-center-shoulder-deg liegt außerhalb des Schulterbereichs."
            )
        if not 0 < args.speed_deg_s <= MAX_TRACK_SPEED_DEG_S:
            raise ValueError(
                f"--speed-deg-s muss größer als 0 und höchstens "
                f"{MAX_TRACK_SPEED_DEG_S:.0f} sein."
            )
        if not 0 < args.max_deviation_deg <= MAX_TRACK_DEVIATION_DEG:
            raise ValueError(
                f"--max-deviation-deg muss größer als 0 und höchstens "
                f"{MAX_TRACK_DEVIATION_DEG:.0f} sein."
            )

        camera_python = camera_python_path(args.camera_python)
        face_app = PROJECT_ROOT / "face_safety" / "app.py"
        if not camera_python.is_file():
            raise RuntimeError(
                f"Face-Safety-Python nicht gefunden: {camera_python}. "
                "Installiere zuerst face_safety/.venv."
            )
        if not face_app.is_file():
            raise RuntimeError(f"Face-Safety-Anwendung nicht gefunden: {face_app}")

        print(
            "WARNUNG: USB-Öffnen startet den RoArm-Controller neu und kann eine "
            "Firmware-Initialfahrt auslösen."
        )
        print(
            "Action-Cam sicher befestigen, Arm stabil aufstellen und den gesamten "
            "Bewegungsbereich samt Kabeln freiräumen."
        )
        if input("Sicherheitsbereich geprüft? Start mit j bestätigen [j/N]: ").strip().lower() not in {
            "j",
            "ja",
            "y",
            "yes",
        }:
            print("Abgebrochen; keine Verbindung geöffnet.")
            return 0

        port = args.port or discover_port()
        connection = serial.Serial()
        connection.port = port
        connection.baudrate = args.baudrate
        connection.timeout = 0.25
        connection.write_timeout = 3.0
        connection.rts = False
        connection.dtr = False
        connection.open()
        print(f"Verbunden mit {port}; warte {args.startup_delay:g} s auf den Controller …")
        if args.startup_delay:
            time.sleep(args.startup_delay)

        controller = RoArmController(connection)
        state = controller.enable_required_torque()
        controller.set_elbow_target_from_state(state)
        state = controller.move_to(2, START_SHOULDER_DEG)
        start_base_deg = math.degrees(state["b"])
        start_shoulder_deg = math.degrees(state["s"])
        if not JOINT_LIMITS_DEG[1][0] <= start_base_deg <= JOINT_LIMITS_DEG[1][1]:
            raise RuntimeError("Die Basis-Startpose liegt außerhalb des Gelenkbereichs.")
        if not JOINT_LIMITS_DEG[2][0] <= start_shoulder_deg <= JOINT_LIMITS_DEG[2][1]:
            raise RuntimeError("Die Schulter-Startpose liegt außerhalb des Gelenkbereichs.")
        shoulder_center_deg = (
            start_shoulder_deg
            if args.camera_center_shoulder_deg is None
            else args.camera_center_shoulder_deg
        )
        print(
            f"Startpose: Basis {start_base_deg:.1f}°, Schulter "
            f"{start_shoulder_deg:.1f}°, Ellenbogen "
            f"{math.degrees(state['e']):.1f}°; max. Abweichung "
            f"±{args.max_deviation_deg:.1f}°."
        )
        camera_process = start_face_safety_camera(camera_python, args.camera_index)
        if camera_process.stdout is None:
            raise RuntimeError("Die Face-Safety-Ausgabe konnte nicht geöffnet werden.")
        print("Face-Tracking aktiv. Q/Esc im Kamerafenster oder Ctrl+C beendet es.")
        track_centers(
            camera_process.stdout,
            controller,
            start_base_deg,
            start_shoulder_deg,
            math.degrees(state["e"]),
            args.camera_hfov_deg,
            args.camera_center_base_deg,
            shoulder_center_deg,
            args.speed_deg_s,
            args.max_deviation_deg,
        )
        camera_process.wait(timeout=3.0)
        if camera_process.returncode != 0:
            raise RuntimeError(
                f"Face-Safety-Prozess endete mit Status {camera_process.returncode}."
            )
        print("Face-Tracking beendet; der Arm hält seine letzte Position.")
        return 0
    except KeyboardInterrupt:
        print("\nAbbruch angefordert; Face-Tracking wird beendet.")
        return 130
    except (
        OSError,
        serial.SerialException,
        RuntimeError,
        subprocess.SubprocessError,
        TimeoutError,
        ValueError,
    ) as error:
        print(f"FEHLER: {error}", file=sys.stderr)
        return 1
    finally:
        try:
            if camera_process is not None and camera_process.poll() is None:
                try:
                    camera_process.terminate()
                except ProcessLookupError:
                    pass
                try:
                    camera_process.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    camera_process.kill()
                    camera_process.wait()
        finally:
            if connection is not None and connection.is_open:
                connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
