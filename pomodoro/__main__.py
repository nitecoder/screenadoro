"""Run with python3 -m pomodoro [--demo | --real-time] [--no-spin-dial]."""
import argparse
from pathlib import Path
import sys
from time import monotonic

from PySide6.QtCore import QProcess, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QHBoxLayout, QLabel, QMenu, QMessageBox,
    QPushButton, QSlider, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from .render import Renderer
from .timer import Frame, Preview, digits

SOUNDS = Path(__file__).resolve().parents[1] / "docs/pomodoro/sounds"
CUES = {
    "start": "01-start-focus.wav",
    "five": "02-five-minutes.wav",
    "done": "03-focus-complete.wav",
    "ready": "04-thirty-seconds.wav",
}


class Dial(QWidget):
    def __init__(self, renderer):
        super().__init__()
        self.renderer = renderer
        self.frame = Frame()
        self.time = 0
        self.setMinimumSize(240, 240)

    def sizeHint(self):
        return QSize(388, 388)

    def paintEvent(self, event):
        size = min(self.width(), self.height())
        with QPainter(self) as painter:
            painter.translate((self.width() - size) / 2, (self.height() - size) / 2)
            self.renderer.paint(painter, size, self.frame, self.time)


class Window(QWidget):
    def __init__(self, demo=False, spin_dial=True):
        super().__init__()
        self.setWindowTitle("ScreenaDoro · Preview")
        self.setStyleSheet("""
            QWidget { background: #fcf9f1; color: #26362d; font-size: 14px; }
            QLabel { font-size: 17px; font-weight: 600; }
            QPushButton { background: #eee9dd; border: none; border-radius: 19px;
                          padding: 11px 23px; font-weight: 600; }
            QPushButton:hover { background: #e6dfce; }
            QPushButton#action { background: #214737; color: white; }
            QPushButton#action:hover { background: #31634c; }
            QPushButton:disabled { color: #98998d; }
            QPushButton:focus { border: 2px solid #d69d40; padding: 9px 21px; }
            QMenu::item:selected { background: #dedacd; }
        """)
        self.timer = Preview(60 if demo else 1)
        self.dial = Dial(Renderer(spin_dial))
        self.speed = QComboBox()
        self.speed.setAccessibleName("Preview speed")
        self.speed.addItem("Real time", 1)
        self.speed.addItem("60× preview", 60)
        self.speed.setCurrentIndex(int(demo))
        self.speed.currentIndexChanged.connect(self.change_speed)
        self.spin = QCheckBox("Rotate dial")
        self.spin.setToolTip("Move the minute scale under the pointer as focus time runs down")
        self.spin.setChecked(spin_dial)
        self.spin.toggled.connect(self.change_dial)
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.action = QPushButton()
        self.action.setObjectName("action")
        self.action.clicked.connect(self.toggle)
        self.end = QPushButton("End session")
        self.end.clicked.connect(self.end_session)
        self.pin = QCheckBox("Keep on top")
        self.pin.toggled.connect(self.pin_window)
        self.audio = QProcess(self)
        self.audio.errorOccurred.connect(self.audio_error)
        self.sound = QCheckBox("Sound")
        self.sound.setChecked(True)
        self.sound.toggled.connect(self.set_sound)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setAccessibleName("Volume")
        self.volume.setRange(0, 100)
        self.volume.setValue(72)
        self.volume.setMaximumWidth(90)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.addWidget(self.label)
        layout.addWidget(self.dial, 1)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.action)
        buttons.addWidget(self.end)
        buttons.addStretch()
        layout.addLayout(buttons)
        layout.addSpacing(12)
        preview = QHBoxLayout()
        preview.addWidget(self.speed)
        preview.addStretch()
        preview.addWidget(self.spin)
        layout.addLayout(preview)
        options = QHBoxLayout()
        options.addWidget(self.pin)
        options.addStretch()
        options.addWidget(self.sound)
        options.addWidget(self.volume)
        layout.addLayout(options)

        self.tray = QSystemTrayIcon(self)
        self.menu = QMenu(self)
        self.menu.addAction("Show timer", self.reveal)
        self.menu.addAction("Quit timer", self.quit_timer)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.activate)
        self.last_icon = None
        self.tick = QTimer(self)
        self.tick.timeout.connect(self.update_frame)
        self.update_frame()
        self.tray.show()

    def change_speed(self):
        self.timer.set_speed(self.speed.currentData(), monotonic())
        self.update_frame()

    def change_dial(self, checked):
        self.dial.renderer.spin_dial = checked
        self.dial.update()

    def pin_window(self, checked):
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, checked)
        self.show()

    def activate(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.reveal()

    def reveal(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.update_frame()

    def closeEvent(self, event):
        if self.tray.isSystemTrayAvailable():
            self.hide()
            event.ignore()
        elif not self.confirm_exit():
            event.ignore()

    def confirm_exit(self):
        if self.timer.state in ("Off", "Ready", "Ending"):
            return True
        return QMessageBox.question(
            self, "Quit timer", "End the session and quit the timer?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes

    def quit_timer(self):
        if self.confirm_exit():
            QApplication.quit()

    def toggle(self):
        self.timer.toggle(monotonic())
        self.update_frame()

    def end_session(self):
        self.audio.kill()
        self.timer.stop(self.dial.frame, monotonic())
        self.update_frame()

    def set_sound(self, enabled):
        self.volume.setEnabled(enabled)
        if not enabled:
            self.audio.kill()

    def audio_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.sound.setChecked(False)
            self.sound.setText("Audio unavailable")
            self.sound.setEnabled(False)

    def play(self, cue):
        if not self.sound.isChecked() or not self.volume.value():
            return
        volume = str(self.volume.value() / 100)
        path = str(SOUNDS / CUES[cue])
        if sys.platform == "darwin":
            self.audio.start("/usr/bin/afplay", ["-v", volume, path])
        else:
            self.audio.start("/usr/bin/pw-play", ["--volume", volume, path])

    def update_frame(self):
        now = monotonic()
        frame, cue = self.timer.sample(now)
        self.dial.frame = frame
        self.dial.time = now
        visible = self.isVisible() and not self.isMinimized()
        if visible:
            self.dial.update()
        if cue:
            self.play(cue)
        state = self.timer.state
        paused = self.timer.paused is not None
        counting = state in ("Focus", "Break")
        steady = counting or state in ("Ready", "Off")
        title = state + (" · Paused" if paused else "")
        self.label.setText(title)
        self.action.setText("Resume" if paused else "Pause" if counting else "Start focus")
        self.action.setEnabled(steady)
        self.end.setEnabled(steady and state != "Off")
        time = digits(frame.remaining)[0] if frame.remaining is not None else ""
        tip = f"ScreenaDoro · {title} {time}".strip()
        if self.tray.toolTip() != tip:
            self.tray.setToolTip(tip)
        # Keep the hidden window idle. Repaint the panel only for meaningful progress.
        key = (state, int(frame.progress * 100))
        if not steady or key != self.last_icon:
            pixmap = QPixmap(96, 96)
            pixmap.fill(Qt.GlobalColor.transparent)
            with QPainter(pixmap) as painter:
                self.dial.renderer.paint(painter, 96, frame, now, mini=True)
            icon = QIcon(pixmap)
            self.tray.setIcon(icon)
            self.setWindowIcon(icon)
            self.last_icon = key
        delay = 33 if visible or not steady else 100 if self.timer.speed > 1 else 500
        if self.tick.interval() != delay:
            self.tick.start(delay)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    speed = parser.add_mutually_exclusive_group()
    speed.add_argument("--demo", action="store_true", help="Start the countdown at 60×")
    speed.add_argument("--real-time", action="store_false", dest="demo",
                       help="Use real time (default)")
    parser.add_argument("--spin-dial", action=argparse.BooleanOptionalAction, default=True,
                        help="Rotate the minute scale during focus (default on)")
    args = parser.parse_args()
    app = QApplication([sys.argv[0]])
    app.setApplicationName("ScreenaDoro")
    window = Window(args.demo, args.spin_dial)
    app.aboutToQuit.connect(window.audio.kill)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
