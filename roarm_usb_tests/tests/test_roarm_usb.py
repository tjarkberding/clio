import json
import unittest
from collections import deque

from roarm_usb_tests.roarm_usb_test import (
    FEEDBACK_REQUEST,
    parse_feedback,
    read_feedback,
)


def make_feedback(model: str = "m2") -> bytes:
    data = {"T": 1051, "x": 1.0, "y": 2.0, "z": 3.0}
    if model == "m2":
        data.update({"b": 0.1, "s": 0.2, "e": 0.3, "t": 0.4})
    else:
        data.update(
            {
                "tit": 0.0,
                "b": 0.1,
                "s": 0.2,
                "e": 0.3,
                "t": 0.4,
                "r": 0.5,
                "g": 0.6,
            }
        )
    return json.dumps(data).encode() + b"\r\n"


class FakeSerial:
    def __init__(self, responses: list[bytes]) -> None:
        self.responses = deque(responses)
        self.writes: list[bytes] = []
        self.input_was_reset = False

    def reset_input_buffer(self) -> None:
        self.input_was_reset = True

    def write(self, data: bytes) -> int:
        self.writes.append(data)
        return len(data)

    def flush(self) -> None:
        pass

    def readline(self) -> bytes:
        if self.responses:
            return self.responses.popleft()
        return b""


class ParseFeedbackTests(unittest.TestCase):
    def test_detects_m2_feedback(self) -> None:
        model, feedback = parse_feedback(make_feedback("m2"))
        self.assertEqual(model, "RoArm-M2")
        self.assertEqual(feedback["b"], 0.1)

    def test_detects_m3_feedback(self) -> None:
        model, feedback = parse_feedback(make_feedback("m3"))
        self.assertEqual(model, "RoArm-M3")
        self.assertEqual(feedback["g"], 0.6)

    def test_rejects_non_feedback_response(self) -> None:
        with self.assertRaisesRegex(ValueError, "Antworttyp"):
            parse_feedback(b'{"T":105}')

    def test_rejects_non_finite_joint_value(self) -> None:
        response = json.loads(make_feedback().decode())
        response["b"] = float("nan")
        with self.assertRaisesRegex(ValueError, "nicht endlich"):
            parse_feedback(json.dumps(response).encode())


class ReadFeedbackTests(unittest.TestCase):
    def test_sends_only_read_only_feedback_request(self) -> None:
        connection = FakeSerial([make_feedback()])
        model, _ = read_feedback(connection, timeout=0.1)
        self.assertEqual(model, "RoArm-M2")
        self.assertEqual(connection.writes, [FEEDBACK_REQUEST])
        self.assertTrue(connection.input_was_reset)

    def test_reports_invalid_response_when_no_feedback_arrives(self) -> None:
        connection = FakeSerial([b'{"T":105}\r\n'])
        with self.assertRaisesRegex(TimeoutError, "Letzte empfangene Zeile"):
            read_feedback(connection, timeout=0.001)


if __name__ == "__main__":
    unittest.main()
