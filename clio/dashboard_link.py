"""Meldet den Stand der Lernlogik an das Dashboard, ohne Kamerabilder zu übertragen."""

import json
import sys
import time
from dataclasses import dataclass, replace
from urllib.request import Request, urlopen

from .companion import Companion
from .companion_eyes import FACE_ART, EyePhase
from .eyes import MAX_LOWERED_DEGREES, MIN_CLOSED_SCORE
from .heart_gesture import HeartGesture
from .learning import Settings, head_turned
from .learning_unit import Command, Phase, UnitStatus

REPORT_INTERVAL = 0.5
REQUEST_TIMEOUT = 0.3
SATISFIED_SECONDS = 2.0
BOOT_SECONDS = 1.4
COMPLETE_SECONDS = 1.4
PHONE_EYE_SECONDS = 2.0
DESK_AWAY_SECONDS = 2.0
DESK_ANGRY_SECONDS = 10.0
ANGRY_PHASES = (EyePhase.ANGRY, EyePhase.ANGRY_AWAY, EyePhase.DESK_ANGRY)
VOICE_EYES = {
    "listening": EyePhase.LISTENING,
    "followUp": EyePhase.LISTENING,
    "thinking": EyePhase.THINKING,
    "speaking": EyePhase.SPEAKING,
}
SPEAKING_EYES = {"gentle": EyePhase.SPEAKING_GENTLE, "bright": EyePhase.SPEAKING_BRIGHT}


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
    phone_since: float | None = None
    phone_angry: bool = False
    absent_since: float | None = None

    @property
    def learning_seconds(self) -> float:
        return self.previous_seconds + (self.status.learning_time if self.status else 0)

    def desk_phase(self, now: float) -> EyePhase | None:
        if self.absent_since is None:
            return None
        elapsed = now - self.absent_since
        if elapsed >= DESK_ANGRY_SECONDS:
            return EyePhase.DESK_ANGRY
        if elapsed >= DESK_AWAY_SECONDS:
            return EyePhase.DESK_AWAY
        return None


