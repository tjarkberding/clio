import argparse
import sys
import time
from collections.abc import Sequence

import cv2
import mediapipe as mp

from .config import AppSettings, ConfigError, build_argument_parser, load_settings
from .gaze import GazeCalibration, TARGETS, is_on_display, screen_relative_direction
from .l2cs_model import L2CSModel, face_crop


WINDOW_NAME = "Clio Eye Tracking - Blickrichtungs-Schaetzung"
SETTLE_SECONDS = 1.0


def _landmark_pixel(landmark: object, width: int, height: int) -> tuple[int, int]:
    return round(landmark.x * width), round(landmark.y * height)


def _draw_face_overlay(
    frame: object,
    landmarks: Sequence[object],
    screen_point: tuple[float, float] | None,
    settings: AppSettings,
) -> None:
    height, width = frame.shape[:2]
    for index in (33, 133, 159, 145, 362, 263, 386, 374):
        point = _landmark_pixel(landmarks[index], width, height)
        cv2.circle(frame, point, 3, (0, 220, 255), -1)

    if len(landmarks) < 478:
        return

    direction = (
        screen_relative_direction(screen_point, settings.center_deadzone)
        if screen_point is not None
        else None
    )
    for iris_index in (468, 473):
        start = _landmark_pixel(landmarks[iris_index], width, height)
        cv2.circle(frame, start, 5, (0, 255, 0), 2)
        if direction is not None:
            end = (
                round(start[0] + direction[0] * settings.ray_length_px),
                round(start[1] + direction[1] * settings.ray_length_px),
            )
            cv2.arrowedLine(frame, start, end, (255, 180, 0), 2, tipLength=0.2)


def _draw_target(frame: object, target: tuple[float, float]) -> None:
    height, width = frame.shape[:2]
    center = round(target[0] * width), round(target[1] * height)
    cv2.circle(frame, center, 15, (0, 0, 255), 2)
    cv2.circle(frame, center, 3, (0, 0, 255), -1)


def run_app(settings: AppSettings) -> int:
    gaze_model = L2CSModel(settings)
    camera = cv2.VideoCapture(settings.camera_index)
    if not camera.isOpened():
        camera.release()
        raise RuntimeError(
            f"Webcam mit Index {settings.camera_index} konnte nicht geöffnet werden."
        )
    camera.set(cv2.CAP_PROP_FRAME_WIDTH, settings.camera_width)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.camera_height)
    camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path=str(settings.face_landmarker)
        ),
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
    last_processed_at = 0.0
    last_l2cs_at = 0.0
    last_angles: tuple[float, float] | None = None
    processing_interval = 1.0 / settings.processing_fps
    l2cs_interval = 1.0 / settings.l2cs_fps

    def start_calibration() -> None:
        nonlocal mapper, calibration_groups, current_samples
        nonlocal target_index, target_started, calibrating, calibration_error
        mapper = None
        calibration_groups = []
        current_samples = []
        target_index = 0
        target_started = time.monotonic()
        calibrating = True
        calibration_error = ""

    try:
        cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
        if settings.fullscreen:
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

                now = time.monotonic()
                if now - last_processed_at < processing_interval:
                    key = cv2.waitKey(1) & 0xFF
                    if key in (ord("q"), 27):
                        break
                    if key == ord("c"):
                        start_calibration()
                    continue
                last_processed_at = now

                if settings.mirror_preview:
                    frame = cv2.flip(frame, 1)
                rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
                timestamp_ms = max(
                    time.monotonic_ns() // 1_000_000, last_timestamp_ms + 1
                )
                last_timestamp_ms = timestamp_ms
                result = landmarker.detect_for_video(image, timestamp_ms)

                new_prediction = False
                landmarks = result.face_landmarks[0] if result.face_landmarks else None
                if landmarks is None:
                    last_angles = None
                elif now - last_l2cs_at >= l2cs_interval:
                    crop = face_crop(frame, landmarks, settings.face_crop_padding)
                    last_angles = gaze_model.predict(crop)
                    last_l2cs_at = now
                    new_prediction = True

                screen_point = (
                    mapper.estimate(last_angles)
                    if mapper is not None and last_angles is not None
                    else None
                )
                if landmarks is not None:
                    _draw_face_overlay(frame, landmarks, screen_point, settings)

                status = "Kalibrierung starten: Taste C"
                if calibrating:
                    if landmarks is None:
                        status = "Gesicht nicht erkannt - bitte in die Kamera schauen"
                    else:
                        elapsed = now - target_started
                        if (
                            elapsed >= SETTLE_SECONDS
                            and new_prediction
                            and last_angles is not None
                        ):
                            current_samples.append(last_angles)
                        status = (
                            f"Ziel {target_index + 1}/{len(TARGETS)} - "
                            f"L2CS {len(current_samples)}/"
                            f"{settings.frames_per_target}"
                        )
                        if len(current_samples) >= settings.frames_per_target:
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
                elif mapper is not None and screen_point is not None:
                    status = (
                        "Blick auf dem Display"
                        if is_on_display(screen_point)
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
                    (16, frame.shape[0] - 62),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.48,
                    (255, 255, 255),
                    1,
                    cv2.LINE_AA,
                )
                cv2.putText(
                    frame,
                    "2D-Blickrichtungspfeile ca. 10 cm (Naeherung)",
                    (16, frame.shape[0] - 40),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.42,
                    (255, 255, 255),
                    1,
                    cv2.LINE_AA,
                )
                cv2.putText(
                    frame,
                    f"Max. {settings.processing_fps:g} FPS | "
                    f"L2CS max. {settings.l2cs_fps:g} FPS | "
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
                    start_calibration()
    finally:
        camera.release()
        cv2.destroyAllWindows()

    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_argument_parser()
    args = parser.parse_args(argv)
    try:
        return run_app(load_settings(args.config))
    except (ConfigError, RuntimeError) as error:
        print(f"Fehler: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
