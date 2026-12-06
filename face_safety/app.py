import argparse
import sys
import time
from pathlib import Path


MODEL_DOWNLOAD_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
)
WINDOW_NAME = "Augen- und Wangenmarkierung"

LEFT_EYE = (33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246)
RIGHT_EYE = (362, 382, 381, 380, 374, 373, 390, 249, 263, 466, 388, 387, 386, 385, 384, 398)
LEFT_CHEEK = (234, 93, 132, 58, 172, 136)
RIGHT_CHEEK = (454, 323, 361, 288, 397, 365)
CAMERA_KEY_ACTIONS = {
    2424832: "left",
    2490368: "up",
    2555904: "right",
    2621440: "down",
    65361: "left",
    65362: "up",
    65363: "right",
    65364: "down",
    ord("t"): "elbow_step",
    ord("T"): "elbow_step",
    ord("r"): "elbow_reset",
    ord("R"): "elbow_reset",
}
CENTER_OUTPUT_INTERVAL_S = 0.5


def camera_key_action(key_code: int) -> str | None:
    if key_code in (ord("q"), ord("Q"), 27):
        return "quit"
    return CAMERA_KEY_ACTIONS.get(key_code)


def should_emit_green_center(
    now_s: float,
    last_emit_s: float | None,
) -> bool:
    return last_emit_s is None or now_s - last_emit_s >= CENTER_OUTPUT_INTERVAL_S


def landmark_to_pixel(landmark: object, width: int, height: int) -> tuple[int, int]:
    x = round(float(landmark.x) * (width - 1))
    y = round(float(landmark.y) * (height - 1))
    return max(0, min(width - 1, x)), max(0, min(height - 1, y))


def _camera_facing_side(landmarks: object) -> str:
    left_depth = sum(float(landmarks[index].z) for index in LEFT_CHEEK) / len(LEFT_CHEEK)
    right_depth = sum(float(landmarks[index].z) for index in RIGHT_CHEEK) / len(RIGHT_CHEEK)

    # MediaPipe uses smaller relative z values for points closer to the camera.
    if left_depth <= right_depth:
        return "left"
    return "right"


def draw_face_safety_overlay(
    frame: object, landmarks: object
) -> tuple[int, int] | None:
    import cv2
    import numpy as np

    height, width = frame.shape[:2]
    points = [landmark_to_pixel(point, width, height) for point in landmarks]
    if len(points) <= max(*LEFT_EYE, *RIGHT_EYE, *LEFT_CHEEK, *RIGHT_CHEEK):
        return

    eye_red = (0, 0, 255)
    cheek_green = (0, 220, 0)
    cheek_gray = (128, 128, 128)
    landmark_color = (220, 220, 220)
    camera_side = _camera_facing_side(landmarks)
    for x, y in points:
        cv2.circle(frame, (x, y), 1, landmark_color, -1, cv2.LINE_AA)

    left_side = np.array(points[234], dtype=np.float64)
    right_side = np.array(points[454], dtype=np.float64)
    face_axis = right_side - left_side
    face_width = float(np.linalg.norm(face_axis))
    if face_width < 1:
        return
    face_axis /= face_width

    cheek_offset = max(1, round(face_width * 0.12))
    cheek_radius = max(2, round(face_width * 0.012))

    overlay = frame.copy()
    cheek_polygons = []
    green_center = None
    cheek_groups = (
        (LEFT_CHEEK, 1, "left"),
        (RIGHT_CHEEK, -1, "right"),
    )
    for cheek_indices, inward_direction, side in cheek_groups:
        cheek_color = (
            cheek_green if camera_side in (side, "both") else cheek_gray
        )
        outer_contour = np.array(
            [points[index] for index in cheek_indices], dtype=np.int32
        )
        inner_rows = [
            outer_contour
            + np.round(face_axis * cheek_offset * inward_direction * row).astype(
                np.int32
            )
            for row in (1, 2)
        ]
        polygon = np.concatenate((outer_contour, inner_rows[-1][::-1]))
        cheek_polygons.append((polygon, inner_rows, cheek_color))
        if camera_side == side:
            green_mask = np.zeros((height, width), dtype=np.uint8)
            cv2.fillPoly(green_mask, [polygon], 1)
            moments = cv2.moments(green_mask, binaryImage=True)
            if moments["m00"] != 0:
                green_center = (
                    round(moments["m10"] / moments["m00"]),
                    round(moments["m01"] / moments["m00"]),
                )
        cv2.fillPoly(overlay, [polygon], cheek_color)

    for eye_indices in (LEFT_EYE, RIGHT_EYE):
        eye_outline = np.array([points[index] for index in eye_indices], dtype=np.int32)
        cv2.fillPoly(overlay, [eye_outline], eye_red)

    cv2.addWeighted(overlay, 0.38, frame, 0.62, 0, frame)

    for eye_indices in (LEFT_EYE, RIGHT_EYE):
        eye_outline = np.array([points[index] for index in eye_indices], dtype=np.int32)
        cv2.polylines(frame, [eye_outline], True, eye_red, 2, cv2.LINE_AA)

    for cheek_indices, (polygon, inner_rows, cheek_color) in zip(
        (LEFT_CHEEK, RIGHT_CHEEK), cheek_polygons
    ):
        cv2.polylines(frame, [polygon], True, cheek_color, 2, cv2.LINE_AA)
        for index in cheek_indices:
            cv2.circle(frame, points[index], cheek_radius, cheek_color, -1, cv2.LINE_AA)
        for row in inner_rows:
            cv2.polylines(frame, [row], False, cheek_color, 2, cv2.LINE_AA)
            for x, y in row:
                cv2.circle(
                    frame,
                    (int(x), int(y)),
                    cheek_radius,
                    cheek_color,
                    -1,
                    cv2.LINE_AA,
                )

    cv2.putText(
        frame,
        "AUGEN ROT: SCHUTZBEREICH",
        (16, 32),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        eye_red,
        2,
        cv2.LINE_AA,
    )
    cv2.putText(
        frame,
        "WANGEN GRUEN: ZUGEWANDT | GRAU: ABGEWANDT",
        (16, 56),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.48,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )
    side_label = {
        "left": "BILDLINKS",
        "right": "BILDRECHTS",
    }[camera_side]
    cv2.putText(
        frame,
        f"HELMSEITE ZUR KAMERA: {side_label}",
        (16, 80),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.48,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )
    return green_center


