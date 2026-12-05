"""Die Companion-Augen, als Text, zum Mitlesen neben den Displays."""


class ConsoleCompanionEyes:
    """Meldet jeden Wechsel zwischen ruhig, böse und Herz."""

    def __init__(self, write=lambda line: print(line, flush=True)) -> None:
        self._write = write
        self.angry: bool | None = None  # None: noch nichts angezeigt
        self.joyful = False

    def update(self, escalation_level: int, joyful: bool = False) -> None:
        """Ab der ersten Eskalationsstufe böse; sonst bei Freude ein Herz."""
        angry = escalation_level > 0
        joyful = joyful and not angry
        if (angry, joyful) != (self.angry, self.joyful):
            self.angry, self.joyful = angry, joyful
            self._write(f"Companion-Augen: {'böse' if angry else 'Herz' if joyful else 'ruhig'}")
