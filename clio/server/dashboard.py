"""Zustand des Dashboards: Einstellungen, Timer, Messwerte des Companion und Statistik.

Alle Zeiten sind ganze Sekunden seit 1970 und kommen von außen. Die Fehlertexte
und Feldnamen sind die Schnittstelle zur Weboberfläche.
"""

import copy
import json
import os
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

from ..companion_eyes import FACE_ART, EyePhase
from . import break_coaching
from .break_coaching import BreakCoaching
from .persona_audio import CLIPS, DEFAULT_SPEECH_VOICE, SPEECH_VOICES, PersonaAudio
from .voice_playback import VoicePlayback

OBSERVATION_LIFETIME = 5
SAVE_INTERVAL = 15
DISTRACTION_TOLERANCE = 10  # nur für Clients ohne Companion
VOICE_THRESHOLD = 20  # nur für Clients ohne Companion
VOICE_LEVEL = 2  # Eskalationsstufe der Ansage
BREAK_PHASES = ("break", "longBreak")
DESK_REMINDER_SECONDS = 4
TIMER_CUE_SECONDS = 5
MAX_REPORTED_DISTRACTION = 24 * 60 * 60

REASONS = ("absent", "head_turned", "phone", "eyes_closed", "gaze_away")
EYE_PHASES = tuple(phase.value for phase in EyePhase)
MAXIMUM_SETTINGS = {"rounds": 12, "breakMinutes": 60, "longBreakMinutes": 120}
DEFAULT_SETTINGS = {
    "faceArt": "cat", "shootingMode": False, "silentMode": False, "active": True,
    "followFace": False, "focusMinutes": 25, "breakMinutes": 5, "longBreakMinutes": 15,
    "rounds": 4, "breakCoaching": True, "wakePhrase": "hey clio", "persona": "",
    "speechVoice": DEFAULT_SPEECH_VOICE,
}
WAKE_PHRASE = re.compile(r"[a-z']+( [a-z']+){0,3}")
MAX_PAST_WEEKS = 520
MAX_PERSONA = 500
DEMO_MINUTES = (90, 120, 105, 135, 150, 0, 0)
DEMO_SESSIONS = (3, 4, 3, 4, 5, 0, 0)


class Conflict(Exception):
    """Der Befehl passt nicht zum laufenden Timer."""


@dataclass
class Timer:
    phase: str = "idle"  # idle, focus, break, longBreak
    started: int = 0
    accounted: int = 0
    duration: int = 0
    round: int = 0
    counted: bool = False
    blockId: int = 0
    cycle: dict = field(default_factory=dict)  # Einstellungen beim Start


@dataclass
class _Observation:
    time: int
    face: dict | None
    productive: bool | None


@dataclass
class _Detection:
    present: bool | None
    reason: str | None
    interruption: int
    level: int
    eye_phase: str | None


@dataclass
class _Distraction:
    started: int
    handled: bool = False
    desk_away: bool = False


def _known_settings(stored):
    """Gespeicherte Einstellungen ohne die, die diese Version nicht kennt."""
    if not isinstance(stored, dict):
        return stored  # merged_settings weist das ab
    return {key: value for key, value in stored.items() if key in DEFAULT_SETTINGS}


def _is_int(value) -> bool:
    return type(value) is int  # bool zählt nicht


def _is_number(value) -> bool:
    return type(value) in (int, float)


def merged_settings(current: dict, patch) -> dict:
    if not isinstance(patch, dict):
        raise ValueError("Settings must be a JSON object.")
    result = dict(current)
    for key, value in patch.items():
        if key not in current:
            raise ValueError(f"Unknown setting: {key}")
        if key == "faceArt":
            if value not in FACE_ART:
                raise ValueError("faceArt must be cat, pixel, or calm.")
        elif key == "persona":
            if not isinstance(value, str) or len(value) > MAX_PERSONA:
                raise ValueError(f"persona must be text of at most {MAX_PERSONA} characters.")
            value = " ".join(value.split())
        elif key == "speechVoice":
            if not isinstance(value, str) or value not in SPEECH_VOICES:
                raise ValueError("Choose Jade or Darian as Clio’s voice.")
        elif key == "wakePhrase":
            value = " ".join(value.lower().split()) if isinstance(value, str) else value
            if not isinstance(value, str) or not WAKE_PHRASE.fullmatch(value) or len(value) > 40:
                raise ValueError("wakePhrase must be one to four words of letters, at most 40 characters.")
        elif isinstance(current[key], bool):
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be true or false.")
        else:
            maximum = MAXIMUM_SETTINGS.get(key, 180)
            if not _is_int(value) or not 1 <= value <= maximum:
                raise ValueError(f"{key} must be a whole number from 1 to {maximum}.")
        result[key] = value
    return result


