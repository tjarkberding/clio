from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray


Point = tuple[float, float]
TARGETS: tuple[Point, ...] = (
    (0.06, 0.06),
    (0.94, 0.06),
    (0.06, 0.94),
    (0.94, 0.94),
    (0.50, 0.50),
)


class GazeCalibration:
    def __init__(self, coefficients: NDArray[np.float64]) -> None:
        self._coefficients = coefficients

    @classmethod
    def fit(
        cls,
        frame_groups: Sequence[Sequence[Point]],
        screen_targets: Sequence[Point] = TARGETS,
    ) -> "GazeCalibration":
        if len(frame_groups) != len(screen_targets) or len(frame_groups) < 3:
            raise ValueError("Mindestens drei passende Kalibrierungsziele sind nötig.")

        medians: list[Point] = []
        for group in frame_groups:
            frames = np.asarray(group, dtype=np.float64)
            if frames.ndim != 2 or frames.shape[1] != 2 or len(frames) < 2:
                raise ValueError("Jedes Ziel benötigt mindestens zwei gültige Frames.")
            if not np.isfinite(frames).all():
                raise ValueError(
                    "Kalibrierungs-Frames müssen endliche Werte enthalten."
                )
            medians.append(tuple(np.median(frames, axis=0)))

        targets = np.asarray(screen_targets, dtype=np.float64)
        if targets.shape != (len(medians), 2) or not np.isfinite(targets).all():
            raise ValueError(
                "Für jedes Ziel müssen endliche x/y-Koordinaten vorliegen."
            )

        features = np.column_stack((medians, np.ones(len(medians))))
        if np.linalg.matrix_rank(features) < 3:
            raise ValueError("Die Kalibrierungsziele müssen zwei Dimensionen abdecken.")

        coefficients, _, _, _ = np.linalg.lstsq(features, targets, rcond=None)
        return cls(coefficients)

    def estimate(self, feature: Point) -> Point:
        values = np.asarray(feature, dtype=np.float64)
        if values.shape != (2,) or not np.isfinite(values).all():
            raise ValueError("Blickmerkmale müssen endliche x/y-Werte enthalten.")
        estimated = np.append(values, 1.0) @ self._coefficients
        return float(estimated[0]), float(estimated[1])


def is_on_display(point: Point) -> bool:
    x, y = point
    return 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0


def gaze_feature(landmarks: Sequence[object]) -> Point:
    if len(landmarks) < 478:
        raise ValueError("Face Landmarker lieferte nicht alle Iris-Landmarks.")

    eye_specs = (
        (468, 33, 133, 159, 145),
        (473, 362, 263, 386, 374),
    )
    offsets: list[Point] = []
    for iris_index, corner_a, corner_b, lid_a, lid_b in eye_specs:
        iris = landmarks[iris_index]
        first_corner = landmarks[corner_a]
        second_corner = landmarks[corner_b]
        eye_width = abs(first_corner.x - second_corner.x)
        if eye_width <= 1e-6:
            raise ValueError("Augen-Landmarks sind für die Blickschätzung ungültig.")
        center_x = (first_corner.x + second_corner.x) / 2
        center_y = (landmarks[lid_a].y + landmarks[lid_b].y) / 2
        scale = eye_width / 2
        offsets.append(((iris.x - center_x) / scale, (iris.y - center_y) / scale))

    average = np.mean(np.asarray(offsets, dtype=np.float64), axis=0)
    return float(average[0]), float(average[1])