def run_app(model_path: Path, camera_index: int) -> int:
    if not model_path.is_file():
        raise RuntimeError(
            f"Face-Landmarker-Modell nicht gefunden: {model_path}\n"
            f"Download: {MODEL_DOWNLOAD_URL}"
        )

    try:
        import cv2
        import mediapipe as mp
    except ModuleNotFoundError as error:
        if error.name not in {"cv2", "mediapipe"}:
            raise
        raise RuntimeError(
            f"Modul {error.name!r} fehlt im Python-Interpreter {sys.executable}."
        ) from error

    camera = cv2.VideoCapture(camera_index)
    if not camera.isOpened():
        camera.release()
        raise RuntimeError(f"Webcam mit Index {camera_index} konnte nicht geöffnet werden.")

    options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_faces=1,
    )
    last_timestamp_ms = -1
    last_center_emit_time: float | None = None

    try:
        cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
        with mp.tasks.vision.FaceLandmarker.create_from_options(options) as landmarker:
            while True:
                success, frame = camera.read()
                if not success:
                    raise RuntimeError("Ein Frame konnte nicht von der Webcam gelesen werden.")

                rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
                timestamp_ms = max(time.monotonic_ns() // 1_000_000, last_timestamp_ms + 1)
                last_timestamp_ms = timestamp_ms
                result = landmarker.detect_for_video(image, timestamp_ms)

                for face_landmarks in result.face_landmarks:
                    green_center = draw_face_safety_overlay(frame, face_landmarks)
                    now = time.monotonic()
                    if green_center is not None and should_emit_green_center(
                        now, last_center_emit_time
                    ):
                        print(
                            f"GREEN_CENTER x={green_center[0]} y={green_center[1]} "
                            f"width={frame.shape[1]} height={frame.shape[0]}",
                            flush=True,
                        )
                        last_center_emit_time = now

                cv2.putText(
                    frame,
                    "KEINE SCHUSSFREIGABE - Erkennung kann Personen uebersehen",
                    (16, frame.shape[0] - 16),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.48,
                    (255, 255, 255),
                    2,
                    cv2.LINE_AA,
                )
                cv2.putText(
                    frame,
                    "PFEILE: OFFSET | T: ELLBOGEN +60 | R: RESET | Q/ESC: ENDE",
                    (16, 28),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.48,
                    (255, 255, 255),
                    2,
                    cv2.LINE_AA,
                )
                cv2.imshow(WINDOW_NAME, frame)
                action = camera_key_action(cv2.waitKeyEx(1))
                if action == "quit":
                    break
                if action is not None:
                    print(f"TRACK_KEY key={action}", flush=True)
    finally:
        camera.release()
        cv2.destroyAllWindows()

    return 0


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Zeigt Gesichtslandmarks mit Augen- und Wangenmarkierungen."
    )
    parser.add_argument(
        "--model",
        type=Path,
        default=Path(__file__).resolve().parent / "models" / "face_landmarker.task",
        help="Pfad zum MediaPipe Face-Landmarker-Modell",
    )
    parser.add_argument("--camera-index", type=int, default=0, help="Webcam-Index")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_argument_parser()
    args = parser.parse_args(argv)
    if args.camera_index < 0:
        parser.error("--camera-index darf nicht negativ sein.")
    try:
        return run_app(args.model.expanduser().resolve(), args.camera_index)
    except (OSError, RuntimeError) as error:
        print(f"Fehler: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
