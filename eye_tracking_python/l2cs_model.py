import json
import math
from typing import Any

import cv2
import numpy as np

from .config import AppSettings


def face_crop(
    frame: np.ndarray,
    landmarks: Any,
    padding: float,
) -> np.ndarray:
    height, width = frame.shape[:2]
    points = np.asarray(
        [(point.x * width, point.y * height) for point in landmarks[:468]],
        dtype=np.float32,
    )
    if points.size == 0:
        raise ValueError("Face Landmarker lieferte keine Gesichts-Landmarks.")

    left, top = points.min(axis=0)
    right, bottom = points.max(axis=0)
    pad_x = (right - left) * padding
    pad_y = (bottom - top) * padding
    x1 = max(0, int(left - pad_x))
    y1 = max(0, int(top - pad_y))
    x2 = min(width, int(right + pad_x))
    y2 = min(height, int(bottom + pad_y))
    if x2 <= x1 or y2 <= y1:
        raise ValueError("Das erkannte Gesicht ergibt keinen gültigen Bildausschnitt.")
    return frame[y1:y2, x1:x2]


class L2CSModel:
    def __init__(self, settings: AppSettings) -> None:
        self._onnx_session = None
        if settings.l2cs_model.suffix.lower() == ".onnx":
            self._init_onnx(settings)
        else:
            self._init_safetensors(settings)

    def _init_onnx(self, settings: AppSettings) -> None:
        try:
            import onnxruntime as ort
        except ImportError as error:
            raise RuntimeError(
                "ONNX Runtime fehlt. Installiere "
                "eye_tracking_python/requirements-l2cs.txt."
            ) from error

        model_config_path = settings.l2cs_model.with_name("config.json")
        try:
            with model_config_path.open(encoding="utf-8") as config_file:
                model_config = json.load(config_file)["model"]
            input_config = model_config["inputs"][0]
            output_names = {output["name"] for output in model_config["outputs"]}
            preprocessing = input_config["preprocessing"]
            input_shape = input_config["shape"]
            mean = np.asarray(preprocessing["mean"], dtype=np.float32)
            scale = np.asarray(preprocessing["scale"], dtype=np.float32)
        except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
            raise RuntimeError(
                f"ONNX-Konfiguration kann nicht gelesen werden: {model_config_path}: "
                f"{error}"
            ) from error

        if (
            input_config.get("layout") != "NCHW"
            or input_config.get("dtype") != "float32"
            or len(input_shape) != 4
            or input_shape[0] != 1
            or input_shape[1] != 3
            or not all(type(dimension) is int and dimension > 0 for dimension in input_shape)
            or mean.shape != (3,)
            or scale.shape != (3,)
            or not np.isfinite(mean).all()
            or not np.isfinite(scale).all()
            or np.any(scale == 0)
            or not isinstance(preprocessing.get("reverse_channels"), bool)
            or not {"pitch", "yaw"}.issubset(output_names)
        ):
            raise RuntimeError(
                f"Nicht unterstütztes L2CS-ONNX-Eingabe-/Ausgabeformat: "
                f"{model_config_path}"
            )

        session_options = ort.SessionOptions()
        session_options.intra_op_num_threads = settings.inference_threads
        try:
            self._onnx_session = ort.InferenceSession(
                str(settings.l2cs_model),
                sess_options=session_options,
                providers=["CPUExecutionProvider"],
            )
        except RuntimeError as error:
            raise RuntimeError(
                f"ONNX-Modell konnte nicht geladen werden: {settings.l2cs_model}: "
                f"{error}"
            ) from error

        runtime_inputs = self._onnx_session.get_inputs()
        runtime_outputs = {output.name for output in self._onnx_session.get_outputs()}
        if (
            len(runtime_inputs) != 1
            or runtime_inputs[0].name != input_config["name"]
            or tuple(runtime_inputs[0].shape) != tuple(input_shape)
            or not {"pitch", "yaw"}.issubset(runtime_outputs)
        ):
            raise RuntimeError(
                f"ONNX-Modell und Konfiguration passen nicht zusammen: "
                f"{settings.l2cs_model} / {model_config_path}"
            )

        self._onnx_input_name = input_config["name"]
        self._onnx_size = (input_shape[3], input_shape[2])
        self._onnx_mean = mean.reshape(1, 1, 3)
        self._onnx_scale = scale.reshape(1, 1, 3)
        self._onnx_reverse_channels = preprocessing["reverse_channels"]

    def _init_safetensors(self, settings: AppSettings) -> None:
        try:
            import torch
            from l2cs.utils import getArch
            from safetensors.torch import load_file
            from torchvision import transforms
        except ImportError as error:
            raise RuntimeError(
                "Safetensors-/L2CS-Abhängigkeiten fehlen. Installiere "
                "eye_tracking_python/requirements-l2cs.txt."
            ) from error

        self._torch = torch
        torch.set_num_threads(settings.inference_threads)
        self._device = torch.device("cpu")
        self._model = getArch(settings.l2cs_arch, 90)
        try:
            state = load_file(str(settings.l2cs_model), device="cpu")
            self._model.load_state_dict(state, strict=True)
        except (OSError, ValueError, RuntimeError) as error:
            raise RuntimeError(
                f"Safetensors-Modell passt nicht zu {settings.l2cs_arch}: "
                f"{settings.l2cs_model}: {error}"
            ) from error
        self._model.to(self._device).eval()
        self._transform = transforms.Compose(
            [
                transforms.ToPILImage(),
                transforms.Resize(
                    (settings.l2cs_input_size, settings.l2cs_input_size)
                ),
                transforms.ToTensor(),
                transforms.Normalize(
                    mean=[0.485, 0.456, 0.406],
                    std=[0.229, 0.224, 0.225],
                ),
            ]
        )

    def predict(
        self,
        face_frame_bgr: np.ndarray,
    ) -> tuple[float, float]:
        if self._onnx_session is not None:
            image = (
                cv2.cvtColor(face_frame_bgr, cv2.COLOR_BGR2RGB)
                if self._onnx_reverse_channels
                else face_frame_bgr
            )
            image = cv2.resize(image, self._onnx_size).astype(np.float32)
            image = ((image - self._onnx_mean) / self._onnx_scale).transpose(
                2, 0, 1
            )[None]
            pitch, yaw = self._onnx_session.run(
                ["pitch", "yaw"], {self._onnx_input_name: image}
            )
            values = np.asarray([pitch, yaw], dtype=np.float32).reshape(-1)
            if values.shape != (2,) or not np.isfinite(values).all():
                raise RuntimeError("Das ONNX-Modell lieferte ungültige Blickwinkel.")
            return float(values[0]), float(values[1])

        rgb = cv2.cvtColor(face_frame_bgr, cv2.COLOR_BGR2RGB)
        image = self._transform(rgb).unsqueeze(0).to(self._device)
        with self._torch.inference_mode():
            pitch_logits, yaw_logits = self._model(image)
            bins = self._torch.arange(
                90, device=self._device, dtype=self._torch.float32
            )
            pitch = (pitch_logits.softmax(dim=1) * bins).sum(dim=1) * 4 - 180
            yaw = (yaw_logits.softmax(dim=1) * bins).sum(dim=1) * 4 - 180
        return math.radians(float(pitch[0])), math.radians(float(yaw[0]))
