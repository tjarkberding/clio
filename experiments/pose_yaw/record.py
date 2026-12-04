"""Geführte Messung mit der Laptop-Kamera (Wegwerfcode, #17).

Aufruf: python record.py [Kameranummer]
Gespeichert werden nur die Ohrpunkte als Zahlen, keine Bilder. q bricht ab.
"""

import csv
import sys
import time
from datetime import datetime
from pathlib import Path

import cv2
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

from analyze import report

HERE = Path(__file__).resolve().parent
MODEL = HERE.parents[1] / "models" / "pose_landmarker_full.task"
WINDOW = "Clio: Kopfdrehwinkel"
EARS = {"left": 7, "right": 8}  # aus Sicht der gefilmten Person
FIELDS = ["condition", "section", "timestamp_ms"] + [
    f"{source}_{ear}_{value}"
    for source in ("world", "image")
    for ear in EARS
    for value in ("x", "y", "z", "visibility")
]

# (Bedingung, Sekunden, Anweisung)
STILL = ("neutral", 4, "Wieder gerade zum Bildschirm schauen")
LEFT = ("left", 5, "Kopf nach LINKS drehen und halten")
RIGHT = ("right", 5, "Kopf nach RECHTS drehen und halten")
DOWN = ("down", 6, "Kopf SENKEN wie beim Lesen, nicht drehen")
SECTIONS = [
    ("neutral", 5, "Gerade zum Bildschirm schauen"),
    ("still", 10, "Ganz stillhalten, weiter geradeaus"),
    LEFT, STILL, RIGHT, STILL, DOWN, STILL, LEFT, STILL, RIGHT, STILL, DOWN,
]
PREPARE_SECONDS = 3  # Zeit zum Umsetzen, wird nicht aufgezeichnet


def ear_values(result):
    row = {}
    for source, poses in (("world", result.pose_world_landmarks), ("image", result.pose_landmarks)):
        for ear, index in EARS.items():
            for value in ("x", "y", "z", "visibility"):
                row[f"{source}_{ear}_{value}"] = getattr(poses[0][index], value) if poses else ""
    return row


def show(frame, text, status, recording):
    view = cv2.flip(frame, 1)  # wie ein Spiegel, damit links auch links ist
    color = (0, 0, 255) if recording else (0, 200, 255)
    cv2.rectangle(view, (0, 0), (view.shape[1], 70), (0, 0, 0), -1)
    cv2.putText(view, text, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
    cv2.putText(view, status, (10, 56), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 1)
    cv2.imshow(WINDOW, view)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        sys.exit("Abgebrochen.")


def record(camera, landmarker):
    rows = []
    start = time.monotonic()
    for section, (condition, seconds, text) in enumerate(SECTIONS):
        begin = time.monotonic() + PREPARE_SECONDS
        while (now := time.monotonic()) < begin + seconds:
            ok, frame = camera.read()
            if not ok:
                sys.exit("Kamera liefert kein Bild.")
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            timestamp_ms = int((now - start) * 1000)
            result = landmarker.detect_for_video(image, timestamp_ms)
            recording = now >= begin
            if recording:
                rows.append({"condition": condition, "section": section,
                             "timestamp_ms": timestamp_ms, **ear_values(result)})
            left = begin + seconds - now if recording else begin - now
            phase = "MESSUNG" if recording else "bereit machen"
            pose = "" if result.pose_landmarks else "  KEINE POSE"
            show(frame, text, f"{phase} {left:.0f}s  ({section + 1}/{len(SECTIONS)}){pose}", recording)
    return rows


def main():
    if not MODEL.is_file():
        sys.exit(f"Modell fehlt: {MODEL} (siehe docs/experiments/pose-yaw.md)")
    index = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    camera = cv2.VideoCapture(index)
    if not camera.isOpened():
        sys.exit(f"Kamera {index} lässt sich nicht öffnen.")
    options = vision.PoseLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO,
    )
    try:
        with vision.PoseLandmarker.create_from_options(options) as landmarker:
            rows = record(camera, landmarker)
    finally:
        camera.release()
        cv2.destroyAllWindows()

    path = HERE / "recordings" / f"{datetime.now():%Y%m%d-%H%M%S}.csv"
    path.parent.mkdir(exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Gespeichert: {path}")
    with path.open(newline="", encoding="utf-8") as file:
        print(report(list(csv.DictReader(file))))


if __name__ == "__main__":
    main()
