"""Eine simulierte Ablenkung auf dem Display, ohne Kamera.

Aufruf im Wurzelverzeichnis des Repos auf dem Pi: python -m clio.simulation
Die Companion-Augen sind ruhig, nach 15 s böse und nach 20 s wieder ruhig.
"""

import time

from clio.display import open_display
from clio.companion_eyes import CompanionEyes
from clio.learning import Learning
from clio.observation import Observation

DISTRACTED_FROM = 5.0  # Sekunden ab Beginn
DISTRACTED_UNTIL = 20.0
DURATION = 25.0
STEP = 0.1


def run_simulation(companion_eyes: CompanionEyes, clock=time.monotonic, sleep=time.sleep) -> None:
    """Gibt der Lernlogik erfundene Beobachtungen: zeitweise liegt ein Handy da."""
    start = clock()
    learning = Learning(start)
    shown_level = None
    while (now := clock()) - start < DURATION:
        distracted = DISTRACTED_FROM <= now - start < DISTRACTED_UNTIL
        status = learning.observe(Observation(now, present=True, phone_visible=distracted))
        companion_eyes.update(status.escalation_level)
        if status.escalation_level != shown_level:
            shown_level = status.escalation_level
            print(f"{now - start:5.1f} s  Eskalationsstufe {shown_level}", flush=True)
        sleep(STEP)


def main() -> None:
    with open_display() as show:
        try:
            run_simulation(CompanionEyes(show))
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
