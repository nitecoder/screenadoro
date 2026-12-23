#!/usr/bin/env python3
"""LAN-only authenticated Screenpeek service; retains desktop portal consent."""
import argparse
import asyncio
from collections import deque
import getpass
import hashlib
import hmac
import ipaddress
import json
import logging
from http.cookies import SimpleCookie, CookieError
import os
from pathlib import Path
import secrets
import selectors
import re
import subprocess
import time
from web_ui import LOGIN, VIEWER, STYLE, LOGIN_JS, VIEWER_JS

CONFIG = Path("/etc/screenpeek/control.json")
CERT = "/etc/screenpeek/server.crt"
KEY = "/etc/screenpeek/server.key"
CAPTURE = ["/usr/bin/sudo", "-n", "-H", "-u", "ulocal", "/usr/local/bin/screenpeek-capture"]
MAX_JPEG = 20 * 1024 * 1024
LOG = logging.getLogger("screenpeek")

def digest(password, salt):
    return hashlib.scrypt(password, salt=salt, n=2**17, r=8, p=1,
                          maxmem=256 * 1024 * 1024, dklen=32)

def make_password():
    first = getpass.getpass("Screenpeek password (minimum 16 characters): ")
    second = getpass.getpass("Confirm: ")
    if first != second or len(first) < 16 or len(first.encode()) > 256:
        raise SystemExit("Passwords must match, be at least 16 characters and at most 256 UTF-8 bytes.")
    salt = secrets.token_bytes(16)
    return {"salt": salt.hex(), "hash": digest(first.encode(), salt).hex()}

def init_config(path, bind, port, capture_user="ulocal"):
    ip = ipaddress.ip_address(bind)
    if ip.is_unspecified or ip.is_multicast:
        raise SystemExit("Use an explicit LAN address or loopback, not a wildcard.")
    if not 1 <= port <= 65535:
        raise SystemExit("Invalid port.")
    validate_user(capture_user)
    data = {"bind": bind, "port": port, "capture_user": capture_user, "password": make_password()}
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    print(f"Created {path}. Set group ownership and read permissions before starting service.")

def check_password(password, record):
    if not isinstance(password, str):
        return False
    try:
        raw = password.encode("utf-8")
        if not 1 <= len(raw) <= 256:
            return False
        return hmac.compare_digest(digest(raw, bytes.fromhex(record["salt"])),
                                   bytes.fromhex(record["hash"]))
    except (ValueError, UnicodeError):
        return False

def validate_user(user):
    if not re.fullmatch(r"[a-z_][a-z0-9_-]*", user) or user == "root":
        raise ValueError("Invalid non-root capture account")
    return user


CAPTURE_TIMEOUT = 125
MAX_STDERR = 64 * 1024


