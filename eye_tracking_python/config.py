import argparse
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib


MODEL_DOWNLOAD_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
)
L2CS_MODEL_FORMATS = {".onnx", ".safetensors"}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class AppSettings:
    config_path: Path
    face_landmarker: Path
    l2cs_model: Path
    l2cs_arch: str
    camera_index: int
    camera_width: int
    camera_height: int
    processing_fps: float
    l2cs_fps: float
    inference_threads: int
    l2cs_input_size: int
    face_crop_padding: float
    frames_per_target: int
    ray_length_px: int
    center_deadzone: float
    fullscreen: bool
    mirror_preview: bool


def default_config_path() -> Path:
    return Path(__file__).resolve().with_name("config.toml")


def _section(document: dict[str, Any], name: str) -> dict[str, Any]:
    value = document.get(name, {})
    if not isinstance(value, dict):
        raise ConfigError(f"Der Abschnitt [{name}] muss eine TOML-Tabelle sein.")
    return value


def _integer(
    section: dict[str, Any],
    name: str,
    default: int,
    minimum: int,
    maximum: int | None = None,
) -> int:
    value = section.get(name, default)
    if type(value) is not int or value < minimum:
        raise ConfigError(f"{name} muss eine ganze Zahl >= {minimum} sein.")
    if maximum is not None and value > maximum:
        raise ConfigError(f"{name} darf höchstens {maximum} sein.")
    return value


def _number(
    section: dict[str, Any],
    name: str,
    default: float,
    minimum: float,
    maximum: float | None = None,
) -> float:
    value = section.get(name, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{name} muss eine Zahl sein.")
    result = float(value)
    if not math.isfinite(result) or result < minimum:
        raise ConfigError(f"{name} muss endlich und >= {minimum} sein.")
    if maximum is not None and result > maximum:
        raise ConfigError(f"{name} darf höchstens {maximum} sein.")
    return result


def _boolean(section: dict[str, Any], name: str, default: bool) -> bool:
    value = section.get(name, default)
    if not isinstance(value, bool):
        raise ConfigError(f"{name} muss true oder false sein.")
    return value


def _model_file(
    models: dict[str, Any],
    name: str,
    default: str,
    config_directory: Path,
    description: str,
    download_hint: str,
) -> Path:
    value = models.get(name, default)
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"models.{name} muss ein Dateipfad sein.")
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = config_directory / path
    path = path.resolve()
    if not path.is_file():
        raise ConfigError(
            f"{description} nicht gefunden: {path}\n{download_hint}"
        )
    return path


def load_settings(config_path: str | Path) -> AppSettings:
    path = Path(config_path).expanduser().resolve()
    try:
        with path.open("rb") as config_file:
            document = tomllib.load(config_file)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(
            f"Konfiguration kann nicht gelesen werden: {path}: {error}"
        ) from error

    camera = _section(document, "camera")
    inference = _section(document, "inference")
    models = _section(document, "models")
    calibration = _section(document, "calibration")
    display = _section(document, "display")

    face_landmarker = _model_file(
        models,
        "face_landmarker",
        "../eye_tracking/models/face_landmarker.task",
        path.parent,
        "MediaPipe-Modell",
        f"Download: {MODEL_DOWNLOAD_URL}",
    )
    l2cs_model = _model_file(
        models,
        "l2cs_model",
        "../eye_tracking/models/l2cs.onnx",
        path.parent,
        "L2CS-Modell",
        "Verwende eine .onnx- oder .safetensors-Datei.",
    )
    if l2cs_model.suffix.lower() not in L2CS_MODEL_FORMATS:
        raise ConfigError(
            "models.l2cs_model muss auf eine .onnx- oder .safetensors-Datei zeigen."
        )

    processing_fps = _number(camera, "processing_fps", 15.0, 1.0, 60.0)
    l2cs_fps = _number(inference, "l2cs_fps", 5.0, 0.5, 60.0)
    if l2cs_fps > processing_fps:
        raise ConfigError(
            "inference.l2cs_fps darf camera.processing_fps nicht überschreiten."
        )

    input_size = _integer(inference, "l2cs_input_size", 448, 64, 448)
    if input_size % 32 != 0:
        raise ConfigError("inference.l2cs_input_size muss durch 32 teilbar sein.")

    arch = models.get("l2cs_arch", "ResNet50")
    if not isinstance(arch, str) or arch not in {
        "ResNet18",
        "ResNet34",
        "ResNet50",
        "ResNet101",
        "ResNet152",
    }:
        raise ConfigError("models.l2cs_arch ist keine unterstützte L2CS-Architektur.")

    return AppSettings(
        config_path=path,
        face_landmarker=face_landmarker,
        l2cs_model=l2cs_model,
        l2cs_arch=arch,
        camera_index=_integer(camera, "index", 0, 0),
        camera_width=_integer(camera, "width", 640, 160),
        camera_height=_integer(camera, "height", 480, 120),
        processing_fps=processing_fps,
        l2cs_fps=l2cs_fps,
        inference_threads=_integer(inference, "inference_threads", 2, 1, 16),
        l2cs_input_size=input_size,
        face_crop_padding=_number(
            inference, "face_crop_padding", 0.15, 0.0, 0.5
        ),
        frames_per_target=_integer(calibration, "frames_per_target", 8, 2, 120),
        ray_length_px=_integer(display, "ray_length_px", 90, 10, 500),
        center_deadzone=_number(display, "center_deadzone", 0.025, 0.0, 0.25),
        fullscreen=_boolean(display, "fullscreen", True),
        mirror_preview=_boolean(display, "mirror_preview", True),
    )


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Lokaler Clio-Prototyp mit MediaPipe und L2CS-Net."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=default_config_path(),
        help="TOML-Konfiguration (Standard: eye_tracking_python/config.toml)",
    )
    return parser
