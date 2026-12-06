"""Anwesend oder nicht, je Bild aus den Pose-Punkten.

Wie lange jemand weg sein muss, bewertet die Lernlogik. Läuft ohne Kamera und
MediaPipe.
"""

# Nase und Schultern: Beim Vorbeugen oder Zurücklehnen darf ein Teil davon fehlen.
UPPER_BODY = (0, 11, 12)
MIN_VISIBILITY = 0.5


WRISTS = (15, 16)


def wrists_visible(poses) -> bool:
    """Ob bei einer Pose beide Handgelenke sichtbar sind; nur dann lohnt die Suche nach Gesten."""
    return any(all(pose[index].visibility >= MIN_VISIBILITY for index in WRISTS) for pose in poses)


def a_wrist_visible(poses) -> bool:
    """Ob bei einer Pose ein Handgelenk sichtbar ist; das reicht für den Daumen hoch."""
    return any(pose[index].visibility >= MIN_VISIBILITY for pose in poses for index in WRISTS)


def is_present(poses) -> bool:
    """poses ist die Liste der erkannten Posen (pose_landmarks), je Pose 33 Punkte.

    Anwesend, wenn bei einer Pose mindestens ein Punkt des Oberkörpers sichtbar
    ist. Ohne erkannte Pose ist niemand da.
    """
    return any(
        pose[index].visibility >= MIN_VISIBILITY for pose in poses for index in UPPER_BODY
    )
