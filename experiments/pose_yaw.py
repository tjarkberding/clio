#!/usr/bin/env python3
"""Analyze head yaw from recorded pose_landmarker ear landmarks."""

import argparse
import csv
import json
import math
import statistics
import sys


def ear_axis(row):
    dx = float(row["right_x"]) - float(row["left_x"])
    dz = float(row["right_z"]) - float(row["left_z"])
    length = math.hypot(dx, dz)
    if not math.isfinite(length) or length == 0:
        raise ValueError("ear landmarks must define a finite, non-zero X/Z axis")
    return dx / length, dz / length


def angle_from_neutral(axis, neutral_axis):
    cross = neutral_axis[0] * axis[1] - neutral_axis[1] * axis[0]
    dot = neutral_axis[0] * axis[0] + neutral_axis[1] * axis[1]
    return math.degrees(math.atan2(cross, dot))


def analyze_rows(rows):
    rows = list(rows)
    neutral = [ear_axis(row) for row in rows if row["condition"].strip().lower() == "neutral"]
    if not neutral:
        raise ValueError("input must contain at least one row with condition=neutral")

    neutral_axis = (
        statistics.mean(axis[0] for axis in neutral),
        statistics.mean(axis[1] for axis in neutral),
    )
    norm = math.hypot(*neutral_axis)
    if norm == 0:
        raise ValueError("neutral ear axes cancel out; record a consistent neutral pose")
    neutral_axis = neutral_axis[0] / norm, neutral_axis[1] / norm

    frames = []
    for index, row in enumerate(rows):
        condition = row["condition"].strip().lower()
        angle = angle_from_neutral(ear_axis(row), neutral_axis)
        frames.append(
            {
                "timestamp_ms": row.get("timestamp_ms") or index,
                "condition": condition,
                "yaw_degrees": angle,
            }
        )

    summary = {}
    for condition in sorted({frame["condition"] for frame in frames}):
        values = [frame["yaw_degrees"] for frame in frames if frame["condition"] == condition]
        summary[condition] = {
            "samples": len(values),
            "mean_degrees": statistics.mean(values),
            "stdev_degrees": statistics.stdev(values) if len(values) > 1 else None,
            "min_degrees": min(values),
            "max_degrees": max(values),
        }
    return {"frames": frames, "summary": summary}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", help="CSV with condition,left_x,left_z,right_x,right_z columns")
    args = parser.parse_args()

    try:
        with open(args.csv_file, newline="", encoding="utf-8") as source:
            result = analyze_rows(csv.DictReader(source))
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))
    json.dump(result, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
