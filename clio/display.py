"""Das Joy-it-Display 1,8" (RB-TFT1.8, ST7735R) am SPI des Pi.

Verkabelung siehe docs/pi-einrichtung.md.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from clio.companion_eyes import SIZE

DC_PIN = 25  # BCM-Nummern
RESET_PIN = 24


@contextmanager
def open_display() -> Iterator[Callable[[bytes], None]]:
    """Liefert eine Funktion, die ein RGB-Bild der Größe SIZE anzeigt."""
    # Erst hier, damit alles andere ohne diese Pakete läuft.
    from luma.core.interface.serial import spi
    from luma.lcd.device import st7735
    from PIL import Image

    serial = spi(port=0, device=0, gpio_DC=DC_PIN, gpio_RST=RESET_PIN)
    width, height = SIZE
    # Das Display hat keinen Pin für die Beleuchtung. Ohne diese Angabe schaltet
    # luma.lcd GPIO 18, an dem etwas anderes hängen kann.
    device = st7735(serial, width=width, height=height, backlight=lambda on: None)
    yield lambda frame: device.display(Image.frombytes("RGB", SIZE, frame))
