"""Hilfen für Tests, die Bilder der Companion-Augen prüfen."""

from clio.companion_eyes import CompanionEyes


def shown_frame(escalation_level):
    """Das Bild, das die Companion-Augen bei dieser Eskalationsstufe zeigen."""
    frames = []
    CompanionEyes(frames.append).update(escalation_level)
    return frames[-1]
