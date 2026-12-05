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
MAX_FRAME_GAP = 5.0
AMBIENT_BLOCK_SECONDS = 24 * 60 * 60


@dataclass
class Block:
    id: int
    deadline: float
    previous_seconds: float
    companion: Companion
    observed_at: float
    status: UnitStatus | None = None
    phone_visible: bool = False

    @property
    def learning_seconds(self) -> float:
        return self.previous_seconds + (self.status.learning_time if self.status else 0)


class DashboardLink:
    """Der Dashboard-Timer gibt die Blöcke vor. Companion berechnet ihre Lernzeit."""

    def __init__(self, base_url: str, companion_eyes, settings=Settings(),
                 closed_score=MIN_CLOSED_SCORE, max_lowered=MAX_LOWERED_DEGREES):
        self._url = base_url.rstrip("/") + "/api/companion"
        self._state_url = base_url.rstrip("/") + "/api/state"
        self._eyes = companion_eyes
        self._settings = settings
        self._closed_score = closed_score
        self._max_lowered = max_lowered
        self._wall_offset = time.time() - time.monotonic()
        self._next_report = 0.0
        self._block: Block | None = None
        self._ambient: Block | None = None
        self._timer_phase = "idle"
        self._active = True
        self._follow_face = False
        self._available = None
        self._detection = (None, None, None)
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
        present = bool(present or position)
        self._detection = (present, *(position or (None, None)))
        block = self._block or self._ambient_block(now, present)
        if block and now >= block.deadline:
            if now - block.observed_at <= MAX_FRAME_GAP:
                self._finish_block(block.deadline)
        elif block:
            if now - block.observed_at > MAX_FRAME_GAP:
                block.previous_seconds = block.learning_seconds
                block.companion = self._start_companion(now, block.deadline)
                block.phone_visible = False
            block.status = block.companion.frame(now, present, yaw, closure, lowered, phone_visible)
            if block.companion.phone_visible is not None:
                block.phone_visible = block.companion.phone_visible
            block.observed_at = now

        if now >= self._next_report:
            self._next_report = now + REPORT_INTERVAL
            self._exchange(now)
        self._show_eyes(now, position)
        return self._block.status if self._block else None

    def finish(self, now: float) -> None:
        if self._block and self._block.status:
            self._finish_block(self._block.observed_at)
            self._exchange(now)
        self._eyes.show_phase(EyePhase.CHILL if self._active else None)

    def _finish_block(self, when: float) -> None:
        block = self._block
        if block and block.status and block.status.phase is not Phase.ENDED:
            block.status = block.companion.command(Command.END, when)
            block.observed_at = when
            block.phone_visible = False

    def _start_companion(self, now: float, deadline: float) -> Companion:
        settings = replace(self._settings, block_duration=max(1, deadline - now))
        companion = Companion(None, settings, self._closed_score, self._max_lowered)
        companion.command(Command.START, now)
        return companion

    def _ambient_block(self, now: float, present: bool) -> Block | None:
        if self._timer_phase != "idle" or not present:
            self._ambient = None
        elif not self._ambient or now >= self._ambient.deadline:
            deadline = now + AMBIENT_BLOCK_SECONDS
            self._ambient = Block(0, deadline, 0, self._start_companion(now, deadline), now)
        return self._ambient

    def _eye_phase(self, now: float) -> EyePhase:
        block = self._block or self._ambient
        if not block or now >= block.deadline:
            return EyePhase.CHILL
        if block.phone_visible or (block.status and block.status.escalation_level > 0):
            return EyePhase.ANGRY
        return EyePhase.ATTENTIVE

    def _show_eyes(self, now: float, position: tuple[float, float] | None) -> None:
        phase = self._eye_phase(now)
        if not self._active:
            self._eyes.show_phase(None)
        elif phase is EyePhase.ATTENTIVE:
            self._eyes.show_phase(phase, position if self._follow_face else None)
        else:
            self._eyes.show_phase(phase)

    def _exchange(self, now: float) -> None:
        block = self._block
        live = block or self._ambient
        status = live.status if live else None
        present, x, y = self._detection
        report = {
            "x": x,
            "y": y,
            "present": present,
            "reason": "phone" if live and live.phone_visible
            else status.distraction.value if status and status.distraction else None,
            "interruptionSeconds": int(status.interruption_time) if status else 0,
            "escalationLevel": max(int(live.phone_visible), status.escalation_level) if live and status else 0,
            "eyePhase": self._eye_phase(now).name.lower(),
            "learning": {
                "id": block.id,
                "seconds": max(0, int(block.learning_seconds)),
                "observedAt": int((block.observed_at + self._wall_offset) * 1000),
            } if block and status else None,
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
            self._block = None
        elif not block or block.id != pending["id"]:
            self._ambient = None
            deadline = pending["endsAt"] - self._wall_offset
            self._block = Block(pending["id"], deadline, pending["learningSeconds"],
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
        if self._timer_phase != "idle":
            self._ambient = None
        if face_art in FACE_ART and face_art != self._face_art:
            self._eyes.set_face_art(face_art)
            self._face_art = face_art
            print(f"Companion-Augen: Design {face_art}", flush=True)
