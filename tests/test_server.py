"""Das Dashboard: Timer, Companion-Meldungen, Statistik und die HTTP-Schnittstelle."""

import io
import json
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from clio.dashboard_link import DashboardLink
from clio.learning import Settings
from clio.server.dashboard import Conflict, Dashboard
from clio.server.web import RequestHandler, create_server

NOON = int(datetime(2026, 12, 2, 12).timestamp())  # Mittwoch
PUBLIC = Path(__file__).resolve().parents[1] / "public"


def report(learning=None, reason=None, level=0, interruption=0, eye_phase="attentive"):
    return {"x": 0.1, "y": -0.2, "present": True, "reason": reason,
            "interruptionSeconds": interruption, "escalationLevel": level,
            "eyePhase": eye_phase, "learning": learning}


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

    def test_invalid_reports_are_refused(self):
        for bad in ({**report(), "escalationLevel": 4}, {**report(), "reason": "bored"},
                    {**report(), "x": 2}, {**report(), "extra": 1},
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
        for short_times, minutes, warned_at in (
                (False, 1, None), (False, 2, 60), (True, 1, 50)):
            dashboard = Dashboard(f"{self.data}/{short_times}{minutes}",
                                  short_times=short_times)
            dashboard.set_settings({"breakMinutes": minutes}, NOON)
            dashboard.timer_command({"action": "start"}, NOON)
            heard = {}
            for second in range(minutes * 60):
                cue = dashboard.state(BREAK + second)["voice"]["cue"]
                heard.setdefault(cue, second)

            self.assertEqual(heard.get("break-ending"), warned_at, (short_times, minutes))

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
        dashboard = Dashboard(directory.name, companion_tracking=True)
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

    def test_errors_have_the_status_the_page_expects(self):
        cases = ((b"{", 400), (b'{"action": NaN}', 400), (b'{"action": "skip"}', 409),
                 (b" " * 5000, 413))
        for body, expected in cases:
            self.assertEqual(self.request("/api/timer", "POST", body)[0], expected, body[:20])
        self.assertEqual(self.request("/audio/")[0], 404)
        self.assertEqual(self.request("/..%2f..%2fREADME.md")[0], 404)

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
