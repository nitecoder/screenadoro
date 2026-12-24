#!/usr/bin/env python3
"""Prototype: user-authorized Plasma screenshots via the public ScreenCast portal.

Run as the active desktop user, never root. Enrollment is explicit and
requesting access always respects the portal's consent and revocation UI.
JPEG bytes go to stdout; status messages go to stderr.
"""
import argparse
import fcntl
import html
import json
import os
import re
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gio, GLib, Gst

PORTAL = "org.freedesktop.portal.Desktop"
OBJECT = "/org/freedesktop/portal/desktop"
CAST = "org.freedesktop.portal.ScreenCast"
REQUEST = "org.freedesktop.portal.Request"
SESSION = "org.freedesktop.portal.Session"
STATE = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "screenadoro"

def msg(s):
    print(s, file=sys.stderr)

def active():
    """Refuse capture if the invoking user does not own the active unlocked seat0."""
    s = subprocess.check_output(["/usr/bin/loginctl", "show-seat", "seat0", "-p",
                                 "ActiveSession", "--value"], text=True, timeout=2).strip()
    if not s:
        raise RuntimeError("NO_SESSION")
    out = subprocess.check_output(["/usr/bin/loginctl", "show-session", s,
        "-p", "User", "-p", "Seat", "-p", "Remote", "-p", "Type",
        "-p", "Active", "-p", "LockedHint", "-p", "Class"], text=True, timeout=2)
    p = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    if (p.get("User") != str(os.getuid()) or p.get("Seat") != "seat0"
            or p.get("Remote") != "no" or p.get("Type") != "wayland"
            or p.get("Active") != "yes" or p.get("Class") != "user"
            or os.environ.get("SCREENADORO_SESSION", s) != s):
        raise RuntimeError("NO_ELIGIBLE_SESSION")
    if p.get("LockedHint") != "no":
        raise RuntimeError("LOCKED")
    return s

def v(sig, value):
    return GLib.Variant(sig, value)

