"""Eine gesprochene Frage an ElevenLabs Realtime schicken und die Antwort holen.

Ein- und Ausgabe sind PCM mit 16 Bit, little-endian, mono, 24 kHz.
"""

import base64
import binascii
import json
import re
import time
from dataclasses import dataclass
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SECRET_URL = "https://api.elevenlabs.io/v1/convai/realtime/client_secrets"
REALTIME_URL = "wss://api.elevenlabs.io/v1/convai/realtime"
SIGNED_URL = "https://api.elevenlabs.io/v1/convai/conversation/get-signed-url"
AGENT_AUDIO_FORMAT = "pcm_24000"
BYTES_PER_SECOND = 24000 * 2
AGENT_AUDIO_TAIL = 2 * BYTES_PER_SECOND
AGENT_REPLY_QUIET = 1.6
MAX_QUESTION = 20 * BYTES_PER_SECOND
MAX_ANSWER = 20 * BYTES_PER_SECOND
MAX_EVENT = 256 * 1024
MAX_SECRET_BODY = 32 * 1024
MAX_TRANSCRIPT = 1024
TIMEOUT = 30.0
CONNECT_TIMEOUT = 6.0
_TOKEN = re.compile(r"[A-Za-z0-9!#$%&'*+\-.^_`|~]{1,8192}")


@dataclass
class VoiceAnswer:
    pcm: bytes = b""
    question_text: str = ""
    answer_text: str = ""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # der API-Schlüssel darf nirgendwo anders hin


def _post(url: str, body: bytes, headers: dict, timeout: float) -> bytes:
    return _request(Request(url, data=body, headers=headers, method="POST"), timeout)


def _request(request: Request, timeout: float) -> bytes:
    try:
        with build_opener(_NoRedirect).open(request, timeout=timeout) as response:
            return response.read(MAX_SECRET_BODY + 1)
    except HTTPError as error:
        if error.code in (401, 403):
            raise RuntimeError("ElevenLabs rejected the API credentials") from None
        if error.code == 429:
            raise RuntimeError("ElevenLabs voice usage limit reached") from None
        raise RuntimeError("Could not start an ElevenLabs voice session") from None
    except OSError:
        raise RuntimeError("Could not start an ElevenLabs voice session") from None


def _connect(url: str, subprotocols: list | None, timeout: float):
    from websockets.sync.client import connect  # nur für gesprochene Fragen installiert

    try:
        return connect(url, subprotocols=subprotocols, open_timeout=timeout, close_timeout=1,
                       max_size=MAX_EVENT, compression=None)
    except Exception:
        raise RuntimeError("Could not connect to ElevenLabs Realtime") from None


class _Guard:
    def __init__(self, allowed):
        self.allowed = allowed
        self.deadline = time.monotonic() + TIMEOUT

    def check(self) -> None:
        if not self.allowed():
            raise RuntimeError("Voice request cancelled")
        if time.monotonic() >= self.deadline:
            raise RuntimeError("Voice request timed out")

    def remaining(self, limit: float) -> float:
        self.check()
        return min(limit, self.deadline - time.monotonic())


def _ephemeral_secret(api_key, voice, instructions, guard, post) -> str:
    payload = {
        "expires_after": {"anchor": "created_at", "seconds": 60},
        "session": {
            "type": "realtime",
            "model": "eleven_realtime_v1_mini",
            "instructions": instructions,
            "output_modalities": ["audio"],
            "max_duration_seconds": 60,
            "audio": {
                "input": {"format": {"type": "audio/pcm", "rate": 24000}, "turn_detection": None,
                          "pacing": "bursty", "transcription": {}},
                "output": {"format": {"type": "audio/pcm"}, "voice": voice or "brian"},
            },
        },
    }
    body = post(SECRET_URL, json.dumps(payload).encode(),
                {"Content-Type": "application/json", "xi-api-key": api_key},
                guard.remaining(CONNECT_TIMEOUT))
    guard.check()
    try:
        token = json.loads(body)["value"] if len(body) <= MAX_SECRET_BODY else None
    except (ValueError, KeyError, TypeError):
        token = None
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        raise RuntimeError("Invalid ElevenLabs session token")
    return token


def _receive(connection, guard, until: float) -> dict | None:
    """Das nächste Ereignis; None, wenn bis until keines kommt."""
    while time.monotonic() < until:
        guard.check()
        try:
            message = connection.recv(timeout=0.05)
        except TimeoutError:
            continue
        except Exception:
            raise RuntimeError("ElevenLabs voice connection closed") from None
        try:
            event = json.loads(message) if isinstance(message, str) else None
        except ValueError:
            event = None
        if not isinstance(event, dict) or not isinstance(event.get("type"), str):
            raise RuntimeError("Invalid ElevenLabs voice event")
        if event["type"] in ("error", "client_error"):
            raise RuntimeError("ElevenLabs rejected the voice request")
        return event
    return None