class DashboardLink:
    """Der Dashboard-Timer gibt die Blöcke vor. Companion berechnet ihre Lernzeit.

    Die Herz-Geste gilt in den Blöcken und in den Pausen des Timers, aber nicht,
    solange die Companion-Augen böse sind. Ein Daumen hoch beschwichtigt den
    Companion im Block: Augen und gemeldete Stufe sind dann wie ohne Anlass.

    Ohne Fokusblock zeigen die Companion-Augen den Start, das Blockende oder den Ruhezustand.

    companion_eyes bietet set_face_art, show_phase und report_level. report_end
    bekommt am Ende jedes Blocks seinen Beginn, die Zeitleiste und den Endstand.
    """

    def __init__(self, base_url: str, companion_eyes, settings=Settings(),
                 closed_score=MIN_CLOSED_SCORE, max_lowered=MAX_LOWERED_DEGREES,
                 report_end=lambda started, timeline, status: None, *, flag=None):
        self._url = base_url.rstrip("/") + "/api/companion"
        self._state_url = base_url.rstrip("/") + "/api/state"
        self._eyes = companion_eyes
        self._settings = settings
        # Eine für Blöcke und Pausen, damit ein gehaltenes Herz nicht doppelt zählt.
        self._heart = HeartGesture()
        self._closed_score = closed_score
        self._max_lowered = max_lowered
        self._report_end = report_end
        self._flag = flag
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
        self._someone_there = False
        self._looking_away = False
        self._ready_at: float | None = None
        self._complete_until = 0.0
        self._face_art = "cat"
        self._voice_eyes = None
        self._eyes.set_face_art(self._face_art)
        self._eyes.show_phase(None)

    def frame(
        self,
        now: float,
        present: bool,
        yaw: float | None,
        closure: float | None,
        lowered: float | None,
        position: tuple[float, float] | None = None,
        phone_visible: bool | None = None,
        heart_found: bool | None = None,
        thumb_found: bool | None = None,
    ) -> UnitStatus | None:
        if self._ready_at is None:
            self._ready_at = now
        block = self._block
        self._someone_there = bool(present or position)
        # Im Block und in der Pause gilt wie in der Lernlogik nur die Pose als anwesend.
        by_pose = block or self._timer_phase in ("break", "longBreak")
        self._detection = (present if by_pose else self._someone_there, *(position or (None, None)))
        if block and now >= block.deadline:
            self._finish_block(now)
        elif block:
            was_angry = self._eyes_are_angry(block.observed_at)
            if self._someone_there:
                block.absent_since = None
            elif block.absent_since is None:
                block.absent_since = now
            if phone_visible is True:
                if block.phone_since is None:
                    block.phone_since = now
                block.phone_angry = now - block.phone_since >= PHONE_EYE_SECONDS
            elif phone_visible is False:
                block.phone_since = None
                block.phone_angry = False
            status = block.companion.frame(now, present, yaw, closure, lowered, phone_visible,
                                           heart_found, self._angry_beside_learning(now), thumb_found)
            block.status = status
            if self._eyes_are_angry(now):
                block.satisfied_until = 0.0
            elif was_angry:
                block.satisfied_until = now + SATISFIED_SECONDS
            block.observed_at = now
            if block.status.working_direction_degrees is not None:
                self._direction = block.status.working_direction_degrees
        elif self._timer_phase in ("break", "longBreak"):
            self._heart.see(now, heart_found)
            self._heart.react(now, blocked=False)
        self._looking_away = self._someone_there and head_turned(
            yaw, self._direction, self._settings.head_turn_threshold_degrees,
        ) is True

        if now >= self._next_report:
            self._next_report = now + REPORT_INTERVAL
            self._exchange(now)
            if self._block is not None and self._block is not block:
                if phone_visible is True:
                    self._block.phone_since = now
                if not self._someone_there:
                    self._block.absent_since = now
        phase = self._eye_phase(now)
        self._show_eyes(phase, position)
        if self._flag is not None and self._active and self._available:
            self._flag.update(now, annoyed=phase in ANGRY_PHASES)
        return self._block.status if self._block else None

    def finish(self, now: float) -> None:
        if self._block and self._block.status:
            self._finish_block(now)
            self._exchange(now)
        self._eyes.close()

    def _finish_block(self, now: float) -> None:
        block = self._block
        if not block or not block.status or block.status.phase is Phase.ENDED:
            return
        when = max(block.observed_at, min(now, block.deadline))
        block.status = block.companion.command(Command.END, when)
        block.observed_at = when
        self._complete_until = now + COMPLETE_SECONDS
        self._report_end(block.started, block.companion.timeline(when), block.status)

    def _start_companion(self, now: float, deadline: float) -> Companion:
        settings = replace(self._settings, block_duration=max(1, deadline - now))
        if self._direction is not None:
            settings = replace(settings, working_direction_degrees=self._direction)
        companion = Companion(None, settings, self._closed_score, self._max_lowered, self._heart)
        companion.command(Command.START, now)
        return companion

    @property
    def is_angry(self) -> bool:
        """Ob die Companion-Augen nach dem letzten Bild böse sind."""
        return self._block is not None and self._eyes_are_angry(self._block.observed_at)

    def _escalation_level(self) -> int:
        block = self._block
        if not block or not block.status or block.companion.appeased:
            return 0
        return block.status.escalation_level

    def _eyes_are_angry(self, now: float) -> bool:
        if self._block is None or self._block.companion.appeased:
            return False
        if self._block.desk_phase(now) is None and self._escalation_level() > 0:
            return True
        return self._angry_beside_learning(now)

    def _angry_beside_learning(self, now: float) -> bool:
        """Ob Handy oder leerer Platz die Augen böse machen, auch ohne Eskalationsstufe."""
        desk_phase = self._block.desk_phase(now)
        if desk_phase is not None:
            return desk_phase is EyePhase.DESK_ANGRY
        return self._block.phone_angry

    def _eye_phase(self, now: float) -> EyePhase:
        if self._heart.joyful(now):
            return EyePhase.HEART
        block = self._block
        if not block or now >= block.deadline or (block.status and block.status.phase is not Phase.LEARNING_BLOCK):
            if now < self._complete_until:
                return EyePhase.COMPLETE
            if self._ready_at is not None and now - self._ready_at < BOOT_SECONDS:
                return EyePhase.BOOTING
            return EyePhase.CHILL
        desk_phase = block.desk_phase(now)
        if desk_phase is not None:
            return desk_phase
        angry = self._eyes_are_angry(now)
        if self._looking_away:
            return EyePhase.ANGRY_AWAY if angry else EyePhase.AWAY
        if angry:
            return EyePhase.ANGRY
        if now < block.satisfied_until:
            return EyePhase.SATISFIED
        return EyePhase.ATTENTIVE

    def _show_eyes(self, phase: EyePhase, position: tuple[float, float] | None) -> None:
        # Ist der Companion deaktiviert, bleiben auch die Ausgaben aus.
        self._eyes.report_level(self._escalation_level() if self._active else 0)
        phase = self._voice_eyes or phase
        if not self._active:
            self._eyes.show_phase(None)
        elif phase in (EyePhase.ATTENTIVE, EyePhase.AWAY):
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
            "deskAwaySeconds": int(now - block.absent_since) if block and block.absent_since is not None else None,
            "reason": status.distraction.value if status and status.distraction else None,
            "interruptionSeconds": int(status.interruption_time) if status else 0,
            "escalationLevel": self._escalation_level(),
            "eyePhase": self._eye_phase(now).value,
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
            self._voice_eyes = None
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
            self._voice_eyes = None
            return
        self._follow_face = settings.get("followFace") is True
        voice = state.get("voice", {})
        self._voice_eyes = None if settings.get("silentMode") else VOICE_EYES.get(voice.get("question"))
        if self._voice_eyes is EyePhase.SPEAKING:
            self._voice_eyes = SPEAKING_EYES.get(voice.get("expression"), EyePhase.SPEAKING)
        self._timer_phase = state.get("timer", {}).get("phase", "idle")
        if face_art in FACE_ART and face_art != self._face_art:
            self._eyes.set_face_art(face_art)
            self._face_art = face_art
            print(f"Companion-Augen: Design {face_art}", flush=True)
