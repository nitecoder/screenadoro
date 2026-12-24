"""Synthetic logind, identity transition and portal tests. No real desktop."""
import importlib.util
import io
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch


def backend():
    spec = importlib.util.spec_from_file_location("backend", Path(__file__).with_name("screenadoro.py"))
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"gi": Mock(), "gi.repository": Mock()}):
        spec.loader.exec_module(module)
    return module


class Desktop(unittest.TestCase):
    def test_helper_switches_before_exec(self):
        helper = runpy.run_path(str(Path(__file__).with_name("screenadoro-capture")))["main"]
        for uid in (1001, 1002, 0):
            user = Mock(pw_gid=uid, pw_name=f"user{uid}", pw_dir=f"/home/user{uid}")
            system = Mock()
            system.getuid.return_value = 0
            with patch.dict(helper.__globals__, os=system, sys=Mock(argv=["helper"]),
                            loginctl=Mock(side_effect=["c2", str(uid)]),
                            pwd=Mock(getpwuid=Mock(return_value=user))):
                if uid == 0:
                    with self.assertRaises(SystemExit):
                        helper()
                    system.execve.assert_not_called()
                    continue
                helper()
                system.assert_has_calls([call.initgroups(user.pw_name, uid),
                                         call.setgid(uid), call.setuid(uid), call.execve(
                                             *system.execve.call_args.args)])
                env = system.execve.call_args.args[2]
                self.assertEqual(env["HOME"], user.pw_dir)
                self.assertEqual(env["XDG_RUNTIME_DIR"], f"/run/user/{uid}")
                self.assertEqual(env["SCREENADORO_SESSION"], "c2")

    def test_previous_desktop_authorization(self):
        app = backend()
        with tempfile.TemporaryDirectory() as tmp, patch.object(os, "getuid", return_value=1001), \
                patch.object(os, "umask"), patch.object(sys, "argv", ["screenadoro", "capture"]), \
                patch.object(app, "active", return_value="c2"), patch.object(app, "Portal") as factory:
            app.STATE = Path(tmp) / "screenadoro"
            old = Path(tmp) / "screenpeek" / "restore-token"
            old.parent.mkdir()
            old.write_text("previous-token")
            portal = factory.return_value
            portal.start.side_effect = RuntimeError("CAPTURE_DENIED")
            with self.assertRaisesRegex(RuntimeError, "CAPTURE_DENIED"):
                app.main()
            portal.start.assert_called_once_with("previous-token")
            portal.frame.assert_not_called()
            self.assertFalse(old.exists())
            self.assertEqual((app.STATE / "restore-token").read_text(), "previous-token")

    def test_session_lookup_timeout(self):
        app = backend()
        timeout = app.subprocess.TimeoutExpired("loginctl", 2)
        for answers in ([timeout], ["c2", timeout]):
            with patch.object(app.subprocess, "check_output", side_effect=answers) as query:
                with self.assertRaises(app.subprocess.TimeoutExpired):
                    app.active()
                for invocation in query.call_args_list:
                    self.assertEqual(invocation.kwargs["timeout"], 2)

    def test_ineligible_sessions(self):
        app = backend()
        properties = "User=1001\nSeat=seat0\nClass=user\nActive=yes\nLockedHint=no\nRemote=no\nType=wayland"
        for override in ("LockedHint=yes", "Remote=yes", "Class=greeter", "User=1002",
                         "Type=x11", "Active=no", "Seat=seat1", ""):
            with self.subTest(override=override), patch.object(os, "getuid", return_value=1001), \
                    patch.dict(os.environ, SCREENADORO_SESSION="c2" if override else "c3"), \
                    patch.object(app.subprocess, "check_output", side_effect=["c2", properties+"\n"+override]), \
                    self.assertRaises(RuntimeError):
                app.active()

    def test_first_prompt_denial_and_reuse(self):
        app = backend()
        with tempfile.TemporaryDirectory() as tmp, patch.object(os, "getuid", return_value=1001), \
                patch.object(os, "umask"), patch.object(sys, "argv", ["screenadoro", "capture"]), \
                patch.object(app, "active", return_value="c2"), patch.object(app, "Portal") as factory, \
                patch.object(sys, "stdout", Mock(buffer=io.BytesIO())):
            app.STATE = Path(tmp) / "screenadoro"
            portal = factory.return_value
            portal.start.side_effect = [RuntimeError("CAPTURE_DENIED"),
                                        {"streams": [(1, {})], "restore_token": "first"},
                                        {"streams": [(1, {})]}]
            portal.frame.return_value = b"\xff\xd8test\xff\xd9"
            with self.assertRaisesRegex(RuntimeError, "CAPTURE_DENIED"):
                app.main()
            portal.frame.assert_not_called()
            self.assertEqual(sys.stdout.buffer.getvalue(), b"")
            app.main()
            app.main()
            self.assertEqual(portal.start.call_args_list, [call(None), call(None), call("first")])
            self.assertEqual(portal.notify.call_count, 3)
            self.assertEqual(portal.close.call_count, 3)
            self.assertFalse((app.STATE / "restore-token").exists())
            self.assertEqual(sys.stdout.buffer.getvalue(), portal.frame.return_value * 2)