def _record_transcript(event: dict, answer: VoiceAnswer) -> None:
    transcript = event.get("transcript")
    if not isinstance(transcript, str) or len(transcript.encode()) > MAX_TRANSCRIPT:
        return
    if event["type"] == "conversation.item.input_audio_transcription.completed":
        answer.question_text = transcript
    if event["type"] in ("response.output_audio_transcript.done", "response.audio_transcript.done"):
        answer.answer_text = transcript


def _await_event(connection, guard, expected: str, answer: VoiceAnswer) -> None:
    while event := _receive(connection, guard, guard.deadline):
        if event["type"] == expected:
            return
        _record_transcript(event, answer)
    raise RuntimeError("Voice request timed out")


def _decode(delta, size_so_far: int) -> bytes:
    try:
        audio = base64.b64decode(delta, validate=True) if isinstance(delta, str) else None
    except (binascii.Error, ValueError):
        audio = None
    if audio is None:
        raise RuntimeError("Invalid ElevenLabs audio")
    if len(audio) > MAX_ANSWER - size_so_far:
        raise RuntimeError("ElevenLabs audio reply is too long")
    return audio


def _send(connection, guard, event: dict) -> None:
    guard.check()
    try:
        connection.send(json.dumps(event))
    except Exception:
        raise RuntimeError("Could not send ElevenLabs audio") from None


def request_voice_answer(api_key: str, voice: str, question: bytes, instructions: str, allowed,
                         post=_post, connect=_connect) -> VoiceAnswer:
    """Löst RuntimeError aus, wenn etwas scheitert oder allowed() False wird."""
    if not question or len(question) % 2 or len(question) > MAX_QUESTION:
        raise RuntimeError("Invalid microphone audio for ElevenLabs")
    if (not _TOKEN.fullmatch(api_key) or len(voice) > 200
            or len(instructions.encode()) > 32 * 1024):
        raise RuntimeError("Invalid ElevenLabs voice configuration")

    guard = _Guard(allowed)
    token = _ephemeral_secret(api_key, voice, instructions, guard, post)
    with connect(REALTIME_URL, ["realtime", f"openai-insecure-api-key.{token}"],
                 guard.remaining(CONNECT_TIMEOUT)) as connection:
        answer = VoiceAnswer()
        _await_event(connection, guard, "session.created", answer)
        chunk = BYTES_PER_SECOND // 10
        for offset in range(0, len(question), chunk):
            _send(connection, guard, {"type": "input_audio_buffer.append",
                                     "audio": base64.b64encode(question[offset:offset + chunk]).decode()})
        _send(connection, guard, {"type": "input_audio_buffer.commit"})
        _await_event(connection, guard, "input_audio_buffer.committed", answer)
        _send(connection, guard, {"type": "response.create"})

        pcm = bytearray()
        while event := _receive(connection, guard, guard.deadline):
            _record_transcript(event, answer)
            if event["type"] in ("response.output_audio.delta", "response.audio.delta"):
                pcm += _decode(event.get("delta"), len(pcm))
            if event["type"] != "response.done":
                continue
            response = event.get("response")
            status = response.get("status") if isinstance(response, dict) else None
            if status != "completed" or not pcm or len(pcm) % 2:
                raise RuntimeError("ElevenLabs did not complete an audio reply")
            # Die Mitschrift der Frage kann unabhängig von der Antwort fertig werden.
            until = min(guard.deadline, time.monotonic() + 0.4)
            while not (answer.question_text and answer.answer_text):
                try:
                    trailing = _receive(connection, guard, until)
                except RuntimeError:
                    break
                if trailing is None:
                    break
                _record_transcript(trailing, answer)
            guard.check()
            answer.pcm = bytes(pcm)
            return answer
    raise RuntimeError("Voice request timed out")


def _signed_agent_url(api_key: str, agent_id: str, guard, request) -> str:
    url = f"{SIGNED_URL}?{urlencode({'agent_id': agent_id})}"
    body = request(Request(url, headers={"xi-api-key": api_key}), guard.remaining(CONNECT_TIMEOUT))
    guard.check()
    try:
        signed = json.loads(body)["signed_url"] if len(body) <= MAX_SECRET_BODY else None
        parsed = urlsplit(signed) if isinstance(signed, str) else None
        if (parsed and parsed.scheme == "wss" and parsed.netloc == "api.elevenlabs.io"
                and parsed.path == "/v1/convai/conversation" and parsed.query and not parsed.fragment):
            return signed
    except (ValueError, KeyError, TypeError):
        pass
    raise RuntimeError("Invalid ElevenLabs signed conversation URL")


