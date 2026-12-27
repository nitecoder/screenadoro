"""Preview timeline. All timestamps are monotonic seconds supplied by the caller."""
from dataclasses import dataclass
from math import ceil

DIGIT_INTERVAL = 10
FADE_SECONDS = 1.2
FOCUS_SECONDS = 25 * 60
BREAK_SECONDS = 5 * 60
FLIGHT = 1.65
TURN = 1.05
BELL = 1.34


def ease(value):
    x = max(0, min(1, value))
    return x * x * (3 - 2 * x)


def clock(seconds):
    minutes, seconds = divmod(seconds, 60)
    return f"{minutes:02}:{seconds:02}"


def digits(remaining):
    rounded = max(0, ceil((remaining - 1e-8) / DIGIT_INTERVAL) * DIGIT_INTERVAL)
    following = max(0, rounded - DIGIT_INTERVAL)
    fade = 0 if rounded == 0 else 1 - (remaining - following) / FADE_SECONDS
    return clock(rounded), clock(following), max(0, min(1, fade))


@dataclass(frozen=True)
class Frame:
    phase: str = "Off"
    progress: float = 0
    flight: float = 1
    turn: float = 1
    bell: float = 0
    remaining: float | None = None


class Preview:
    """Real or accelerated countdown with wall-speed animations."""

    def __init__(self, speed=1):
        self.speed = speed
        self.state = "Off"
        self.started = 0
        self.paused = None
        self.warned = False
        self.origin = Frame()
        self.drain = 0

    def enter(self, state, now):
        self.state = state
        self.started = now
        self.paused = None
        self.warned = False

    def set_speed(self, speed, now):
        """Preserve elapsed timer time, including when switching while paused."""
        if speed <= 0:
            raise ValueError("Speed must be positive")
        if self.state in ("Focus", "Break"):
            anchor = now if self.paused is None else self.paused
            elapsed = (anchor - self.started) * self.speed
            self.started = anchor - elapsed / speed
        self.speed = speed

    def toggle(self, now):
        if self.state == "Off":
            self.enter("Starting", now)
        elif self.state == "Ready":
            self.enter("Turning to focus", now)
        elif self.state in ("Focus", "Break"):
            if self.paused is None:
                self.paused = now
            else:
                self.started += now - self.paused
                self.paused = None

    def stop(self, frame, now):
        self.origin = frame
        self.drain = .4 + 1.32 * frame.progress if frame.phase == "Focus" else 0
        self.enter("Ending", now)

    def sample(self, now):
        """Advance to the current frame and emit a sound only at its boundary."""
        elapsed = (self.paused if self.paused is not None else now) - self.started
        if self.state == "Off":
            return Frame(), None
        if self.state == "Ending":
            f = self.origin
            if elapsed < self.drain:
                return Frame("Focus", f.progress * (1 - ease(elapsed / self.drain))), None
            flight = 1 - (elapsed - self.drain) / FLIGHT
            if flight > 0:
                return Frame(f.phase, 0 if self.drain else f.progress, flight), None
            self.enter("Off", now)
            return Frame(), None
        if self.state == "Starting":
            if elapsed < FLIGHT:
                return Frame("Focus", flight=elapsed / FLIGHT), None
            self.enter("Focus", now)
            return Frame("Focus", remaining=FOCUS_SECONDS), "start"
        if self.state == "Complete":
            if elapsed < BELL:
                return Frame("Focus", 1, bell=elapsed / BELL, remaining=0), None
            self.enter("Turning to break", now)
            elapsed = 0
        if self.state.startswith("Turning"):
            to_focus = self.state == "Turning to focus"
            if elapsed < TURN:
                turn = 2 * ease(elapsed / TURN) - 1
                focus = (turn >= 0) == to_focus
                length = FOCUS_SECONDS if focus else BREAK_SECONDS
                return Frame("Focus" if focus else "Break", float(turn < 0),
                             turn=abs(turn), remaining=0 if turn < 0 else length), None
            phase = "Focus" if to_focus else "Break"
            self.enter(phase, now)
            return Frame(phase, remaining=FOCUS_SECONDS if to_focus else BREAK_SECONDS), (
                "start" if to_focus else None)
        if self.state == "Ready":
            return Frame("Break", 1, remaining=0), None

        focus = self.state == "Focus"
        length = FOCUS_SECONDS if focus else BREAK_SECONDS
        left = max(0, length - elapsed * self.speed)
        cue = None
        frame = Frame(self.state, 1 - left / length, remaining=left)
        if left == 0:
            self.enter("Complete" if focus else "Ready", now)
            cue = "done" if focus else None
        elif not self.warned and left <= (300 if focus else 30):
            self.warned = True
            cue = "five" if focus else "ready"
        return frame, cue
