import io
import json
import unittest
from unittest.mock import Mock, patch

from clio.companion_eyes import EyePhase
from clio.dashboard_link import DashboardLink
from clio.learning import Reason, Settings
from clio.roarm_flag import RoArmFlag


class DashboardLinkTest(unittest.TestCase):
    def test_idle_eyes_boot_then_stay_chill_and_never_escalate(self):
        eyes = Mock()
        reports = []

        def exchange(request, **_):
            if isinstance(request, str):
                return io.BytesIO(b'{"settings":{"faceArt":"cat","followFace":true},"timer":{"phase":"idle"}}')
            reports.append(json.loads(request.data))
            return io.BytesIO(b'{"tracking":true,"active":true,"block":null}')

        with patch("clio.dashboard_link.urlopen", side_effect=exchange):
            link = DashboardLink("http://dashboard", eyes, Settings(working_direction_degrees=0))
            link.frame(0, False, None, None, None)
            eyes.show_phase.assert_called_with(EyePhase.BOOTING)
            link.frame(0.5, False, 0, None, None, (0.25, 0.0))
            eyes.show_phase.assert_called_with(EyePhase.BOOTING)
            self.assertTrue(reports[-1]["present"])

            for step in range(10, 300):
                link.frame(step / 10, True, 50, None, None)
            eyes.show_phase.assert_called_with(EyePhase.CHILL)
            self.assertEqual(reports[-1]["eyePhase"], "chill")
            self.assertEqual(reports[-1]["escalationLevel"], 0)
            self.assertIsNone(reports[-1]["learning"])

            link.frame(30, False, None, None, None)
            eyes.show_phase.assert_called_with(EyePhase.CHILL)

    def test_a_held_heart_pleases_the_companion_in_focus_and_pause_but_not_when_idle(self):
        for phase, expected in (("focus", True), ("break", True), ("longBreak", True), ("idle", False)):
            with self.subTest(phase=phase):
                eyes = Mock()
                reports = []
                block = {"id": 1, "endsAt": 1060, "learningSeconds": 0} if phase == "focus" else None

                def exchange(request, **_):
                    if isinstance(request, str):
                        return io.BytesIO(json.dumps(
                            {"settings": {"faceArt": "cat"}, "timer": {"phase": phase}}).encode())
                    reports.append(json.loads(request.data))
                    return io.BytesIO(json.dumps({"tracking": True, "active": True, "block": block}).encode())

                with (
                    patch("clio.dashboard_link.time.time", return_value=1000),
                    patch("clio.dashboard_link.time.monotonic", return_value=0),
                    patch("clio.dashboard_link.urlopen", side_effect=exchange),
                ):
                    link = DashboardLink("http://dashboard", eyes, Settings(working_direction_degrees=0))
                    for step in range(40):
                        link.frame(step / 10, True, 0, None, None)
                    for step in range(40, 56):
                        link.frame(step / 10, True, 0, None, None, heart_found=True)

                shown = eyes.show_phase.call_args.args[0]
                self.assertEqual(shown is EyePhase.HEART, expected)
                self.assertEqual(reports[-1]["eyePhase"] == "heart", expected)

    def test_the_heart_does_nothing_while_the_eyes_are_visibly_angry(self):
        eyes = Mock()
        block = {"id": 1, "endsAt": 1060, "learningSeconds": 0}

        def exchange(request, **_):
            if isinstance(request, str):
                return io.BytesIO(b'{"settings": {"faceArt": "cat"}, "timer": {"phase": "focus"}}')
            return io.BytesIO(json.dumps({"tracking": True, "active": True, "block": block}).encode())

        with (
            patch("clio.dashboard_link.time.time", return_value=1000),
            patch("clio.dashboard_link.time.monotonic", return_value=0),
            patch("clio.dashboard_link.urlopen", side_effect=exchange),
        ):
            link = DashboardLink("http://dashboard", eyes, Settings(working_direction_degrees=0))
            # Das Handy macht die Augen nach 2 s böse, weit unter der Toleranzschwelle.
            for step in range(50):
                link.frame(step / 10, True, 0, None, None, phone_visible=True)
            eyes.show_phase.assert_called_with(EyePhase.ANGRY)
            for step in range(50, 66):
                link.frame(step / 10, True, 0, None, None, phone_visible=True, heart_found=True)
            eyes.show_phase.assert_called_with(EyePhase.ANGRY)

            # Handy weg und Herz neu gezeigt.
            for step in range(66, 100):
                link.frame(step / 10, True, 0, None, None, phone_visible=False, heart_found=False)
            for step in range(100, 116):
                link.frame(step / 10, True, 0, None, None, phone_visible=False, heart_found=True)
            eyes.show_phase.assert_called_with(EyePhase.HEART)

    def test_a_thumbs_up_silences_the_angry_eyes_and_all_levels_of_this_interruption(self):
        with Dashboard() as dashboard:
            link, eyes = dashboard.link, dashboard.eyes
            dashboard.play(0, 3, phone_visible=True)  # böse nach 2 s, weit unter der Toleranzschwelle
            eyes.show_phase.assert_called_with(EyePhase.ANGRY)
            self.assertTrue(link.is_angry)

            dashboard.play(3.1, 4.5, phone_visible=True, thumb_found=True)
            eyes.show_phase.assert_called_with(EyePhase.SATISFIED)
            self.assertFalse(link.is_angry)

            dashboard.play(4.6, 50, phone_visible=True, thumb_found=False)
            eyes.show_phase.assert_called_with(EyePhase.ATTENTIVE, None)
            self.assertEqual(dashboard.reports[-1]["escalationLevel"], 0)
            self.assertEqual(dashboard.reports[-1]["reason"], "phone")
            self.assertEqual({call.args for call in eyes.report_level.call_args_list}, {(0,)})

            dashboard.play(50.1, 56)
            dashboard.play(56.1, 59, phone_visible=True)
            eyes.show_phase.assert_called_with(EyePhase.ANGRY)

    def test_a_thumbs_up_turns_the_red_light_off(self):
        with Dashboard() as dashboard:
            dashboard.play(0, 3)
            dashboard.play(3.1, 45, yaw=50)
            dashboard.eyes.report_level.assert_called_with(3)

            dashboard.play(45.1, 47, yaw=50, thumb_found=True)
            dashboard.eyes.report_level.assert_called_with(0)
            self.assertEqual(dashboard.reports[-1]["escalationLevel"], 0)

    def test_displays_remain_black_before_the_first_camera_frame(self):
        eyes = Mock()
        DashboardLink("http://dashboard", eyes)
        eyes.show_phase.assert_called_once_with(None)

    def test_reads_face_art_from_dashboard_while_idle(self):
        eyes = Mock()
        with patch("clio.dashboard_link.urlopen", side_effect=[
            io.BytesIO(b'{"tracking": true, "active": true, "block": null}'),
            io.BytesIO(b'{"settings": {"faceArt": "pixel"}}'),
        ]):
            link = DashboardLink("http://dashboard", eyes)
            link.frame(1, True, None, None, None)

        self.assertEqual([call.args for call in eyes.set_face_art.call_args_list], [("cat",), ("pixel",)])

    def test_voice_status_drives_the_physical_eyes_and_then_restores_focus_art(self):
        with Dashboard() as dashboard:
            dashboard.play(0, 0.5)
            for now, status, expected in (
                (1, "listening", EyePhase.LISTENING), (2, "thinking", EyePhase.THINKING),
                (3, "speaking", EyePhase.SPEAKING), (4, "followUp", EyePhase.LISTENING),
            ):
                dashboard.voice = status
                dashboard.link.frame(now, True, 0, None, None)
                dashboard.eyes.show_phase.assert_called_with(expected)
            dashboard.voice = "speaking"
            for now, expression, expected in (
                (4.5, "gentle", EyePhase.SPEAKING_GENTLE), (5, "bright", EyePhase.SPEAKING_BRIGHT),
            ):
                dashboard.voice_expression = expression
                dashboard.link.frame(now, True, 0, None, None)
                dashboard.eyes.show_phase.assert_called_with(expected)
            dashboard.voice = "ready"
            dashboard.link.frame(6, True, 0, None, None)
            dashboard.eyes.show_phase.assert_called_with(EyePhase.ATTENTIVE, None)

    def test_publishes_main_learning_time_after_a_retroactive_deduction(self):
        reports = []
        eyes = Mock()
        block = {"id": 1, "endsAt": 1060, "learningSeconds": 0}

        def exchange(request, **_):
            if request == "http://dashboard/api/state":
                return io.BytesIO(b'{"settings": {"faceArt": "cat"}}')
            reports.append(json.loads(request.data))
            return io.BytesIO(json.dumps({"tracking": True, "active": True, "block": block}).encode())

        with (
            patch("clio.dashboard_link.time.time", return_value=1000),
            patch("clio.dashboard_link.time.monotonic", return_value=0),
            patch("clio.dashboard_link.urlopen", side_effect=exchange),
        ):
            link = DashboardLink("http://dashboard", eyes)
            for step in range(24):
                now = step / 2
                present = now < 2
                link.frame(now, present, None, None, None, (0.25, -0.5) if present else None)
            provisional = reports[-1]
            eyes.show_phase.assert_called_with(EyePhase.DESK_AWAY)
            link.frame(12, False, None, None, None)
            eyes.show_phase.assert_called_with(EyePhase.DESK_ANGRY)

        self.assertEqual((reports[0]["x"], reports[0]["y"]), (0.25, -0.5))
        self.assertIsNone(reports[0]["learning"])
        self.assertEqual(provisional["learning"]["seconds"], 11)
        self.assertIsNone(provisional["reason"])
        self.assertEqual(provisional["deskAwaySeconds"], 9)
        self.assertEqual(reports[-1]["learning"], {"id": 1, "observedAt": 1012000, "seconds": 2})
        self.assertEqual(reports[-1]["reason"], "absent")
        self.assertEqual(reports[-1]["escalationLevel"], 1)

    def test_leaving_desk_switches_eyes_at_two_and_ten_seconds(self):
        settings = Settings(working_direction_degrees=0, tolerance=5, escalation=(5, 10, 20))
        with Dashboard(settings=settings) as dashboard:
            link, eyes = dashboard.link, dashboard.eyes
            link.frame(0, True, 0, None, None)
            link.frame(1, False, None, None, None)
            link.frame(2.99, False, None, None, None)
            eyes.show_phase.assert_called_with(EyePhase.ATTENTIVE, None)
            link.frame(3, False, None, None, None)
            eyes.show_phase.assert_called_with(EyePhase.DESK_AWAY)

            link.frame(10.99, False, None, None, None)
            eyes.show_phase.assert_called_with(EyePhase.DESK_AWAY)
            self.assertEqual(dashboard.reports[-1]["eyePhase"], "desk_away")
            self.assertEqual(dashboard.reports[-1]["escalationLevel"], 1)
            link.frame(11, False, None, None, None)
            eyes.show_phase.assert_called_with(EyePhase.DESK_ANGRY)
            link.frame(11.5, False, None, None, None)
            self.assertEqual(dashboard.reports[-1]["eyePhase"], "desk_angry")

            link.frame(12, True, 0, None, None)
            eyes.show_phase.assert_called_with(EyePhase.SATISFIED)
            link.frame(14, True, 0, None, None)
            eyes.show_phase.assert_called_with(EyePhase.ATTENTIVE, None)

    def test_visible_face_resets_the_desk_absence_timer(self):
        with Dashboard() as dashboard:
            link, eyes = dashboard.link, dashboard.eyes
            link.frame(0, True, 0, None, None)
            link.frame(1, False, None, None, None)
            link.frame(3, False, None, None, None)
            eyes.show_phase.assert_called_with(EyePhase.DESK_AWAY)
            link.frame(3.5, False, 0, None, None, position=(0.2, 0.1))
            eyes.show_phase.assert_called_with(EyePhase.ATTENTIVE, None)
            self.assertIsNone(dashboard.reports[-1]["deskAwaySeconds"])
            link.frame(4, False, None, None, None)
            link.frame(5.5, False, None, None, None)
            eyes.show_phase.assert_called_with(EyePhase.ATTENTIVE, None)
            link.frame(6, False, None, None, None)
            eyes.show_phase.assert_called_with(EyePhase.DESK_AWAY)

    def test_phone_triggers_angry_eyes_after_two_seconds_before_the_learning_escalation(self):
        with Dashboard(followFace=True) as dashboard:
            link, eyes = dashboard.link, dashboard.eyes
            link.frame(0, True, 0, None, None, (0.4, -0.5))
            eyes.show_phase.assert_called_with(EyePhase.ATTENTIVE, (0.4, -0.5))
            dashboard.play(0.5, 2.4, phone_visible=True)
            eyes.show_phase.assert_called_with(EyePhase.ATTENTIVE, None)
            self.assertEqual(dashboard.reports[-1]["escalationLevel"], 0)
            self.assertIsNone(dashboard.reports[-1]["reason"])
            eyes.report_level.assert_called_with(0)

            link.frame(2.5, True, 0, None, None, phone_visible=True)
            eyes.show_phase.assert_called_with(EyePhase.ANGRY)
            self.assertEqual(dashboard.reports[-1]["eyePhase"], "angry")
            self.assertEqual(dashboard.reports[-1]["escalationLevel"], 0)
            eyes.report_level.assert_called_with(0)

            link.frame(2.6, True, 50, None, None, phone_visible=True)
            eyes.show_phase.assert_called_with(EyePhase.ANGRY_AWAY)
            dashboard.play(2.7, 11, phone_visible=True)
            self.assertEqual(dashboard.reports[-1]["escalationLevel"], 1)
            self.assertEqual(dashboard.reports[-1]["reason"], "phone")
            eyes.report_level.assert_called_with(1)

    def test_a_deactivated_companion_reports_no_level_to_the_outputs(self):
        with Dashboard() as dashboard:
            dashboard.play(0, 3)
            dashboard.play(3.1, 45, yaw=50)
            dashboard.eyes.report_level.assert_called_with(3)

            dashboard.active = False
            dashboard.play(45.1, 46, yaw=50)
            dashboard.eyes.report_level.assert_called_with(0)

    def test_flag_follows_distraction_and_appeasement_even_with_a_voice_overlay(self):
        connection = Mock(write=Mock(side_effect=len))
        flag = RoArmFlag(connection, rest_degrees=5, raised_degrees=45, ready_at=0)
        with Dashboard(flag=flag) as dashboard:
            dashboard.voice = "speaking"
            dashboard.play(0, 1.9, phone_visible=True)
            connection.write.assert_not_called()

            dashboard.play(2, 3, phone_visible=True)
            dashboard.eyes.show_phase.assert_called_with(EyePhase.SPEAKING)
            self.assertTrue(dashboard.link.is_angry)
            self.assertEqual(connection.write.call_count, 1)

            dashboard.play(3.1, 4.5, phone_visible=True, thumb_found=True)
            dashboard.play(4.6, 5, phone_visible=True, thumb_found=False)
            self.assertFalse(dashboard.link.is_angry)
            self.assertEqual(connection.write.call_count, 2)

            dashboard.play(5.1, 6)
            dashboard.play(6.1, 16, present=False, yaw=None)
            self.assertEqual(connection.write.call_count, 2)
            dashboard.play(16.1, 18, present=False, yaw=None)
            self.assertTrue(dashboard.link.is_angry)
            self.assertEqual(connection.write.call_count, 3)

            dashboard.block, dashboard.timer = None, "break"
            dashboard.play(18.1, 19, present=False, yaw=None)

        commands = [json.loads(call.args[0]) for call in connection.write.call_args_list]
        self.assertEqual([(cmd["T"], cmd["joint"], cmd["angle"]) for cmd in commands],
                         [(121, 3, 45), (121, 3, 5), (121, 3, 45), (121, 3, 5)])

    def test_flag_cannot_raise_while_the_companion_is_inactive_or_offline(self):
        connection = Mock(write=Mock(side_effect=len))
        flag = RoArmFlag(connection, rest_degrees=5, raised_degrees=45, ready_at=0)
        with Dashboard(flag=flag) as dashboard:
            dashboard.active = False
            dashboard.play(0, 3, phone_visible=True)
            self.assertTrue(dashboard.link.is_angry)
            connection.write.assert_not_called()

            dashboard.active = True
            dashboard.play(3.1, 4)
            dashboard.online = False
            dashboard.play(4.1, 7, phone_visible=True)
            self.assertTrue(dashboard.link.is_angry)
            connection.write.assert_not_called()

            dashboard.online = True
            dashboard.play(7.1, 8, phone_visible=True)

        connection.write.assert_called_once()
        self.assertEqual(json.loads(connection.write.call_args.args[0])["angle"], 45)

    def test_phone_timing_resets_on_a_negative_frame_and_waits_for_a_new_positive_sample(self):
        with Dashboard() as dashboard:
            dashboard.play(0, 0.5)
            dashboard.link.frame(1, True, 0, None, None, phone_visible=True)
            dashboard.link.frame(2, True, 0, None, None, phone_visible=False)
            dashboard.link.frame(3, True, 0, None, None, phone_visible=True)
            dashboard.link.frame(5, True, 0, None, None)
            dashboard.eyes.show_phase.assert_called_with(EyePhase.ATTENTIVE, None)
            dashboard.link.frame(5.1, True, 0, None, None, phone_visible=True)
            dashboard.eyes.show_phase.assert_called_with(EyePhase.ANGRY)
            dashboard.link.frame(5.3, True, 0, None, None, phone_visible=False)
            dashboard.eyes.show_phase.assert_called_with(EyePhase.SATISFIED)

    def test_refocusing_shows_green_briefly_then_returns_to_neutral(self):
        with Dashboard() as dashboard:
            dashboard.play(0, 3)
            dashboard.play(3.1, 13, yaw=50)
            dashboard.eyes.show_phase.assert_called_with(EyePhase.AWAY, None)
            dashboard.play(13.1, 15, yaw=50)
            dashboard.eyes.show_phase.assert_called_with(EyePhase.ANGRY_AWAY)

            dashboard.play(15.1, 16)
            dashboard.eyes.show_phase.assert_called_with(EyePhase.SATISFIED)
            self.assertEqual(dashboard.reports[-1]["eyePhase"], "satisfied")

            dashboard.play(16.1, 18)
            dashboard.eyes.show_phase.assert_called_with(EyePhase.ATTENTIVE, None)

    def test_a_face_without_a_pose_counts_as_absent(self):
        with Dashboard() as dashboard:
            dashboard.play(0, 11, present=False, position=(0.0, 0.0))

            self.assertEqual(dashboard.reports[-1]["reason"], "absent")
            self.assertFalse(dashboard.reports[-1]["present"])

    def test_in_a_break_too_only_a_pose_counts_as_present(self):
        for phase in ("break", "longBreak"):
            with Dashboard() as dashboard:
                dashboard.block, dashboard.timer = None, phase
                dashboard.play(0, 3, present=False, position=(0.0, 0.0))

                self.assertFalse(dashboard.reports[-1]["present"])

    def test_a_stall_between_frames_counts_as_learning_time(self):
        with Dashboard() as dashboard:
            dashboard.play(0, 5)
            status = dashboard.link.frame(25, True, 0, None, None)

            self.assertEqual(status.learning_time, 25)

    def test_the_working_direction_holds_for_all_blocks_of_one_timer_cycle(self):
        with Dashboard(settings=Settings()) as dashboard:
            dashboard.play(0, 5, yaw=30)
            dashboard.block, dashboard.timer = None, "break"
            dashboard.play(5, 8)
            dashboard.block, dashboard.timer = {"id": 2, "endsAt": 1100, "learningSeconds": 0}, "focus"
            dashboard.play(8, 9)
            status = dashboard.link.frame(9.1, True, 0, None, None)
            self.assertEqual(status.working_direction_degrees, 30)

            dashboard.block, dashboard.timer = None, "idle"
            dashboard.play(10, 11)
            dashboard.block, dashboard.timer = {"id": 3, "endsAt": 1200, "learningSeconds": 0}, "focus"
            dashboard.play(11, 12)
            status = dashboard.link.frame(12.1, True, 0, None, None)
            self.assertIsNone(status.working_direction_degrees)

    def test_stopping_the_timer_reports_the_end_of_the_block_once(self):
        with Dashboard() as dashboard:
            dashboard.play(0, 3)
            dashboard.play(3.1, 15, present=False)
            dashboard.block, dashboard.timer = None, "idle"
            dashboard.play(15.1, 17)
            dashboard.link.finish(17)

            dashboard.ended.assert_called_once()
            started, timeline, status = dashboard.ended.call_args.args
            self.assertEqual(started, 0)
            self.assertEqual([entry.reason for entry in timeline], [Reason.ABSENT])
            self.assertAlmostEqual(status.learning_time, 3, delta=1)
            dashboard.eyes.show_phase.assert_any_call(EyePhase.COMPLETE)
            dashboard.eyes.close.assert_called_once()


