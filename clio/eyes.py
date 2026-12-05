"""Die Companion-Augen, vorerst als Text. Das Display folgt mit Issue #6."""


class ConsoleEyes:
    """Meldet jeden Wechsel zwischen ruhig und böse."""

    def __init__(self) -> None:
        self._angry: bool | None = None  # None: noch nichts angezeigt

    def show(self, escalation_level: int) -> None:
        """Ab der ersten Eskalationsstufe böse."""
        angry = escalation_level > 0
        if angry != self._angry:
            self._angry = angry
            print(f"Companion-Augen: {'böse' if angry else 'ruhig'}", flush=True)
