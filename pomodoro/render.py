"""Paint in the same 512-unit coordinate system as the browser prototype."""
from math import atan2, ceil, cos, degrees, pi, sin
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QRadialGradient

from .timer import FOCUS_SECONDS, digits, ease

ART = Path(__file__).with_name("art")
BOUNDS = QRectF(0, 0, 512, 512)


def line(p, x, y, end_x, end_y, color, width):
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.drawLine(QPointF(x, y), QPointF(end_x, end_y))


def text(p, frame):
    current, upcoming, fade = digits(frame.remaining)
    focus = frame.phase == "Focus"
    font = QFont("Arial")
    font.setPixelSize(85)
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor("#fff9e8" if focus else "#733804"))
    for i, offset in enumerate((-82, -35, 0, 35, 82)):
        rect = QRectF(226 + offset, 184 if focus else 209, 60, 100)
        if current[i] == upcoming[i] or not fade:
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, current[i])
            continue
        p.save()
        opacity = p.opacity()
        p.setOpacity(opacity * (1 - ease(fade / .64)))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, current[i])
        p.setOpacity(opacity * ease((fade - .36) / .64))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, upcoming[i])
        p.restore()


def sun(p, progress, time, light, mini):
    # Beach lighting stays fixed while the break sun shimmers.
    glow = QRadialGradient(256, 256, 270)
    glow.setColorAt(.5, QColor(255, 226, 86, 60 + int(light * 80)))
    glow.setColorAt(1, QColor(255, 215, 60, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(glow)
    p.drawEllipse(QPointF(256, 256), 270, 270)
    for i in range(24):
        amount = min(1, max(0, i + 1 - progress * 24)) * (1 - light)
        p.save()
        p.translate(256, 256)
        p.rotate(-15 * i)
        if light and not mini and i % 2 == 0:
            line(p, 0, -143, 0, -213, QColor(255, 254, 185, int(70 * light)), 17)
        if amount:
            length = (65 - 23 * (i % 2) + sin(time * 3.8 - i) * 5) * amount
            line(p, 0, -165, 0, -165 - length, "#ffa91a", (20 if mini else 14) * amount)
        p.restore()
    face = QRadialGradient(222 + 13 * sin(time * 2.4) * (1 - light), 194, 217)
    for stop, color in [(0, "#fff193"), (.38, "#ffdc52"), (.66, "#ffc526"),
                        (.87, "#ffac13"), (1, "#e9790c")]:
        face.setColorAt(stop, QColor(color))
    p.setBrush(face)
    p.setPen(QPen(QColor("#ef9809"), 2))
    p.drawEllipse(QPointF(256, 256), 144, 144)
    p.setPen(QPen(QColor("#fff7c2"), 6))
    p.drawArc(QRectF(130, 130, 252, 252), 110 * 16, 44 * 16)
    if not mini:
        for i, (x, y) in enumerate([(217, 178), (317, 331), (190, 311), (340, 202)]):
            r = 2 + 10 * ((sin(time * 3 + i * 1.4) + 1) / 2) ** 3
            line(p, x - r, y, x + r, y, "#fffce3", 3)
            line(p, x, y - r, x, y + r, "#fffce3", 3)


# The eight cubic segments in the reference and the matching arcs on the sun.
OUTLINE = (
    (213, 99, 154, 97, 111, 130), (72, 158, 49, 217, 53, 280),
    (56, 346, 94, 402, 152, 420), (192, 433, 221, 424, 256, 426),
    (302, 431, 343, 431, 380, 412), (441, 381, 465, 323, 459, 248),
    (456, 184, 421, 130, 368, 112), (330, 99, 296, 101, 256, 112),
)


def silhouette(ripe):
    shape = QPainterPath(QPointF(256, 112))
    k = 144 * .26521649
    for i, segment in enumerate(OUTLINE):
        a = -(2 + i) * pi / 4
        b = a - pi / 4
        arc = (256 + 144*cos(a) + k*sin(a), 256 + 144*sin(a) - k*cos(a),
               256 + 144*cos(b) - k*sin(b), 256 + 144*sin(b) + k*cos(b),
               256 + 144*cos(b), 256 + 144*sin(b))
        shape.cubicTo(*(x + (y - x) * ripe for x, y in zip(arc, segment)))
    shape.closeSubpath()
    return shape


def minute_labels():
    """Cache outlines so the printed numbers can move by fractions of a pixel."""
    font = QFont("Arial")
    font.setBold(True)
    font.setPixelSize(19)
    labels = {}
    for minute in range(60):
        path = QPainterPath()
        path.addText(0, 0, font, str(minute))
        labels[minute] = path.translated(-path.boundingRect().center().x(), 36)
    return labels


# Magnify the section under the pointer. A full 60-minute ring moves only
# 0.24 pixels per second at the default window size.
VISIBLE_MINUTES = 6
TICKS_PER_MINUTE = 6


def minute_scale(p, labels, seconds):
    """Move a curved strip past the pointer using unrounded countdown time."""
    center = seconds * TICKS_PER_MINUTE / 60
    span = VISIBLE_MINUTES * TICKS_PER_MINUTE
    ink = QColor("#ffefda")
    p.save()
    p.setClipPath(silhouette(1), Qt.ClipOperation.IntersectClip)
    for tick in range(ceil(center - span / 2), ceil(center + span / 2)):
        angle = (tick - center) * pi / span
        depth = cos(angle)
        if depth < .04:
            continue
        p.save()
        p.setOpacity(p.opacity() * ease(depth / .45))
        p.translate(256 + 201 * sin(angle), 273 + 37 * depth)
        p.rotate(degrees(atan2(-37 * sin(angle), 201 * depth)))
        p.scale(depth, .65 + .35 * depth)
        minute, part = divmod(tick, TICKS_PER_MINUTE)
        if part == 0:
            line(p, 0, 0, 0, 16, ink, 3.2)
            p.fillPath(labels[minute % 60], ink)
        else:
            line(p, 0, 0, 0, 11 if part == TICKS_PER_MINUTE // 2 else 6, ink, 2)
        p.restore()
    p.restore()


class Renderer:
    def __init__(self, spin_dial=True):
        self.spin_dial = spin_dial
        self.labels = minute_labels()
        self.images = {}
        for name in ("beach", "panel", "leaves", "ripe", "empty", "full", "empty-small", "full-small"):
            image = QImage(str(ART / f"{name}.png"))
            if image.isNull():
                raise RuntimeError(f"Missing artwork: {name}")
            self.images[name] = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)

    def ripen(self, p, time, mini, ripe):
        if not ripe:
            sun(p, 1, time, 1, mini)
            return
        shape = silhouette(ripe)
        p.save()
        p.setClipPath(shape)
        p.save()
        p.translate(256, 256)
        p.scale(1 + .65 * ripe, 1 + .45 * ripe)
        p.translate(-256, -256)
        sun(p, 1, time, 1, mini)
        p.restore()
        p.setOpacity(ripe)
        p.drawImage(BOUNDS, self.images["empty-small" if mini else "empty"])
        if not mini:
            minute_scale(p, self.labels, FOCUS_SECONDS if self.spin_dial else 0)
        p.restore()
        scale = ease((ripe - .25) / .7)
        if scale:
            p.save()
            p.translate(256, 120)
            p.scale(scale, scale)
            p.translate(-256, -120)
            p.drawImage(BOUNDS, self.images["leaves"])
            p.restore()

    def tomato(self, p, frame, time, mini):
        suffix = "-small" if mini else ""
        progress = frame.progress
        if 0 < frame.bell < 1:
            for i in range(20):
                u = ease(frame.bell * 1.4 - .05 * (i % 3))
                if 0 < u < 1:
                    p.save()
                    p.translate(256, 256)
                    p.rotate(i * 18)
                    start = 208 + 23 * u
                    line(p, 0, -start, 0, -start - 24 * sin(pi * u),
                         "#ff8118", (16 if mini else 7) * sin(pi * u))
                    p.restore()
        if progress >= 1:
            p.drawImage(BOUNDS, self.images["full" + suffix])
            return
        p.drawImage(BOUNDS, self.images["empty" + suffix])
        if progress <= 0:
            return
        level = 429 - 326 * progress
        wave = QPainterPath()
        wave.moveTo(28, 465)
        for x in range(28, 485, 6):
            y = level + 5 * (sin(x * .024 - time * 2.65) + .42 * sin(x * .046 + time * 1.9))
            wave.lineTo(x, y)
        wave.lineTo(484, 465)
        wave.closeSubpath()
        p.save()
        p.setClipPath(wave)
        p.setClipPath(silhouette(1), Qt.ClipOperation.IntersectClip)
        p.drawImage(BOUNDS, self.images["full" + suffix])
        p.strokePath(wave, QPen(QColor(255, 205, 148, 160), 5))
        p.restore()

    def paint(self, p, size, frame, time, mini=False):
        p.save()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.scale(size / 512, size / 512)
        flight = 0 if frame.phase == "Off" else frame.flight
        f = ease(flight)
        if not mini:
            p.save()
            p.translate(256, 455)
            p.scale(1, .075)
            shade = QRadialGradient(0, 0, 177)
            shade.setColorAt(0, QColor(77, 44, 25, 48))
            shade.setColorAt(1, QColor(77, 44, 25, 0))
            p.setBrush(shade)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(), 177, 177)
            p.restore()
        if flight < 1:
            p.save()
            p.setOpacity(1 - ease((flight - .04) / .79))
            p.drawImage(BOUNDS, self.images["panel" if mini else "beach"])
            p.restore()
        x, y, radius = (113, 146, 70) if mini else (144, 144, 44)
        p.translate(x + (256 - x) * f + 16 * sin(f * pi), y + (256 - y) * f - 24 * sin(f * pi))
        scale = radius / 144 * (1 - f) + f
        if mini:
            scale *= 1 + .16 * f
        p.scale(scale * max(.001, frame.turn), scale)
        p.translate(-256, -256)
        if frame.phase == "Focus":
            if flight < 1:
                self.ripen(p, time, mini, ease((flight - .13) / .8))
            else:
                self.tomato(p, frame, time, mini)
                if not mini:
                    # While draining, the hidden countdown rewinds with the fill.
                    seconds = frame.remaining
                    if seconds is None:
                        seconds = FOCUS_SECONDS * (1 - frame.progress)
                    minute_scale(p, self.labels, seconds if self.spin_dial else 0)
                p.drawImage(BOUNDS, self.images["ripe" if frame.progress >= 1 else "leaves"])
        else:
            sun(p, frame.progress, time, ease((1 - flight) * 2.35), mini)
        if frame.remaining is not None and not mini:
            text(p, frame)
        p.restore()
