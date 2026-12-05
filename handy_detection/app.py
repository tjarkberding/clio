import argparse
import math
import sys
import time
from collections.abc import Iterable
from pathlib import Path


MODEL_DOWNLOAD_URL = (
    "https://storage.googleapis.com/mediapipe-models/object_detector/"
    "efficientdet_lite0/float32/1/efficientdet_lite0.tflite"
)
PHONE_LABELS = {"cell phone", "mobile phone", "mobile", "phone", "smartphone"}
WINDOW_NAME = "Handy-Erkennung"


def is_phone_label(label: str | None) -> bool:
    return label is not None and " ".join(label.casefold().split()) in PHONE_LABELS


def is_phone_detection(detection: object) -> bool:
    categories = getattr(detection, "categories", ())
    return any(
        is_phone_label(getattr(category, "category_name", None))
        or is_phone_label(getattr(category, "display_name", None))
        for category in categories
    )


def _phone_category(detection: object) -> object:
    return next(
        category
        for category in detection.categories
        if is_phone_label(getattr(category, "category_name", None))
        or is_phone_label(getattr(category, "display_name", None))
    )


def filter_phone_detections(detections: Iterable[object]) -> list[object]:
    return [detection for detection in detections if is_phone_detection(detection)]


def _positive_fps(value: str) -> float:
    try:
        fps = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("FPS muss eine Zahl sein.") from error
    if not math.isfinite(fps) or not 0 < fps <= 60:
        raise argparse.ArgumentTypeError("FPS muss zwischen 0 und 60 liegen.")
    return fps


def _score_threshold(value: str) -> float:
    try:
        threshold = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "Der Schwellenwert muss eine Zahl sein."
        ) from error
    if not math.isfinite(threshold) or not 0 <= threshold <= 1:
        raise argparse.ArgumentTypeError(
            "Der Schwellenwert muss zwischen 0 und 1 liegen."
        )
    return threshold


def _draw_detections(frame: object, detections: Iterable[object]) -> None:
    import cv2

    height, width = frame.shape[:2]
    for detection in detections:
        box = detection.bounding_box
        x1 = max(0, min(width - 1, box.origin_x))
        y1 = max(0, min(height - 1, box.origin_y))
        x2 = max(x1, min(width - 1, box.origin_x + box.width))
        y2 = max(y1, min(height - 1, box.origin_y + box.height))
        category = _phone_category(detection)
        label = category.category_name or category.display_name or "Handy"
        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 220, 0), 2)
        cv2.putText(
            frame,
            f"{label} {category.score:.0%}",
            (x1, max(20, y1 - 8)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (0, 220, 0),
            2,
            cv2.LINE_AA,
        )


def run_app(
    model_path: Path,
    camera_index: int,
    width: int,
    height: int,
    processing_fps: float,
    score_threshold: float,
) -> int:
    if not model_path.is_file():
        raise RuntimeError(
            f"MediaPipe-Objektdetektormodell nicht gefunden: {model_path}\n"
            f"Download: {MODEL_DOWNLOAD_URL}"
        )

    import cv2
    import mediapipe as mp

    camera = cv2.VideoCapture(camera_index)
    if not camera.isOpened():
        camera.release()
        raise RuntimeError(
            f"Webcam mit Index {camera_index} konnte nicht geöffnet werden."
        )
    camera.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    options = mp.tasks.vision.ObjectDetectorOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        max_results=10,
        score_threshold=score_threshold,
    )
    last_timestamp_ms = -1
    processing_interval = 1.0 / processing_fps
    last_processed_at = 0.0

    try:
        cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
        with mp.tasks.vision.ObjectDetector.create_from_options(options) as detector:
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
                    continue
                last_processed_at = now

                rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
                timestamp_ms = max(
                    time.monotonic_ns() // 1_000_000, last_timestamp_ms + 1
                )
                last_timestamp_ms = timestamp_ms
                result = detector.detect_for_video(image, timestamp_ms)
                phones = filter_phone_detections(result.detections)
                _draw_detections(frame, phones)

                status = (
                    f"Handy erkannt: {len(phones)}"
                    if phones
                    else "Kein Handy erkannt"
                )
                cv2.putText(
                    frame,
                    status,
                    (16, 30),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (255, 255, 255),
                    2,
                    cv2.LINE_AA,
                )
                cv2.putText(
                    frame,
                    f"MediaPipe Object Detector | max. {processing_fps:g} FPS | Q/ESC: Ende",
                    (16, frame.shape[0] - 16),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.45,
                    (255, 255, 255),
                    1,
                    cv2.LINE_AA,
                )
                cv2.imshow(WINDOW_NAME, frame)

                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), 27):
                    break
    finally:
        camera.release()
        cv2.destroyAllWindows()

    return 0


def build_argument_parser() -> argparse.ArgumentParser:
    default_model = Path(__file__).resolve().parent / "models" / "efficientdet_lite0.tflite"
    parser = argparse.ArgumentParser(
        description="Erkennt Handys lokal per MediaPipe Object Detector."
    )
    parser.add_argument("--model", type=Path, default=default_model, help="TFLite-Modell")
    parser.add_argument("--camera-index", type=int, default=0, help="Webcam-Index")
    parser.add_argument("--width", type=int, default=640, help="Kamerabildbreite")
    parser.add_argument("--height", type=int, default=480, help="Kamerabildhöhe")
    parser.add_argument(
        "--processing-fps",
        type=_positive_fps,
        default=15.0,
        help="Maximale Erkennungsrate (1–60 FPS)",
    )
    parser.add_argument(
        "--score-threshold",
        type=_score_threshold,
        default=0.35,
        help="Mindestkonfidenz der Erkennung (0–1)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_argument_parser()
    args = parser.parse_args(argv)
    if args.camera_index < 0:
        parser.error("--camera-index darf nicht negativ sein.")
    if args.width < 160 or args.height < 120:
        parser.error("Auflösung muss mindestens 160x120 Pixel betragen.")
    try:
        return run_app(
            args.model.expanduser().resolve(),
            args.camera_index,
            args.width,
            args.height,
            args.processing_fps,
            args.score_threshold,
        )
    except (OSError, RuntimeError) as error:
        print(f"Fehler: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
