"""Small web server for the dashboard page. Standard library only: the car's Wi-Fi has no
internet, so nothing can be downloaded when it runs."""
from __future__ import annotations

import hmac
import json
import os
import shutil
import socket
import socketserver
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import cv2

from src.web.board import TRACKS, start_picture
from src.web.session import CarSession, Refused
from src.web.video import VIEWS

PAGE = Path(__file__).parent / "static" / "page.html"
OLD_ADDRESS = PAGE.with_name("old_address.html")
FONTS = {file.stem: file for file in PAGE.parent.glob("fonts/*.woff2")}
MAX_BODY_BYTES = 10_000
CLIENT_TIMEOUT_S = 10.0
VIDEO_BUFFER_BYTES = 64 * 1024  # small, so a slow phone sees few old pictures
INSIDE_THIS_COMPUTER = ("127.", "192.168.56.")  # the second is VirtualBox: no phone gets there


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows "reuse" would let two dashboards share one port and drive the same car.
    allow_reuse_address = os.name != "nt"

    def __init__(self, session: CarSession, host: str, port: int, token: str) -> None:
        self.session, self.token = session, token
        self.phones = host == "0.0.0.0"  # other devices on the network may open the page
        super().__init__((host, port), Handler)

    def server_bind(self) -> None:
        # HTTPServer looks up the computer's name here, which is slow without internet.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def phone_addresses(self) -> list[str]:
        return lan_addresses() if self.phones else []

    def handle_error(self, request: object, client_address: object) -> None:
        """A page that was closed in the middle of an answer is not worth a message."""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = CLIENT_TIMEOUT_S
    disable_nagle_algorithm = True
    server: DashboardServer

    def do_GET(self) -> None:  # noqa: N802 (standard library naming)
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        if not self._is_allowed(query):
            if url.path == "/":  # a person looks at this one
                return self._send(403, "text/html; charset=utf-8", OLD_ADDRESS.read_bytes())
            return self._send_json(403, {"error": "forbidden"})
        parts = url.path.split("/")
        if url.path == "/":
            return self._send(200, "text/html; charset=utf-8", PAGE.read_bytes())
        if url.path == "/video":
            return self._send_video(query.get("view", ["overlay"])[0])
        if url.path == "/runs":
            return self._send_json(200, self.server.session.runs())
        if len(parts) == 4 and parts[1] == "runs":
            return self._send_file(self.server.session.find_file(unquote(parts[2]),
                                                                 unquote(parts[3])))
        name = query.get("name", [""])[0]
        if url.path == "/track" and name in TRACKS:
            return self._send(200, "image/jpeg", start_picture(name))
        if url.path == "/font" and name in FONTS:
            return self._send(200, "font/woff2", FONTS[name].read_bytes())
        if url.path == "/phones":
            return self._send_json(200, self.server.phone_addresses())
        if url.path == "/code" and name in self.server.phone_addresses():
            return self._send(200, "image/png", scan_code(
                f"http://{name}:{self.server.server_port}/?token={self.server.token}"))
        if url.path == "/picture":
            return self._send_picture(*(query.get(key, [""])[0] for key in ("run", "file", "at")))
        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        url = urlsplit(self.path)
        # Another web site open in the same browser could post here, but not with our Origin.
        same_site = self.headers.get("Origin") == f"http://{self.headers.get('Host')}"
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or int(length) > MAX_BODY_BYTES:
            self.close_connection = True
            return self._send_json(413, {"error": "too_big"})
        body = self.rfile.read(int(length))
        if not self._is_allowed(parse_qs(url.query)) or not same_site:
            return self._send_json(403, {"error": "forbidden"})
        if self.headers.get_content_type() != "application/json":
            return self._send_json(415, {"error": "not_json"})
        name = url.path.removeprefix("/api/")
        if url.path != f"/api/{name}" or name not in ACTIONS:
            return self._send_json(404, {"error": "not_found"})
        try:
            data = json.loads(body)
            page = data["page"]
            if not isinstance(page, str) or not 0 < len(page) <= 40:
                raise ValueError("page")
            ACTIONS[name](self.server.session, page, data)
        except Refused as problem:
            return self._send_json(409, {"error": str(problem)})
        except (ValueError, KeyError, TypeError, OverflowError):
            return self._send_json(400, {"error": "bad_request"})
        self._send_json(200, self.server.session.state(page))

    def _is_allowed(self, query: dict[str, list[str]]) -> bool:
        """The right token, and a Host that is really this computer's address."""
        token = query.get("token", [""])[0]
        address, port = self.connection.getsockname()[:2]
        return hmac.compare_digest(token.encode(), self.server.token.encode()) \
            and self.headers.get("Host") in (f"{address}:{port}", f"localhost:{port}")

    def _send_json(self, status: int, data: object) -> None:
        self._send(status, "application/json", json.dumps(data).encode())

    def _send(self, status: int, kind: str, body: bytes) -> None:
        self._send_head(status, kind, {"Content-Length": str(len(body))})
        self.wfile.write(body)

    def _send_head(self, status: int, kind: str, extra: dict[str, str]) -> None:
        self.send_response(status)
        for name, value in {"Content-Type": kind, "Cache-Control": "no-store",
                            "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
                            "Referrer-Policy": "same-origin", **extra}.items():
            self.send_header(name, value)
        self.end_headers()

    def _send_file(self, path: Path | None) -> None:
        if path is None:
            return self._send_json(404, {"error": "not_found"})
        with open(path, "rb") as file:
            self._send_head(200, "application/octet-stream", {
                "Content-Length": str(os.fstat(file.fileno()).st_size),
                "Content-Disposition": f'attachment; filename="{path.parent.name}-{path.name}"'})
            shutil.copyfileobj(file, self.wfile)

    def _send_picture(self, run: str, file: str, at: str) -> None:
        """One moment of a saved drive. The page asks again and again, and that is the film."""
        try:
            jpeg = self.server.session.picture(run, file, float(at))
        except Refused as problem:
            return self._send_json(409, {"error": str(problem)})
        except ValueError:
            return self._send_json(400, {"error": "bad_request"})
        if jpeg is None:
            return self._send_json(404, {"error": "not_found"})
        self._send(200, "image/jpeg", jpeg)

    def _send_video(self, view: str) -> None:
        """Pictures one after the other, always the newest one."""
        feed = self.server.session.feed
        self.close_connection = True
        if view not in VIEWS or not feed.live or view == "board" and feed.board is None:
            return self._send_json(404, {"error": "no_video"})
        self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, VIDEO_BUFFER_BYTES)
        self._send_head(200, "multipart/x-mixed-replace; boundary=picture",
                        {"Connection": "close"})
        self.wfile.write(b"--picture\r\n")
        number = 0
        while feed.live:
            if (news := feed.next_jpeg(view, number, 1.0)) is None:
                continue
            number, jpeg = news
            # The separator goes right after the picture: browsers show it only then.
            self.wfile.write(b"Content-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n"
                             % len(jpeg) + jpeg + b"\r\n--picture\r\n")

    def log_message(self, *_: object) -> None:
        """The page asks for news many times a second, so requests are not printed."""


