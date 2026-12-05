import io
import json
import unittest
from unittest.mock import Mock, patch

from clio.companion_eyes import EyePhase
from clio.dashboard_link import DashboardLink
from clio.learning import Settings


class DashboardLinkTest(unittest.TestCase):
    def test_idle_eyes_wake_for_a_face_and_react_without_recording_learning_time(self):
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
            eyes.show_phase.assert_called_with(EyePhase.CHILL)
            link.frame(0.5, False, 0, None, None, (0.25, 0.0))
            eyes.show_phase.assert_called_with(EyePhase.ATTENTIVE, (0.25, 0.0))
            self.assertTrue(reports[-1]["present"])

            for step in range(10, 100):
                link.frame(step / 10, True, 50, None, None)
            eyes.show_phase.assert_called_with(EyePhase.ATTENTIVE, None)
            for step in range(100, 126):
                link.frame(step / 10, True, 50, None, None)
            eyes.show_phase.assert_called_with(EyePhase.ANGRY)
            self.assertEqual(reports[-1]["eyePhase"], "angry")
            self.assertIsNone(reports[-1]["learning"])

            link.frame(13, False, None, None, None)
            eyes.show_phase.assert_called_with(EyePhase.CHILL)

    def test_draws_calm_eyes_before_the_first_focus_block(self):
        eyes = Mock()
        DashboardLink("http://dashboard", eyes)
        eyes.show_phase.assert_called_once_with(EyePhase.CHILL)

    def test_reads_face_art_from_dashboard_while_idle(self):
        eyes = Mock()
        with patch("clio.dashboard_link.urlopen", side_effect=[
            io.BytesIO(b'{"tracking": true, "active": true, "block": null}'),
            io.BytesIO(b'{"settings": {"faceArt": "pixel"}}'),
        ]):
            link = DashboardLink("http://dashboard", eyes)
            link.frame(1, True, None, None, None)

        self.assertEqual([call.args for call in eyes.set_face_art.call_args_list], [("cat",), ("pixel",)])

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
            eyes.show_phase.assert_called_with(EyePhase.ATTENTIVE, None)
            link.frame(12, False, None, None, None)
            eyes.show_phase.assert_called_with(EyePhase.ANGRY)

        self.assertEqual((reports[0]["x"], reports[0]["y"]), (0.25, -0.5))
        self.assertIsNone(reports[0]["learning"])
        self.assertEqual(provisional["learning"]["seconds"], 11)
        self.assertIsNone(provisional["reason"])
        self.assertEqual(reports[-1]["learning"], {"id": 1, "observedAt": 1012000, "seconds": 2})
        self.assertEqual(reports[-1]["reason"], "absent")
        self.assertEqual(reports[-1]["escalationLevel"], 1)

    def test_following_starts_in_attention_and_phone_switches_to_angry_immediately(self):
        eyes = Mock()
        block = {"id": 1, "endsAt": 1060, "learningSeconds": 0}

        def exchange(request, **_):
            payload = ({"settings": {"faceArt": "cat", "followFace": True}}
                       if isinstance(request, str)
                       else {"tracking": True, "active": True, "block": block})
            return io.BytesIO(json.dumps(payload).encode())

        with (
            patch("clio.dashboard_link.time.time", return_value=1000),
            patch("clio.dashboard_link.time.monotonic", return_value=0),
            patch("clio.dashboard_link.urlopen", side_effect=exchange),
        ):
            link = DashboardLink("http://dashboard", eyes)
            link.frame(0, True, 0, None, None, (0.4, -0.5))
            eyes.show_phase.assert_called_with(EyePhase.ATTENTIVE, (0.4, -0.5))
            status = link.frame(0.5, True, 0, None, None, (0.4, -0.5), phone_visible=True)
            eyes.show_phase.assert_called_with(EyePhase.ANGRY)
            self.assertEqual(status.escalation_level, 0)


if __name__ == "__main__":
    unittest.main()
