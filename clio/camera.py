"""Die OAK-D Lite als reine Farbkamera (ADR 0005).

Die Bilder bleiben im Arbeitsspeicher: nichts wird gespeichert oder übertragen
(ADR 0002).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta

import cv2
import depthai as dai
import numpy as np

SIZE = (640, 480)
FPS = 15
# Die Kamera sitzt in der Box aufrecht; sonst hier True setzen, dann wird das Bild um 180 Grad gedreht.
UPSIDE_DOWN = False
TIMEOUT = timedelta(seconds=5)


class Camera:
    def __init__(self, queue: dai.MessageQueue, usb_speed: str) -> None:
        self._queue = queue
        self.usb_speed = usb_speed  # "SUPER" ist USB 3, "HIGH" nur USB 2

    def read(self) -> np.ndarray:
        """Wartet auf das nächste Bild und liefert es aufrecht als RGB-Array."""
        frame = self._queue.get(TIMEOUT)
        if not isinstance(frame, dai.ImgFrame):  # None nach Ablauf der Wartezeit
            raise RuntimeError("Die Kamera liefert kein Bild mehr.")
        image = frame.getCvFrame()
        if UPSIDE_DOWN:
            image = cv2.rotate(image, cv2.ROTATE_180)
        return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


@contextmanager
def open_camera() -> Iterator[Camera]:
    """Öffnet die Kamera. Es kann immer nur ein Programm sie verwenden."""
    with dai.Pipeline() as pipeline:
        node = pipeline.create(dai.node.Camera).build(dai.CameraBoardSocket.CAM_A)
        output = node.requestOutput(SIZE, dai.ImgFrame.Type.BGR888p, fps=FPS)
        # Nur das neueste Bild behalten, damit eine langsame Erkennung nicht nachhinkt.
        queue = output.createOutputQueue(maxSize=1, blocking=False)
        pipeline.start()
        yield Camera(queue, pipeline.getDefaultDevice().getUsbSpeed().name)
