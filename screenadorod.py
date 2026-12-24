"""LAN-only authenticated Screenadoro service; retains desktop portal consent."""

import argparse
import asyncio
import hashlib
import hmac
import json
import logging
import math
import os
import secrets
import selectors
import subprocess
import time
from collections import deque
from dataclasses import dataclass, field
from http.cookies import CookieError, SimpleCookie
from pathlib import Path

from settings import CONFIG, digest, load_config

CAPTURE = ["/usr/bin/sudo", "-n", "-H", "/usr/local/bin/screenadoro-capture"]
MAX_JPEG = 20 * 1024 * 1024
LOG = logging.getLogger("screenadoro")


def check_password(password, record):
    if not isinstance(password, str):
        return False
    try:
        raw = password.encode("utf-8")
        if not 1 <= len(raw) <= 256:
            return False
        return hmac.compare_digest(
            digest(raw, bytes.fromhex(record["salt"])), bytes.fromhex(record["hash"])
        )
    except (ValueError, UnicodeError):
        return False


CAPTURE_TIMEOUT = 135
MESSAGE_START_TIMEOUT = 22
MAX_STDERR = 64 * 1024


def run_capture():
    """Drain both pipes concurrently under a shared deadline and size limits."""
    deadline = time.monotonic() + CAPTURE_TIMEOUT
    image, errors = bytearray(), bytearray()
    with (
        subprocess.Popen(
            CAPTURE, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        ) as proc,
        selectors.DefaultSelector() as pipes,
    ):
        try:
            pipes.register(proc.stdout, selectors.EVENT_READ, (image, MAX_JPEG))
            pipes.register(proc.stderr, selectors.EVENT_READ, (errors, MAX_STDERR))
            while pipes.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(CAPTURE, CAPTURE_TIMEOUT)
                for key, _ in pipes.select(remaining):
                    buf, limit = key.data
                    chunk = os.read(key.fd, min(65536, limit - len(buf) + 1))
                    if not chunk:
                        pipes.unregister(key.fileobj)
                    elif len(buf) + len(chunk) > limit:
                        raise OverflowError("capture output limit")
                    else:
                        buf.extend(chunk)
            code = proc.wait(timeout=max(0, deadline - time.monotonic()))
            return subprocess.CompletedProcess(CAPTURE, code, bytes(image), bytes(errors))
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()


def capture_image():
    # Fixed command; all permission checks and the visible notification remain in Screenadoro.
    try:
        result = run_capture()
    except OverflowError:
        return 502, b"Capture output too large"
    except subprocess.TimeoutExpired:
        return 504, b"Capture timed out"
    except OSError:
        return 503, b"Capture service unavailable"
    if result.returncode in (124, 137):
        return 504, b"Capture timed out"
    if result.returncode:
        err = result.stderr.lower()
        if any(
            x in err for x in [b"locked", b"no_session", b"no_eligible_session", b"session_changed"]
        ):
            return 409, b"No active unlocked desktop"
        if any(x in err for x in [b"not_enrolled", b"authorization", b"capture_denied"]):
            return 403, b"Screen capture authorization required"
        return 503, b"Screenshot capture failed"
    data = result.stdout
    if len(data) > MAX_JPEG or not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
        return 502, b"Invalid screenshot"
    return 200, data


async def deliver_message(mode, text, receipts, identifier, started):
    """Return on desktop acceptance, then record only an explicit button click as an ack."""
    proc = None
    try:
        proc = await asyncio.create_subprocess_exec(
            *CAPTURE,
            "message",
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            limit=256,
        )
        proc.stdin.write(json.dumps({"mode": mode, "text": text}, ensure_ascii=False).encode())
        await proc.stdin.drain()
        proc.stdin.close()
        line = await asyncio.wait_for(proc.stdout.readline(), MESSAGE_START_TIMEOUT)
        if line.strip() != b"sent":
            started.set_result(
                (409, b"Message unavailable. Check the unlocked desktop and helper.")
            )
            return
        started.set_result((200, b""))
        if mode != "gentle":
            line = await asyncio.wait_for(proc.stdout.readline(), 96)
            state = {b"ack": "ack", b"closed": "closed"}.get(line.strip(), "unknown")
            receipts.append({"id": identifier, "state": state, "at": int(time.time() * 1000)})
    except (OSError, TimeoutError, ValueError):
        if started.done():
            receipts.append({"id": identifier, "state": "unknown", "at": int(time.time() * 1000)})
    finally:
        if not started.done():
            started.set_result((503, b"Could not confirm delivery."))
        if proc and proc.returncode is None:
            try:
                await asyncio.wait_for(proc.wait(), 2)
            except TimeoutError:
                try:
                    proc.terminate()
                    await asyncio.wait_for(proc.wait(), 2)
                except TimeoutError:
                    proc.kill()
                except ProcessLookupError:
                    pass
                # A helper can leave a descendant holding its stdout open.
                try:
                    await asyncio.wait_for(proc.wait(), 2)
                except TimeoutError:
                    LOG.warning("Message helper did not close its pipes")


