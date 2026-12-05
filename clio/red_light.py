"""Das rote Licht: die dritte Eskalationsstufe. Läuft ohne LED und Pi."""

from collections.abc import Iterator
from contextlib import contextmanager

# BCM-Nummer des roten Anschlusses der RGB-LED, so wie sie gesteckt ist.
RED_GPIO = 17


class RedLight:
    """Schaltet led (bietet on() und off()) ab der dritten Eskalationsstufe ein.

    Ohne led (None) ist alles ohne Wirkung.
    """

    def __init__(self, led) -> None:
        self._led = led

    def update(self, escalation_level: int) -> None:
        if self._led is None:
            return
        if escalation_level >= 3:
            self._led.on()
        else:
            self._led.off()


@contextmanager
def open_red_light(report=lambda line: print(line, flush=True)) -> Iterator[RedLight]:
    """Das rote Licht an der LED am Pi; beim Verlassen ist sie aus.

    Lässt sich die LED nicht öffnen (etwa weil ein anderes Programm den Pin
    hält), wird das gemeldet und alles andere läuft ohne rotes Licht weiter.
    """
    try:
        from gpiozero import LED  # erst hier, damit alles andere ohne das Paket läuft

        led = LED(RED_GPIO)
    except Exception as error:  # gpiozero und lgpio werfen verschiedene Klassen
        report(f"Kein rotes Licht: GPIO {RED_GPIO} lässt sich nicht öffnen ({error})")
        yield RedLight(None)
        return
    with led:
        yield RedLight(led)
