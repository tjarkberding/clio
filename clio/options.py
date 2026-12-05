"""Die Optionen beim Start, mit denen sich Zeiten und Schwellen einstellen lassen.

Läuft ohne Kamera und MediaPipe.
"""

import argparse
import dataclasses
import math

from .eyes import MAX_LOWERED_DEGREES, MIN_CLOSED_SCORE
from .learning import Settings

# Verkürzte Zeiten für die Vorführung; Startwerte, noch nicht geprobt.
DEMO_SETTINGS = Settings(
    tolerance=5, escalation=(5, 10, 20), block_duration=2 * 60, pause_duration=30
)
# Option, Feld in Settings, Beschreibung
SECONDS_OPTIONS = (
    ("--block", "block_duration", "Dauer eines Lernblocks"),
    ("--pause", "pause_duration", "Dauer einer Pause"),
    ("--tolerance", "tolerance", "Toleranzschwelle"),
    ("--unknown-gap", "unknown_gap", "erlaubte Lücke in einer Unterbrechung"),
    ("--direction-duration", "working_direction_duration", "Messung der Arbeitsrichtung"),
)
DEGREES_OPTIONS = (
    ("--head-turn-threshold", "head_turn_threshold_degrees", "ab so viel gilt der Kopf als weggedreht"),
    ("--working-direction", "working_direction_degrees", "Arbeitsrichtung vorgeben statt messen"),
)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--demo", action="store_true", help="Demo-Modus mit verkürzten Zeiten")
    for options, metavar in ((SECONDS_OPTIONS, "SEKUNDEN"), (DEGREES_OPTIONS, "GRAD")):
        for option, field, text in options:
            parser.add_argument(option, dest=field, type=float, metavar=metavar, help=text)
    parser.add_argument(
        "--escalation",
        type=float,
        nargs=3,
        metavar=("STUFE1", "STUFE2", "STUFE3"),
        help="Sekunden je Eskalationsstufe",
    )
    parser.add_argument(
        "--closed-score",
        type=_closed_score,
        default=MIN_CLOSED_SCORE,
        help="ab diesem Lidschlusswert sind die Augen zu (Standard: %(default)s)",
    )
    parser.add_argument(
        "--max-lowered",
        type=_finite,
        default=MAX_LOWERED_DEGREES,
        metavar="GRAD",
        help="weiter gesenkt ist der Kopf nicht aufrecht (Standard: %(default)s)",
    )


def settings_from(args: argparse.Namespace) -> Settings:
    """Die Werte der Lernlogik; ValueError, wenn sie sich widersprechen."""
    fields = [field for _, field, _ in SECONDS_OPTIONS + DEGREES_OPTIONS]
    given = {field: getattr(args, field) for field in fields if getattr(args, field) is not None}
    if args.escalation is not None:
        given["escalation"] = tuple(args.escalation)
    return dataclasses.replace(DEMO_SETTINGS if args.demo else Settings(), **given)


def _finite(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise argparse.ArgumentTypeError("muss eine endliche Zahl sein")
    return value


def _closed_score(text: str) -> float:
    value = _finite(text)
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError("muss zwischen 0 und 1 liegen")
    return value