WEB = Path(__file__).with_name("web")
LOGIN = (WEB / "login.html").read_bytes()
VIEWER = (WEB / "viewer.html").read_bytes()
ASSETS = {
    "/" + name: ((WEB / name).read_bytes(), content_type)
    for name, content_type in (
        ("style.css", b"text/css; charset=utf-8"),
        ("login.js", b"application/javascript; charset=utf-8"),
        ("viewer.js", b"application/javascript; charset=utf-8"),
        ("history.js", b"application/javascript; charset=utf-8"),
        ("timeline.js", b"application/javascript; charset=utf-8"),
    )
}
COOKIE = "__Host-screenadoro"
COOKIE_FLAGS = "Path=/; Secure; HttpOnly; SameSite=Strict"
IDLE_SECONDS = 20 * 60
SESSION_SECONDS = 2 * 60 * 60
MAX_SESSIONS = 8


@dataclass
class Session:
    created: float
    last_seen: float
    receipts: deque = field(default_factory=lambda: deque(maxlen=32))
    last_capture: float = float("-inf")


class LoginThrottle:
    """Called under auth_lock. Use the TCP peer, never client-supplied headers."""

    def __init__(self):
        self.peers = {}
        self.tokens = 5
        self.updated = time.monotonic()

    def retry_after(self, peer):
        now = time.monotonic()
        count, last = self.peers.get(peer, (0, 0))
        if count >= 2:
            delay = min(30, 2 ** (count - 1))
            if now < last + delay:
                return math.ceil(last + delay - now)

        # Across all addresses, allow a small burst then one check every two
        # seconds. Rejected requests never extend the wait.
        self.tokens = min(5, self.tokens + (now - self.updated) / 2)
        self.updated = now
        if self.tokens < 1:
            return math.ceil((1 - self.tokens) * 2)
        self.tokens -= 1
        return 0

    def record(self, peer, valid):
        now = time.monotonic()
        # The shared rate limits this five-minute window to at most 155 entries.
        self.peers = {ip: state for ip, state in self.peers.items() if now - state[1] < 300}
        count, _ = self.peers.pop(peer, (0, 0))
        if not valid:
            self.peers[peer] = (min(6, count + 1), now)


