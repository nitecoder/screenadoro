"""Exercise isolated pieces of the installer without root or system changes."""
from pathlib import Path
import json
import shutil
import socket
import ssl
import threading
from unittest.mock import patch
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("install.sh").read_text()


class Installer(unittest.TestCase):
    def test_rollback_restores_previous_files_and_service(self):
        rollback = SCRIPT[SCRIPT.index("rollback() {"):SCRIPT.index('\nif [[ -n $net', SCRIPT.index("rollback() {"))]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Substitute only temporary paths and simulate all privileged commands.
            rollback = rollback.replace("/etc/", "$root/etc/").replace("/opt/", "$root/opt/")
            rollback = rollback.replace("cp -a --remove-destination", "cp -p")
            result = subprocess.run(["bash", "-c", '''
set -eu
root=$1
cd "$root"
stage=$root/stage
backup=$root/backup
unit=screenpeekd.service
state=enabled
running=true
files=("$root/old" "$root/new")
mkdir -p "$stage" "$backup$root"
echo original > "$backup$root/old"
echo changed > old
echo added > new
systemctl() { echo "$*" >> calls; }
''' + rollback + '''
trap rollback EXIT
exit 17
''', "test", tmp], capture_output=True, text=True)
            self.assertEqual(result.returncode, 17, result.stderr)
            self.assertEqual((root / "old").read_text(), "original\n")
            self.assertFalse((root / "new").exists())
            self.assertFalse((root / "stage").exists())
            self.assertEqual((root / "calls").read_text().splitlines(),
                             ["stop screenpeekd.service", "daemon-reload",
                              "enable screenpeekd.service", "start screenpeekd.service"])

    @unittest.skipUnless(shutil.which("openssl"), "requires openssl")
    def test_tls_preflight(self):
        check = SCRIPT.split("<<'PYTLS'\n")[1].split("\nPYTLS")[0]
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "control.json"
            config.write_text(json.dumps({"password": {"salt": "00"*16, "hash": "00"*32}}))

            def validate():
                return subprocess.run([sys.executable, "-I", "-c", check, tmp],
                                      capture_output=True).returncode

            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                            "-subj", "/CN=localhost", "-out", "server.crt", "-keyout",
                            "server.key"], cwd=tmp, check=True, capture_output=True)
            self.assertEqual(validate(), 0)
            self.check_readiness(tmp)
            subprocess.run(["openssl", "genrsa", "-out", "server.key", "2048"],
                           cwd=tmp, check=True, capture_output=True)
            self.assertNotEqual(validate(), 0)

    def check_readiness(self, tmp):
        # Exercise the real TLS handshake and HTTP probe over an in-memory socket pair.
        check = SCRIPT.split("<<'PYREADY'\n")[1].split("\nPYREADY")[0]
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        cert = Path(tmp) / "server.crt"
        context.load_cert_chain(cert, Path(tmp) / "server.key")
        class LocalSocket(socket.socket):
            def setsockopt(self, level, option, *args):
                if (level, option) != (socket.IPPROTO_TCP, socket.TCP_NODELAY):
                    super().setsockopt(level, option, *args)

        local, server = socket.socketpair()
        client = LocalSocket(fileno=local.detach())
        server.settimeout(3)

        def serve():
            with context.wrap_socket(server, server_side=True) as stream:
                stream.recv(4096)
                stream.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 17\r\n\r\n<form id="login">')

        thread = threading.Thread(target=serve)
        thread.start()
        try:
            with patch.object(sys, "argv", ["probe", "127.0.0.1", "18443", str(cert)]), \
                    patch.object(socket, "create_connection", return_value=client), \
                    patch("time.sleep"):
                exec(check, {})
        finally:
            client.close()
            thread.join(4)