class Portal:
    def __init__(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.session = None
        self.deadline = time.monotonic() + 75

    def call(self, interface, method, args, reply=None, path=OBJECT, timeout=10000):
        return self.bus.call_sync(PORTAL, path, interface, method, args,
            GLib.VariantType.new(reply) if reply else None,
            Gio.DBusCallFlags.NONE, timeout, None)

    def request(self, method, sig, prefix, options):
        # Subscribe before invoking the portal to avoid a response race.
        token = "screenadoro_" + uuid.uuid4().hex
        options = dict(options, handle_token=v("s", token))
        sender = self.bus.get_unique_name()[1:].replace(".", "_")
        expected = f"{OBJECT}/request/{sender}/{token}"
        target = [expected]
        answer = []
        loop = GLib.MainLoop()

        def response(_bus, _sender, path, _iface, _signal, params, *_):
            if path == target[0]:
                answer.append(params.unpack())
                loop.quit()

        def timeout():
            loop.quit()
            return GLib.SOURCE_REMOVE

        sub = self.bus.signal_subscribe(PORTAL, REQUEST, "Response", None,
            None, Gio.DBusSignalFlags.NONE, response, None)
        timer = None
        try:
            result = self.call(CAST, method, v(sig, (*prefix, options)), "(o)")
            target[0] = result.unpack()[0]
            # All three portal requests share one approval budget.
            remaining = self.deadline - time.monotonic()
            timer = GLib.timeout_add(max(1, int(remaining * 1000)), timeout)
            if not answer:
                loop.run()
            if not answer:
                try:
                    self.call(REQUEST, "Close", None, path=target[0], timeout=2000)
                except GLib.Error:
                    pass
                raise RuntimeError("AUTHORIZATION_TIMEOUT")
            code, data = answer[0]
            if code != 0:
                raise RuntimeError(f"CAPTURE_DENIED (portal response {code})")
            return data
        finally:
            self.bus.signal_unsubscribe(sub)
            if timer and GLib.MainContext.default().find_source_by_id(timer):
                GLib.source_remove(timer)

    def start(self, restore):
        data = self.request("CreateSession", "(a{sv})", (),
            {"session_handle_token": v("s", "screenadoro_" + uuid.uuid4().hex)})
        self.session = data["session_handle"]
        options = {"types": v("u", 1), "multiple": v("b", False),
                   "persist_mode": v("u", 2)}
        if restore:
            options["restore_token"] = v("s", restore)
        self.request("SelectSources", "(oa{sv})", (self.session,), options)
        return self.request("Start", "(osa{sv})", (self.session, ""), {})

    def notify(self, title="Family screen supervision",
               body="An authorized parent has requested a screenshot of this desktop.",
               icon="camera-photo", transient=False):
        # Do not suppress the portal's own screen-sharing indicator.
        self.bus.call_sync("org.freedesktop.Notifications",
            "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
            "Notify", v("(susssasa{sv}i)", ("ScreenaDoro", 0,
            icon, title, body, [], {"urgency": v("y", 1), "transient": v("b", transient)},
            8000 if transient else 5000)), GLib.VariantType.new("(u)"),
            Gio.DBusCallFlags.NONE, 5000, None)

    def frame(self, node):
        result, fd_list = self.bus.call_with_unix_fd_list_sync(
            PORTAL, OBJECT, CAST, "OpenPipeWireRemote",
            v("(oa{sv})", (self.session, {})), GLib.VariantType.new("(h)"),
            Gio.DBusCallFlags.NONE, 10000, None, None)
        fd = fd_list.get(result.unpack()[0])
        pipeline = None
        try:
            # Use only the compositor-authorized PipeWire node; no input channel.
            pipeline = Gst.parse_launch(f"pipewiresrc fd={fd} path={int(node)} "
                "! videoconvert ! jpegenc quality=75 ! appsink name=sink "
                "max-buffers=1 drop=true sync=false")
            sink = pipeline.get_by_name("sink")
            if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
                raise RuntimeError("PIPELINE_START_FAILED")
            sample = sink.emit("try-pull-sample", 15 * Gst.SECOND)
            if sample is None:
                raise RuntimeError("FRAME_TIMEOUT")
            buf = sample.get_buffer()
            return buf.extract_dup(0, buf.get_size())
        finally:
            if pipeline is not None:
                pipeline.set_state(Gst.State.NULL)
            # Some pipewiresrc versions consume the fd.
            try:
                os.close(fd)
            except OSError:
                pass

    def close(self):
        if self.session:
            try:
                self.call(SESSION, "Close", None, path=self.session, timeout=2000)
            except GLib.Error:
                pass

def save_token(path, token):
    tmp = path.with_name("restore-token.tmp")
    fd = os.open(tmp, os.O_CREAT | os.O_TRUNC | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(token)
    os.replace(tmp, path)


def show_message():
    """Read plain text only after switching to the active desktop account."""
    data = json.loads(sys.stdin.buffer.read(2049))
    mode, text = data["mode"], data["text"]
    if mode not in ("gentle", "important", "shark") or not isinstance(text, str):
        raise RuntimeError("INVALID_MESSAGE")
    if not text.strip() or len(text) > 300 or not text.isprintable():
        raise RuntimeError("INVALID_MESSAGE")
    session = active()
    if mode == "gentle":
        # Notification servers may interpret markup and keep notification history.
        Portal().notify("Message from home", html.escape(text), "mail-message-new", True)
        print("sent", flush=True)
        return

    # Only use the Wayland socket name from this user's session manager.
    env = subprocess.check_output(
        ["/usr/bin/systemctl", "--user", "show-environment"], text=True, timeout=4)
    display = next((line.split("=", 1)[1] for line in env.splitlines()
                    if line.startswith("WAYLAND_DISPLAY=")), "")
    if not re.fullmatch(r"wayland-[0-9]+", display):
        raise RuntimeError("NO_ELIGIBLE_SESSION")
    os.environ.update(WAYLAND_DISPLAY=display, QT_QPA_PLATFORM="wayland")
    popup(session, mode, text)


def popup(session, mode, text):
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import (
        QApplication,
        QDialog,
        QLabel,
        QPushButton,
        QVBoxLayout,
    )

    app = QApplication.instance() or QApplication(["ScreenaDoro"])
    dialog = QDialog()
    app.setApplicationName("ScreenaDoro")
    dialog.setWindowTitle("ScreenaDoro · Message from home")
    dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(30, 24, 30, 24)
    layout.setSpacing(18)
    shark = mode == "shark"
    if shark:
        from PySide6.QtSvgWidgets import QSvgWidget
        # A bespectacled shark with a white moustache.
        portrait = QSvgWidget()
        portrait.load(bytearray(b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 200">
          <rect width="400" height="200" rx="26" fill="#a5e8ef"/>
          <path fill="#22557c" d="M145 74 Q183 4 249 6 L226 67 M92 104 L16 166 Q70 172 126 153 M308 104 L384 166 Q330 172 274 153"/>
          <ellipse cx="200" cy="118" rx="127" ry="78" fill="#427faa"/>
          <ellipse cx="200" cy="150" rx="96" ry="49" fill="#f5fcfa"/>
          <path d="M146 142 Q200 228 254 142Z" fill="#7d2945"/>
          <path d="M165 144 l10 16 10 -16 M215 144 l10 16 10 -16" fill="white"/>
          <path fill="#fff" stroke="#cbd9df" stroke-width="2" d="M200 126 Q174 100 150 129 Q135 143 121 126 Q135 168 200 140 Q265 168 279 126 Q265 143 250 129 Q226 100 200 126Z"/>
          <g fill="white" stroke="#142e49" stroke-width="6">
            <circle cx="150" cy="90" r="29"/><circle cx="250" cy="90" r="29"/>
            <path d="M179 90 Q200 76 221 90" fill="none"/>
          </g>
          <g fill="#142e49"><circle cx="155" cy="90" r="10"/><circle cx="245" cy="90" r="10"/></g>
        </svg>"""))
        portrait.setFixedSize(400, 200)
        layout.addWidget(portrait, alignment=Qt.AlignmentFlag.AlignCenter)

    title = QLabel("Grandpa Shark says" if shark else "Message from home")
    title.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(title)
    message = QLabel()
    message.setTextFormat(Qt.TextFormat.PlainText)
    message.setText(text)
    message.setWordWrap(True)
    message.setFixedWidth(520 if shark else 390)
    message.setAlignment(Qt.AlignmentFlag.AlignCenter)
    message.setStyleSheet("font-weight: bold; font-size: " + ("26px" if shark else "20px"))
    layout.addWidget(message)
    button = QPushButton("OK, Grandpa!" if shark else "Got it")
    button.setMinimumHeight(44)
    button.clicked.connect(dialog.accept)
    layout.addWidget(button)

    if active() != session:
        raise RuntimeError("SESSION_CHANGED")

    # Only the GUI thread may close the dialog. Never queue overlapping checks.
    with ThreadPoolExecutor(max_workers=1) as worker:
        check = None

        def check_session():
            nonlocal check
            if check is None:
                check = worker.submit(active)
                timer.start(100)
                return
            if not check.done():
                return
            try:
                if check.result() != session:
                    dialog.reject()
            except (RuntimeError, OSError, subprocess.SubprocessError):
                dialog.reject()
            check = None
            timer.start(2000)

        timer = QTimer(dialog)
        timer.timeout.connect(check_session)
        timer.start(2000)
        QTimer.singleShot(90000, dialog.reject)
        QTimer.singleShot(0, lambda: print("sent", flush=True))
        result = dialog.exec()
        timer.stop()
    print("ack" if result == QDialog.DialogCode.Accepted else "closed", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["enroll", "capture", "forget", "message"])
    args = ap.parse_args()
    if os.getuid() == 0:
        raise RuntimeError("Run as the consenting desktop user, not root.")
    os.umask(0o077)
    if args.action == "message":
        return show_message()
    # Run only as the desktop user. KDE still decides whether the token is valid.
    first_use = not STATE.exists()
    previous = STATE.with_name("screenpeek") / "restore-token"
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    tokenfile = STATE / "restore-token"
    with (STATE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if first_use and previous.is_file() and not previous.is_symlink() and not tokenfile.exists():
            previous.rename(tokenfile)
        if args.action == "forget":
            tokenfile.unlink(missing_ok=True)
            msg("Saved restore token forgotten. KDE may ask again on the next request.")
            return
        s = active()
        restore = None
        if args.action == "capture" and tokenfile.exists():
            restore = tokenfile.read_text().strip() or None
        Gst.init(None)
        p = Portal()
        try:
            if args.action == "enroll":
                msg("Select the laptop screen in KDE's authorization dialog.")
            else:
                # If the portal requires consent again, its dialog remains intact.
                p.notify()
            data = p.start(restore)
            new_token = data.get("restore_token")
            if new_token:
                save_token(tokenfile, new_token)
            else:
                # A successful Start can authorize only this portal session.
                tokenfile.unlink(missing_ok=True)
                if args.action == "enroll":
                    raise RuntimeError("PERSISTENT_AUTHORIZATION_NOT_GRANTED")
            if args.action == "enroll":
                msg("Enrollment succeeded; no image captured.")
                return
            if active() != s:
                raise RuntimeError("SESSION_CHANGED")
            streams = data.get("streams", [])
            if len(streams) != 1:
                raise RuntimeError("EXPECTED_ONE_AUTHORIZED_SCREEN")
            jpg = p.frame(streams[0][0])
            if active() != s:
                raise RuntimeError("SESSION_CHANGED")
            if not jpg.startswith(b"\xff\xd8"):
                raise RuntimeError("NOT_JPEG")
            sys.stdout.buffer.write(jpg)
            sys.stdout.buffer.flush()
        finally:
            p.close()

if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, GLib.Error, subprocess.SubprocessError) as exc:
        msg(f"screenadoro: {exc}")
        sys.exit(1)
