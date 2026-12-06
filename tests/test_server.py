"""Das Dashboard: Timer, Companion-Meldungen, Statistik und die HTTP-Schnittstelle."""

import io
import json
import struct
import tempfile
import threading
import time
import unittest
import wave
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from clio.dashboard_link import DashboardLink
from clio.learning import Settings
from clio.server.break_coaching import CUES
from clio.server.dashboard import Conflict, Dashboard
from clio.server.persona_audio import (
    CLIPS, DEFAULT_SPEECH_VOICE, LEGACY_PACK_VERSIONS, PACK_VERSION,
    SPEECH_VOICES, TIMER_PHRASES, ElevenLabsPhrases, _mono_pcm,
)
from clio.server.web import RequestHandler, create_server

NOON = int(datetime(2026, 12, 2, 12).timestamp())  # Mittwoch
PUBLIC = Path(__file__).resolve().parents[1] / "public"


def report(learning=None, reason=None, level=0, interruption=0, eye_phase="attentive"):
    return {"x": 0.1, "y": -0.2, "present": True, "reason": reason,
            "interruptionSeconds": interruption, "escalationLevel": level,
            "eyePhase": eye_phase, "learning": learning}


class PersonaAudioFormatTest(unittest.TestCase):
    @patch.object(ElevenLabsPhrases, "_generate", return_value=b"\x40\x00" * 240)
    def test_explicit_voice_choice_is_independent_of_persona(self, generate):
        phrases = ElevenLabsPhrases(lambda: "fake-key")
        for choice in SPEECH_VOICES:
            with self.subTest(choice=choice):
                generate.reset_mock()
                phrases("An old man who whispers", choice)
                endpoints = [call.args[0] for call in generate.call_args_list]
                voice = f"text-to-speech/{SPEECH_VOICES[choice]}"
                self.assertEqual(endpoints, ["sound-generation", *([voice] * 5)])
                self.assertEqual(generate.call_args_list[2].args[1]["text"],
                                 "[whispers] Come back. Your focus block is still running.")

    @patch.object(ElevenLabsPhrases, "_generate", return_value=b"\x40\x00" * 240)
    def test_persona_shapes_delivery_without_becoming_spoken_text(self, generate):
        phrases = ElevenLabsPhrases(lambda: "fake-key")
        persona = "A cheeky high-pitch robo cat who teases me while I procrastinate."
        clips = phrases(persona, DEFAULT_SPEECH_VOICE)
        requests = [call.args[1]["text"] for call in generate.call_args_list]
        self.assertTrue(all(persona not in request and "procrastinate" not in request for request in requests))
        self.assertIn("playfully insistent", requests[0])
        self.assertEqual(requests[1], "[mischievously] Back to the task.")
        self.assertEqual(requests[2], "[mischievously] Come back. Your focus block is still running.")
        self.assertEqual(requests[3:], [
            "[mischievously] Start.",
            "[mischievously] Focus block complete.",
            "[mischievously] Break’s over.",
        ])
        self.assertTrue(all(call.args[1]["language_code"] == "en" for call in generate.call_args_list[3:]))
        self.assertEqual(len(clips["return-to-desk"]), 480)

    def test_downmixes_the_provider_stereo_meow_without_changing_its_length(self):
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as clip:
            clip.setparams((2, 2, 24000, 0, "NONE", "not compressed"))
            clip.writeframes(struct.pack("<hhhh", 300, 100, -500, 300))
        self.assertEqual(_mono_pcm(buffer.getvalue()), struct.pack("<hh", 200, -100))
        with self.assertRaises((ValueError, wave.Error)):
            _mono_pcm(buffer.getvalue()[:-2])


class DashboardTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = directory.name
        self.dashboard = Dashboard(self.data, companion_tracking=True)

    def start(self):
        self.dashboard.timer_command({"action": "start"}, NOON)

    def learning(self, now, seconds):
        return {"id": 1, "seconds": seconds, "observedAt": now * 1000}

    def test_focus_break_and_next_round_follow_the_settings(self):
        self.start()
        self.assertEqual(self.dashboard.state(NOON + 60)["timer"]["remainingSeconds"], 24 * 60)
        self.assertEqual(self.dashboard.state(NOON + 25 * 60)["timer"]["phase"], "break")
        timer = self.dashboard.state(NOON + 30 * 60)["timer"]
        self.assertEqual((timer["phase"], timer["round"]), ("focus", 2))

    def test_timer_plays_one_clip_per_transition_and_exposes_it_to_the_dashboard(self):
        self.dashboard.set_settings({"breakCoaching": False}, NOON)
        with patch.object(self.dashboard._playback, "play", return_value=True) as play:
            started = self.dashboard.timer_command({"action": "start"}, NOON)["voice"]["timerCue"]
            ended = self.dashboard.state(NOON + 25 * 60)["voice"]["timerCue"]
            self.assertEqual(self.dashboard.state(NOON + 25 * 60 + 1)["voice"]["timerCue"], ended)
            resumed = self.dashboard.state(NOON + 30 * 60)["voice"]["timerCue"]
            self.assertIsNone(self.dashboard.state(NOON + 30 * 60 + 5)["voice"]["timerCue"])

        clips = [cue["clip"] for cue in (started, ended, resumed)]
        self.assertEqual(clips, ["focus-start", "focus-complete", "focus-resume"])
        self.assertEqual([call.args[0] for call in play.call_args_list], clips)
        self.assertEqual(len({cue["id"] for cue in (started, ended, resumed)}), 3)
        for clip in clips:
            self.assertTrue(any(_mono_pcm((PUBLIC / "audio" / f"{clip}.wav").read_bytes())))

    def test_timer_cues_are_silent_when_muted_and_old_transitions_are_not_replayed(self):
        self.start()
        self.assertIsNotNone(self.dashboard.state(NOON)["voice"]["timerCue"])
        muted = self.dashboard.set_settings({"silentMode": True}, NOON + 1)
        self.assertIsNone(muted["voice"]["timerCue"])
        self.assertIsNone(self.dashboard.state(NOON + 25 * 60)["voice"]["timerCue"])
        self.dashboard.set_settings({"silentMode": False}, NOON + 25 * 60 + 1)
        self.assertIsNone(self.dashboard.state(NOON + 30 * 60 + 6)["voice"]["timerCue"])

    def test_the_heart_eyes_of_the_companion_show_during_a_break(self):
        self.start()
        for eye_phase, shown in (("heart", "heart"), ("attentive", "chill")):
            state = self.dashboard.report_companion(
                report(eye_phase=eye_phase), NOON + 26 * 60)
            detection = self.dashboard.state(NOON + 26 * 60)["device"]["detection"]
            self.assertEqual(detection["eyePhase"], shown)

    def test_commands_that_do_not_fit_are_refused(self):
        with self.assertRaises(Conflict):
            self.dashboard.timer_command({"action": "skip"}, NOON)
        self.start()
        with self.assertRaises(Conflict):
            self.start()
        for bad in ({}, {"action": "pause"}, {"action": 1}):
            with self.assertRaises(ValueError):
                self.dashboard.timer_command(bad, NOON)

    def test_settings_are_checked_and_saved(self):
        for bad in ({"rounds": 13}, {"rounds": True}, {"active": 1}, {"faceArt": "dog"},
                    {"volume": 1}, []):
            with self.assertRaises(ValueError):
                self.dashboard.set_settings(bad, NOON)
        self.dashboard.set_settings({"faceArt": "pixel", "focusMinutes": 1}, NOON)
        self.assertEqual(Dashboard(self.data).state(NOON)["settings"]["faceArt"], "pixel")

    def test_the_wake_phrase_is_normalised_checked_and_saved(self):
        for bad in ("", "   ", "hey, clio", "one two three four five", "x" * 41, "hey 2", 7, None):
            with self.assertRaises(ValueError):
                self.dashboard.set_settings({"wakePhrase": bad}, NOON)
        self.assertEqual(self.dashboard.state(NOON)["settings"]["wakePhrase"], "hey clio")
        self.dashboard.set_settings({"wakePhrase": "  What's   UP Clio "}, NOON)
        self.assertEqual(self.dashboard.wake_phrase(), "what's up clio")
        self.assertEqual(Dashboard(self.data).wake_phrase(), "what's up clio")

    def test_the_persona_is_checked_and_saved(self):
        for bad in (7, None, "x" * 501):
            with self.assertRaises(ValueError):
                self.dashboard.set_settings({"persona": bad}, NOON)
        self.dashboard.set_settings({"persona": "  A cheeky\n cat  "}, NOON)
        self.assertEqual(Dashboard(self.data).state(NOON)["settings"]["persona"], "A cheeky cat")

    def test_persona_audio_survives_restart_and_a_failed_regeneration(self):
        audio = {name: bytes([index, 0]) * 240 for index, name in enumerate(CLIPS, 1)}
        generate = Mock(side_effect=[audio, RuntimeError("ElevenLabs unavailable")])
        dashboard = Dashboard(self.data, audio_directory=PUBLIC / "audio", phrase_generator=generate)
        self.addCleanup(dashboard.close)
        saved = dashboard.set_settings({"persona": "a cheeky kitten", "wakePhrase": "hello clio",
                                        "speechVoice": "darian"}, NOON)
        self.assertIn(saved["voice"]["phrases"]["status"], ("generating", "ready"))
        for _ in range(100):
            voice = dashboard.state(NOON)["voice"]["phrases"]
            if voice["status"] == "ready":
                break
            time.sleep(0.01)
        self.assertEqual(voice["status"], "ready")
        files = {name: dashboard.phrase_path(name) for name in CLIPS}
        for name, file in files.items():
            with wave.open(str(file), "rb") as wav:
                self.assertEqual((wav.getframerate(), wav.getnchannels(), wav.getsampwidth()), (24000, 1, 2))
                self.assertEqual(wav.readframes(wav.getnframes()), audio[name])

        dashboard.close()
        dashboard = Dashboard(self.data, audio_directory=PUBLIC / "audio", phrase_generator=generate)
        self.addCleanup(dashboard.close)
        state = dashboard.state(NOON)
        self.assertEqual(state["settings"]["wakePhrase"], "hello clio")
        self.assertEqual(state["settings"]["persona"], "a cheeky kitten")
        self.assertEqual(state["settings"]["speechVoice"], "darian")
        self.assertEqual(state["voice"]["phrases"], voice)
        generate.assert_called_once_with("a cheeky kitten", "darian")

        dashboard.set_settings({"persona": "a gentle kitten"}, NOON)
        for _ in range(100):
            failed = dashboard.state(NOON)["voice"]["phrases"]
            if failed["status"] == "error":
                break
            time.sleep(0.01)
        self.assertEqual((failed["status"], failed["revision"]), ("error", voice["revision"]))
        self.assertEqual(files, {name: dashboard.phrase_path(name) for name in CLIPS})

    def test_existing_persona_retains_reminders_until_the_timer_pack_is_ready(self):
        bundled = PUBLIC / "audio"
        self.dashboard.set_settings({"persona": "a gentle kitten", "speechVoice": "darian"}, NOON)
        directory = Path(self.data) / "persona-audio"
        revision = "a" * 32
        original = directory / revision
        original.mkdir(parents=True)
        for clip in CLIPS:
            (original / f"{clip}.wav").write_bytes((bundled / f"{clip}.wav").read_bytes())
        manifest = directory / "current.json"
        manifest.write_text(json.dumps({
            "version": LEGACY_PACK_VERSIONS[-1], "revision": revision,
            "persona": "a gentle kitten", "speechVoice": "darian",
        }), encoding="utf-8")
        # A dashboard without ElevenLabs still plays the existing saved reminders.
        offline = Dashboard(self.data, audio_directory=bundled)
        self.addCleanup(offline.close)
        self.assertEqual(offline.phrase_path("refocus"), original / "refocus.wav")
        self.assertEqual(offline.phrase_path("focus-start"), bundled / "focus-start.wav")

        generate = Mock(return_value=dict.fromkeys(CLIPS, b"\x18\x00" * 240))
        dashboard = Dashboard(self.data, audio_directory=bundled, phrase_generator=generate)
        self.addCleanup(dashboard.close)
        for _ in range(100):
            if dashboard.state(NOON)["voice"]["phrases"]["status"] == "ready":
                break
            time.sleep(0.01)
        self.assertEqual(json.loads(manifest.read_text(encoding="utf-8"))["version"], PACK_VERSION)
        generate.assert_called_once_with("a gentle kitten", "darian")
        self.assertNotEqual(dashboard.phrase_path("focus-start"), bundled / "focus-start.wav")

    def test_earlier_weeks_show_their_own_days(self):
        self.start()
        self.dashboard.report_companion(report(self.learning(NOON + 600, 600)), NOON + 600)
        self.dashboard.timer_command({"action": "stop"}, NOON + 600)
        now = NOON + 8 * 24 * 3600  # Donnerstag der Woche danach
        current = self.dashboard.state(now)["stats"]
        before = self.dashboard.state(now, -1)["stats"]
        self.assertEqual((current["weekSeconds"], current["hasEarlier"]), (0, True))
        self.assertEqual((before["weekSeconds"], before["week"], before["hasEarlier"]),
                         (600, -1, False))
        self.assertEqual(before["days"][2]["seconds"], 600)  # Mittwoch
        self.assertEqual(before["todaySeconds"], 0)
        for bad in (1, -521, "0", True):
            with self.assertRaises(ValueError):
                self.dashboard.state(now, bad)

    def test_settings_of_a_newer_version_are_ignored_but_kept(self):
        self.start()
        file = Path(self.data) / "dashboard.json"
        saved = json.loads(file.read_text(encoding="utf-8"))
        saved["settings"]["futureSetting"] = saved["timer"]["cycle"]["futureSetting"] = "on"
        file.write_text(json.dumps(saved), encoding="utf-8")

        dashboard = Dashboard(self.data, companion_tracking=True)
        self.assertNotIn("futureSetting", dashboard.state(NOON + 60)["settings"])
        self.assertEqual(dashboard.state(NOON + 60)["timer"]["phase"], "focus")
        dashboard.set_settings({"faceArt": "pixel"}, NOON + 61)

        settings = json.loads(file.read_text(encoding="utf-8"))["settings"]
        self.assertEqual((settings["futureSetting"], settings["faceArt"]), ("on", "pixel"))
        with self.assertRaises(ValueError):  # von außen bleibt Unbekanntes abgewiesen
            dashboard.set_settings({"futureSetting": "off"}, NOON + 62)

    def test_a_running_timer_survives_a_restart(self):
        self.start()
        timer = Dashboard(self.data, companion_tracking=True).state(NOON + 60)["timer"]

        self.assertEqual((timer["phase"], timer["remainingSeconds"]), ("focus", 24 * 60))

    def test_learning_time_of_the_companion_appears_in_the_statistics(self):
        self.start()
        self.dashboard.report_companion(report(self.learning(NOON + 100, 90)), NOON + 100)
        # Rückwirkend abgezogen, danach eine veraltete Meldung.
        self.dashboard.report_companion(report(self.learning(NOON + 120, 80)), NOON + 120)
        self.dashboard.report_companion(report(self.learning(NOON + 110, 105)), NOON + 121)

        state = self.dashboard.state(NOON + 121)
        self.assertEqual(state["timer"]["learningSeconds"], 80)
        self.assertEqual((state["stats"]["todaySeconds"], state["stats"]["sessions"]), (80, 1))
        self.assertEqual(state["stats"]["days"][2], {"date": "2026-12-02", "seconds": 80})

    def test_the_announcement_comes_at_the_second_escalation_level(self):
        self.start()
        now = NOON + 100
        self.dashboard.report_companion(
            report(self.learning(now, 80), "phone", 1, 19, "angry"), now)
        self.assertIsNone(self.dashboard.state(now)["voice"]["cue"])

        self.dashboard.report_companion(
            report(self.learning(now + 1, 80), "phone", 2, 10, "angry"), now + 1)
        voice = self.dashboard.state(now + 1)["voice"]
        self.assertEqual((voice["cue"], voice["sequence"]), ("refocus", 1))

    def test_the_empty_desk_reminder_uses_four_seconds_even_before_learning_marks_absence(self):
        self.start()
        for seconds, duration, reason, expected in (
            (3, 3, None, 0), (4, 4, None, 1), (8, 8, None, 1), (12, 12, "absent", 1),
            (13, 0, None, 1), (17, 4, None, 2),
        ):
            with self.subTest(seconds=seconds):
                now = NOON + seconds
                self.dashboard.report_companion({**report(self.learning(now, 0), reason=reason),
                                                  "x": None, "y": None, "present": False,
                                                  "deskAwaySeconds": duration}, now)
                voice = self.dashboard.state(now)["voice"]
                cue = "return-to-desk" if expected and duration >= 4 else None
                self.assertEqual((voice["cue"], voice["sequence"]), (cue, expected))

    def test_a_face_in_frame_blocks_the_empty_desk_reminder_even_when_the_pose_is_missing(self):
        self.start()
        now = NOON + 20
        self.dashboard.report_companion({**report(self.learning(now, 0), "absent", 2, 20),
                                          "present": False, "deskAwaySeconds": None}, now)
        self.assertIsNone(self.dashboard.state(now)["voice"]["cue"])

    def test_the_empty_desk_reminder_stays_quiet_in_silent_mode_and_during_breaks(self):
        self.start()
        self.dashboard.set_settings({"silentMode": True}, NOON)
        away = {**report(self.learning(NOON + 4, 0)), "present": False,
                "x": None, "y": None, "deskAwaySeconds": 4}
        self.dashboard.report_companion(away, NOON + 4)
        self.assertIsNone(self.dashboard.state(NOON + 4)["voice"]["cue"])
        self.dashboard.set_settings({"silentMode": False}, NOON + 4)
        self.dashboard.timer_command({"action": "skip"}, NOON + 5)
        self.dashboard.report_companion(away, NOON + 6)
        self.assertEqual(self.dashboard.state(NOON + 6)["voice"]["sequence"], 0)

    def test_an_announcement_stops_when_the_companion_is_appeased(self):
        self.start()
        self.dashboard._playback = playback = Mock()
        now = NOON + 100
        self.dashboard.report_companion(
            report(self.learning(now, 80), "phone", 2, 20, "angry"), now)
        playback.play.assert_called_once_with("refocus")
        playback.stop_reminder.reset_mock()

        # Nach dem Daumen hoch: Die Ablenkung läuft weiter, die Stufe ist 0.
        self.dashboard.report_companion(
            report(self.learning(now + 1, 80), "phone", 0, 21), now + 1)
        playback.stop_reminder.assert_called()
        self.assertIsNone(self.dashboard.state(now + 1)["voice"]["cue"])
        playback.play.assert_called_once()

        # Danach weggegangen: Der Companion meckert wieder.
        self.dashboard.report_companion(
            report(self.learning(now + 2, 80), "absent", 2, 22, "desk_angry"), now + 2)
        playback.play.assert_called_with("return-to-desk")

    def test_invalid_reports_are_refused(self):
        for bad in ({**report(), "escalationLevel": 4}, {**report(), "reason": "bored"},
                    {**report(), "x": 2}, {**report(), "extra": 1},
                    {**report(), "deskAwaySeconds": 4},
                    report({"id": 0, "seconds": 0, "observedAt": 0})):
            with self.assertRaises(ValueError):
                self.dashboard.report_companion(bad, NOON)

    def test_without_a_companion_the_focus_time_counts(self):
        dashboard = Dashboard(self.data + "/timer")
        dashboard.timer_command({"action": "start"}, NOON)

        self.assertEqual(dashboard.state(NOON + 600)["stats"]["todaySeconds"], 600)


