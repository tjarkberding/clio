"""Die Companion-Augen, als Text; an die Displays noch nicht angeschlossen."""


class ConsoleCompanionEyes:
    """Meldet jeden Wechsel zwischen ruhig und böse."""

    def __init__(self, write=lambda line: print(line, flush=True)) -> None:
        self._write = write
        self.angry: bool | None = None  # None: noch nichts angezeigt

    def update(self, escalation_level: int) -> None:
        """Ab der ersten Eskalationsstufe böse."""
        angry = escalation_level > 0
        if angry != self.angry:
            self.angry = angry
            self._write(f"Companion-Augen: {'böse' if angry else 'ruhig'}")
