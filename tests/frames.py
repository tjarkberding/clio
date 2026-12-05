"""Hilfen für Tests, die Bilder der Companion-Augen prüfen."""

from clio.companion_eyes import CompanionEyes


def shown_frames(escalation_level):
    """Die Bilder (linkes, rechtes Display) bei dieser Eskalationsstufe."""
    shown = []
    CompanionEyes(lambda left, right: shown.append((left, right))).update(escalation_level)
    return shown[-1]
