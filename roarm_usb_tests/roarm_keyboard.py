#!/usr/bin/env python3
"""Keyboard UI for centering and jogging a Waveshare RoArm M2."""

from __future__ import annotations

import argparse
import curses
import json
import math
import sys
import time
from typing import Any

import serial

from roarm_usb_tests.roarm_usb_test import discover_port, read_feedback

JOINT_FIELDS = {1: "b", 2: "s"}
JOINT_TORQUE_FIELDS = {1: "torswitchB", 2: "torswitchS"}
JOINT_LIMITS_DEG = {1: (-180.0, 180.0), 2: (-180.0, 90.0)}
ELBOW_JOINT = 3
ELBOW_LIMITS_DEG = (-360.0, 360.0)
ELBOW_TRAVEL_FROM_START_DEG = 360.0
STEP_DEG = 15.0
SPEED_DEG_S = 100.0
ACCELERATION_DEG_S2 = 5.0
POSITION_TOLERANCE_DEG = 2.5
CIRCLE_RADIUS_MM = 40.0
CIRCLE_STEPS = 16
CIRCLE_POSITION_TOLERANCE_MM = 8.0
CIRCLE_JOINT_RADIUS_DEG = 15.0


def key_step(key: int) -> tuple[int, float] | None:
    if key == curses.KEY_LEFT:
        return 1, STEP_DEG
    if key == curses.KEY_RIGHT:
        return 1, -STEP_DEG
    if key == curses.KEY_UP:
        return 2, -STEP_DEG
    if key == curses.KEY_DOWN:
        return 2, STEP_DEG
    return None


def next_target(joint: int, current_deg: float, delta_deg: float) -> float:
    if joint not in JOINT_LIMITS_DEG:
        raise ValueError(f"Nicht unterstütztes Gelenk: {joint}")
    if delta_deg not in (-STEP_DEG, STEP_DEG):
        raise ValueError(f"Ein Tastendruck darf genau {STEP_DEG:.0f}° ändern.")
    if not math.isfinite(current_deg):
        raise ValueError("Aktueller Gelenkwinkel ist ungültig.")

    target = current_deg + delta_deg
    lower, upper = JOINT_LIMITS_DEG[joint]
    if not lower <= target <= upper:
        raise ValueError(
            f"Ziel {target:.1f}° außerhalb des Bereichs "
            f"{lower:.0f}° bis {upper:.0f}°."
        )
    return target


def joint_angle_command(
    joint: int,
    angle_deg: float,
    *,
    elbow_limits_deg: tuple[float, float] | None = None,
) -> dict[str, int | float]:
    if joint == ELBOW_JOINT:
        limits = ELBOW_LIMITS_DEG if elbow_limits_deg is None else elbow_limits_deg
    elif joint in JOINT_LIMITS_DEG:
        if elbow_limits_deg is not None:
            raise ValueError("Benutzerdefinierte Grenzen sind nur für den Ellenbogen erlaubt.")
        limits = JOINT_LIMITS_DEG[joint]
    else:
        raise ValueError(f"Nicht unterstütztes Gelenk: {joint}")
    if not all(math.isfinite(value) for value in limits) or limits[0] > limits[1]:
        raise ValueError("Gelenkgrenzen müssen endlich und aufsteigend sein.")
    if not math.isfinite(angle_deg):
        raise ValueError("Zielwinkel ist ungültig.")
    lower, upper = limits
    if not lower <= angle_deg <= upper:
        raise ValueError(
            f"Ziel {angle_deg:.1f}° außerhalb des Bereichs "
            f"{lower:.0f}° bis {upper:.0f}°."
        )
    return {
        "T": 121,
        "joint": joint,
        "angle": angle_deg,
        "spd": SPEED_DEG_S,
        "acc": ACCELERATION_DEG_S2,
    }


