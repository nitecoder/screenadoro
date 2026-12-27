"""Exercise real Qt controls and both rendering sizes without a desktop."""
import os
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from .__main__ import QApplication, QSystemTrayIcon, Window


def scale_image(dial):
    """Crop to the minute marks, away from the digits and initial liquid fill."""
    pixmap = dial.grab()
    size = min(pixmap.width(), pixmap.height())
    x = (pixmap.width() - size) // 2
    y = (pixmap.height() - size) // 2 + int(.60 * size)
    return pixmap.copy(x, y, size, int(.10 * size)).toImage()


def tick_position(image):
    """Locate the long cream tick near the pointer below the shorter ticks."""
    width = image.width()
    y = round(width * 322 / 512) - int(width * .60)
    candidates = range(int(width * .46), int(width * .54))
    return max(candidates, key=lambda x: image.pixelColor(x, y).green())


def main():
    app = QApplication([])
    with patch("pomodoro.__main__.monotonic", return_value=0) as now:
        w = Window()
        assert w.speed.currentData() == 1
        w.show()
        app.processEvents()
        w.sound.click()
        w.action.click()
        for second in (1, 2, 12, 28, 33, 33.5, 35, 35.5, 37, 41.5, 42):
            now.return_value = second
            w.update_frame()
            assert not w.grab().isNull()
            assert not w.tray.icon().isNull()
            if second == 2:
                initial = scale_image(w.dial)
                assert w.dial.frame.remaining == 1500
                now.return_value = 7
                w.update_frame()
                # The 25-minute tick must visibly move before the first digit fade.
                moved = scale_image(w.dial)
                assert w.dial.frame.remaining == 1495
                assert tick_position(moved) - tick_position(initial) > initial.width() * .012
                w.action.click()
                paused = scale_image(w.dial)
                now.return_value = 7.5
                w.update_frame()
                assert paused == scale_image(w.dial)
                w.action.click()
                w.spin.click()
                fixed = scale_image(w.dial)
                now.return_value = 8
                w.update_frame()
                assert fixed == scale_image(w.dial)
                w.spin.click()
                w.speed.setCurrentIndex(1)
                assert w.timer.speed == 60
            if second == 12:
                w.action.click()
                assert w.action.text() == "Resume"
                remaining = w.dial.frame.remaining
                w.speed.setCurrentIndex(0)
                assert w.timer.speed == 1 and w.dial.frame.remaining == remaining
                w.speed.setCurrentIndex(1)
                w.action.click()
                with patch.object(QSystemTrayIcon, "isSystemTrayAvailable", return_value=True):
                    w.close()
                    assert not w.isVisible() and w.tick.isActive()
                w.reveal()
        assert w.timer.state == "Ready"
        w.end.click()
        now.return_value = 44
        w.update_frame()
        assert w.timer.state == "Off"
        w.tray.hide()
        w.close()
    print("PASS: Qt preview, tray lifecycle, controls and complete demo round")


if __name__ == "__main__":
    main()
