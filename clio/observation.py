"""Der gemeinsame Datensatz zwischen Erkennung und Lernlogik."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Observation:
    """Momentbeobachtung zu einem Kamerabild.

    Was die Erkennung nicht beurteilen kann, bleibt None ("unbekannt"). Sie
    bewertet nichts: keine Schwellen, keine Dauer, keine Arbeitsrichtung.
    """

    timestamp: float  # Sekunden einer monotonen Uhr, z. B. time.monotonic()
    present: bool | None = None  # Person am Platz
    head_yaw_degrees: float | None = None  # rohe Kopfdrehung, zur eigenen linken Seite positiv
    phone_visible: bool | None = None
    eyes_closed: bool | None = None
    head_upright: bool | None = None
    gaze_away: bool | None = None  # optional: Blick abgewandt
    gesture_shown: bool | None = None  # eine Geste wird gezeigt
    # Nur ohne erkanntes Gesicht: rohe Kopfdrehung der letzten Bilder, auf denen es zu sehen war.
    head_yaws_before_loss_degrees: tuple[float, ...] | None = None
