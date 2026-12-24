"""Network-independent application tests. No desktop capture is performed."""

import asyncio
import json
import secrets
import time
from unittest.mock import patch

import screenadorod as d


async def call(
    app, path, method="GET", cookie=None, data=None, scheme="https", origin=None, marker=True, peer="127.0.0.1"
):
    events = []

    async def send(event):
        events.append(event)

    async def receive():
        return {"type": "http.request", "body": json.dumps(data).encode(), "more_body": False}

    h = [(b"host", b"cachy:18443")]
    if marker:
        h.append((b"x-screenadoro-request", b"1"))
    if cookie:
        h.append((b"cookie", cookie))
    if origin:
        h.append((b"origin", origin))
    if data is not None:
        h.append((b"content-type", b"application/json"))
    await app(
        {
            "type": "http",
            "scheme": scheme,
            "client": (peer, 12345),
            "path": path,
            "query_string": b"",
            "method": method,
            "headers": h,
        },
        receive,
        send,
    )
    return events[0]["status"], dict(events[0]["headers"]), events[1]["body"]


async def test():
    salt = secrets.token_bytes(16)
    pw = "example test password"
    app = d.App({"salt": salt.hex(), "hash": d.digest(pw.encode(), salt).hex()}, secrets.token_bytes(32))
    jpg = b"\xff\xd8synthetic test bytes\xff\xd9"
    with patch.object(d, "capture_image", return_value=(200, jpg)) as cap:
        status, h, body = await call(app, "/")
        assert status == 200 and b'type="password"' in body and h[b"cache-control"] == b"no-store"
        assert b"Auto-refresh" not in body
        assert (await call(app, "/view"))[2] == body
        assert (await call(app, "/v1/screenshot", "POST"))[0] == 401
        assert (await call(app, "/v1/login", "POST", data={"password": pw}, scheme="http"))[
            0
        ] == 400
        assert (await call(app, "/v1/login", "POST", data={"password": pw}, marker=False))[0] == 403
        assert (
            await call(
                app, "/v1/login", "POST", data={"password": pw}, origin=b"https://evil.example"
            )
        )[0] == 403
        assert (await call(app, "/v1/login", "POST", data={"password": "wrong"}))[0] == 401
        assert cap.call_count == 0
        status, h, _ = await call(
            app, "/v1/login", "POST", data={"password": pw}, origin=b"https://cachy:18443"
        )
        assert status == 200
        c = h[b"set-cookie"]
        assert b"Secure" in c and c.startswith(b"__Host-screenadoro=")
        assert all(x in c for x in [b"HttpOnly", b"SameSite=Strict", b"Path=/"])
        cookie = c.split(b";")[0]
        viewer = (await call(app, "/view", cookie=cookie))[2]
        assert b"Auto-refresh" not in viewer and b'id="interval"' not in viewer
        assert b'id="message-form"' in viewer.split(b"</header>")[0]
        assert b'id="refresh"' in viewer
        assert (await call(app, "/v1/screenshot", "GET", cookie=cookie))[0] == 405
        assert (await call(app, "/v1/screenshot", "POST", cookie=cookie, marker=False))[0] == 403
        status, h, body = await call(app, "/v1/screenshot", "POST", cookie=cookie)
        assert status == 200 and h[b"content-type"] == b"image/jpeg" and body == jpg
        assert (await call(app, "/v1/screenshot", "POST", cookie=cookie))[0] == 429
        assert cap.call_count == 1
        key = next(iter(app.sessions))
        app.sessions[key].last_capture = 0
        with patch.object(d, "capture_image", return_value=(409, b"No active unlocked desktop")):
            assert (await call(app, "/v1/screenshot", "POST", cookie=cookie))[0] == 409
        assert (await call(app, "/v1/logout", "POST", cookie=cookie))[0] == 200
        assert (await call(app, "/v1/screenshot", "POST", cookie=cookie))[0] == 401
        _, h, _ = await call(app, "/v1/login", "POST", data={"password": pw})
        cookie = h[b"set-cookie"].split(b";")[0]
        next(iter(app.sessions.values())).last_seen = time.monotonic() - d.IDLE_SECONDS - 1
        assert (await call(app, "/v1/screenshot", "POST", cookie=cookie))[0] == 401
        for _ in range(2):
            assert (await call(app, "/v1/login", "POST", data={"password": "wrong"}))[0] == 401
        assert (await call(app, "/v1/login", "POST", data={"password": pw}))[0] == 429
    print(
        "PASS: unauthenticated login page, HTTPS, CSRF, login, cookie, viewer, JPEG, cooldown, inactive session, logout, expiry, brute-force protection"
    )


if __name__ == "__main__":
    asyncio.run(test())
