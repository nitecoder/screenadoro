"""Exercise real Qt controls and both rendering sizes without a desktop."""
import os
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from .__main__ import QApplication, QSystemTrayIcon, Window


def main():
    app = QApplication([])
    with patch("pomodoro.__main__.monotonic", return_value=0) as now:
        w = Window(demo=True)
        w.show()
        app.processEvents()
        w.sound.click()
        w.action.click()
        for second in (1, 2, 12, 22, 27, 27.5, 29, 29.5, 31, 35.5, 36):
            now.return_value = second
            w.update_frame()
            assert not w.grab().isNull()
            assert not w.tray.icon().isNull()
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
        now.return_value = 38
        w.update_frame()
        assert w.timer.state == "Off"
        w.tray.hide()
        w.close()
    print("PASS: Qt preview, tray lifecycle, controls and complete demo round")


if __name__ == "__main__":
    main()