class App:
    def __init__(self, record, history_key):
        if len(history_key) != 32:
            raise ValueError("Invalid timeline key")
        self.history_key = history_key
        self.record = record
        self.throttle = LoginThrottle()
        self.capture_lock = asyncio.Lock()
        self.auth_lock = asyncio.Lock()
        self.sessions = {}
        self.message_task = None
        self.last_message = float("-inf")

    async def reply(self, send, code, body, content_type=b"text/plain; charset=utf-8", extra=()):
        headers = [
            (b"content-type", content_type),
            (b"cache-control", b"no-store"),
            (b"x-content-type-options", b"nosniff"),
            (b"content-length", str(len(body)).encode()),
            (b"referrer-policy", b"no-referrer"),
            (b"x-frame-options", b"DENY"),
            (
                b"content-security-policy",
                b"default-src 'none'; script-src 'self'; style-src 'self'; img-src blob:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
            ),
        ]
        headers.extend(extra)
        await send({"type": "http.response.start", "status": code, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    def prune(self):
        now = time.monotonic()
        for key, s in list(self.sessions.items()):
            if now - s.created >= SESSION_SECONDS or now - s.last_seen >= IDLE_SECONDS:
                del self.sessions[key]

    def session(self, headers, touch=False):
        self.prune()
        try:
            cookies = SimpleCookie()
            for k, v in headers:
                if k == b"cookie":
                    cookies.load(v.decode("ascii"))
            token = cookies[COOKIE].value
            if len(token) != 43:
                return None
            key = hashlib.sha256(token.encode("ascii")).digest()
        except (KeyError, UnicodeError, CookieError):
            return None
        session = self.sessions.get(key)
        if session is None:
            return None
        if touch:
            session.last_seen = time.monotonic()
        return key

    @staticmethod
    def new_cookie(token):
        return (b"set-cookie", f"{COOKIE}={token}; {COOKIE_FLAGS}".encode())

    @staticmethod
    def expired_cookie():
        return (b"set-cookie", f"{COOKIE}=; {COOKIE_FLAGS}; Max-Age=0".encode())

    @staticmethod
    def same_origin(headers):
        # A non-simple header plus no CORS permission blocks cross-origin browser POSTs.
        if [v for k, v in headers if k == b"x-screenadoro-request"] != [b"1"]:
            return False
        origins = [v for k, v in headers if k == b"origin"]
        hosts = [v for k, v in headers if k == b"host"]
        if origins and (
            len(origins) != 1 or len(hosts) != 1 or origins[0] != b"https://" + hosts[0]
        ):
            return False
        return all(v in (b"same-origin", b"none") for k, v in headers if k == b"sec-fetch-site")

    async def read_json(self, h, receive, send):
        if [v for k, v in h if k == b"content-type"] != [b"application/json"]:
            return await self.reply(send, 400, b"JSON required")
        raw = bytearray()
        deadline = time.monotonic() + 8
        while True:
            try:
                packet = await asyncio.wait_for(
                    receive(), timeout=max(0, min(5, deadline - time.monotonic()))
                )
            except TimeoutError:
                return await self.reply(send, 408, b"Request timed out")
            if packet["type"] != "http.request":
                return
            raw.extend(packet.get("body", b""))
            if len(raw) > 2048:
                return await self.reply(send, 413, b"Request too large")
            if not packet.get("more_body"):
                break
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            data = None
        if not isinstance(data, dict):
            return await self.reply(send, 400, b"Invalid request")
        return data

    async def message(self, key, headers, receive, send):
        data = await self.read_json(headers, receive, send)
        if data is None:
            return
        mode, text = data.get("mode"), data.get("text")
        if (
            mode not in ("gentle", "important", "shark")
            or not isinstance(text, str)
            or not text.strip()
            or not text.isprintable()
            or len(text) > 300
        ):
            return await self.reply(send, 400, b"Use 1 to 300 characters of plain text.")
        if self.session(headers) != key:
            return await self.reply(send, 401, b"Session ended")
        if self.message_task and not self.message_task.done():
            return await self.reply(send, 409, b"A message is still open on the desktop.")
        if time.monotonic() - self.last_message < 5:
            return await self.reply(send, 429, b"Wait five seconds between messages.")

        self.last_message = time.monotonic()
        # Retain only short-lived receipts in this login session. Text stays out of logs.
        receipts = self.sessions[key].receipts
        identifier = secrets.token_urlsafe(16)
        started = asyncio.get_running_loop().create_future()
        self.message_task = asyncio.create_task(
            deliver_message(mode, text.strip(), receipts, identifier, started)
        )
        status, detail = await asyncio.shield(started)
        if self.session(headers) != key:
            return await self.reply(send, 401, b"Session ended")
        if status != 200:
            return await self.reply(send, status, detail)
        return await self.reply(send, 200, identifier.encode())

    async def login(self, peer, h, receive, send):
        data = await self.read_json(h, receive, send)
        if data is None:
            return
        if "password" not in data:
            return await self.reply(send, 400, b"Invalid request")
        password = data["password"]
        async with self.auth_lock:
            wait = self.throttle.retry_after(peer)
            if wait:
                return await self.reply(
                    send,
                    429,
                    f"Retry in {wait} seconds.".encode(),
                    extra=((b"retry-after", str(wait).encode()),),
                )
            valid = await asyncio.to_thread(check_password, password, self.record)
            self.throttle.record(peer, valid)
            if not valid:
                return await self.reply(send, 401, b"Incorrect password")
            old = self.session(h)
            if old is not None:
                self.sessions.pop(old, None)
            while len(self.sessions) >= MAX_SESSIONS:
                self.sessions.pop(next(iter(self.sessions)))
            token = secrets.token_urlsafe(32)
            now = time.monotonic()
            self.sessions[hashlib.sha256(token.encode()).digest()] = Session(now, now)
        return await self.reply(send, 200, b"Signed in", extra=(self.new_cookie(token),))

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return
        if scope.get("scheme") != "https":
            return await self.reply(send, 400, b"HTTPS required")
        path, method, h = scope["path"], scope["method"], scope["headers"]
        if scope.get("query_string"):
            return await self.reply(send, 404, b"Not found")
        if method == "GET":
            if path in ("/", "/view"):
                body = VIEWER if self.session(h, touch=True) else LOGIN
                return await self.reply(send, 200, body, b"text/html; charset=utf-8")
            if path in ASSETS:
                body, ctype = ASSETS[path]
                return await self.reply(send, 200, body, ctype)
        if path not in (
            "/v1/login",
            "/v1/screenshot",
            "/v1/logout",
            "/v1/message",
            "/v1/receipts",
            "/v1/session",
            "/v1/history-key",
        ):
            return await self.reply(send, 404, b"Not found")
        if method != "POST":
            return await self.reply(send, 405, b"POST required")
        if not self.same_origin(h):
            return await self.reply(send, 403, b"Same-origin request required")
        if path == "/v1/login":
            peer = scope.get("client") or ("unknown", 0)
            return await self.login(peer[0], h, receive, send)
        if path != "/v1/message" and any(
            k == b"transfer-encoding" or (k == b"content-length" and v != b"0") for k, v in h
        ):
            return await self.reply(send, 400, b"Request body not supported")
        key = self.session(h, touch=path in ("/v1/message", "/v1/screenshot"))
        if path == "/v1/logout":
            if key is not None:
                self.sessions.pop(key, None)
            return await self.reply(send, 200, b"Signed out", extra=(self.expired_cookie(),))
        if key is None:
            return await self.reply(send, 401, b"Session expired; sign in again")
        if path == "/v1/history-key":
            return await self.reply(send, 200, self.history_key, b"application/octet-stream")
        if path == "/v1/session":
            session = self.sessions[key]
            expires = min(session.created + SESSION_SECONDS, session.last_seen + IDLE_SECONDS)
            remaining = max(1, math.ceil(expires - time.monotonic()))
            return await self.reply(send, 200, str(remaining).encode())
        if path == "/v1/message":
            return await self.message(key, h, receive, send)
        if path == "/v1/receipts":
            body = json.dumps(list(self.sessions[key].receipts)).encode()
            return await self.reply(send, 200, body, b"application/json")
        return await self.screenshot(key, h, send)

    async def screenshot(self, key, headers, send):
        if self.capture_lock.locked():
            return await self.reply(send, 409, b"Another screenshot is in progress")
        if time.monotonic() - self.sessions[key].last_capture < 5:
            return await self.reply(
                send, 429, b"Wait five seconds between screenshots", extra=((b"retry-after", b"5"),)
            )
        self.sessions[key].last_capture = time.monotonic()
        async with self.capture_lock:
            status, data = await asyncio.to_thread(capture_image)
        # Do not transmit a screenshot if the session ended while capture was running.
        if self.session(headers) != key:
            return await self.reply(send, 401, b"Session ended")
        LOG.info("Capture request result: %s", status)
        return await self.reply(
            send, status, data, b"image/jpeg" if status == 200 else b"text/plain; charset=utf-8"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG)
    args = parser.parse_args()
    if os.geteuid() == 0:
        raise SystemExit("Run daemon as the dedicated non-root service account.")
    cfg = load_config(args.config)
    logging.basicConfig(level=logging.INFO)
    import uvicorn

    uvicorn.run(
        App(cfg["password"], args.config.with_name("timeline.key").read_bytes()),
        host=cfg["bind"],
        port=cfg["port"],
        ssl_certfile=str(args.config.with_name("server.crt")),
        ssl_keyfile=str(args.config.with_name("server.key")),
        proxy_headers=False,
        access_log=False,
        server_header=False,
        limit_concurrency=8,
        timeout_keep_alive=3,
        lifespan="off",
        ws="none",
    )


if __name__ == "__main__":
    main()
