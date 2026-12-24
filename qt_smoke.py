"""Optional headless dialog check using PySide6. No desktop bus or capture."""

import io
import os
from contextlib import redirect_stdout
from unittest.mock import Mock

from test_desktop import backend


def main():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtCore import QTimer
    from PySide6.QtSvgWidgets import QSvgWidget
    from PySide6.QtWidgets import QApplication, QDialog, QPushButton

    app = QApplication(["ScreenaDoro test"])
    desktop = backend()
    desktop.active = Mock(return_value="test")
    for mode, expected in (("important", "ack"), ("shark", "ack"), ("important", "closed")):

        def respond(mode=mode, expected=expected):
            dialog = app.activeModalWidget()
            assert isinstance(dialog, QDialog)
            if mode == "shark":
                assert dialog.findChild(QSvgWidget).renderer().isValid()
            if expected == "ack":
                dialog.findChild(QPushButton).click()
            else:
                dialog.close()

        QTimer.singleShot(200, respond)
        with redirect_stdout(io.StringIO()) as output:
            desktop.popup("test", mode, "Dinner is ready!")
        assert output.getvalue().splitlines() == ["sent", expected]
    desktop.active = Mock(side_effect=["test", RuntimeError("LOCKED")])
    with redirect_stdout(io.StringIO()) as output:
        desktop.popup("test", "important", "Session check")
    assert output.getvalue().splitlines() == ["sent", "closed"]
    print("PASS: Important and Shark acknowledgment, illustration and dismissal")


if __name__ == "__main__":
    main()
