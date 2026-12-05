"""Clio, ein Lernbegleiter auf dem Schreibtisch.

Tests ohne Kamera und Pi, im Wurzelverzeichnis des Repos: python -m unittest
"""

from .learning import Learning, Reason, Settings, Status
from .observation import Observation

__all__ = ["Learning", "Observation", "Reason", "Settings", "Status"]
