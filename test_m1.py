"""Offline Web v3 boundary checks. Never run the capture adapter."""

import asyncio
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

import screenadorod as daemon
from test_protocol import call


class Sessions(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = daemon.App({}, bytes(32))
        with patch.object(daemon, "check_password", return_value=True):
            status, headers, _ = await call(
                self.app, "/v1/login", "POST", data={"password": "synthetic"}
            )
        self.assertEqual(status, 200)
        self.cookie = headers[b"set-cookie"].split(b";")[0]

    def post(self, action="screenshot", **kwargs):
        return call(self.app, "/v1/" + action, "POST", self.cookie, **kwargs)

    async def test_absolute_expiry_even_with_recent_activity(self):
        session = next(iter(self.app.sessions.values()))
        session.created = time.monotonic() - daemon.SESSION_SECONDS - 1
        with patch.object(daemon, "capture_image") as capture:
            status, headers, _ = await self.post()
            self.assertEqual(status, 401)
            self.assertNotIn(b"set-cookie", headers)
            capture.assert_not_called()

    async def test_timeline_key_requires_login_and_never_extends_idle_time(self):
        session = next(iter(self.app.sessions.values()))
        session.last_seen -= 30
        before = session.last_seen
        for endpoint in ("history-key", "session"):
            path = "/v1/" + endpoint
            self.assertEqual((await call(self.app, path, "POST"))[0], 401)
            self.assertEqual((await call(self.app, path, cookie=self.cookie))[0], 405)
            self.assertEqual((await self.post(endpoint, marker=False))[0], 403)
            self.assertEqual((await self.post(endpoint, origin=b"https://example.org"))[0], 403)
        status, headers, key = await self.post("history-key")
        self.assertEqual(
            (status, headers[b"cache-control"], key), (200, b"no-store", self.app.history_key)
        )
        self.assertLessEqual(int((await self.post("session"))[2]), daemon.IDLE_SECONDS - 30)
        self.assertEqual(before, session.last_seen)
        await self.post("logout")
        self.assertEqual((await self.post("history-key"))[0], 401)

    async def test_foreign_origin_cannot_sign_out_or_capture(self):
        with patch.object(daemon, "capture_image") as capture:
            for action in ("logout", "screenshot"):
                response = await self.post(action, origin=b"https://elsewhere.invalid")
                self.assertEqual(response[0], 403)
            capture.assert_not_called()
        self.assertEqual(len(self.app.sessions), 1)

    async def test_lock_during_capture_allows_later_retry(self):
        jpg = b"\xff\xd8retry\xff\xd9"
        with patch.object(daemon, "capture_image", side_effect=[(409, b"Locked"), (200, jpg)]):
            self.assertEqual((await self.post())[0], 409)
            self.assertFalse(self.app.capture_lock.locked())
            next(iter(self.app.sessions.values())).last_capture -= 6
            status, _, body = await self.post()
            self.assertEqual((status, body), (200, jpg))

    async def test_busy_then_logout_discards_inflight_image(self):
        started = asyncio.Event()
        release = threading.Event()
        loop = asyncio.get_running_loop()
        jpeg = b"\xff\xd8synthetic\xff\xd9"

        def delayed_capture():
            loop.call_soon_threadsafe(started.set)
            if not release.wait(5):
                raise TimeoutError("test did not release capture")
            return 200, jpeg

        with patch.object(daemon, "capture_image", side_effect=delayed_capture) as cap:
            pending = asyncio.create_task(self.post())
            try:
                await asyncio.wait_for(started.wait(), 3)
                self.assertEqual((await self.post())[0], 409)
                self.assertEqual((await self.post("logout"))[0], 200)
            finally:
                release.set()
                status, _, body = await pending
            cap.assert_called_once()
            self.assertEqual(status, 401)
            self.assertNotIn(jpeg, body)


class Adapter(unittest.TestCase):
    def test_bounded_pipes_and_recovery(self):
        def run(code):
            with patch.object(daemon, "CAPTURE", [sys.executable, "-I", "-c", code]):
                return daemon.capture_image()

        with patch.object(daemon, "MAX_JPEG", 32), patch.object(daemon, "MAX_STDERR", 64):
            for fd in (1, 2):
                self.assertEqual(run(f"import os; os.write({fd}, b'x'*1000000)")[0], 502)
            with patch.object(daemon, "CAPTURE_TIMEOUT", 0.1):
                self.assertEqual(run("import time; time.sleep(5)")[0], 504)
            self.assertEqual(run("import sys; sys.exit(124)")[0], 504)
            self.assertEqual(run("import sys; sys.stderr.write('LOCKED'); sys.exit(1)")[0], 409)
            self.assertEqual(run("import os; os.write(1, bytes.fromhex('ffd800ffd9'))")[0], 200)

    def test_failed_helper_never_returns_stdout(self):
        for reason, expected in [
            (b"LOCKED", 409),
            (b"SESSION_CHANGED", 409),
            (b"NOT_ENROLLED", 403),
            (b"CAPTURE_DENIED", 403),
            (b"PIPELINE_START_FAILED", 503),
        ]:
            result = subprocess.CompletedProcess([], 1, b"private frame", reason)
            with (
                self.subTest(reason=reason),
                patch.object(daemon, "run_capture", return_value=result),
            ):
                status, body = daemon.capture_image()
                self.assertEqual(status, expected)
                self.assertNotIn(result.stdout, body)

    def test_malformed_and_oversized_output(self):
        with patch.object(daemon, "MAX_JPEG", 8), patch.object(daemon, "run_capture") as run:
            for data in (b"", b"\xff\xd8short", b"\xff\xd8oversize\xff\xd9"):
                run.return_value = subprocess.CompletedProcess([], 0, data, b"")
                self.assertEqual(daemon.capture_image()[0], 502)

    def test_timeout_and_missing_helper(self):
        for error, status in [
            (subprocess.TimeoutExpired([], 125), 504),
            (FileNotFoundError(), 503),
        ]:
            with patch.object(daemon, "run_capture", side_effect=error):
                self.assertEqual(daemon.capture_image()[0], status)


class LoginLimits(unittest.IsolatedAsyncioTestCase):
    async def test_clients_are_independent(self):
        app = daemon.App({}, bytes(32))

        async def login(peer):
            return await call(app, "/v1/login", "POST", data={"password": "test"}, peer=peer)

        with patch.object(daemon, "check_password", side_effect=[False, False, True]):
            self.assertEqual((await login("127.0.0.1"))[0], 401)
            self.assertEqual((await login("127.0.0.1"))[0], 401)
            status, headers, _ = await login("127.0.0.1")
            self.assertEqual(status, 429)
            self.assertIn(b"retry-after", headers)
            self.assertEqual((await login("192.168.1.5"))[0], 200)

    def test_rotating_peers_and_recovery(self):
        with patch.object(daemon.time, "monotonic", return_value=0) as clock:
            limit = daemon.LoginThrottle()
            for peer in range(5):
                self.assertEqual(limit.retry_after(peer), 0)
                limit.record(peer, False)
            self.assertEqual(limit.retry_after(5), 2)
            clock.return_value = 1
            self.assertEqual(limit.retry_after(6), 1)
            clock.return_value = 2
            self.assertEqual(limit.retry_after(7), 0)
            clock.return_value = 305
            limit.record(7, True)
            self.assertFalse(limit.peers)

    def test_backoff_and_reset(self):
        with patch.object(daemon.time, "monotonic", return_value=0) as clock:
            limit = daemon.LoginThrottle()
            limit.record("a", False)
            for delay in [2, 4, 8, 16, 30, 30]:
                limit.record("a", False)
                self.assertEqual(limit.retry_after("a"), delay)
                clock.return_value += delay
                self.assertEqual(limit.retry_after("a"), 0)
            limit.record("a", True)
            self.assertEqual(limit.retry_after("a"), 0)


if __name__ == "__main__":
    unittest.main()
