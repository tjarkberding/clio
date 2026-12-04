"""Kopfdrehwinkel aus den beiden Ohrpunkten von pose_landmarker (Wegwerfcode, #17).

Aufruf: python analyze.py recordings/<datei>.csv
"""

import csv
import math
import statistics
import sys


SOURCES = ("world", "image")


def column(source, ear, value):
    """Spaltenname in der CSV, z. B. world_left_x."""
    return f"{source}_{ear}_{value}"


def _ear_angle(row, source):
    """Winkel der Ohrachse in der X/Z-Ebene; None, wenn keine Pose erkannt wurde."""
    keys = [column(source, ear, axis) for ear in ("left", "right") for axis in "xz"]
    if any(row[key] == "" for key in keys):
        return None
    left_x, left_z, right_x, right_z = (float(row[key]) for key in keys)
    return math.degrees(math.atan2(left_z - right_z, left_x - right_x))


def _visibility(rows, source):
    """Mittlere Sichtbarkeit des jeweils schlechter sichtbaren Ohrs."""
    keys = [column(source, ear, "visibility") for ear in ("left", "right")]
    worst = [min(float(row[k]) for k in keys) for row in rows if all(row.get(k) for k in keys)]
    return statistics.mean(worst) if worst else None


def analyze(rows, source="world"):
    """Winkel in Grad je Bedingung, relativ zu den neutralen Bildern; links positiv.

    source wählt die Punkte: "world" (Meter) oder "image" (Bildkoordinaten).
    """
    by_condition = {}
    for row in rows:
        by_condition.setdefault(row["condition"], []).append(row)
    angles = {c: [_ear_angle(row, source) for row in group] for c, group in by_condition.items()}
    neutral = [a for a in angles.get("neutral", []) if a is not None]
    if not neutral:
        raise ValueError("Keine neutralen Bilder mit erkannter Pose.")
    reference = statistics.mean(neutral)

    result = {}
    for condition, values in angles.items():
        relative = [a - reference for a in values if a is not None]
        result[condition] = {
            "frames": len(relative),
            "missed": len(values) - len(relative),
            "mean": statistics.mean(relative) if relative else None,
            "stdev": statistics.stdev(relative) if len(relative) > 1 else None,
            "min": min(relative, default=None),
            "max": max(relative, default=None),
            "visibility": _visibility(by_condition[condition], source),
        }
    return result


def report(rows):
    """Tabelle für World- und Bildpunkte."""
    lines = []
    for source in SOURCES:
        lines.append(f"\n{source}-Punkte (Grad, links positiv)")
        lines.append("Abschnitt   Bilder  ohne  Mittel  Streuung    Min    Max  Ohr-Sicht")
        for condition, s in analyze(rows, source).items():
            values = " ".join(
                f"{'-':>7}" if s[key] is None else f"{s[key]:7.1f}"
                for key in ("mean", "stdev", "min", "max")
            )
            seen = "-" if s["visibility"] is None else f"{s['visibility']:.2f}"
            lines.append(f"{condition:<11} {s['frames']:6} {s['missed']:5} {values} {seen:>10}")
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(sys.argv[1], newline="", encoding="utf-8") as file:
        print(report(list(csv.DictReader(file))))