BREAK = NOON + 25 * 60  # Beginn der ersten Pause, sie dauert 5 Minuten
SUGGESTIONS = {"break-stretch", "break-water", "break-eyes"}


class BreakCoachingTest(unittest.TestCase):
    def test_every_coaching_cue_has_audio(self):
        for cue in CUES:
            with self.subTest(cue=cue):
                wav = (PUBLIC / "audio" / f"{cue}.wav").read_bytes()
                self.assertTrue(any(_mono_pcm(wav)))

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = directory.name
        self.dashboard = Dashboard(self.data, companion_tracking=True)

    def start(self, **settings):
        if settings:
            self.dashboard.set_settings(settings, NOON)
        self.dashboard.timer_command({"action": "start"}, NOON)

    def voice(self, now):
        return self.dashboard.state(now)["voice"]

    def skip(self, now):
        return self.dashboard.timer_command({"action": "skip"}, now)["voice"]

    def test_a_break_begins_with_a_suggestion_never_the_same_twice_in_a_row(self):
        self.start(rounds=12)
        self.assertIsNone(self.voice(BREAK - 1)["cue"])
        heard = [self.voice(BREAK)["cue"]]
        self.assertEqual(self.voice(BREAK + 1)["sequence"], 1)
        now = BREAK + 1
        for _ in range(10):
            self.skip(now + 1)
            now += 2
            heard.append(self.skip(now)["cue"])

        self.assertLessEqual(set(heard), SUGGESTIONS)
        self.assertTrue(all(first != second for first, second in zip(heard, heard[1:])), heard)

    def test_the_long_break_has_its_own_clip(self):
        self.start(rounds=1)

        self.assertEqual(self.voice(BREAK)["cue"], "long-break")

    def test_one_minute_before_the_end_a_warning_comes_once(self):
        self.start()
        self.voice(BREAK)
        self.assertIn(self.voice(BREAK + 239)["cue"], SUGGESTIONS)

        self.assertEqual(self.voice(BREAK + 240), self.voice(BREAK + 241))
        self.assertEqual(self.voice(BREAK + 241)["cue"], "break-ending")
        self.assertEqual(self.voice(BREAK + 241)["sequence"], 2)

    def test_a_short_break_has_no_warning_and_demo_times_warn_later(self):
        for demo_times, minutes, warned_at in (
                (False, 1, None), (False, 2, 60), (True, 1, 50)):
            dashboard = Dashboard(f"{self.data}/{demo_times}{minutes}",
                                  demo_times=demo_times)
            dashboard.set_settings({"breakMinutes": minutes}, NOON)
            dashboard.timer_command({"action": "start"}, NOON)
            heard = {}
            for second in range(minutes * 60):
                cue = dashboard.state(BREAK + second)["voice"]["cue"]
                heard.setdefault(cue, second)

            self.assertEqual(heard.get("break-ending"), warned_at, (demo_times, minutes))

    def sit(self, presence, **settings):
        """Eine Pause mit einer Meldung je Sekunde; liefert, wann welcher Clip kam."""
        self.start(**settings)
        heard = []
        for second in range(5 * 60):
            seen = {**report(eye_phase="chill"), "present": presence(second)}
            self.dashboard.report_companion(seen, BREAK + second)
            voice = self.voice(BREAK + second)
            if voice["sequence"] > len(heard):
                heard.append((second, voice["cue"]))
        return {cue: second for second, cue in heard}, len(heard)

    def test_sitting_through_the_first_half_earns_one_nudge(self):
        heard, count = self.sit(lambda second: not 40 <= second < 43)  # 3 s Lücke

        self.assertEqual(heard["break-stand-up"], 150)
        self.assertEqual(count, 3)

    def test_who_got_up_hears_no_nudge(self):
        heard, _ = self.sit(lambda second: not 40 <= second < 45)

        self.assertNotIn("break-stand-up", heard)
        self.assertIn("break-ending", heard)

    def test_the_nudge_waits_for_no_gap_in_the_reports(self):
        self.start()
        for second in (*range(60), *range(90, 151)):
            self.dashboard.report_companion(report(eye_phase="chill"), BREAK + second)

        self.assertIn(self.voice(BREAK + 150)["cue"], SUGGESTIONS)

    def test_without_a_companion_only_the_nudge_is_missing(self):
        self.start()
        cues = {self.voice(BREAK + second)["cue"] for second in range(5 * 60)}

        self.assertEqual(len(cues - SUGGESTIONS), 1, cues)
        self.assertIn("break-ending", cues)

    def test_who_already_left_hears_no_suggestion(self):
        self.start()
        gone = {**report(self.learning(BREAK - 1)), "present": False}
        self.dashboard.report_companion(gone, BREAK - 1)

        self.assertIsNone(self.voice(BREAK)["cue"])

    def learning(self, now):
        return {"id": 1, "seconds": 1000, "observedAt": now * 1000}

    def test_silent_inactive_or_switched_off_nothing_is_said(self):
        for number, setting in enumerate(
                ({"silentMode": True}, {"active": False}, {"breakCoaching": False})):
            self.dashboard = Dashboard(f"{self.data}/{number}", companion_tracking=True)
            heard, count = self.sit(lambda second: True, **setting)

            self.assertEqual(count, 0, (setting, heard))

    def test_switching_the_coaching_off_withdraws_the_hint(self):
        self.start()
        self.voice(BREAK)

        state = self.dashboard.set_settings({"breakCoaching": False}, BREAK + 1)
        self.assertIsNone(state["voice"]["cue"])
        self.dashboard.set_settings({"breakCoaching": True}, BREAK + 2)
        self.assertIsNone(self.voice(BREAK + 3)["cue"])

    def test_a_spoken_question_takes_precedence(self):
        self.dashboard = Dashboard(self.data, playback_device="default")
        self.start()
        self.assertTrue(self.dashboard.begin_voice_question())
        self.assertIsNone(self.voice(BREAK)["cue"])
        self.dashboard.end_voice_question(False)

        self.assertIsNone(self.voice(BREAK + 1)["cue"])

    def test_the_coaching_leaves_learning_time_and_escalation_alone(self):
        self.start()
        self.dashboard.report_companion(report(self.learning(BREAK - 1)), BREAK - 1)
        for second in range(151):
            self.dashboard.report_companion(report(eye_phase="chill"), BREAK + second)

        state = self.dashboard.state(BREAK + 150)
        self.assertEqual(state["voice"]["cue"], "break-stand-up")
        self.assertEqual(state["stats"]["todaySeconds"], 1000)
        self.assertEqual(state["device"]["detection"]["escalationLevel"], 0)

    def test_a_restart_during_a_break_keeps_only_the_warning(self):
        self.start()
        self.voice(BREAK)
        self.dashboard.set_settings({}, BREAK + 20)
        self.dashboard = Dashboard(self.data, companion_tracking=True)

        self.assertIsNone(self.voice(BREAK + 30)["cue"])
        self.assertEqual(self.voice(BREAK + 240)["cue"], "break-ending")


class HttpTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.pcm = bytes((20, 0)) * 240
        dashboard = self.dashboard = Dashboard(
            directory.name, companion_tracking=True, audio_directory=PUBLIC / "audio",
            phrase_generator=lambda persona, voice: dict.fromkeys(
                CLIPS, b"\x05\x00" * 240 if persona == "Whisper" or voice == "darian" else self.pcm))
        self.addCleanup(dashboard.close)
        server = create_server(dashboard, PUBLIC, "127.0.0.1", 0)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"

    def request(self, path, method="GET", body=None):
        try:
            with urlopen(Request(self.url + path, body, method=method), timeout=5) as response:
                return response.status, response.headers["Content-Type"], response.read()
        except HTTPError as error:
            with error:
                return error.code, error.headers["Content-Type"], error.read()

    def test_serves_the_page_and_the_state(self):
        status, content_type, page = self.request("/")
        self.assertEqual((status, content_type), (200, "text/html; charset=utf-8"))
        self.assertIn(b"Clio", page)
        self.assertEqual(self.request("/app.js")[1], "text/javascript; charset=utf-8")
        status, content_type, iris = self.request("/kit-nova-iris.svg")
        self.assertEqual((status, content_type), (200, "image/svg+xml"))
        self.assertEqual(iris.count(b'href="#petal"'), 8)
        self.assertEqual(self.request("/api/health")[2], b'{"status": "ok"}')
        self.assertEqual(json.loads(self.request("/api/state")[2])["timer"]["phase"], "idle")
        past = json.loads(self.request("/api/state?week=-2")[2])["stats"]
        self.assertEqual((past["week"], past["weekSeconds"]), (-2, 0))
        for bad in ("week=1", "week=x", "week="):
            self.assertEqual(self.request(f"/api/state?{bad}")[0], 400, bad)

    def test_play_previews_switch_from_bundled_to_generated_wavs(self):
        path = "/audio/meow.wav"
        bundled = self.request(path)[2]
        self.assertEqual(self.request("/api/settings", "PUT", b'{"persona":"a cheerful cat"}')[0], 200)
        for _ in range(100):
            phrases = json.loads(self.request("/api/state")[2])["voice"]["phrases"]
            if phrases["status"] == "ready":
                break
            time.sleep(0.01)
        self.assertEqual(phrases["status"], "ready")
        for name in CLIPS:
            status, content_type, body = self.request(f"/audio/{name}.wav?v={phrases['revision']}")
            self.assertEqual((status, content_type), (200, "audio/wav"))
            self.assertNotEqual(body, bundled)
            with wave.open(io.BytesIO(body), "rb") as wav:
                self.assertEqual(wav.readframes(wav.getnframes()), self.pcm)

    def test_timer_preview_buttons_use_the_selected_voice_and_persona(self):
        page = self.request("/")[2]
        for clip in TIMER_PHRASES:
            self.assertIn(f'data-phrase="{clip}"'.encode(), page)
            body = json.dumps({"clip": clip, "persona": "Whisper", "speechVoice": "darian"}).encode()
            status, content_type, audio = self.request("/api/preview", "POST", body)
            self.assertEqual((status, content_type), (200, "audio/wav"))
            self.assertEqual(_mono_pcm(audio), b"\x05\x00" * 240)

    def test_errors_have_the_status_the_page_expects(self):
        cases = ((b"{", 400), (b'{"action": NaN}', 400), (b'{"action": "skip"}', 409),
                 (b" " * 5000, 413))
        for body, expected in cases:
            self.assertEqual(self.request("/api/timer", "POST", body)[0], expected, body[:20])
        self.assertEqual(self.request("/audio/")[0], 404)
        self.assertEqual(self.request("/..%2f..%2fREADME.md")[0], 404)

    def test_roarm_check_enumerates_usb_ports_through_a_read_only_route(self):
        bluetooth = SimpleNamespace(device="COM3", vid=None, pid=None)
        generic = SimpleNamespace(device="COM7", vid=1, pid=2, manufacturer=None,
                                  product=None, description="USB Serial Device")
        arm = SimpleNamespace(device="COM8", vid=1, pid=2, manufacturer="Waveshare",
                              product="RoArm", description="USB Serial Device")
        path = "/api/roarm/usb"
        with (patch.dict("os.environ", {"CLIO_ROARM_PORT": ""}),
              patch("clio.server.roarm_usb._serial_ports", return_value=[bluetooth, generic]) as scan):
            self.assertEqual(json.loads(self.request(path)[2]), {"status": "unidentified", "ports": ["COM7"]})
            scan.return_value.append(arm)
            self.assertEqual(json.loads(self.request(path)[2]),
                             {"status": "detected", "port": "COM8", "ports": ["COM7", "COM8"]})
            scan.return_value = [bluetooth]
            self.assertEqual(json.loads(self.request(path)[2]), {"status": "missing", "ports": []})
            scan.side_effect = ImportError
            self.assertEqual(json.loads(self.request(path)[2]), {"status": "unavailable", "ports": []})
        self.assertEqual(self.request(path, "POST", b"{}")[0], 404)

    def test_roarm_check_uses_an_explicit_port_for_a_generic_usb_adapter(self):
        generic = SimpleNamespace(device="COM7", vid=1, pid=2)
        with (patch.dict("os.environ", {"CLIO_ROARM_PORT": "COM7"}),
              patch("clio.server.roarm_usb._serial_ports", return_value=[generic])):
            parsed = json.loads(self.request("/api/roarm/usb")[2])
        self.assertEqual(parsed, {"status": "detected", "port": "COM7", "ports": ["COM7"]})

    def test_browser_play_uses_the_draft_without_saving_it(self):
        previews = []
        for draft in ("Whisper", "Announcer"):
            body = json.dumps({"clip": "refocus", "persona": draft}).encode()
            status, content_type, clip = self.request("/api/preview", "POST", body)
            self.assertEqual((status, content_type), (200, "audio/wav"))
            with wave.open(io.BytesIO(clip), "rb") as wav:
                previews.append(wav.readframes(wav.getnframes()))
        self.assertNotEqual(*previews)
        self.assertEqual(json.loads(self.request("/api/state")[2])["settings"]["persona"], "")

    def test_browser_can_audition_both_voices_with_the_same_persona(self):
        previews = []
        for voice in ("jade", "darian", "jade"):
            body = json.dumps({"clip": "refocus", "persona": "a cheerful cat", "speechVoice": voice}).encode()
            status, content_type, clip = self.request("/api/preview", "POST", body)
            self.assertEqual((status, content_type), (200, "audio/wav"))
            previews.append(clip)
        self.assertNotEqual(previews[0], previews[1])
        self.assertEqual(previews[0], previews[2])
        self.assertEqual(self.request("/api/settings", "PUT", b'{"speechVoice":"wyatt"}')[0], 400)
        self.assertEqual(json.loads(self.request("/api/state")[2])["settings"]["speechVoice"], "jade")

    def test_connected_companion_plays_the_preview_on_the_speaker(self):
        playback = self.dashboard._playback
        self.request("/api/companion", "POST", json.dumps(report()).encode())
        with (patch.object(type(playback), "enabled", new_callable=PropertyMock, return_value=True),
              patch.object(playback, "play_preview", return_value="a" * 32) as play,
              patch.object(playback, "stop_preview") as stop):
            status, content_type, ticket = self.request("/api/preview", "POST",
                                                       b'{"clip":"meow","persona":"Whisper"}')
            self.assertEqual((status, content_type), (200, "application/json; charset=utf-8"))
            play.assert_not_called()
            status, _, receipt = self.request("/api/preview/play", "POST", ticket)
            self.assertEqual(status, 200)
            with wave.open(io.BytesIO(play.call_args.args[0]), "rb") as wav:
                self.assertEqual(wav.readframes(wav.getnframes()), b"\x05\x00" * 240)
            self.assertEqual(self.request("/api/preview/play", "POST", ticket)[0], 409)
            self.assertEqual(self.request("/api/preview/stop", "POST", receipt)[0], 200)
            stop.assert_called_once_with("a" * 32)

    def test_a_client_that_stopped_waiting_is_ignored(self):
        handler = RequestHandler.__new__(RequestHandler)
        handler.request_version, handler.requestline = "HTTP/1.0", ""
        handler.wfile = Mock()
        handler.wfile.write.side_effect = ConnectionAbortedError

        handler._json({"status": "ok"})

        self.assertTrue(handler.close_connection)

    def test_the_companion_and_the_dashboard_understand_each_other(self):
        self.request("/api/timer", "POST", b'{"action": "start"}')
        eyes = Mock()
        with patch("sys.stdout", new_callable=io.StringIO):
            link = DashboardLink(self.url, eyes, Settings(working_direction_degrees=0))
            start = time.monotonic()
            while time.monotonic() - start < 2.5:
                link.frame(time.monotonic(), True, 0, None, None, (0.0, 0.0))
                time.sleep(0.05)

        state = json.loads(self.request("/api/state")[2])
        self.assertTrue(state["device"]["connected"])
        self.assertEqual(state["device"]["detection"]["eyePhase"], "attentive")
        self.assertGreaterEqual(state["timer"]["learningSeconds"], 1)


if __name__ == "__main__":
    unittest.main()
