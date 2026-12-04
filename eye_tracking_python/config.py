import argparse
from pathlib import Path


MODEL_DOWNLOAD_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
)


def default_model_path() -> Path:
    repository_root = Path(__file__).resolve().parent.parent
    return repository_root / "eye_tracking" / "models" / "face_landmarker.task"


def resolve_model_path(value: str | Path) -> Path:
    path = Path(value).expanduser().resolve()
    if not path.is_file():
        raise argparse.ArgumentTypeError(
            f"MediaPipe-Modell nicht gefunden: {path}\n"
            "Lade face_landmarker.task herunter (Anleitung in README.md) "
            "oder gib einen existierenden Pfad mit --model an.\n"
            f"Download: {MODEL_DOWNLOAD_URL}"
        )
    return path


def positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("muss eine ganze Zahl sein") from error
    if parsed < 1:
        raise argparse.ArgumentTypeError("muss größer als 0 sein")
    return parsed


def frames_per_target(value: str) -> int:
    parsed = positive_int(value)
    if parsed < 2:
        raise argparse.ArgumentTypeError("pro Ziel sind mindestens zwei Frames nötig")
    return parsed


def non_negative_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("muss eine ganze Zahl sein") from error
    if parsed < 0:
        raise argparse.ArgumentTypeError("darf nicht negativ sein")
    return parsed


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Lokaler Clio-Prototyp zur Blickrichtungs-Schätzung."
    )
    parser.add_argument(
        "--model",
        type=resolve_model_path,
        default=str(default_model_path()),
        help="Absoluter oder relativer Pfad zu face_landmarker.task",
    )
    parser.add_argument(
        "--camera-index",
        type=non_negative_int,
        default=0,
        help="OpenCV-Webcamindex (Standard: 0)",
    )
    parser.add_argument(
        "--frames-per-target",
        type=frames_per_target,
        default=20,
        help="Gesichtserkennungs-Frames pro Kalibrierungsziel (Standard: 20)",
    )
    return parser