# Every action the page may ask for. Names that are not here do not exist.
ACTIONS: dict[str, Callable[[CarSession, str, dict], None]] = {
    "connect": lambda session, page, data: session.connect(data["source"],
                                                           data.get("track", TRACKS[0])),
    "disconnect": lambda session, page, data: session.disconnect(),
    "choose": lambda session, page, data: session.choose(data["mode"], data["limit"]),
    "go": lambda session, page, data: session.go(page, int(data["seq"])),
    "stop": lambda session, page, data: session.stop(page, int(data["seq"])),
    "hold": lambda session, page, data: session.hold(page, int(data["seq"]), data["wheel"],
                                                     data["gas"]),
    "beat": lambda session, page, data: session.beat(page, data["driving"] is True),
    "lap": lambda session, page, data: session.lap(),
    "tool": lambda session, page, data: session.tool(page, data["name"]),
    "answer": lambda session, page, data: session.answer(data["id"], data["answer"]),
}


def scan_code(text: str) -> bytes:
    """A QR code as a PNG. The white edge is part of it: a camera finds the code by its edge."""
    code = cv2.resize(cv2.QRCodeEncoder_create().encode(text), None, fx=8, fy=8,
                      interpolation=cv2.INTER_NEAREST)
    code = cv2.copyMakeBorder(code, 32, 32, 32, 32, cv2.BORDER_CONSTANT, value=255)
    return cv2.imencode(".png", code)[1].tobytes()


def lan_addresses(car_ip: str = "172.16.11.1") -> list[str]:
    """Where a phone can find this computer. The address that reaches the car comes first."""
    found = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect((car_ip, 9))  # sends nothing, only picks the network card
            found.append(probe.getsockname()[0])
        except OSError:
            pass
    try:
        found += [info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None,
                                                            socket.AF_INET)]
    except OSError:
        pass
    return [a for a in dict.fromkeys(found) if not a.startswith(INSIDE_THIS_COMPUTER)]
