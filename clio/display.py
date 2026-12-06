"""Die zwei Joy-it-Displays 1,8" (RB-TFT1.8, ST7735R) am Pi, von vorn links und rechts.

Verkabelung siehe docs/pi-einrichtung.md.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from clio.companion_eyes import SIZE

# BCM-Nummern, so wie die Displays gesteckt sind.
LEFT = {"gpio_DC": 24, "gpio_RST": 25}
RIGHT = {"gpio_DC": 23, "gpio_RST": 22}
RIGHT_BITBANG = {"SCLK": 21, "SDA": 20, "CE": 18}  # die Pins von SPI1
SPI1 = Path("/dev/spidev1.0")
BUS_SPEED_HZ = 16_000_000


@contextmanager
def open_display() -> Iterator[Callable[[bytes, bytes], None]]:
    """Liefert eine Funktion, die je ein RGB-Bild der Größe SIZE links und rechts anzeigt."""
    # Erst hier, damit alles andere ohne diese Pakete läuft.
    from luma.core.interface.serial import bitbang, spi
    from luma.lcd.device import st7735
    from PIL import Image

    if SPI1.exists():
        right_serial = spi(port=1, device=0, bus_speed_hz=BUS_SPEED_HZ, **RIGHT)
    else:  # SPI in Software: etwa 6 s je Bild
        right_serial = bitbang(**RIGHT_BITBANG, **RIGHT)
    left_serial = spi(port=0, device=0, bus_speed_hz=BUS_SPEED_HZ, **LEFT)

    width, height = SIZE
    # Das linke Display ist um 180 Grad gedreht eingebaut (rotate=2).
    # Beide haben keinen Pin für die Beleuchtung. Ohne die Angabe backlight
    # schaltet luma.lcd GPIO 18, und dort hängt CS des rechten Displays.
    left, right = (
        st7735(serial, width=width, height=height, rotate=rotate, backlight=lambda on: None)
        for serial, rotate in ((left_serial, 2), (right_serial, 0))
    )

    def show(left_frame: bytes, right_frame: bytes) -> None:
        # Die Bildschirme sind in der Box vertauscht eingebaut.
        for device, frame in ((left, right_frame), (right, left_frame)):
            device.display(Image.frombytes("RGB", SIZE, frame))

    yield show
