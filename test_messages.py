"""Synthetic notification transport. No desktop, sudo, or real session."""

import io
import json
import sys
import unittest
from unittest.mock import Mock, patch

import screenadorod as daemon
from test_desktop import backend
from test_protocol import call


class Messaging(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = daemon.App({}, bytes(32))
        with patch.object(daemon, "check_password", return_value=True):
            _, headers, _ = await call(self.app, "/v1/login", "POST", data={"password": "test"})
        self.cookie = headers[b"set-cookie"].split(b";")[0]
        self.payload = {"mode": "important", "text": "Please come home."}
        # A failed test must never invoke a local privileged helper.
        mock = patch.object(daemon, "CAPTURE", [sys.executable, "-I", "-c", "raise SystemExit(1)"])
        mock.start()
        self.addCleanup(mock.stop)

    async def test_access_controls_and_plain_text(self):
        with patch.object(daemon, "deliver_message") as send:
            for path in ("/v1/message", "/v1/receipts"):
                self.assertEqual((await call(self.app, path, "POST"))[0], 401)
                self.assertEqual(
                    (await call(self.app, path, "POST", self.cookie, marker=False))[0], 403
                )
            for body in (
                None,
                [],
                {},
                {"mode": "shell", "text": "hi"},
                {"mode": "gentle", "text": " "},
                {"mode": "important", "text": "a" * 301},
                {"mode": "shark", "text": "a\x00b"},
            ):
                response = await call(self.app, "/v1/message", "POST", self.cookie, body)
                self.assertEqual(response[0], 400)
            send.assert_not_called()

    async def test_stalled_helper_then_retry(self):
        command = [sys.executable, "-I", "-c"]

        async def attempt(code):
            self.app.last_message = float("-inf")
            with patch.object(daemon, "CAPTURE", [*command, code]):
                response = await call(self.app, "/v1/message", "POST", self.cookie, self.payload)
                await self.app.message_task
                return response[0]

        with patch.object(daemon, "MESSAGE_START_TIMEOUT", 0.1):
            self.assertEqual(await attempt("import time; time.sleep(10)"), 503)
        self.assertEqual(await attempt("print('sent');print('closed')"), 200)

    async def test_failed_delivery(self):
        response = await call(self.app, "/v1/message", "POST", self.cookie, self.payload)
        self.assertIn(response[0], (409, 503))
        await self.app.message_task
        self.assertEqual((await call(self.app, "/v1/receipts", "POST", self.cookie))[2], b"[]")

    async def test_dialog_outcomes_are_separate_and_session_scoped(self):
        for line, state in (("ack", "ack"), ("closed", "closed"), ("", "unknown")):
            self.app.last_message = float("-inf")
            code = f"""import sys,json
assert sys.argv[1:]==['message']
assert json.load(sys.stdin)=={self.payload!r}
print('sent',flush=True)
print({line!r})
"""
            with patch.object(daemon, "CAPTURE", [sys.executable, "-I", "-c", code]):
                status, _, identifier = await call(
                    self.app, "/v1/message", "POST", self.cookie, self.payload
                )
                self.assertEqual(status, 200)
                await self.app.message_task
                self.assertEqual(
                    (await call(self.app, "/v1/message", "POST", self.cookie, self.payload))[0], 429
                )
            data = json.loads((await call(self.app, "/v1/receipts", "POST", self.cookie))[2])
            self.assertEqual(data[-1]["state"], state)
            self.assertEqual(data[-1]["id"], identifier.decode())
            self.assertNotIn("text", data[-1])
        with patch.object(daemon, "check_password", return_value=True):
            _, h, _ = await call(self.app, "/v1/login", "POST", data={"password": "test"})
        other = h[b"set-cookie"].split(b";")[0]
        self.assertEqual((await call(self.app, "/v1/receipts", "POST", other))[2], b"[]")

    def test_notification_escaped_and_no_capture(self):
        app = backend()
        data = json.dumps({"mode": "gentle", "text": "<u>Hi</u>"}).encode()
        with (
            patch.object(app, "active", return_value="c2"),
            patch.object(app, "Portal") as portal,
            patch.object(sys, "stdin", Mock(buffer=io.BytesIO(data))),
            patch("builtins.print"),
        ):
            app.show_message()
            portal.return_value.notify.assert_called_once_with(
                "Message from home", "&lt;u&gt;Hi&lt;/u&gt;", "mail-message-new", True
            )
            portal.return_value.start.assert_not_called()
            portal.return_value.frame.assert_not_called()