def circle_points(state: dict[str, Any], radius_mm: float = CIRCLE_RADIUS_MM) -> list[dict[str, float]]:
    if radius_mm <= 0 or not math.isfinite(radius_mm):
        raise ValueError("Der Kreisradius muss größer als 0 und endlich sein.")

    center_x = float(state["x"])
    center_z = float(state["z"])
    center_y = float(state["y"])
    if not all(math.isfinite(value) for value in (center_x, center_y, center_z)):
        raise ValueError("Die aktuelle Endeffektorposition ist ungültig.")

    points: list[dict[str, float]] = []
    for step in range(CIRCLE_STEPS):
        angle = 2 * math.pi * step / CIRCLE_STEPS
        points.append(
            {
                "x": center_x + radius_mm * math.cos(angle),
                "y": center_y,
                "z": center_z + radius_mm * math.sin(angle),
            }
        )
    return points


def coordinate_command(point: dict[str, float]) -> dict[str, int | float]:
    values = (point["x"], point["y"], point["z"])
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Der Zielpunkt des Kreises ist ungültig.")
    return {
        "T": 104,
        "x": point["x"],
        "y": point["y"],
        "z": point["z"],
    }


def joint_circle_points(
    state: dict[str, Any],
    radius_deg: float = CIRCLE_JOINT_RADIUS_DEG,
) -> list[tuple[float, float]]:
    if radius_deg <= 0 or not math.isfinite(radius_deg):
        raise ValueError("Der Gelenkkreis-Radius muss größer als 0 und endlich sein.")

    center_base = math.degrees(state["b"])
    center_shoulder = math.degrees(state["s"])
    points: list[tuple[float, float]] = []

    for step in range(CIRCLE_STEPS):
        angle = 2 * math.pi * step / CIRCLE_STEPS
        base_deg = center_base + radius_deg * math.cos(angle)
        shoulder_deg = center_shoulder + radius_deg * math.sin(angle)

        for joint, joint_deg in ((1, base_deg), (2, shoulder_deg)):
            lower, upper = JOINT_LIMITS_DEG[joint]
            if not lower <= joint_deg <= upper:
                raise ValueError(
                    f"Gelenkkreis verlässt den Winkelbereich: "
                    f"Gelenk {joint} bei {joint_deg:.1f}° "
                    f"(erlaubt {lower:.0f}° bis {upper:.0f}°)."
                )
        points.append((base_deg, shoulder_deg))

    return points


def validate_joint_state(state: dict[str, Any]) -> None:
    for joint, field in JOINT_FIELDS.items():
        angle_deg = state[field]
        if isinstance(angle_deg, bool) or not isinstance(angle_deg, (int, float)):
            raise ValueError(
                f"Telemetrie für Gelenk {joint} enthält keinen Zahlenwert."
            )
        if not math.isfinite(angle_deg):
            raise ValueError(
                f"Telemetrie für Gelenk {joint} ist nicht endlich."
            )


