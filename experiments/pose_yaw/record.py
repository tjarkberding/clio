"""Geführte Messung mit der Laptop-Kamera (Wegwerfcode, #17).

Aufruf: python record.py [Kameranummer]
Gespeichert werden nur die Ohrpunkte als Zahlen, keine Bilder. q bricht ab.
"""

import csv
import sys
import time
import winsound
from datetime import datetime
from pathlib import Path

import cv2
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

from analyze import SOURCES, column, report

HERE = Path(__file__).resolve().parent
MODEL = HERE.parents[1] / "models" / "pose_landmarker_full.task"
WINDOW = "Clio: Kopfdrehwinkel"
EARS = {"left": 7, "right": 8}  # aus Sicht der gefilmten Person
VALUES = ("x", "y", "z", "visibility")
FIELDS = ["condition", "timestamp_ms"] + [
    column(source, ear, value) for source in SOURCES for ear in EARS for value in VALUES
]

# (Bedingung, Sekunden, Anweisung)
BACK = "Wieder gerade zum Bildschirm schauen"
LEFT = "Kopf nach LINKS drehen und halten"
RIGHT = "Kopf nach RECHTS drehen und halten"
DOWN = "Kopf SENKEN wie beim Lesen, nicht drehen"
# Nur "neutral" bildet den Nullpunkt; jede Wiederholung wird einzeln ausgewertet.
SECTIONS = [
    ("neutral", 5, "Gerade zum Bildschirm schauen"),
    ("still", 10, "Ganz stillhalten, weiter geradeaus"),
    ("left1", 5, LEFT), ("back1", 4, BACK),
    ("right1", 5, RIGHT), ("back2", 4, BACK),
    ("down1", 6, DOWN), ("back3", 4, BACK),
    ("left2", 5, LEFT), ("back4", 4, BACK),
    ("right2", 5, RIGHT), ("back5", 4, BACK),
    ("down2", 6, DOWN),
]
PREPARE_SECONDS = 3  # Zeit zum Umsetzen, wird nicht aufgezeichnet


def ear_values(result):
    row = {}
    for source, poses in zip(SOURCES, (result.pose_world_landmarks, result.pose_landmarks)):
        for ear, index in EARS.items():
            for value in VALUES:
                row[column(source, ear, value)] = getattr(poses[0][index], value) if poses else ""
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


def read_frame(camera):
    for _ in range(30):  # beim Start liefert die Kamera manchmal noch nichts
        ok, frame = camera.read()
        if ok:
            return frame
        time.sleep(0.1)
    sys.exit("Kamera liefert kein Bild.")


def record(camera, landmarker, rows):
    """Hängt an rows an, damit bei einem Abbruch nichts verloren geht."""
    start = time.perf_counter()
    timestamp_ms = -1
    for number, (condition, seconds, text) in enumerate(SECTIONS, 1):
        winsound.Beep(880, 200)  # neue Anweisung, auch mit gesenktem Kopf hörbar
        begin = time.perf_counter() + PREPARE_SECONDS
        while (now := time.perf_counter()) < begin + seconds:
            frame = read_frame(camera)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            timestamp_ms = max(timestamp_ms + 1, int((now - start) * 1000))
            result = landmarker.detect_for_video(image, timestamp_ms)
            recording = now >= begin
            if recording:
                rows.append({"condition": condition, "timestamp_ms": timestamp_ms, **ear_values(result)})
            remaining = begin + seconds - now if recording else begin - now
            phase = "MESSUNG" if recording else "bereit machen"
            pose = "" if result.pose_landmarks else "  KEINE POSE"
            show(frame, text, f"{phase} {remaining:.0f}s  ({number}/{len(SECTIONS)}){pose}", recording)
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
    rows = []
    try:
        with vision.PoseLandmarker.create_from_options(options) as landmarker:
            record(camera, landmarker, rows)
    finally:
        camera.release()
        cv2.destroyAllWindows()
        if rows:
            save_and_report(rows)


def save_and_report(rows):
    path = HERE / "recordings" / f"{datetime.now():%Y%m%d-%H%M%S}.csv"
    path.parent.mkdir(exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Gespeichert: {path}")
    with path.open(newline="", encoding="utf-8") as file:
        try:
            print(report(list(csv.DictReader(file))))
        except ValueError as error:
            print(error)


if __name__ == "__main__":
    main()
