#!/usr/bin/env python3
"""Read-only USB smoke test for Waveshare RoArm M2/M3 arms."""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from typing import Any

import serial
from serial.tools import list_ports

FEEDBACK_REQUEST = b'{"T":105}\n'
FEEDBACK_RESPONSE_TYPE = 1051
COMMON_FIELDS = {"x", "y", "z"}
M2_FIELDS = {"b", "s", "e", "t"}
M3_FIELDS = {"tit", "b", "s", "e", "t", "r", "g"}


def discover_port() -> str:
    ports = [port.device for port in list_ports.comports()]
    if len(ports) == 1:
        return ports[0]
    if not ports:
        raise RuntimeError("Kein serieller USB-Port gefunden. RoArm verbinden.")
    raise RuntimeError(
        "Mehrere serielle Ports gefunden: "
        + ", ".join(ports)
        + ". Bitte --port angeben."
    )


def parse_feedback(line: bytes) -> tuple[str, dict[str, Any]]:
    try:
        data = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Antwort ist kein gültiges UTF-8-JSON.") from error

    if not isinstance(data, dict):
        raise ValueError("Antwort muss ein JSON-Objekt sein.")
    if data.get("T") != FEEDBACK_RESPONSE_TYPE:
        raise ValueError(
            f"Unerwarteter Antworttyp {data.get('T')!r}; "
            f"erwartet wurde {FEEDBACK_RESPONSE_TYPE}."
        )
    if not COMMON_FIELDS.issubset(data):
        raise ValueError("Antwort enthält nicht alle Positionsfelder x, y, z.")

    if M3_FIELDS.issubset(data):
        model = "RoArm-M3"
        required_fields = COMMON_FIELDS | M3_FIELDS
    elif M2_FIELDS.issubset(data):
        model = "RoArm-M2"
        required_fields = COMMON_FIELDS | M2_FIELDS
    else:
        raise ValueError("Antwort enthält keine vollständigen M2- oder M3-Daten.")

    for field in required_fields:
        value = data[field]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"Feld {field!r} ist kein Zahlenwert.")
        if not math.isfinite(value):
            raise ValueError(f"Feld {field!r} ist nicht endlich.")

    return model, data


def read_feedback(
    connection: serial.Serial, timeout: float = 3.0
) -> tuple[str, dict[str, Any]]:
    connection.reset_input_buffer()
    connection.write(FEEDBACK_REQUEST)
    connection.flush()

    deadline = time.monotonic() + timeout
    last_error: ValueError | None = None
    while time.monotonic() < deadline:
        line = connection.readline()
        if not line:
            continue
        try:
            return parse_feedback(line)
        except ValueError as error:
            last_error = error

    message = f"Keine gültige Positionsantwort innerhalb von {timeout:g} s."
    if last_error is not None:
        message += f" Letzte empfangene Zeile: {last_error}"
    raise TimeoutError(message)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Read-only Verbindungstest für Waveshare RoArm M2/M3."
    )
    parser.add_argument("--port", help="Serieller Port, z. B. /dev/ttyUSB0")
    parser.add_argument("--baudrate", type=int, default=115200)
    parser.add_argument("--timeout", type=float, default=3.0)
    parser.add_argument("--startup-delay", type=float, default=5.0)
    args = parser.parse_args()

    if args.baudrate <= 0:
        parser.error("--baudrate muss größer als 0 sein.")
    if args.timeout <= 0:
        parser.error("--timeout muss größer als 0 sein.")
    if args.startup_delay < 0:
        parser.error("--startup-delay darf nicht negativ sein.")

    try:
        port = args.port or discover_port()
        print(
            "Hinweis: Das Öffnen des USB-Ports kann die Steuerplatine neu starten.",
            flush=True,
        )
        print(f"Öffne {port} mit {args.baudrate} Baud …", flush=True)
        with serial.Serial() as connection:
            connection.port = port
            connection.baudrate = args.baudrate
            connection.timeout = min(args.timeout, 0.25)
            connection.write_timeout = args.timeout
            connection.rts = False
            connection.dtr = False
            connection.open()
            if args.startup_delay:
                time.sleep(args.startup_delay)
            model, feedback = read_feedback(connection, timeout=args.timeout)
    except (
        OSError,
        serial.SerialException,
        RuntimeError,
        TimeoutError,
        ValueError,
    ) as error:
        print(f"FEHLER: {error}", file=sys.stderr)
        return 1

    print(f"OK: {model} antwortet über USB.")
    print(json.dumps(feedback, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