class Dashboard:
    """Ein simuliertes Dashboard mit laufendem Fokusblock und simulierter Zeit."""

    def __init__(self, settings=Settings(working_direction_degrees=0), followFace=False, flag=None):
        self.settings = settings
        self.follow_face = followFace
        self.flag = flag
        self.block = {"id": 1, "endsAt": 1060, "learningSeconds": 0}
        self.timer = "focus"
        self.voice = "ready"
        self.voice_expression = None
        self.active = True
        self.online = True
        self.reports = []
        self.eyes = Mock()
        self.ended = Mock()

    def __enter__(self):
        self._patches = [
            patch("clio.dashboard_link.time.time", return_value=1000),
            patch("clio.dashboard_link.time.monotonic", return_value=0),
            patch("clio.dashboard_link.urlopen", side_effect=self._exchange),
            patch("sys.stdout", new_callable=io.StringIO),
        ]
        for active in self._patches:
            active.start()
        self.link = DashboardLink("http://dashboard", self.eyes, self.settings, report_end=self.ended, flag=self.flag)
        return self

    def __exit__(self, *_):
        for active in reversed(self._patches):
            active.stop()

    def play(self, start, end, present=True, yaw=0, position=None, phone_visible=False,
             thumb_found=None):
        """Zehn Bilder je Sekunde von start bis end."""
        for step in range(round(start * 10), round(end * 10) + 1):
            self.link.frame(step / 10, present, yaw, None, None, position, phone_visible,
                            thumb_found=thumb_found)

    def _exchange(self, request, **_):
        if not self.online:
            raise OSError("Dashboard offline")
        if isinstance(request, str):
            payload = {"settings": {"faceArt": "cat", "followFace": self.follow_face},
                       "timer": {"phase": self.timer},
                       "voice": {"question": self.voice, "expression": self.voice_expression}}
        else:
            self.reports.append(json.loads(request.data))
            payload = {"tracking": True, "active": self.active, "block": self.block}
        return io.BytesIO(json.dumps(payload).encode())


if __name__ == "__main__":
    unittest.main()
