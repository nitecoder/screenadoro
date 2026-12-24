"""Optional loopback test using local Chrome, Playwright and Uvicorn."""
import base64
import secrets
import socket
import threading
import time
from unittest.mock import patch

import uvicorn
from playwright.sync_api import sync_playwright, expect
import screenpeekd as daemon


def main():
    password = secrets.token_urlsafe(24)
    salt = secrets.token_bytes(16)
    app = daemon.App({"salt": salt.hex(), "hash": daemon.digest(password.encode(), salt).hex()})
    with socket.socket() as listener, sync_playwright() as playwright:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, lifespan="off", access_log=False,
                                               proxy_headers=False, ws="none"))
        browser = playwright.chromium.launch(channel="chrome", headless=True)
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
            thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if server.started:
                        break
                    time.sleep(0.05)
                page.goto(f"http://127.0.0.1:{port}/")
                page.fill("#password", "wrong")
                page.click("#sign-in")
                expect(page.locator("#status")).to_have_text("Incorrect password")
                page.fill("#password", password)
                page.click("#sign-in")
                expect(page.locator("#capture-info")).to_contain_text("32 x 24")
                expect(page.locator("#interval")).to_have_value("0")
                expect(page.locator("#image")).to_be_visible()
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
                print("PASS: Chrome HTTP login, JPEG, cooldown, stale state, denial, logout")
            finally:
                server.should_exit = True
                thread.join(5)
                browser.close()


if __name__ == "__main__":
    main()
