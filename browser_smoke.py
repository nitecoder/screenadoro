"""Optional loopback test using local Chrome, Playwright and Uvicorn."""

import base64
import hashlib
import secrets
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import uvicorn
from playwright.sync_api import expect, sync_playwright

import screenpeekd as daemon


def main():
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            [
                "bash",
                "-c",
                """
            source "$1"
            umask 077
            stage=$2 config_dir=$2 host=localhost
            prepare_tls
        """,
                "test",
                str(Path(__file__).with_name("install.sh")),
                tmp,
            ],
            check=True,
        )
        run_test(Path(tmp))


def run_test(directory):
    cert, key = directory / "server.crt", directory / "server.key"
    # Limit the disposable Chromium profile's exception to this test key.
    public = subprocess.check_output(
        ["openssl", "pkey", "-in", str(key), "-pubout", "-outform", "DER"]
    )
    pin = base64.b64encode(hashlib.sha256(public).digest()).decode()
    password = secrets.token_urlsafe(24)
    salt = secrets.token_bytes(16)
    app = daemon.App({"salt": salt.hex(), "hash": daemon.digest(password.encode(), salt).hex()})
    with socket.socket() as listener, sync_playwright() as playwright:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                ssl_certfile=str(cert),
                ssl_keyfile=str(key),
                lifespan="off",
                access_log=False,
                proxy_headers=False,
                ws="none",
            )
        )
        browser = playwright.chromium.launch(
            channel="chrome", headless=True, args=[f"--ignore-certificate-errors-spki-list={pin}"]
        )
        page = browser.new_page()
        page.set_default_timeout(8000)
        data = page.evaluate("""() => {
            const c=document.createElement('canvas');
            c.width=32; c.height=24;
            c.getContext('2d').fillRect(0,0,16,12);
            return c.toDataURL('image/jpeg').split(',')[1];
        }""")
        frame = base64.b64decode(data)
        with patch.object(daemon, "capture_image", return_value=(200, frame)) as capture:
            thread = threading.Thread(
                target=server.run, kwargs={"sockets": [listener]}, daemon=True
            )
            thread.start()
            try:
                for _ in range(100):
                    if server.started:
                        break
                    time.sleep(0.05)
                # Test both certificate names against loopback without changing system DNS.
                for name in ("localhost", "localhost.local"):
                    subprocess.run(
                        [
                            "curl",
                            "-q",
                            "--noproxy",
                            "*",
                            "--fail",
                            "--silent",
                            "--show-error",
                            "--cacert",
                            str(cert),
                            "--resolve",
                            f"{name}:{port}:127.0.0.1",
                            f"https://{name}:{port}/",
                        ],
                        check=True,
                        stdout=subprocess.DEVNULL,
                    )
                page.goto(f"https://localhost:{port}/")
                page.fill("#password", "wrong")
                page.click("#sign-in")
                expect(page.locator("#status")).to_have_text("Incorrect password")
                page.fill("#password", password)
                page.click("#sign-in")
                expect(page.locator("#capture-info")).to_contain_text("32 x 24")
                expect(page.locator("#interval")).to_have_value("0")
                expect(page.locator("#image")).to_be_visible()
                (cookie,) = page.context.cookies()
                assert cookie["secure"] and cookie["httpOnly"] and cookie["name"] == daemon.COOKIE
                capture.assert_called_once()
                page.click("#refresh")
                expect(page.locator("#stale")).to_be_visible()
                page.select_option("#interval", "30")
                expect(page.locator("#stale")).to_be_visible()
                time.sleep(5.1)
                capture.return_value = (403, b"Screen capture authorization required")
                page.click("#refresh")
                expect(page.locator("#interval")).to_have_value("0")
                expect(page.locator("#status")).to_contain_text("authorization required")
                page.click("#logout")
                expect(page.locator("#password")).to_be_visible()
                assert not page.context.cookies()
                assert not app.sessions
                print("PASS: Chrome HTTPS login, JPEG, cooldown, stale state, denial, logout")
            finally:
                server.should_exit = True
                thread.join(5)
                browser.close()


if __name__ == "__main__":
    main()
