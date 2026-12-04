import argparse
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from eye_tracking_python.config import build_argument_parser, resolve_model_path


class ModelPathTests(unittest.TestCase):
    def test_existing_model_resolves_to_absolute_path(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            model = Path(directory) / "face_landmarker.task"
            model.touch()

            resolved = resolve_model_path(model)

        self.assertTrue(resolved.is_absolute())
        self.assertEqual(resolved, model.resolve())

    def test_missing_model_has_actionable_error(self) -> None:
        with self.assertRaises(argparse.ArgumentTypeError) as context:
            resolve_model_path("missing-face-landmarker.task")

        self.assertIn("MediaPipe-Modell nicht gefunden", str(context.exception))
        self.assertIn("--model", str(context.exception))

    def test_parser_rejects_missing_model_with_actionable_error(self) -> None:
        parser = build_argument_parser()
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
            parser.parse_args(["--model", "missing-face-landmarker.task"])

        self.assertIn("MediaPipe-Modell nicht gefunden", errors.getvalue())

    def test_parser_validates_model_and_frame_count(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            model = Path(directory) / "face_landmarker.task"
            model.touch()
            parser = build_argument_parser()

            args = parser.parse_args(
                [
                    "--model",
                    str(model),
                    "--camera-index",
                    "0",
                    "--frames-per-target",
                    "8",
                ]
            )
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    parser.parse_args(
                        ["--model", str(model), "--frames-per-target", "1"]
                    )

        self.assertEqual(args.model, model.resolve())
        self.assertEqual(args.camera_index, 0)
        self.assertEqual(args.frames_per_target, 8)


if __name__ == "__main__":
    unittest.main()
