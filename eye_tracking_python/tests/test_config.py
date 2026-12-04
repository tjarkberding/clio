import tempfile
import unittest
from pathlib import Path

from eye_tracking_python.config import ConfigError, build_argument_parser, load_settings


class ConfigurationTests(unittest.TestCase):
    def _write_config(
        self,
        root: Path,
        processing_fps: int = 12,
        l2cs_fps: int = 4,
    ) -> Path:
        (root / "face.task").touch()
        (root / "gaze.safetensors").touch()
        config = root / "config.toml"
        config.write_text(
            f"""
[camera]
processing_fps = {processing_fps}

[inference]
l2cs_fps = {l2cs_fps}
l2cs_input_size = 224
inference_threads = 2

[models]
face_landmarker = "face.task"
l2cs_model = "gaze.safetensors"
""",
            encoding="utf-8",
        )
        return config

    def test_resolves_models_and_loads_raspberry_pi_fps_settings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config = self._write_config(Path(directory))
            settings = load_settings(config)

        self.assertTrue(settings.face_landmarker.is_absolute())
        self.assertTrue(settings.l2cs_model.is_absolute())
        self.assertEqual(settings.processing_fps, 12.0)
        self.assertEqual(settings.l2cs_fps, 4.0)
        self.assertEqual(settings.l2cs_input_size, 224)
        self.assertEqual(settings.inference_threads, 2)

    def test_accepts_onnx_model_path(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "face.task").touch()
            (root / "gaze.onnx").touch()
            config = root / "config.toml"
            config.write_text(
                '[models]\nface_landmarker = "face.task"\n'
                'l2cs_model = "gaze.onnx"\n',
                encoding="utf-8",
            )

            settings = load_settings(config)

        self.assertEqual(settings.l2cs_model.suffix, ".onnx")

    def test_rejects_l2cs_rate_above_processing_rate(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config = self._write_config(
                Path(directory),
                processing_fps=3,
                l2cs_fps=4,
            )

            with self.assertRaisesRegex(ConfigError, "nicht überschreiten"):
                load_settings(config)

    def test_missing_l2cs_model_has_format_hint(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "face.task").touch()
            config = root / "config.toml"
            config.write_text(
                '[models]\nface_landmarker = "face.task"\n'
                'l2cs_model = "missing.onnx"\n',
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ConfigError, "L2CS-Modell nicht gefunden"):
                load_settings(config)

    def test_rejects_unsupported_model_extension(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "face.task").touch()
            (root / "gaze.pkl").touch()
            config = root / "config.toml"
            config.write_text(
                '[models]\nface_landmarker = "face.task"\n'
                'l2cs_model = "gaze.pkl"\n',
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ConfigError, r"\.onnx- oder \.safetensors"):
                load_settings(config)

    def test_argument_parser_accepts_custom_config_path(self) -> None:
        custom = Path("custom.toml")
        args = build_argument_parser().parse_args(["--config", str(custom)])
        self.assertEqual(args.config, custom)

    def test_missing_config_is_reported(self) -> None:
        with self.assertRaisesRegex(
            ConfigError, "Konfiguration kann nicht gelesen werden"
        ):
            load_settings(Path("missing-config.toml"))


if __name__ == "__main__":
    unittest.main()