def _agent_events(connection, guard, until):
    while event := _receive(connection, guard, until):
        if event["type"] == "ping":
            _send(connection, guard, {"type": "pong", "event_id": _event_data(event, "ping_event").get("event_id")})
        else:
            yield event


def _event_data(event: dict, key: str) -> dict:
    value = event.get(key)
    return value if isinstance(value, dict) else {}


def _stream_agent_question(connection, guard, question):
    # Send the recording at microphone speed, including silence for remote turn detection.
    audio = question + bytes(AGENT_AUDIO_TAIL)
    chunk = BYTES_PER_SECOND // 10
    for offset in range(0, len(audio), chunk):
        packet = audio[offset:offset + chunk]
        next_packet = time.monotonic() + len(packet) / BYTES_PER_SECOND
        _send(connection, guard, {"user_audio_chunk": base64.b64encode(packet).decode()})
        yield from _agent_events(connection, guard, min(guard.deadline, next_packet))


def _collect_agent_reply(connection, guard, question) -> VoiceAnswer:
    answer = VoiceAnswer()
    pcm = bytearray()
    completed = False
    last_audio = 0.0

    def collect(event: dict) -> None:
        nonlocal completed, last_audio
        kind = event["type"]
        if kind == "audio":
            data = _decode(_event_data(event, "audio_event").get("audio_base_64"), len(pcm))
            pcm.extend(data)
            if data:
                last_audio = time.monotonic()
        elif kind in ("user_transcript", "agent_response"):
            key = "user_transcription_event" if kind == "user_transcript" else "agent_response_event"
            transcript = _event_data(event, key).get(kind)
            if isinstance(transcript, str) and len(transcript.encode()) <= MAX_TRANSCRIPT:
                if kind == "user_transcript":
                    answer.question_text = transcript
                else:
                    answer.answer_text = transcript
        elif kind == "agent_response_complete":
            completed = True

    for event in _stream_agent_question(connection, guard, question):
        collect(event)

    while not (completed and pcm):
        # Some voice sessions send the final transcript and audio without a completion event.
        quiet_at = last_audio + AGENT_REPLY_QUIET if answer.answer_text and pcm else guard.deadline
        event = next(_agent_events(connection, guard, min(guard.deadline, quiet_at)), None)
        if event is None:
            break
        collect(event)

    guard.check()
    if not pcm or len(pcm) % 2:
        raise RuntimeError("ElevenLabs did not complete an audio reply")
    answer.pcm = bytes(pcm)
    return answer


def request_agent_answer(api_key: str, agent_id: str, question: bytes, context: str, allowed,
                         request=_request, connect=_connect, *, persona: str = "") -> VoiceAnswer:
    """Send the recorded post-wake question to a private ElevenAgents persona."""
    if not question or len(question) % 2 or len(question) > MAX_QUESTION:
        raise RuntimeError("Invalid microphone audio for ElevenLabs")
    if not _TOKEN.fullmatch(api_key) or not re.fullmatch(r"agent_[A-Za-z0-9]{1,100}", agent_id):
        raise RuntimeError("Invalid ElevenLabs agent configuration")

    guard = _Guard(allowed)
    url = _signed_agent_url(api_key, agent_id, guard, request)
    with connect(url, None, guard.remaining(CONNECT_TIMEOUT)) as connection:
        _send(connection, guard, {
            "type": "conversation_initiation_client_data",
            "dynamic_variables": {"clio_persona": persona or "Default desk cat"},
        })
        for event in _agent_events(connection, guard, guard.deadline):
            if event["type"] == "conversation_initiation_metadata":
                formats = _event_data(event, "conversation_initiation_metadata_event")
                if (formats.get("user_input_audio_format") != AGENT_AUDIO_FORMAT
                        or formats.get("agent_output_audio_format") != AGENT_AUDIO_FORMAT):
                    raise RuntimeError("Set the ElevenLabs agent input and output to PCM 24 kHz")
                break
        else:
            raise RuntimeError("ElevenLabs did not initialize the agent session")

        _send(connection, guard, {"type": "contextual_update", "text": context})
        return _collect_agent_reply(connection, guard, question)
