#!/usr/bin/env python3
"""Prototype: user-authorized Plasma screenshots via the public ScreenCast portal.

Run as the active desktop user, never root. Enrollment is explicit and
requesting access always respects the portal's consent and revocation UI.
JPEG bytes go to stdout; status messages go to stderr.
"""
import argparse
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import uuid

import gi
gi.require_version("Gst", "1.0")
from gi.repository import Gio, GLib, Gst

PORTAL = "org.freedesktop.portal.Desktop"
OBJECT = "/org/freedesktop/portal/desktop"
CAST = "org.freedesktop.portal.ScreenCast"
REQUEST = "org.freedesktop.portal.Request"
SESSION = "org.freedesktop.portal.Session"
STATE = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "screenpeek"

def msg(s):
    print(s, file=sys.stderr)

def active():
    """Refuse capture if the invoking user does not own the active unlocked seat0."""
    s = subprocess.check_output(["loginctl", "show-seat", "seat0", "-p",
                                 "ActiveSession", "--value"], text=True).strip()
    if not s:
        raise RuntimeError("NO_SESSION")
    out = subprocess.check_output(["loginctl", "show-session", s,
        "-p", "User", "-p", "Seat", "-p", "Remote", "-p", "Type",
        "-p", "Active", "-p", "LockedHint", "-p", "Class"], text=True)
    p = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    if (p.get("User") != str(os.getuid()) or p.get("Seat") != "seat0"
            or p.get("Remote") != "no" or p.get("Type") != "wayland"
            or p.get("Active") != "yes" or p.get("Class") != "user"
            or os.environ.get("SCREENPEEK_SESSION", s) != s):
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

    def call(self, interface, method, args, reply=None, path=OBJECT, timeout=10000):
        return self.bus.call_sync(PORTAL, path, interface, method, args,
            GLib.VariantType.new(reply) if reply else None,
            Gio.DBusCallFlags.NONE, timeout, None)

    def request(self, method, sig, prefix, options):
        # Subscribe before invoking the portal to avoid a response race.
        token = "sp_" + uuid.uuid4().hex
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
            timer = GLib.timeout_add_seconds(90, timeout)
            if not answer:
                loop.run()
            if not answer:
                try:
                    self.call(REQUEST, "Close", None, path=target[0])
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
            {"session_handle_token": v("s", "sp_" + uuid.uuid4().hex)})
        self.session = data["session_handle"]
        options = {"types": v("u", 1), "multiple": v("b", False),
                   "persist_mode": v("u", 2)}
        if restore:
            options["restore_token"] = v("s", restore)
        self.request("SelectSources", "(oa{sv})", (self.session,), options)
        return self.request("Start", "(osa{sv})", (self.session, ""), {})

    def notify(self):
        # Do not suppress the portal's own screen-sharing indicator.
        self.bus.call_sync("org.freedesktop.Notifications",
            "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
            "Notify", v("(susssasa{sv}i)", ("Screenpeek", 0,
            "camera-photo", "Family screen supervision",
            "An authorized parent has requested a screenshot of this desktop.",
            [], {"urgency": v("y", 1)}, 5000)), GLib.VariantType.new("(u)"),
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
                self.call(SESSION, "Close", None, path=self.session)
            except GLib.Error:
                pass

def save_token(path, token):
    tmp = path.with_name("restore-token.tmp")
    fd = os.open(tmp, os.O_CREAT | os.O_TRUNC | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(token)
    os.replace(tmp, path)

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["enroll", "capture", "forget"])
    args = ap.parse_args()
    if os.getuid() == 0:
        raise RuntimeError("Run as the consenting desktop user, not root.")
    os.umask(0o077)
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    tokenfile = STATE / "restore-token"
    with (STATE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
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
    except (RuntimeError, OSError, GLib.Error, subprocess.CalledProcessError) as exc:
        msg(f"screenpeek: {exc}")
        sys.exit(1)
