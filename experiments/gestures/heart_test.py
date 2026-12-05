"""Versuch: Lässt sich ein mit zwei Händen gezeigtes Herz erkennen?

Läuft am Laptop mit der Webcam. Die Bilder werden nur angezeigt, nie gespeichert
oder übertragen. Braucht models/hand_landmarker.task (siehe README.md daneben).

    python experiments/gestures/heart_test.py [--camera 0] [--seconds 60]

q oder Strg+C beendet.
"""

import argparse
import sys
import time
from pathlib import Path

import cv2
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from clio.heart_gesture import HeartGesture, heart_measures, is_heart  # noqa: E402

MODEL = ROOT / "models" / "hand_landmarker.task"
REPORT_SECONDS = 1.0


def main() -> None:
    parser = argparse.ArgumentParser(description="Herz-Geste mit der Webcam testen")
    parser.add_argument("--camera", type=int, default=0, help="Nummer der Webcam")
    parser.add_argument("--seconds", type=float, help="Laufzeit, sonst bis q oder Strg+C")
    args = parser.parse_args()
    if not MODEL.is_file():
        sys.exit(f"Modell fehlt: {MODEL} (siehe experiments/gestures/README.md)")
    options = vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO,
        num_hands=2,
    )
    capture = cv2.VideoCapture(args.camera)
    if not capture.isOpened():
        sys.exit(f"Webcam {args.camera} lässt sich nicht öffnen.")
    try:
        with vision.HandLandmarker.create_from_options(options) as landmarker:
            run(capture, landmarker, args.seconds)
    except KeyboardInterrupt:
        pass
    finally:
        capture.release()
        cv2.destroyAllWindows()


def run(capture, landmarker, seconds: float | None) -> None:
    gesture = HeartGesture()
    hearts = frames = 0
    joyful = False
    detection_time = 0.0
    timestamp_ms = -1
    start = last_report = time.monotonic()
    while seconds is None or time.monotonic() - start < seconds:
        ok, frame = capture.read()
        if not ok:
            sys.exit("Die Webcam liefert kein Bild mehr.")
        height, width = frame.shape[:2]
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        timestamp_ms = max(timestamp_ms + 1, int((time.monotonic() - start) * 1000))
        before = time.monotonic()
        result = landmarker.detect_for_video(image, timestamp_ms)
        now = time.monotonic()
        detection_time += now - before
        frames += 1

        hands = [[(p.x * width, p.y * height) for p in hand] for hand in result.hand_landmarks]
        measures = heart_measures(hands)
        seen = is_heart(hands)
        gesture.see(now, seen)
        was_joyful, joyful = joyful, gesture.react(now, blocked=False)
        if joyful and not was_joyful:
            hearts += 1
            print(f"{now - start:6.1f} s  HERZ erkannt (Nr. {hearts})", flush=True)

        if now - last_report >= REPORT_SECONDS:
            values = "  ".join(f"{k} {v:.2f}" for k, v in measures.items()) if measures else ""
            print(
                f"{frames / (now - last_report):4.1f} Bilder/s, "
                f"{1000 * detection_time / frames:3.0f} ms je Bild, Hände {len(hands)}  {values}",
                flush=True,
            )
            last_report, frames, detection_time = now, 0, 0.0

        show(frame, hands, seen)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    print(f"{hearts} Herz(en) in {time.monotonic() - start:.0f} s")


def show(frame, hands, seen: bool) -> None:
    """Spiegelbild mit den Handpunkten, grün solange ein Herz erkannt wird."""
    color = (0, 255, 0) if seen else (200, 200, 200)
    for hand in hands:
        for x, y in hand:
            cv2.circle(frame, (int(x), int(y)), 4, color, -1)
    cv2.imshow("Herz-Test (q beendet)", cv2.flip(frame, 1))


if __name__ == "__main__":
    main()
