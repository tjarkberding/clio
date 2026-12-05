#!/usr/bin/env python3
"""Calculate and optionally execute a targeting pose from 3D object coordinates."""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from dataclasses import dataclass
from typing import Iterable

import serial

try:
    from roarm_usb_tests.roarm_usb_test import discover_port, read_feedback
except ModuleNotFoundError:
    from roarm_usb_test import discover_port, read_feedback


BASE_JOINT = 1
SHOULDER_JOINT = 2
ELBOW_JOINT = 3

BASE_LIMIT_DEG = (-180.0, 180.0)
SHOULDER_LIMIT_DEG = (-180.0, 90.0)
ELBOW_LIMIT_DEG = (-180.0, 180.0)


@dataclass(frozen=True)
class Target:
    width_mm: float
    length_mm: float
    height_mm: float


@dataclass(frozen=True)
class Pose:
    base_deg: float
    shoulder_deg: float
    elbow_deg: float | None = None
    objective: float = 0.0


def finite(name: str, value: float) -> float:
    if not math.isfinite(value):
        raise ValueError(f"{name} muss endlich sein.")
    return value


def in_limits(value_deg: float, limits: tuple[float, float]) -> bool:
    return limits[0] <= value_deg <= limits[1]


def forward_planar(
    shoulder_deg: float,
    elbow_deg: float,
    upper_arm_mm: float,
    forearm_mm: float,
) -> tuple[float, float]:
    # In dieser Anwendung zeigt die Schulter bei -90° horizontal nach vorne.
    # 0° ist senkrecht; der Ellenbogen wird relativ zur Schulter gerechnet.
    shoulder_rad = math.radians(shoulder_deg + 90.0)
    elbow_rad = math.radians(elbow_deg)
    radial_mm = upper_arm_mm * math.cos(shoulder_rad)
    radial_mm += forearm_mm * math.cos(shoulder_rad + elbow_rad)
    vertical_mm = upper_arm_mm * math.sin(shoulder_rad)
    vertical_mm += forearm_mm * math.sin(shoulder_rad + elbow_rad)
    return radial_mm, vertical_mm


def objective(
    base_deg: float,
    shoulder_deg: float,
    elbow_deg: float,
    target: Target,
    upper_arm_mm: float,
    forearm_mm: float,
    shoulder_height_mm: float,
) -> float:
    target_radial_mm = math.sqrt(target.width_mm**2 + target.length_mm**2)
    target_vertical_mm = target.height_mm - shoulder_height_mm
    radial_mm, vertical_mm = forward_planar(
        shoulder_deg,
        elbow_deg,
        upper_arm_mm,
        forearm_mm,
    )
    position_error = (
        (radial_mm - target_radial_mm) ** 2
        + (vertical_mm - target_vertical_mm) ** 2
    ) / max(target_radial_mm**2 + target_vertical_mm**2, 1.0)

    predicted_base_deg = math.degrees(
        math.atan2(target.width_mm, target.length_mm)
    )
    base_error = math.radians(base_deg - predicted_base_deg) ** 2
    return position_error + 0.01 * base_error


def candidate_poses(
    target: Target,
    upper_arm_mm: float,
    forearm_mm: float,
    shoulder_height_mm: float,
    grid_step_deg: float,
) -> Iterable[Pose]:
    target_radial_mm = math.sqrt(target.width_mm**2 + target.length_mm**2)
    target_vertical_mm = target.height_mm - shoulder_height_mm
    base_deg = math.degrees(math.atan2(target.width_mm, target.length_mm))

    if not in_limits(base_deg, BASE_LIMIT_DEG):
        raise ValueError(
            f"Berechneter Basiswinkel {base_deg:.1f}° liegt ausserhalb "
            f"{BASE_LIMIT_DEG[0]:.0f}° bis {BASE_LIMIT_DEG[1]:.0f}°."
        )

    shoulder_min, shoulder_max = SHOULDER_LIMIT_DEG
    elbow_min, elbow_max = ELBOW_LIMIT_DEG

    shoulder = shoulder_min
    while shoulder <= shoulder_max:
        elbow = elbow_min
        while elbow <= elbow_max:
            score = objective(
                base_deg,
                shoulder,
                elbow,
                target,
                upper_arm_mm,
                forearm_mm,
                shoulder_height_mm,
            )
            yield Pose(
                base_deg=base_deg,
                shoulder_deg=shoulder,
                elbow_deg=elbow,
                objective=score,
            )
            elbow += grid_step_deg
        shoulder += grid_step_deg


def solve_target(
    target: Target,
    upper_arm_mm: float,
    forearm_mm: float,
    shoulder_height_mm: float,
    grid_step_deg: float = 1.0,
) -> Pose:
    candidates = list(
        candidate_poses(
            target,
            upper_arm_mm,
            forearm_mm,
            shoulder_height_mm,
            grid_step_deg,
        )
    )
    if not candidates:
        raise ValueError("Keine Zielpose gefunden.")
    return min(candidates, key=lambda pose: pose.objective)