class RoArmController:
    def __init__(self, connection: serial.Serial) -> None:
        self.connection = connection
        self._elbow_target_deg: float | None = None
        self._elbow_start_deg: float | None = None

    def read_state(self) -> dict[str, Any]:
        model, state = read_feedback(self.connection, timeout=1.0)
        if model != "RoArm-M2":
            raise RuntimeError(f"RoArm-M2 erwartet, erkannt wurde {model}.")
        validate_joint_state(state)
        return state

    def _send(self, command: dict[str, int | float]) -> None:
        payload = json.dumps(command, separators=(",", ":")).encode() + b"\n"
        self.connection.write(payload)
        self.connection.flush()

    def set_elbow_target_from_state(self, state: dict[str, Any]) -> None:
        elbow_rad = state.get("e")
        if isinstance(elbow_rad, bool) or not isinstance(elbow_rad, (int, float)):
            raise RuntimeError("Ellenbogen-Telemetrie ist kein Zahlenwert.")
        if not math.isfinite(elbow_rad):
            raise RuntimeError("Ellenbogen-Telemetrie ist nicht endlich.")
        target_deg = math.degrees(elbow_rad)
        if not math.isfinite(target_deg):
            raise RuntimeError("Ellenbogen-Winkel ist nicht endlich.")
        self._elbow_target_deg = target_deg
        self._elbow_start_deg = target_deg

    def step_elbow(self, delta_deg: float, speed_deg_s: float) -> float:
        if self._elbow_target_deg is None or self._elbow_start_deg is None:
            raise RuntimeError("Ellenbogen-Zielwinkel wurde noch nicht initialisiert.")
        if not math.isfinite(delta_deg):
            raise ValueError("Ellenbogen-Schritt muss endlich sein.")
        if not math.isfinite(speed_deg_s) or not 0 < speed_deg_s <= SPEED_DEG_S:
            raise ValueError(
                f"Geschwindigkeit muss größer als 0 und höchstens "
                f"{SPEED_DEG_S:.0f}°/s sein."
            )

        target_deg = self._elbow_target_deg + delta_deg
        elbow_limits_deg = (
            self._elbow_start_deg - ELBOW_TRAVEL_FROM_START_DEG,
            self._elbow_start_deg + ELBOW_TRAVEL_FROM_START_DEG,
        )
        if math.isclose(
            target_deg, elbow_limits_deg[0], rel_tol=0.0, abs_tol=1e-9
        ):
            target_deg = elbow_limits_deg[0]
        elif math.isclose(
            target_deg, elbow_limits_deg[1], rel_tol=0.0, abs_tol=1e-9
        ):
            target_deg = elbow_limits_deg[1]
        command = joint_angle_command(
            ELBOW_JOINT,
            target_deg,
            elbow_limits_deg=elbow_limits_deg,
        )
        state = self.read_state()
        for joint, torque_field in JOINT_TORQUE_FIELDS.items():
            if state.get(torque_field) != 1:
                raise RuntimeError(
                    f"Drehmoment für Gelenk {joint} ist nicht bestätigt "
                    f"({torque_field}={state.get(torque_field)!r})."
                )
        elbow_torque = state.get("torswitchE")
        if elbow_torque is not None and elbow_torque != 1:
            raise RuntimeError(
                "Drehmoment für den Ellenbogen ist nicht bestätigt "
                f"(torswitchE={elbow_torque!r})."
            )

        command["spd"] = speed_deg_s
        self._send(command)
        self._elbow_target_deg = target_deg
        return target_deg

    def send_joint_targets(
        self,
        targets: dict[int, float],
        speed_deg_s: float,
    ) -> None:
        if not math.isfinite(speed_deg_s) or not 0 < speed_deg_s <= SPEED_DEG_S:
            raise ValueError(
                f"Geschwindigkeit muss größer als 0 und höchstens "
                f"{SPEED_DEG_S:.0f}°/s sein."
            )
        if any(joint not in JOINT_TORQUE_FIELDS for joint in targets):
            raise ValueError("Tracking-Ziele sind nur für Basis und Schulter erlaubt.")
        commands = {
            joint: joint_angle_command(joint, angle_deg)
            for joint, angle_deg in targets.items()
        }
        state = self.read_state()
        for joint in commands:
            torque_field = JOINT_TORQUE_FIELDS[joint]
            if state.get(torque_field) != 1:
                raise RuntimeError(
                    f"Drehmoment für Gelenk {joint} ist nicht bestätigt "
                    f"({torque_field}={state.get(torque_field)!r})."
                )

        for command in commands.values():
            command["spd"] = speed_deg_s
            self._send(command)

    def enable_required_torque(self) -> dict[str, Any]:
        self._send({"T": 210, "cmd": 1})
        deadline = time.monotonic() + 8.0
        last_state: dict[str, Any] = {}
        while time.monotonic() < deadline:
            last_state = self.read_state()
            if (
                last_state.get(JOINT_TORQUE_FIELDS[1]) == 1
                and last_state.get(JOINT_TORQUE_FIELDS[2]) == 1
            ):
                return last_state
            time.sleep(0.25)
        raise RuntimeError(
            "Drehmoment für Basis und Schulter nicht bestätigt: "
            f"Basis={last_state.get(JOINT_TORQUE_FIELDS[1])!r}, "
            f"Schulter={last_state.get(JOINT_TORQUE_FIELDS[2])!r}."
        )

    def move_to(self, joint: int, target_deg: float) -> dict[str, Any]:
        if joint not in JOINT_TORQUE_FIELDS:
            raise ValueError("Direkte Bewegungen sind nur für Basis und Schulter erlaubt.")
        command = joint_angle_command(joint, target_deg)
        state = self.read_state()
        torque_field = JOINT_TORQUE_FIELDS[joint]
        if state.get(torque_field) != 1:
            raise RuntimeError(
                f"Drehmoment für Gelenk {joint} ist nicht bestätigt "
                f"({torque_field}={state.get(torque_field)!r})."
            )

        current_deg = math.degrees(state[JOINT_FIELDS[joint]])
        self._send(command)
        timeout = max(4.0, abs(target_deg - current_deg) / SPEED_DEG_S * 2 + 3)
        deadline = time.monotonic() + timeout
        stable_samples = 0
        last_state = state
        while time.monotonic() < deadline:
            last_state = self.read_state()
            current_deg = math.degrees(last_state[JOINT_FIELDS[joint]])
            if abs(current_deg - target_deg) <= POSITION_TOLERANCE_DEG:
                stable_samples += 1
                if stable_samples >= 2:
                    return last_state
            else:
                stable_samples = 0
            time.sleep(0.1)

        raise TimeoutError(
            f"Gelenk {joint} erreichte {target_deg:.1f}° nicht; "
            f"gemeldet wurden {current_deg:.1f}°."
        )

    def center_axes(self) -> dict[str, Any]:
        state = self.enable_required_torque()
        for joint in (1, 2):
            current_deg = math.degrees(state[JOINT_FIELDS[joint]])
            if abs(current_deg) <= POSITION_TOLERANCE_DEG:
                continue
            state = self.move_to(joint, 0.0)
        return state

    def draw_circle(self, radius_mm: float = CIRCLE_RADIUS_MM) -> dict[str, Any]:
        state = self.read_state()
        points = circle_points(state, radius_mm)
        last_state = state

        for point in points:
            self._send(coordinate_command(point))
            deadline = time.monotonic() + 6.0
            stable_samples = 0
            while time.monotonic() < deadline:
                last_state = self.read_state()
                distance = math.sqrt(
                    (last_state["x"] - point["x"]) ** 2
                    + (last_state["y"] - point["y"]) ** 2
                    + (last_state["z"] - point["z"]) ** 2
                )
                if distance <= CIRCLE_POSITION_TOLERANCE_MM:
                    stable_samples += 1
                    if stable_samples >= 2:
                        break
                else:
                    stable_samples = 0
                time.sleep(0.1)
            else:
                raise TimeoutError(
                    "Der Kreispunkt "
                    f"({point['x']:.1f}, {point['y']:.1f}, {point['z']:.1f}) mm "
                    f"wurde nicht erreicht; gemeldet wurden "
                    f"({last_state['x']:.1f}, {last_state['y']:.1f}, "
                    f"{last_state['z']:.1f}) mm."
                )

        return last_state

    def draw_joint_circle(
        self,
        radius_deg: float = CIRCLE_JOINT_RADIUS_DEG,
    ) -> dict[str, Any]:
        state = self.read_state()
        points = joint_circle_points(state, radius_deg)
        last_state = state

        for base_deg, shoulder_deg in points:
            self._send(joint_angle_command(1, base_deg))
            self._send(joint_angle_command(2, shoulder_deg))

            deadline = time.monotonic() + 6.0
            stable_samples = 0
            while time.monotonic() < deadline:
                last_state = self.read_state()
                base_error = abs(math.degrees(last_state["b"]) - base_deg)
                shoulder_error = abs(math.degrees(last_state["s"]) - shoulder_deg)
                if (
                    base_error <= POSITION_TOLERANCE_DEG
                    and shoulder_error <= POSITION_TOLERANCE_DEG
                ):
                    stable_samples += 1
                    if stable_samples >= 2:
                        break
                else:
                    stable_samples = 0
                time.sleep(0.1)
            else:
                raise TimeoutError(
                    f"Der Gelenkkreispunkt ({base_deg:.1f}°, "
                    f"{shoulder_deg:.1f}°) wurde nicht erreicht; gemeldet wurden "
                    f"({math.degrees(last_state['b']):.1f}°, "
                    f"{math.degrees(last_state['s']):.1f}°)."
                )

        return last_state


