"""Meldet den Stand der Lernlogik an das Dashboard, ohne Kamerabilder zu übertragen."""

import json
import sys
import time
from dataclasses import dataclass, replace
from urllib.request import Request, urlopen

from .companion import Companion
from .companion_eyes import FACE_ART, EyePhase
from .eyes import MAX_LOWERED_DEGREES, MIN_CLOSED_SCORE
from .learning import Settings
from .learning_unit import Command, Phase, UnitStatus

REPORT_INTERVAL = 0.5
REQUEST_TIMEOUT = 0.3
SATISFIED_SECONDS = 2.0


@dataclass
class Block:
    id: int
    started: float
    deadline: float
    previous_seconds: float
    companion: Companion
    observed_at: float
    status: UnitStatus | None = None
    satisfied_until: float = 0.0

    @property
    def learning_seconds(self) -> float:
        return self.previous_seconds + (self.status.learning_time if self.status else 0)


class DashboardLink:
    """Der Dashboard-Timer gibt die Blöcke vor. Companion berechnet ihre Lernzeit.

    Ohne Fokusblock läuft keine Lerneinheit: Die Companion-Augen wachen dann nur
    auf, wenn jemand da ist, und eskalieren nicht.

    companion_eyes bietet set_face_art, show_phase und report_level. report_end
    bekommt am Ende jedes Blocks seinen Beginn, die Zeitleiste und den Endstand.
    """

    def __init__(self, base_url: str, companion_eyes, settings=Settings(),
                 closed_score=MIN_CLOSED_SCORE, max_lowered=MAX_LOWERED_DEGREES,
                 report_end=lambda started, timeline, status: None):
        self._url = base_url.rstrip("/") + "/api/companion"
        self._state_url = base_url.rstrip("/") + "/api/state"
        self._eyes = companion_eyes
        self._settings = settings
        self._closed_score = closed_score
        self._max_lowered = max_lowered
        self._report_end = report_end
        self._wall_offset = time.time() - time.monotonic()
        self._next_report = 0.0
        self._block: Block | None = None
        # Gilt für alle Blöcke eines Timer-Zyklus; None: noch nicht gemessen.
        self._direction: float | None = None
        self._timer_phase = "idle"
        self._active = True
        self._follow_face = False
        self._available = None
        self._detection = (None, None, None)
        self._someone_there = False  # weckt die Augen auch ohne Fokusblock
        self._face_art = "cat"
        self._eyes.set_face_art(self._face_art)
        self._eyes.show_phase(EyePhase.CHILL)

    def frame(
        self,
        now: float,
        present: bool,
        yaw: float | None,
        closure: float | None,
        lowered: float | None,
        position: tuple[float, float] | None = None,
        phone_visible: bool | None = None,
    ) -> UnitStatus | None:
        block = self._block
        self._someone_there = bool(present or position)
        # Im Block gilt wie in der Lernlogik nur die Pose als anwesend.
        self._detection = (present if block else self._someone_there, *(position or (None, None)))
        if block and now >= block.deadline:
            self._finish_block(now)
        elif block:
            status = block.companion.frame(now, present, yaw, closure, lowered, phone_visible)
            if status.escalation_level > 0:
                block.satisfied_until = 0.0
            elif block.status and block.status.escalation_level > 0:
                block.satisfied_until = now + SATISFIED_SECONDS
            block.status = status
            block.observed_at = now
            if block.status.working_direction_degrees is not None:
                self._direction = block.status.working_direction_degrees

        if now >= self._next_report:
            self._next_report = now + REPORT_INTERVAL
            self._exchange(now)
        self._show_eyes(now, position)
        return self._block.status if self._block else None

    def finish(self, now: float) -> None:
        if self._block and self._block.status:
            self._finish_block(now)
            self._exchange(now)
        self._eyes.show_phase(EyePhase.CHILL if self._active else None, immediate=True)

    def _finish_block(self, now: float) -> None:
        block = self._block
        if not block or not block.status or block.status.phase is Phase.ENDED:
            return
        when = max(block.observed_at, min(now, block.deadline))
        block.status = block.companion.command(Command.END, when)
        block.observed_at = when
        self._report_end(block.started, block.companion.timeline(when), block.status)

    def _start_companion(self, now: float, deadline: float) -> Companion:
        settings = replace(self._settings, block_duration=max(1, deadline - now))
        if self._direction is not None:
            settings = replace(settings, working_direction_degrees=self._direction)
        companion = Companion(None, settings, self._closed_score, self._max_lowered)
        companion.command(Command.START, now)
        return companion

    def _escalation_level(self) -> int:
        status = self._block.status if self._block else None
        return status.escalation_level if status else 0

    def _eye_phase(self, now: float) -> EyePhase:
        block = self._block
        if not block:
            awake = self._timer_phase == "idle" and self._someone_there
            return EyePhase.ATTENTIVE if awake else EyePhase.CHILL
        if now >= block.deadline or (block.status and block.status.phase is not Phase.LEARNING_BLOCK):
            return EyePhase.CHILL
        if self._escalation_level() > 0:
            return EyePhase.ANGRY
        if now < block.satisfied_until:
            return EyePhase.CHILL
        return EyePhase.ATTENTIVE

    def _show_eyes(self, now: float, position: tuple[float, float] | None) -> None:
        # Ist der Companion deaktiviert, bleiben auch die Ausgaben aus.
        self._eyes.report_level(self._escalation_level() if self._active else 0)
        phase = self._eye_phase(now)
        if not self._active:
            self._eyes.show_phase(None)
        elif phase is EyePhase.ATTENTIVE:
            self._eyes.show_phase(phase, position if self._follow_face else None)
        else:
            self._eyes.show_phase(phase)

    def _exchange(self, now: float) -> None:
        block = self._block
        status = block.status if block else None
        present, x, y = self._detection
        report = {
            "x": x,
            "y": y,
            "present": present,
            "reason": status.distraction.value if status and status.distraction else None,
            "interruptionSeconds": int(status.interruption_time) if status else 0,
            "escalationLevel": self._escalation_level(),
            "eyePhase": self._eye_phase(now).name.lower(),
            "learning": {
                "id": block.id,
                "seconds": max(0, int(block.learning_seconds)),
                "observedAt": int((block.observed_at + self._wall_offset) * 1000),
            } if status else None,
        }
        request = Request(self._url, data=json.dumps(report, allow_nan=False).encode(), method="POST",
                          headers={"Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                control = json.load(response)
            if not control["tracking"]:
                raise ValueError("CLIO_TRACKING=companion ist im Dashboard deaktiviert")
        except (OSError, ValueError, KeyError) as error:
            if self._available is not False:
                print(f"Dashboard nicht erreichbar: {error}", file=sys.stderr, flush=True)
            self._available = False
            return

        if not self._available:
            print("Dashboard verbunden.", flush=True)
        self._available = True
        self._active = control["active"]
        self._refresh_settings()
        pending = control["block"]
        if pending is None:
            self._finish_block(now)
            self._block = None
            if self._timer_phase == "idle":
                self._direction = None
        elif not block or block.id != pending["id"]:
            self._finish_block(now)
            deadline = pending["endsAt"] - self._wall_offset
            self._block = Block(pending["id"], now, deadline, pending["learningSeconds"],
                                self._start_companion(now, deadline), now)

    def _refresh_settings(self) -> None:
        try:
            with urlopen(self._state_url, timeout=REQUEST_TIMEOUT) as response:
                state = json.load(response)
                settings = state["settings"]
                face_art = settings["faceArt"]
        except (OSError, ValueError, KeyError, TypeError):
            return
        self._follow_face = settings.get("followFace") is True
        self._timer_phase = state.get("timer", {}).get("phase", "idle")
        if face_art in FACE_ART and face_art != self._face_art:
            self._eyes.set_face_art(face_art)
            self._face_art = face_art
            print(f"Companion-Augen: Design {face_art}", flush=True)