def joint_command(joint: int, angle_deg: float) -> dict[str, int | float]:
    limits = {
        BASE_JOINT: BASE_LIMIT_DEG,
        SHOULDER_JOINT: SHOULDER_LIMIT_DEG,
        ELBOW_JOINT: ELBOW_LIMIT_DEG,
    }[joint]
    if not in_limits(angle_deg, limits):
        raise ValueError(
            f"Gelenk {joint}: Sollwinkel {angle_deg:.1f}° ausserhalb "
            f"{limits[0]:.0f}° bis {limits[1]:.0f}°."
        )
    return {
        "T": 121,
        "joint": joint,
        "angle": angle_deg,
        "spd": 100.0,
        "acc": 5.0,
    }


def send_joint(connection: serial.Serial, joint: int, angle_deg: float) -> None:
    payload = json.dumps(
        joint_command(joint, angle_deg),
        separators=(",", ":"),
    ).encode() + b"\n"
    connection.write(payload)
    connection.flush()


def execute_pose(
    connection: serial.Serial,
    pose: Pose,
    elbow_delta_deg: float,
    startup_delay: float,
) -> dict[str, object]:
    if startup_delay:
        time.sleep(startup_delay)

    model, state = read_feedback(connection, timeout=4.0)
    if model != "RoArm-M2":
        raise RuntimeError(f"RoArm-M2 erwartet, erkannt wurde {model}.")

    elbow_state_rad = state["e"]
    if isinstance(elbow_state_rad, bool) or not isinstance(elbow_state_rad, (int, float)):
        raise RuntimeError("Ellenbogen-Telemetrie ist kein Zahlenwert.")
    if not math.isfinite(elbow_state_rad):
        raise RuntimeError("Ellenbogen-Telemetrie ist nicht endlich.")

    elbow_deg = math.degrees(elbow_state_rad) + elbow_delta_deg
    joint_command(BASE_JOINT, pose.base_deg)
    joint_command(SHOULDER_JOINT, pose.shoulder_deg)
    joint_command(ELBOW_JOINT, elbow_deg)

    send_joint(connection, BASE_JOINT, pose.base_deg)
    time.sleep(0.2)
    send_joint(connection, SHOULDER_JOINT, pose.shoulder_deg)
    send_joint(connection, ELBOW_JOINT, elbow_deg)
    return state


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Berechnet eine Zielpose aus Breite, Länge und Höhe.",
    )
    parser.add_argument("--width", type=float, required=True, help="Seitliche Entfernung in mm")
    parser.add_argument("--length", type=float, required=True, help="Entfernung vor dem Arm in mm")
    parser.add_argument("--height", type=float, required=True, help="Zielhöhe in mm")
    parser.add_argument("--upper-arm", type=float, default=235.0, help="Oberarmlänge in mm")
    parser.add_argument("--forearm", type=float, default=205.0, help="Unterarmlänge in mm")
    parser.add_argument("--shoulder-height", type=float, default=120.0, help="Schulterhöhe in mm")
    parser.add_argument("--grid-step", type=float, default=1.0, help="Suchschritt in Grad")
    parser.add_argument("--elbow-delta", type=float, default=5.0, help="Ellenbogenbewegung in Grad")
    parser.add_argument("--port", help="Serieller Port, z. B. /dev/ttyUSB0")
    parser.add_argument("--baudrate", type=int, default=115200)
    parser.add_argument("--startup-delay", type=float, default=0.0)
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Berechnete Basis-/Schulterpose und Ellenbogenbewegung senden",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.upper_arm <= 0 or args.forearm <= 0 or args.shoulder_height < 0:
        parser.error("Armlängen müssen positiv und die Schulterhöhe nicht negativ sein.")
    if args.grid_step <= 0:
        parser.error("--grid-step muss größer als 0 sein.")
    if args.startup_delay < 0:
        parser.error("--startup-delay darf nicht negativ sein.")
    if args.baudrate <= 0:
        parser.error("--baudrate muss größer als 0 sein.")

    try:
        target = Target(
            width_mm=finite("Breite", args.width),
            length_mm=finite("Länge", args.length),
            height_mm=finite("Höhe", args.height),
        )
        pose = solve_target(
            target,
            args.upper_arm,
            args.forearm,
            args.shoulder_height,
            args.grid_step,
        )
        print(
            json.dumps(
                {
                    "base_deg": round(pose.base_deg, 3),
                    "shoulder_deg": round(pose.shoulder_deg, 3),
                    "elbow_deg": round(pose.elbow_deg or 0.0, 3),
                    "objective": round(pose.objective, 6),
                    "elbow_delta_deg": round(args.elbow_delta, 3),
                },
                ensure_ascii=False,
            )
        )

        if not args.execute:
            return 0

        port = args.port or discover_port()
        with serial.Serial(
            port=port,
            baudrate=args.baudrate,
            timeout=0.25,
            write_timeout=3.0,
        ) as connection:
            connection.rts = False
            connection.dtr = False
            execute_pose(
                connection,
                pose,
                args.elbow_delta,
                args.startup_delay,
            )
        return 0
    except (
        OSError,
        serial.SerialException,
        RuntimeError,
        TimeoutError,
        ValueError,
    ) as error:
        print(f"FEHLER: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
