"""Die Daumen-hoch-Geste: aus Handpunkten wird, ob der Companion beschwichtigt ist.

Läuft ohne Kamera und MediaPipe. Die Zeiten kommen von außen, in Sekunden
einer monotonen Uhr.
"""

import math

from .held_gesture import HeldGesture

# Punkte des Hand-Modells.
WRIST, THUMB_BASE, THUMB_TIP, MIDDLE_BASE = 0, 2, 4, 9
# Zeige- bis kleiner Finger: (Mittelgelenk, Spitze).
FINGERS = ((6, 8), (10, 12), (14, 16), (18, 20))
# Abstände als Vielfaches der Handlänge (Handgelenk bis Grundgelenk Mittelfinger).
# Startwerte; am Pi hat die Erkennung damit funktioniert (06.12.2026), Maße wurden nicht erhoben.
THUMB_RISE = 0.4  # Daumenspitze mindestens so weit über dem Daumengrundgelenk
THUMB_ABOVE = 0.3  # und so weit über dem höchsten Punkt der anderen Finger


def is_thumbs_up(hand) -> bool:
    """hand: 21 (x, y) in Pixeln, y nach unten.

    Die vier Finger sind eingerollt (Spitze näher am Handgelenk als das
    Mittelgelenk), der Daumen zeigt nach oben und überragt sie.
    """
    size = math.dist(hand[WRIST], hand[MIDDLE_BASE])
    if size == 0:
        return False
    (base_x, base_y), (tip_x, tip_y) = hand[THUMB_BASE], hand[THUMB_TIP]
    rise = base_y - tip_y
    return (
        all(math.dist(hand[WRIST], hand[tip]) < math.dist(hand[WRIST], hand[joint])
            for joint, tip in FINGERS)
        and rise >= THUMB_RISE * size
        and rise > abs(tip_x - base_x)
        and min(y for _, y in hand[5:]) - tip_y >= THUMB_ABOVE * size
    )


class Appeasement:
    """Je Bild erst see, dann react.

    Wird der Daumen hoch gehalten, während der Companion meckert, ist er
    beschwichtigt, bis weder eine Unterbrechung läuft noch ein anderer Anlass
    zum Meckern besteht, oder bis eine Abwesenheit zählt.
    """

    def __init__(self) -> None:
        self._thumb = HeldGesture()
        self.appeased = False

    def see(self, now: float, found: bool | None) -> bool:
        """Wie HeldGesture.see."""
        return self._thumb.see(now, found)

    def react(self, complaining: bool, interrupted: bool, absent: bool) -> None:
        """complaining: Der Companion hätte Grund zu meckern. absent: Eine Abwesenheit zählt."""
        if absent or not (complaining or interrupted):
            self.appeased = False
        elif complaining and self._thumb.held:
            self.appeased = True
