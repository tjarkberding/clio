"""Ausgabe für eine stationäre Fahne am RoArm-Ellenbogen."""

import json
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager

ELBOW_JOINT = 3
MAX_TRAVEL_DEGREES = 60
SPEED_DEGREES_PER_SECOND = 20
ACCELERATION_DEGREES_PER_SECOND_SQUARED = 5
STARTUP_SECONDS = 8
LOGGER = logging.getLogger(__name__)


def validate_flag_angles(rest_degrees: float | None, raised_degrees: float | None) -> None:
    if rest_degrees is None or raised_degrees is None:
        raise ValueError("Für die RoArm-Fahne Ruhe- und Hubwinkel angeben.")
    if not (0 <= rest_degrees <= 180 and 0 <= raised_degrees <= 180):
        raise ValueError("RoArm-Fahnenwinkel müssen zwischen 0° und 180° liegen.")
    if not 0 < abs(raised_degrees - rest_degrees) <= MAX_TRAVEL_DEGREES:
        raise ValueError(f"Der Hub der RoArm-Fahne muss zwischen 0° (exklusiv) und {MAX_TRAVEL_DEGREES}° liegen.")


class RoArmFlag:
    def __init__(self, connection, *, rest_degrees: float, raised_degrees: float, ready_at: float):
        validate_flag_angles(rest_degrees, raised_degrees)
        self._connection = connection
        self._rest_degrees = rest_degrees
        self._raised_degrees = raised_degrees
        self._ready_at = ready_at
        self._raised = False
        self._failed = False

    def update(self, now: float, *, annoyed: bool) -> None:
        if self._failed or now < self._ready_at or annoyed == self._raised:
            return
        command = {
            "T": 121,
            "joint": ELBOW_JOINT,
            "angle": self._raised_degrees if annoyed else self._rest_degrees,
            "spd": SPEED_DEGREES_PER_SECOND,
            "acc": ACCELERATION_DEGREES_PER_SECOND_SQUARED,
        }
        payload = (json.dumps(command) + "\n").encode("ascii")
        try:
            if self._connection.write(payload) != len(payload):
                raise OSError("Unvollständiger Schreibvorgang")
        except OSError as error:
            self._failed = True
            LOGGER.error("RoArm-Fahne bis zum Neustart deaktiviert (%s)", error)
            return
        self._raised = annoyed


@contextmanager
def open_roarm_flag(
    port: str | None,
    *,
    rest_degrees: float | None,
    raised_degrees: float | None,
) -> Iterator[RoArmFlag | None]:
    if port is None:
        yield None
        return

    validate_flag_angles(rest_degrees, raised_degrees)
    try:
        import serial

        connection = serial.Serial(baudrate=115200, write_timeout=0.1, exclusive=True)
        connection.port = port
        connection.rts = False
        connection.dtr = False
        connection.open()
    except (ImportError, OSError) as error:
        LOGGER.error("RoArm-Fahne an %s nicht verfügbar (%s)", port, error)
        yield None
        return

    try:
        yield RoArmFlag(connection, rest_degrees=rest_degrees, raised_degrees=raised_degrees,
                        ready_at=time.monotonic() + STARTUP_SECONDS)
    finally:
        try:
            connection.close()
        except OSError as error:
            LOGGER.error("RoArm-Port %s konnte nicht geschlossen werden (%s)", port, error)
