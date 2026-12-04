import argparse
import math
import sys
import time
from collections.abc import Sequence

import cv2
import mediapipe as mp

from .config import build_argument_parser
from .gaze import GazeCalibration, TARGETS, gaze_feature, is_on_display


WINDOW_NAME = "Clio Eye Tracking - Blickrichtungs-Schaetzung"
SETTLE_SECONDS = 1.0
RAY_LENGTH_PIXELS = 90


def _landmark_pixel(landmark: object, width: int, height: int) -> tuple[int, int]:
    return round(landmark.x * width), round(landmark.y * height)


def _draw_face_overlay(
    frame: object, landmarks: Sequence[object]
) -> None:
    height, width = frame.shape[:2]
    for index in (33, 133, 159, 145, 362, 263, 386, 374):
        point = _landmark_pixel(landmarks[index], width, height)
        cv2.circle(frame, point, 3, (0, 220, 255), -1)

    eye_specs = (
        (468, 33, 133, 159, 145),
        (473, 362, 263, 386, 374),
    )
    for iris_index, corner_a, corner_b, lid_a, lid_b in eye_specs:
        iris = landmarks[iris_index]
        start = _landmark_pixel(iris, width, height)
        cv2.circle(frame, start, 5, (0, 255, 0), 2)
        eye_width = abs(landmarks[corner_a].x - landmarks[corner_b].x)
        center_x = (landmarks[corner_a].x + landmarks[corner_b].x) / 2
        center_y = (landmarks[lid_a].y + landmarks[lid_b].y) / 2
        dx = (iris.x - center_x) / max(eye_width / 2, 1e-6)
        dy = (iris.y - center_y) / max(eye_width / 2, 1e-6)
        direction_x, direction_y = dx, dy - 0.3
        direction_length = math.hypot(direction_x, direction_y)
        if direction_length <= 1e-6:
            direction_x, direction_y, direction_length = 0.0, -1.0, 1.0
        ray_end = (
            round(start[0] + direction_x / direction_length * RAY_LENGTH_PIXELS),
            round(start[1] + direction_y / direction_length * RAY_LENGTH_PIXELS),
        )
        cv2.arrowedLine(frame, start, ray_end, (255, 180, 0), 2, tipLength=0.2)


def _draw_target(frame: object, target: tuple[float, float]) -> None:
    height, width = frame.shape[:2]
    center = round(target[0] * width), round(target[1] * height)
    cv2.circle(frame, center, 15, (0, 0, 255), 2)
    cv2.circle(frame, center, 3, (0, 0, 255), -1)


def run_app(args: argparse.Namespace) -> int:
    camera = cv2.VideoCapture(args.camera_index)
    if not camera.isOpened():
        camera.release()
        raise RuntimeError(
            f"Webcam mit Index {args.camera_index} konnte nicht geöffnet werden."
        )

    options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(args.model)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_faces=1,
    )

    mapper: GazeCalibration | None = None
    calibration_groups: list[list[tuple[float, float]]] = []
    current_samples: list[tuple[float, float]] = []
    target_index = 0
    target_started = 0.0
    calibrating = False
    calibration_error = ""
    last_timestamp_ms = -1

    try:
        cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
        cv2.setWindowProperty(
            WINDOW_NAME, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN
        )
        with mp.tasks.vision.FaceLandmarker.create_from_options(options) as landmarker:
            while True:
                success, frame = camera.read()
                if not success:
                    raise RuntimeError(
                        "Ein Frame konnte nicht von der Webcam gelesen werden."
                    )

                frame = cv2.flip(frame, 1)
                rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
                timestamp_ms = max(
                    time.monotonic_ns() // 1_000_000, last_timestamp_ms + 1
                )
                last_timestamp_ms = timestamp_ms
                result = landmarker.detect_for_video(image, timestamp_ms)

                feature = None
                landmarks = result.face_landmarks[0] if result.face_landmarks else None
                if landmarks is not None:
                    feature = gaze_feature(landmarks)
                    _draw_face_overlay(frame, landmarks)

                status = "Kalibrierung starten: Taste C"
                if calibrating:
                    if landmarks is None:
                        status = "Gesicht nicht erkannt - bitte in die Kamera schauen"
                    else:
                        elapsed = time.monotonic() - target_started
                        if elapsed >= SETTLE_SECONDS and feature is not None:
                            current_samples.append(feature)
                        status = (
                            f"Ziel {target_index + 1}/{len(TARGETS)} - "
                            f"Frames {len(current_samples)}/{args.frames_per_target}"
                        )
                        if len(current_samples) >= args.frames_per_target:
                            calibration_groups.append(current_samples)
                            target_index += 1
                            current_samples = []
                            target_started = time.monotonic()
                            if target_index == len(TARGETS):
                                try:
                                    mapper = GazeCalibration.fit(calibration_groups)
                                    calibrating = False
                                    status = "Kalibrierung abgeschlossen"
                                except ValueError as error:
                                    calibration_error = str(error)
                                    calibrating = False
                                    status = f"Kalibrierung fehlgeschlagen: {error}"
                            else:
                                status = (
                                    f"Ziel {target_index + 1}/{len(TARGETS)} - "
                                    "Blick ausrichten"
                                )
                elif mapper is not None and feature is not None:
                    status = (
                        "Blick auf dem Display"
                        if is_on_display(mapper.estimate(feature))
                        else "nicht auf dem Display"
                    )
                elif mapper is not None:
                    status = "nicht auf dem Display"
                elif calibration_error:
                    status = f"Kalibrierung fehlgeschlagen: {calibration_error}"

                if calibrating:
                    _draw_target(frame, TARGETS[target_index])

                cv2.putText(
                    frame,
                    status,
                    (16, 30),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.65,
                    (255, 255, 255),
                    2,
                    cv2.LINE_AA,
                )
                cv2.putText(
                    frame,
                    "Blickrichtungs-Schaetzung - keine Produktivitaetsmessung",
                    (16, frame.shape[0] - 42),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.48,
                    (255, 255, 255),
                    1,
                    cv2.LINE_AA,
                )
                cv2.putText(
                    frame,
                    "Blickstrahlen ca. 10 cm (Naeherung) | "
                    "C: kalibrieren | Q/ESC: Ende",
                    (16, frame.shape[0] - 16),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.42,
                    (255, 255, 255),
                    1,
                    cv2.LINE_AA,
                )
                cv2.imshow(WINDOW_NAME, frame)

                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), 27):
                    break
                if key == ord("c"):
                    mapper = None
                    calibration_groups = []
                    current_samples = []
                    target_index = 0
                    target_started = time.monotonic()
                    calibrating = True
                    calibration_error = ""
    finally:
        camera.release()
        cv2.destroyAllWindows()

    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_argument_parser()
    args = parser.parse_args(argv)
    try:
        return run_app(args)
    except RuntimeError as error:
        print(f"Fehler: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
