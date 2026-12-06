"""Der Webserver: die JSON-Schnittstelle unter /api und die Dateien aus public/."""

import json
import sys
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .dashboard import Conflict, Dashboard
from .persona_audio import CLIPS
from .roarm_usb import usb_status

MAX_PAYLOAD = 4096
PHRASE_PATHS = {f"/audio/{clip}.wav": clip for clip in CLIPS}


def create_server(dashboard: Dashboard, public_directory, host: str, port: int) -> ThreadingHTTPServer:
    handler = partial(RequestHandler, dashboard=dashboard, directory=str(public_directory))
    return ThreadingHTTPServer((host, port), handler)


def _reject_constant(name: str):
    raise json.JSONDecodeError(f"{name} is not JSON", name, 0)


class RequestHandler(SimpleHTTPRequestHandler):
    timeout = 10
    # Nicht aus der Registry des Systems, dort fehlen oder stimmen Typen nicht immer.
    extensions_map = {
        ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".js": "text/javascript; charset=utf-8", ".webp": "image/webp", ".png": "image/png", ".wav": "audio/wav",
        ".svg": "image/svg+xml",
        "": "application/octet-stream",
    }

    def __init__(self, *args, dashboard: Dashboard, **kwargs):
        self._dashboard = dashboard
        super().__init__(*args, **kwargs)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/api/health":
            self._json({"status": "ok"})
        elif path == "/api/state":
            self._handle(lambda: self._dashboard.state(int(time.time()), self._week()))
        elif path == "/api/roarm/usb":
            self._handle(usb_status)
        else:
            super().do_GET()

    def translate_path(self, path: str) -> str:
        phrase = PHRASE_PATHS.get(path.split("?", 1)[0])
        if phrase:
            clip = self._dashboard.phrase_path(phrase)
            if clip.is_file():
                return str(clip)
        return super().translate_path(path)

    def end_headers(self) -> None:
        if getattr(self, "path", "").split("?", 1)[0] in PHRASE_PATHS:
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_PUT(self) -> None:
        self._command({"/api/settings": self._dashboard.set_settings})

    def do_POST(self) -> None:
        self._command({
            "/api/timer": self._dashboard.timer_command,
            "/api/observation": self._dashboard.observe,
            "/api/companion": self._dashboard.report_companion,
            "/api/preview": self._dashboard.preview_phrase,
            "/api/preview/play": self._dashboard.play_preview,
            "/api/preview/stop": self._dashboard.stop_preview,
        })

    def list_directory(self, path):
        self.send_error(404)

    def log_message(self, *args) -> None:
        pass  # sonst eine Zeile je Anfrage, mehrere je Sekunde

    def _week(self) -> int:
        """Der Parameter week der Anfrage; ohne ihn die laufende Woche."""
        values = parse_qs(urlsplit(self.path).query, keep_blank_values=True).get("week", ["0"])
        try:
            return int(values[-1])
        except ValueError:
            raise ValueError("week must be a whole number.") from None

    def _command(self, actions: dict) -> None:
        action = actions.get(self.path.split("?", 1)[0])
        if action is None:
            self.send_error(404)
            return
        length = self.headers.get("Content-Length", "0")
        if not length.isdigit() or int(length) > MAX_PAYLOAD:
            self.send_error(413)
            return
        body = self.rfile.read(int(length))
        self._handle(lambda: action(json.loads(body, parse_constant=_reject_constant),
                                    int(time.time())))

    def _handle(self, action) -> None:
        try:
            result = action()
            if isinstance(result, bytes):
                self._respond(result, "audio/wav", 200)
            else:
                self._json(result)
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._json({"error": "Expected a valid JSON request body."}, 400)
        except ValueError as error:
            self._json({"error": str(error)}, 400)
        except Conflict as error:
            self._json({"error": str(error)}, 409)
        except Exception as error:
            print(f"Dashboard request failed: {error}", file=sys.stderr, flush=True)
            self._json({"error": "Clio could not complete this request."}, 500)

    def _json(self, data: dict, status: int = 200) -> None:
        self._respond(json.dumps(data).encode(), "application/json; charset=utf-8", status)

    def _respond(self, body: bytes, content_type: str, status: int) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            self.close_connection = True  # der Client wartet nicht mehr
