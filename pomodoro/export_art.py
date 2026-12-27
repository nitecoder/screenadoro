"""Rebuild the static artwork from the offline reference with Playwright and Chrome."""
import base64
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
LAYERS = {
    "leaves": "crown(false, false)",
    "ripe": "crown(true, false)",
    "beach": "beach(0, false, true)",
    "panel": "trayBeach(true)",
    # Qt draws the minute scale under the fixed pointer.
    "empty": "tomato(0, 0, false, '', skin, false, false)",
    "full": "tomato(1, 0, false, '', skin, false, false)",
    "empty-small": "tomato(0, 0, true, '', skin, false)",
    "full-small": "tomato(1, 0, true, '', skin, false)",
}


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page()
        page.add_init_script("window.requestAnimationFrame = () => 0")
        page.goto((ROOT.parent / "docs/pomodoro/prototype.html").as_uri())
        for name, draw in LAYERS.items():
            size = 192 if name.endswith("small") or name == "panel" else 1024
            encoded = page.evaluate(f"""() => {{
                const canvas = fresh({size});
                c = context(canvas);
                {draw};
                return canvas.toDataURL().split(',')[1];
            }}""")
            (ROOT / "art" / f"{name}.png").write_bytes(base64.b64decode(encoded))
        browser.close()


if __name__ == "__main__":
    main()
