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


def main():
    app = QApplication([])
    with patch("pomodoro.__main__.monotonic", return_value=0) as now:
        w = Window()
        assert w.speed.currentData() == 1
        w.speed.setCurrentIndex(1)
        assert w.timer.speed == 60
        w.show()
        app.processEvents()
        w.sound.click()
        w.action.click()
        for second in (1, 2, 12, 25, 30, 30.5, 32, 32.5, 34, 38.5, 39):
            now.return_value = second
            w.update_frame()
            assert not w.grab().isNull()
            assert not w.tray.icon().isNull()
            if second == 2:
                w.speed.setCurrentIndex(0)
                assert w.timer.speed == 1
                initial = scale_image(w.dial)
                now.return_value = 4
                w.update_frame()
                assert initial != scale_image(w.dial)
                w.action.click()
                paused = scale_image(w.dial)
                now.return_value = 4.5
                w.update_frame()
                assert paused == scale_image(w.dial)
                w.action.click()
                w.spin.click()
                fixed = scale_image(w.dial)
                now.return_value = 5
                w.update_frame()
                assert fixed == scale_image(w.dial)
                w.spin.click()
                w.speed.setCurrentIndex(1)
            if second == 12:
                w.action.click()
                assert w.action.text() == "Resume"
                w.action.click()
                with patch.object(QSystemTrayIcon, "isSystemTrayAvailable", return_value=True):
                    w.close()
                    assert not w.isVisible() and w.tick.isActive()
                w.reveal()
        assert w.timer.state == "Ready"
        w.end.click()
        now.return_value = 41
        w.update_frame()
        assert w.timer.state == "Off"
        w.tray.hide()
        w.close()
    print("PASS: Qt preview, tray lifecycle, controls and complete demo round")


if __name__ == "__main__":
    main()
