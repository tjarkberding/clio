"""Das rote Licht: die dritte Eskalationsstufe. Läuft ohne LED und Pi."""

from collections.abc import Iterator
from contextlib import contextmanager

# BCM-Nummer des roten Anschlusses der RGB-LED, so wie sie gesteckt ist.
RED_GPIO = 17


class RedLight:
    """Schaltet led (bietet on() und off()) ab der dritten Eskalationsstufe ein."""

    def __init__(self, led) -> None:
        self._led = led

    def update(self, escalation_level: int) -> None:
        if escalation_level >= 3:
            self._led.on()
        else:
            self._led.off()


@contextmanager
def open_red_light() -> Iterator[RedLight]:
    """Das rote Licht an der LED am Pi; beim Verlassen ist sie aus."""
    from gpiozero import LED  # erst hier, damit alles andere ohne das Paket läuft

    with LED(RED_GPIO) as led:
        yield RedLight(led)