def _date_key(seconds: int) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(seconds))


def _midnight(day: date) -> int:
    return int(time.mktime(day.timetuple()))


def _read_face(observation) -> dict | None:
    if not isinstance(observation, dict) or "x" not in observation or "y" not in observation:
        raise ValueError("An observation needs x and y coordinates or two null values.")
    for key in observation:
        if key not in ("x", "y", "productive", "distractionSeconds"):
            raise ValueError(f"Unknown observation field: {key}")
    x, y = observation["x"], observation["y"]
    if x is None and y is None:
        return None
    if not all(_is_number(value) and abs(value) <= 1 for value in (x, y)):
        raise ValueError("x and y must both be between -1 and 1, or both be null.")
    return {"x": x, "y": y}


class Dashboard:
    """Thread-sicher; Webserver und gesprochene Fragen teilen sich eine Instanz."""

    def __init__(self, data_directory, demo: bool = False, audio_directory=Path(),
                 playback_device: str | None = None, companion_tracking: bool = False,
                 speaker_switch_seconds: float = 0.0, demo_times: bool = False, *,
                 phrase_generator=None, duplex=False):
        directory = Path(data_directory)
        directory.mkdir(parents=True, exist_ok=True)
        self._file = directory / "dashboard.json"
        self._demo = demo
        self._demo_times = demo_times
        self._coaching: BreakCoaching | None = None
        self._last_suggestion: str | None = None
        self._companion_tracking = companion_tracking
        self._settings = dict(DEFAULT_SETTINGS)
        # Von einer anderen Version gespeichert: ohne Wirkung, bleibt in der Datei.
        self._foreign_settings: dict = {}
        self._days: dict = {}
        self._measured_blocks: dict = {}
        self._last_block_id = 0
        self._timer = Timer()
        self._observation: _Observation | None = None
        self._detection: _Detection | None = None
        self._distraction: _Distraction | None = None
        self._cue: str | None = None
        self._voice_sequence = 0
        self._timer_cue: tuple[str, str, int] | None = None
        self._question_status: str | None = None
        self._prepared_preview: tuple[str, bytes] | None = None
        self._phrases = PersonaAudio(directory, audio_directory, phrase_generator)
        self._playback = VoicePlayback(audio_directory, playback_device, speaker_switch_seconds,
                                       clip_path=self.phrase_path, duplex=duplex)
        self._dirty = False
        self._last_saved = 0
        self._lock = threading.Lock()
        self._load()
        self._phrases.update(self._settings["persona"], self._settings["speechVoice"], resume=True)

    # Befehle und Abfragen

    def state(self, now: int, week: int = 0) -> dict:
        """week: 0 für die laufende Woche, -1 für die davor und so weiter."""
        if not _is_int(week) or not -MAX_PAST_WEEKS <= week <= 0:
            raise ValueError(f"week must be a whole number from -{MAX_PAST_WEEKS} to 0.")
        with self._lock:
            self._advance(now)
            self._update_voice(now, False)
            self._coach(now)
            self._maybe_persist(now)
            return self._state(now, week)

    def wake_phrase(self) -> str:
        with self._lock:
            return self._settings["wakePhrase"]

    def phrase_path(self, name: str) -> Path:
        return self._phrases.clip(name)

    def set_settings(self, patch, now: int) -> dict:
        with self._lock:
            updated = merged_settings(self._settings, patch)
            self._advance(now)
            self._settings = updated
            if self._muted():
                self._playback.cancel_question()
                self._playback.stop_preview()
                self._playback.stop_reminder()
                self._timer_cue = None
                self._prepared_preview = None
            self._update_voice(now, False)
            self._coach(now)
            self._dirty = True
            self._persist(now)
            if "persona" in patch or "speechVoice" in patch:
                self._phrases.update(updated["persona"], updated["speechVoice"])
            return self._state(now)

    def timer_command(self, command, now: int) -> dict:
        if (not isinstance(command, dict) or list(command) != ["action"]
                or not isinstance(command["action"], str)):
            raise ValueError("A timer command needs one action.")
        action = command["action"]
        with self._lock:
            self._advance(now)
            if action == "start":
                if self._timer.phase != "idle":
                    raise Conflict("A focus cycle is already running.")
                self._reset_voice()
                self._timer = Timer("focus", now, now, self._settings["focusMinutes"] * 60, 1,
                                    cycle=dict(self._settings))
                self._start_measured_block()
                self._say_timer_cue("focus-start", now)
            elif action == "stop":
                self._close_measured_block(now)
                self._timer = Timer()
                self._reset_voice()
                self._timer_cue = None
            elif action == "skip":
                if self._timer.phase == "idle":
                    raise Conflict("Start a focus cycle first.")
                self._transition(max(self._timer.accounted, now))
            else:
                raise ValueError("Action must be start, stop, or skip.")
            self._coach(now)
            self._dirty = True
            self._persist(now)
            return self._state(now)

    def observe(self, observation, now: int) -> dict:
        """Blickpunkt und optional Produktivität von Clients ohne Companion."""
        face = _read_face(observation)
        productive = None
        if "productive" in observation:
            productive = observation["productive"]
            if not isinstance(productive, bool):
                raise ValueError("productive must be true or false.")
        seconds = None
        if "distractionSeconds" in observation:
            seconds = observation["distractionSeconds"]
            if (productive is not False or not _is_int(seconds)
                    or not 0 <= seconds <= MAX_REPORTED_DISTRACTION):
                raise ValueError("distractionSeconds must be an integer from 0 to 86400 "
                                 "with productive false.")
        with self._lock:
            self._advance(now)
            self._update_voice(now, False)
            self._observation = _Observation(now, face, productive)
            self._detection = None
            if self._timer.phase == "focus" and productive is False:
                if self._distraction is None or seconds is not None:
                    started = now - (DISTRACTION_TOLERANCE if seconds is None else seconds)
                    self._distract_since(started)
            self._update_voice(now, True)
            self._coach(now)
            self._maybe_persist(now)
            return self._state(now)

    def report_companion(self, report, now: int) -> dict:
        """Meldung des Companion: Erkennung und Lernzeit des laufenden Blocks."""
        required = {"x", "y", "present", "reason", "interruptionSeconds", "escalationLevel", "learning"}
        if (not isinstance(report, dict) or not required <= report.keys()
                or report.keys() - (required | {"eyePhase", "deskAwaySeconds"})):
            raise ValueError("Expected the Companion detection and learning report.")
        face = _read_face({"x": report["x"], "y": report["y"]})
        present, reason = report["present"], report["reason"]
        interruption, level = report["interruptionSeconds"], report["escalationLevel"]
        eye_phase = report.get("eyePhase")
        desk_away = report.get("deskAwaySeconds")
        if (not (present is None or isinstance(present, bool))
                or not (reason is None or reason in REASONS)
                or not _is_int(interruption)
                or not 0 <= interruption <= MAX_REPORTED_DISTRACTION
                or not _is_int(level) or not 0 <= level <= 3
                or not (eye_phase is None or eye_phase in EYE_PHASES)):
            raise ValueError("Invalid Companion detection values.")
        if desk_away is not None and (present is not False or face is not None
                or not _is_int(desk_away) or not 0 <= desk_away <= MAX_REPORTED_DISTRACTION):
            raise ValueError("Invalid Companion desk absence duration.")
        learning = report["learning"]
        if learning is not None and (
                not isinstance(learning, dict)
                or set(learning) != {"id", "seconds", "observedAt"}
                or not all(_is_int(value) for value in learning.values())
                or learning["id"] < 1 or learning["seconds"] < 0
                or not 0 <= learning["observedAt"] < (now + 1) * 1000):
            raise ValueError("Invalid Companion learning values.")

        with self._lock:
            self._advance(now)
            self._update_voice(now, False)
            current = False
            if self._companion_tracking and learning is not None:
                block = self._measured_blocks.get(str(learning["id"]))
                if block is not None:
                    sampled, seconds = learning["observedAt"], learning["seconds"]
                    if (block["start"] * 1000 <= sampled <= block["end"] * 1000
                            and seconds <= sampled // 1000 - block["start"]
                            and sampled >= block["observedAt"]):
                        if sampled > block["observedAt"]:
                            # Eine Ablenkung kann rückwirkend abgezogen werden.
                            block["seconds"] = seconds
                            block["observedAt"] = sampled
                            self._dirty = True
                        current = learning["id"] == self._timer.blockId

            live = current or (self._timer.phase == "idle" and learning is None
                               and eye_phase is not None)
            shown = eye_phase
            if self._timer.phase in BREAK_PHASES and eye_phase not in ("booting", "complete", "heart"):
                shown = "chill"
            self._detection = _Detection(present, reason if live else None,
                                         interruption if live else 0, level if live else 0, shown)
            # A visible face can confirm presence even while the pose tracker reports absence.
            distracted = current and (desk_away is not None or (
                reason is not None and (reason != "absent" or "deskAwaySeconds" not in report)))
            if distracted:
                # A return between reports can show up as a drop in the camera's absence timer.
                if (desk_away is not None and self._distraction is not None and self._distraction.desk_away
                        and desk_away < self._observation.time - self._distraction.started):
                    self._reset_voice()
                self._distract_since(now - (desk_away if desk_away is not None else interruption),
                                     desk_away=desk_away is not None)
            self._observation = _Observation(now, face, not distracted)
            self._update_voice(now, True)
            if self._timer.phase in BREAK_PHASES and self._coaching:
                self._coaching.see(present, now)
            self._coach(now)
            self._maybe_persist(now)
            return {"tracking": self._companion_tracking, "active": self._settings["active"],
                    "block": self._active_block()}

    # Stimme

    def preview_phrase(self, request, now: int) -> dict | bytes:
        if (not isinstance(request, dict) or set(request) not in ({"clip", "persona"}, {"clip", "persona", "speechVoice"})
                or request["clip"] not in CLIPS):
            raise ValueError("Select a Clio preview clip.")
        with self._lock:
            preferences = merged_settings(self._settings, {key: value for key, value in request.items() if key != "clip"})
            if not self._settings["active"] or self._settings["silentMode"]:
                raise Conflict("Activate Clio and turn off Silent mode to listen.")
        started = time.monotonic()
        try:
            audio = self._phrases.preview(request["clip"], preferences["persona"], preferences["speechVoice"])
        except RuntimeError as error:
            raise Conflict(str(error)) from None
        with self._lock:
            if not self._settings["active"] or self._settings["silentMode"]:
                raise Conflict("Activate Clio and turn off Silent mode to listen.")
            recent = self._observation and now + time.monotonic() - started < (
                self._observation.time + OBSERVATION_LIFETIME)
            if self._companion_tracking and recent and self._detection and self._playback.enabled:
                token = uuid4().hex
                self._prepared_preview = (token, audio)
                return {"previewId": token}
            return audio

    @staticmethod
    def _preview_token(request) -> str:
        if (not isinstance(request, dict) or set(request) != {"previewId"}
                or not isinstance(request["previewId"], str)
                or not re.fullmatch(r"[a-f0-9]{32}", request["previewId"])):
            raise ValueError("Expected a preview ID.")
        return request["previewId"]

    def play_preview(self, request, now: int) -> dict:
        token = self._preview_token(request)
        with self._lock:
            if self._prepared_preview is None or self._prepared_preview[0] != token:
                raise Conflict("This preview has changed. Press Play again.")
            _, audio = self._prepared_preview
            self._prepared_preview = None
            if self._observation is None or now >= self._observation.time + OBSERVATION_LIFETIME:
                raise Conflict("Clio disconnected. Press Play again to use the browser.")
            preview_id = self._playback.play_preview(audio)
            if preview_id is None:
                raise Conflict("Clio’s speaker is busy. Try again when it is quiet.")
            return {"previewId": preview_id}

    def stop_preview(self, request, _now: int) -> dict:
        self._playback.stop_preview(self._preview_token(request))
        return {"status": "ok"}

    def may_listen(self) -> bool:
        """Ob das Mikrofon offen sein darf: Clio ist an, nicht stumm und selbst still."""
        with self._lock:
            return not self._muted() and not self._playback.playing()

    def set_microphone_open(self, is_open: bool) -> None:
        self._playback.set_microphone_open(is_open)

    def begin_voice_question(self, *, follow_up=False) -> bool:
        with self._lock:
            if self._muted() or not self._playback.begin_question():
                return False
            self._question_status = "followUp" if follow_up else "listening"
            return True

    def voice_question_allowed(self) -> bool:
        return self._playback.question_allowed()

    def cancel_voice_question(self) -> None:
        self._playback.cancel_question()

    def speak_voice_answer(self, pcm: bytes, *, text="", duplex=False) -> None:
        self.set_voice_question_status("speaking")
        self._playback.speak_answer(pcm, text=text, duplex=duplex)  # ohne Sperre, dauert bis zum Ende der Antwort

    def end_voice_question(self, failed: bool) -> None:
        with self._lock:
            self._playback.end_question()
            self._question_status = "error" if failed else "ready"

    def set_voice_question_status(self, status: str) -> None:
        with self._lock:
            self._question_status = status

    def close(self) -> None:
        self._phrases.close()
        self._playback.close()

    def _muted(self) -> bool:
        """Companion deaktiviert oder Stummmodus."""
        return not self._settings["active"] or self._settings["silentMode"]

    def _distract_since(self, started: int, *, desk_away=False) -> None:
        if self._distraction is not None and self._distraction.desk_away != desk_away:
            self._reset_voice()
        if self._distraction is None:
            self._distraction = _Distraction(started, desk_away=desk_away)
        else:
            self._distraction.started = started

    def _reset_voice(self) -> None:
        self._distraction = None
        self._cue = None
        self._playback.stop_reminder()

    def _update_voice(self, now: int, new_observation: bool) -> None:
        distraction, observation = self._distraction, self._observation
        if distraction is None:
            return
        if (self._timer.phase != "focus" or observation is None
                or observation.productive is not False
                or now >= observation.time + OBSERVATION_LIFETIME):
            self._reset_voice()
            return
        if self._muted():
            distraction.handled = True
            self._cue = None
            self._playback.stop_reminder()
            return
        # Stufe 0 trotz Ablenkung: beschwichtigt; auch eine laufende Ansage verstummt.
        # Nicht am leeren Platz: dessen Ansage kommt, bevor der Companion eine Stufe meldet.
        if not distraction.desk_away and self._detection and self._detection.level == 0:
            self._cue = None
            self._playback.stop_reminder()
            distraction.handled = False  # steigt die Stufe wieder, ist eine Ansage fällig
        if distraction.desk_away:
            due = now - distraction.started >= DESK_REMINDER_SECONDS
        # Der Companion meldet die Eskalationsstufe; sie entscheidet über die Ansage.
        elif self._detection:
            due = self._detection.level >= VOICE_LEVEL
        else:
            due = now - distraction.started >= VOICE_THRESHOLD
        if new_observation and not distraction.handled and due:
            absent = distraction.desk_away or (
                self._detection.reason == "absent" if self._detection else observation.face is None)
            cue = "return-to-desk" if absent else "refocus"
            if self._playback.play(cue):
                distraction.handled = True
                self._cue = cue
                self._voice_sequence += 1

    def _coach(self, now: int) -> None:
        """Pausen-Coaching: spielt den nächsten fälligen Hinweis oder lässt ihn verfallen."""
        if self._timer.phase not in BREAK_PHASES or not self._coaching:
            return
        muted = self._muted() or not self._settings["breakCoaching"]
        if muted and self._cue in break_coaching.CUES:
            self._cue = None
            self._playback.stop_reminder()
        dropped = muted or self._playback.asking()  # eine Frage hat Vorrang
        if not dropped and self._playback.playing():
            return  # nach dem laufenden Clip
        away = bool(self._detection and self._detection.present is False
                    and self._observation
                    and now < self._observation.time + OBSERVATION_LIFETIME)
        cue = self._coaching.due(now, away, self._last_suggestion)
        if cue is None or dropped:
            return
        if cue in break_coaching.SUGGESTIONS:
            self._last_suggestion = cue
            self._dirty = True
        self._say(cue)

    def _say(self, cue: str) -> None:
        self._cue = cue
        self._voice_sequence += 1
        self._playback.play(cue)

    # Timer und Blöcke

    def _say_timer_cue(self, clip: str, now: int) -> None:
        if not self._muted() and self._playback.play(clip):
            self._timer_cue = (clip, uuid4().hex, now)

    def _advance(self, now: int) -> None:
        self._start_measured_block()
        while self._timer.phase != "idle" and now >= self._timer.accounted:
            timer = self._timer
            end = timer.started + timer.duration
            until = min(now, end)
            if timer.phase == "focus" and not self._companion_tracking:
                self._credit_focus(timer.accounted, until)
            self._dirty = self._dirty or until != timer.accounted
            timer.accounted = until
            if until != end:
                break
            self._transition(end, announce=now - end < TIMER_CUE_SECONDS)
            self._dirty = True

    def _transition(self, now: int, *, announce=True) -> None:
        self._reset_voice()
        self._timer_cue = None
        timer = self._timer
        cue = "focus-complete" if timer.phase == "focus" else "focus-resume"
        if timer.phase == "focus":
            self._close_measured_block(now)
            long_break = timer.round >= timer.cycle["rounds"]
            timer.phase = "longBreak" if long_break else "break"
            timer.duration = timer.cycle["longBreakMinutes" if long_break else "breakMinutes"] * 60
        elif timer.phase == "break":
            timer.phase = "focus"
            timer.duration = timer.cycle["focusMinutes"] * 60
            timer.round += 1
        else:
            self._timer = Timer()
        timer.started = timer.accounted = now
        timer.counted = False
        self._coaching = self._new_coaching() if timer.phase in BREAK_PHASES else None
        self._start_measured_block()
        if announce:
            self._say_timer_cue(cue, now)

    def _new_coaching(self) -> BreakCoaching:
        timer = self._timer
        return BreakCoaching(timer.started, timer.duration, timer.phase == "longBreak",
                             self._demo_times)

    def _start_measured_block(self) -> None:
        timer = self._timer
        if not self._companion_tracking or timer.phase != "focus" or timer.blockId:
            return
        self._last_block_id += 1
        timer.blockId = self._last_block_id
        self._measured_blocks[str(timer.blockId)] = {
            "start": timer.started, "end": timer.started + timer.duration,
            "observedAt": 0, "seconds": 0,
        }
        self._dirty = True

    def _close_measured_block(self, now: int) -> None:
        if not self._timer.blockId:
            return
        block = self._measured_blocks[str(self._timer.blockId)]
        block["end"] = max(block["start"], min(now, block["end"]))
        self._timer.blockId = 0

    def _active_block(self) -> dict | None:
        if not self._companion_tracking or not self._timer.blockId:
            return None
        block = self._measured_blocks[str(self._timer.blockId)]
        return {"id": self._timer.blockId, "endsAt": block["end"],
                "learningSeconds": block["seconds"]}

    def _credit_focus(self, start: int, until: int) -> None:
        observation = self._observation
        if observation and observation.productive is False:
            start = max(start, observation.time + OBSERVATION_LIFETIME)
        while start < until:
            day = date.fromtimestamp(start)
            edge = min(until, _midnight(day + timedelta(days=1)))
            if edge <= start:
                raise RuntimeError("Could not determine the next calendar day.")
            current = self._days.setdefault(day.isoformat(), {"seconds": 0, "sessions": 0})
            current["seconds"] += edge - start
            if not self._timer.counted:
                current["sessions"] += 1
                self._timer.counted = True
            start = edge

    # Ausgabe

    def _statistics(self, now: int, week: int = 0) -> dict:
        today = date.fromtimestamp(now)
        monday = today - timedelta(days=today.weekday()) + timedelta(weeks=week)
        totals = self._days
        if self._companion_tracking:
            totals = {}
            for block in self._measured_blocks.values():
                if not block["seconds"]:
                    continue
                day = totals.setdefault(_date_key(block["start"]), {"seconds": 0, "sessions": 0})
                day["seconds"] += block["seconds"]
                day["sessions"] += 1
        entries = [totals.get((monday + timedelta(days=i)).isoformat(), {}) for i in range(7)]
        seconds = [entry.get("seconds", 0) for entry in entries]
        sessions = sum(entry.get("sessions", 0) for entry in entries)
        earlier = any(key < monday.isoformat() and entry.get("seconds") for key, entry in totals.items())
        sample = self._demo and week == 0 and sum(seconds) == 0
        if sample:
            seconds = [minutes * 60 for minutes in DEMO_MINUTES]
            sessions = sum(DEMO_SESSIONS)
        today_seconds = (seconds[today.weekday()] if week == 0
                         else totals.get(today.isoformat(), {}).get("seconds", 0))
        return {
            "weekSeconds": sum(seconds),
            "todaySeconds": today_seconds,
            "todayDate": today.isoformat(),
            "week": week,
            "hasEarlier": earlier,
            "sessions": sessions,
            "days": [{"date": (monday + timedelta(days=i)).isoformat(), "seconds": value}
                     for i, value in enumerate(seconds)],
            "demo": sample,
        }

    def _state(self, now: int, week: int = 0) -> dict:
        settings, timer, detection = self._settings, self._timer, self._detection
        connected = bool(self._observation
                         and now < self._observation.time + OBSERVATION_LIFETIME)
        face = None
        if connected and settings["active"] and settings["followFace"]:
            face = self._observation.face
        remaining = max(0, min(timer.started + timer.duration - now, timer.duration))
        block = self._active_block()
        shown = None
        if connected and detection:
            shown = {"present": detection.present, "reason": detection.reason,
                     "interruptionSeconds": detection.interruption,
                     "escalationLevel": detection.level, "eyePhase": detection.eye_phase}
        timer_cue = None
        if self._timer_cue:
            clip, cue_id, started = self._timer_cue
            if now - started < TIMER_CUE_SECONDS:
                timer_cue = {"clip": clip, "id": cue_id}
        return copy.deepcopy({
            "settings": settings,
            "timer": {"phase": timer.phase, "remainingSeconds": remaining,
                      "totalSeconds": timer.duration, "round": timer.round,
                      "learningSeconds": block["learningSeconds"] if block else None},
            "device": {"connected": connected, "face": face,
                       "tracking": self._companion_tracking, "detection": shown},
            "voice": {"cue": self._cue, "sequence": self._voice_sequence,
                      "timerCue": timer_cue,
                      "localPlayback": self._playback.enabled,
                      "previewId": self._playback.preview_id(),
                      "question": self._question_status, "phrases": self._phrases.state(),
                      "expression": self._playback.speaking_expression() if self._question_status == "speaking" else None},
            "stats": self._statistics(now, week),
        })

    # Speichern

    def _load(self) -> None:
        if not self._file.exists():
            return
        saved = json.loads(self._file.read_text(encoding="utf-8"))
        stored = saved["settings"]
        self._settings = merged_settings(self._settings, _known_settings(stored))
        self._foreign_settings = {key: value for key, value in stored.items()
                                  if key not in DEFAULT_SETTINGS}
        self._days = saved["days"]
        self._measured_blocks = saved.get("measuredBlocks", {})
        self._last_block_id = saved.get("lastBlockId", 0)
        self._last_suggestion = saved.get("lastSuggestion")
        timer = saved["timer"]
        if timer["phase"] == "idle":
            return
        if timer["phase"] not in ("focus", "break", "longBreak"):
            raise RuntimeError("Saved timer has an invalid phase.")
        self._timer = Timer(timer["phase"], timer["started"], timer["accounted"],
                            timer["duration"], timer["round"], timer["counted"],
                            timer.get("blockId", 0),
                            merged_settings(self._settings, _known_settings(timer["cycle"])))
        loaded = self._timer
        if (loaded.duration <= 0
                or not loaded.started <= loaded.accounted <= loaded.started + loaded.duration
                or not 1 <= loaded.round <= loaded.cycle["rounds"]):
            raise RuntimeError("Saved timer is invalid.")
        if loaded.phase in BREAK_PHASES:
            self._coaching = self._new_coaching()
            self._coaching.resume()

    def _persist(self, now: int) -> None:
        saved = {
            "settings": {**self._foreign_settings, **self._settings}, "days": self._days,
            "measuredBlocks": self._measured_blocks, "lastBlockId": self._last_block_id,
            "timer": asdict(self._timer), "lastSuggestion": self._last_suggestion,
        }
        temporary = self._file.with_name(self._file.name + ".tmp")
        temporary.write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, self._file)
        self._dirty = False
        self._last_saved = now

    def _maybe_persist(self, now: int) -> None:
        if self._dirty and (now - self._last_saved >= SAVE_INTERVAL or self._timer.phase == "idle"):
            self._persist(now)