def _draw(screen: Any, state: dict[str, Any], message: str) -> None:
    screen.erase()
    height, width = screen.getmaxyx()
    lines = [
        "Waveshare RoArm M2 — Tastatursteuerung",
        f"Basis: {math.degrees(state['b']):6.1f}°    Schulter: "
        f"{math.degrees(state['s']):6.1f}°",
        "",
        f"← / →  Basis: +{STEP_DEG:.0f}° links / −{STEP_DEG:.0f}° rechts",
        f"↑ / ↓  Schulter: −{STEP_DEG:.0f}° hoch / +{STEP_DEG:.0f}° runter",
        f"Geschwindigkeit: {SPEED_DEG_S:.0f}°/s",
        f"t: 3D-Kreis einmal zeichnen",
        f"r: Gelenkkreis einmal zeichnen    q: Beenden",
        "",
        message,
    ]
    for row, line in enumerate(lines[:height]):
        screen.addnstr(row, 0, line, max(0, width - 1))
    screen.refresh()


def keyboard_ui(screen: Any, controller: RoArmController, state: dict[str, Any]) -> None:
    screen.keypad(True)
    screen.timeout(250)
    message = f"Pfeiltasten bewegen jeweils genau {STEP_DEG:.0f}°."
    while True:
        _draw(screen, state, message)
        key = screen.getch()
        if key in (ord("q"), 27):
            return
        if key == ord("t"):
            try:
                state = controller.draw_circle()
                message = "Ein Kreis wurde gezeichnet."
            except (OSError, serial.SerialException, RuntimeError, TimeoutError, ValueError) as error:
                message = str(error)
            continue
        if key == ord("r"):
            try:
                state = controller.draw_joint_circle()
                message = "Gelenkkreis wurde gezeichnet."
            except (OSError, serial.SerialException, RuntimeError, TimeoutError, ValueError) as error:
                message = str(error)
            continue

        step = key_step(key)
        if step is None:
            continue
        joint, delta_deg = step
        current_deg = math.degrees(state[JOINT_FIELDS[joint]])
        try:
            target_deg = next_target(joint, current_deg, delta_deg)
            state = controller.move_to(joint, target_deg)
            message = f"Gelenk {joint}: {target_deg:.1f}°"
        except (OSError, serial.SerialException, RuntimeError, TimeoutError, ValueError) as error:
            message = str(error)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Zentriert Basis/Schulter und steuert den RoArm M2 mit Pfeiltasten."
    )
    parser.add_argument("--port", help="Serieller Port, z. B. /dev/ttyUSB0")
    parser.add_argument("--baudrate", type=int, default=115200)
    parser.add_argument("--startup-delay", type=float, default=8.0)
    args = parser.parse_args()

    if args.baudrate <= 0:
        parser.error("--baudrate muss größer als 0 sein.")
    if args.startup_delay < 0:
        parser.error("--startup-delay darf nicht negativ sein.")

    print(
        "Warnung: USB-Öffnen startet den Controller neu; die Firmware kann "
        "dabei selbstständig eine Initialfahrt ausführen."
    )
    print(
        "Vor dem Start Arm stabil aufstellen und Bewegungsbereich samt Kabeln "
        "freimachen."
    )
    if input("Sicherheitsbereich geprüft? Start mit j bestätigen [j/N]: ").strip().lower() not in {
        "j",
        "ja",
        "y",
        "yes",
    }:
        print("Abgebrochen; keine Verbindung geöffnet.")
        return 0

    connection: serial.Serial | None = None
    try:
        port = args.port or discover_port()
        connection = serial.Serial()
        connection.port = port
        connection.baudrate = args.baudrate
        connection.timeout = 0.25
        connection.write_timeout = 3.0
        connection.rts = False
        connection.dtr = False
        connection.open()
        print(f"Verbunden mit {port}; warte {args.startup_delay:g} s auf den Start …")
        if args.startup_delay:
            time.sleep(args.startup_delay)

        controller = RoArmController(connection)
        state = controller.read_state()
        print("Richte Basis und Schulter auf 0° aus …")
        state = controller.center_axes()
        print("Zentriert. Pfeiltasten steuern; q beendet die UI.")
        curses.wrapper(keyboard_ui, controller, state)
        print("UI beendet; Drehmoment bleibt eingeschaltet.")
        return 0
    except (
        OSError,
        serial.SerialException,
        RuntimeError,
        TimeoutError,
        ValueError,
        curses.error,
    ) as error:
        print(f"FEHLER: {error}", file=sys.stderr)
        return 1
    finally:
        if connection is not None and connection.is_open:
            connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