def run_capture():
    """Drain both pipes concurrently under a shared deadline and size limits."""
    deadline = time.monotonic() + CAPTURE_TIMEOUT
    image, errors = bytearray(), bytearray()
    with subprocess.Popen(CAPTURE, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as proc, selectors.DefaultSelector() as pipes:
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
    # Fixed command; all permission checks and the visible notification remain in Screenpeek.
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
        if any(x in err for x in [b"locked", b"no_session", b"no_eligible_session", b"session_changed"]):
            return 409, b"No active unlocked desktop"
        if any(x in err for x in [b"not_enrolled", b"authorization", b"capture_denied"]):
            return 403, b"Screen capture authorization required"
        return 503, b"Screenshot capture failed"
    data = result.stdout
    if len(data) > MAX_JPEG or not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
        return 502, b"Invalid screenshot"
    return 200, data

COOKIE = "__Host-screenpeek"
IDLE_SECONDS = 20 * 60
SESSION_SECONDS = 2 * 60 * 60
MAX_SESSIONS = 8

class App:
    def __init__(self, record):
        self.record = record
        self.requests = deque()
        self.failures = deque()
        self.capture_lock = asyncio.Lock()
        self.auth_lock = asyncio.Lock()
        self.sessions = {}

    async def reply(self, send, code, body, content_type=b"text/plain; charset=utf-8", extra=()):
        headers = [(b"content-type", content_type),
            (b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff"),
            (b"content-length", str(len(body)).encode()),
            (b"referrer-policy", b"no-referrer"),
            (b"x-frame-options", b"DENY"),
            (b"content-security-policy", b"default-src 'none'; script-src 'self'; style-src 'self'; img-src blob:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")]
        headers.extend(extra)
        if code == 429:
            headers.append((b"retry-after", b"60"))
        await send({"type": "http.response.start", "status": code, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    def prune(self):
        now = time.monotonic()
        for key, s in list(self.sessions.items()):
            if now - s[0] >= SESSION_SECONDS or now - s[1] >= IDLE_SECONDS:
                del self.sessions[key]

    def session(self, headers, touch=False):
        self.prune()
        try:
            cookies = SimpleCookie()
            for k, v in headers:
                if k == b"cookie": cookies.load(v.decode("ascii"))
            token = cookies[COOKIE].value
            if len(token) != 43: return None
            key = hashlib.sha256(token.encode("ascii")).digest()
        except (KeyError, UnicodeError, CookieError):
            return None
        session = self.sessions.get(key)
        if session is None: return None
        if touch: session[1] = time.monotonic()
        return key

    @staticmethod
    def new_cookie(token):
        return (b"set-cookie", f"{COOKIE}={token}; Path=/; Secure; HttpOnly; SameSite=Strict".encode())

    @staticmethod
    def expired_cookie():
        return (b"set-cookie", f"{COOKIE}=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0".encode())

    @staticmethod
    def same_origin(headers):
        # A non-simple header plus no CORS permission blocks cross-origin browser POSTs.
        if [v for k,v in headers if k == b"x-screenpeek-request"] != [b"1"]: return False
        origins = [v for k,v in headers if k == b"origin"]
        hosts = [v for k,v in headers if k == b"host"]
        if origins and (len(origins) != 1 or len(hosts) != 1 or origins[0] != b"https://" + hosts[0]):
            return False
        if any(v not in (b"same-origin", b"none") for k,v in headers if k == b"sec-fetch-site"):
            return False
        return True

    async def login(self, h, receive, send):
        if [v for k,v in h if k == b"content-type"] != [b"application/json"]:
            return await self.reply(send, 400, b"JSON required")
        raw = bytearray()
        deadline = time.monotonic() + 8
        while True:
            try: packet = await asyncio.wait_for(receive(), timeout=max(0, min(5, deadline-time.monotonic())))
            except asyncio.TimeoutError: return await self.reply(send, 408, b"Request timed out")
            if packet["type"] != "http.request": return
            raw.extend(packet.get("body", b""))
            if len(raw) > 2048: return await self.reply(send, 413, b"Request too large")
            if not packet.get("more_body"): break
        try:
            password = json.loads(raw)["password"]
        except (ValueError, KeyError, TypeError):
            return await self.reply(send, 400, b"Invalid request")
        async with self.auth_lock:
            now = time.monotonic()
            for q in (self.requests, self.failures):
                while q and q[0] < now - 60: q.popleft()
            if len(self.requests) >= 30 or len(self.failures) >= 5:
                return await self.reply(send, 429, b"Too many attempts; retry in a minute")
            self.requests.append(now)
            valid = await asyncio.to_thread(check_password, password, self.record)
            if not valid:
                self.failures.append(time.monotonic())
                return await self.reply(send, 401, b"Incorrect password")
            self.prune()
            old = self.session(h)
            if old is not None: self.sessions.pop(old, None)
            while len(self.sessions) >= MAX_SESSIONS: self.sessions.pop(next(iter(self.sessions)))
            token = secrets.token_urlsafe(32)
            now = time.monotonic()
            self.sessions[hashlib.sha256(token.encode()).digest()] = [now, now, 0.0]
        return await self.reply(send, 200, b"Signed in", extra=(self.new_cookie(token),))

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http": return
        if scope.get("scheme") != "https":
            return await self.reply(send, 400, b"HTTPS required")
        path, method, h = scope["path"], scope["method"], scope["headers"]
        if scope.get("query_string"):
            return await self.reply(send, 404, b"Not found")
        if method == "GET":
            if path in ("/", "/view"):
                body = VIEWER if self.session(h, touch=True) else LOGIN
                return await self.reply(send, 200, body, b"text/html; charset=utf-8")
            assets = {"/style.css": (STYLE, b"text/css; charset=utf-8"),
                      "/login.js": (LOGIN_JS, b"application/javascript; charset=utf-8"),
                      "/viewer.js": (VIEWER_JS, b"application/javascript; charset=utf-8")}
            if path in assets:
                body, ctype = assets[path]
                return await self.reply(send, 200, body, ctype)
        if path not in ("/v1/login", "/v1/screenshot", "/v1/logout"):
            return await self.reply(send, 404, b"Not found")
        if method != "POST": return await self.reply(send, 405, b"POST required")
        if not self.same_origin(h): return await self.reply(send, 403, b"Same-origin request required")
        if path == "/v1/login": return await self.login(h, receive, send)
        if any(k == b"transfer-encoding" or (k == b"content-length" and v != b"0") for k,v in h):
            return await self.reply(send, 400, b"Request body not supported")
        key = self.session(h, touch=True)
        if path == "/v1/logout":
            if key is not None: self.sessions.pop(key, None)
            return await self.reply(send, 200, b"Signed out", extra=(self.expired_cookie(),))
        if key is None:
            return await self.reply(send, 401, b"Session expired; sign in again", extra=(self.expired_cookie(),))
        if self.capture_lock.locked():
            return await self.reply(send, 409, b"Another screenshot is in progress")
        if time.monotonic() - self.sessions[key][2] < 5:
            return await self.reply(send, 429, b"Wait five seconds between screenshots")
        self.sessions[key][2] = time.monotonic()
        async with self.capture_lock:
            status, data = await asyncio.to_thread(capture_image)
        # Do not transmit a screenshot if the session ended while capture was running.
        if self.session(h) != key: return await self.reply(send, 401, b"Session ended")
        LOG.info("Capture request result: %s", status)
        return await self.reply(send, status, data, b"image/jpeg" if status == 200 else b"text/plain; charset=utf-8")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--init", action="store_true", help="Create new config; refuses overwrite")
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18443)
    parser.add_argument("--capture-user", default="ulocal")
    args = parser.parse_args()
    if args.init:
        init_config(args.config, args.bind, args.port, args.capture_user)
        return
    if os.geteuid() == 0:
        raise SystemExit("Run daemon as the dedicated non-root service account.")
    cfg = json.loads(args.config.read_text())
    address = ipaddress.ip_address(cfg["bind"])
    if address.is_unspecified or address.is_multicast:
        raise SystemExit("Wildcard or multicast bind not allowed.")
    global CAPTURE
    user = validate_user(cfg.get("capture_user", "ulocal"))
    CAPTURE = ["/usr/bin/sudo", "-n", "-H", "-u", user, "/usr/local/bin/screenpeek-capture"]
    logging.basicConfig(level=logging.INFO)
    import uvicorn
    import ssl
    uvicorn.run(App(cfg["password"]), host=cfg["bind"], port=int(cfg["port"]),
        ssl_certfile=CERT, ssl_keyfile=KEY, ssl_version=ssl.PROTOCOL_TLS_SERVER,
        proxy_headers=False, access_log=False, server_header=False,
        limit_concurrency=8, timeout_keep_alive=3, lifespan="off", ws="none")

if __name__ == "__main__":
    main()
