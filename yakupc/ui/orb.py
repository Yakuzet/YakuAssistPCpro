import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient, QConicalGradient
from PySide6.QtWidgets import QWidget

from .theme import STATE_COLORS


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t), int(a.alpha() + (b.alpha() - a.alpha()) * t))


class Orb(QWidget):
    def __init__(self, parent=None, size=84):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.state = "sleep"
        self.live = False
        self.level = 0.0
        self._shown_level = 0.0
        self.c1, self.c2 = STATE_COLORS["sleep"]
        self._target = STATE_COLORS["sleep"]
        self.t0 = time.time()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)

    def set_state(self, state):
        self.state = state
        self._target = STATE_COLORS.get(state, STATE_COLORS["sleep"])
        self.timer.setInterval(33 if state in ("sleep", "muted") else 16)

    def set_level(self, v):
        self.level = max(0.0, min(1.0, v * 9))

    def _tick(self):
        self.c1 = _mix(self.c1, self._target[0], 0.08)
        self.c2 = _mix(self.c2, self._target[1], 0.08)
        self._shown_level += (self.level - self._shown_level) * 0.25
        self.level *= 0.92
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2
        t = time.time() - self.t0
        base = min(w, h) / 2 - 6
        st = self.state
        lvl = self._shown_level if st in ("listen", "wake", "hearing", "speaking") else 0.0
        if st in ("sleep", "muted"):
            breath = 0.5 + 0.5 * math.sin(t * 1.4)
            r = base * (0.80 + 0.03 * breath)
            glow_a = 50 + 40 * breath
        elif st in ("thinking", "transcribing", "loading", "model"):
            r = base * (0.84 + 0.02 * math.sin(t * 6))
            glow_a = 120
        else:
            r = base * (0.84 + 0.14 * lvl + 0.015 * math.sin(t * 3))
            glow_a = 130 + 100 * lvl

        glow = QRadialGradient(QPointF(cx, cy), base + 6)
        gc = QColor(self.c1)
        gc.setAlpha(int(min(255, glow_a)))
        glow.setColorAt(0.45, gc)
        gc2 = QColor(self.c2)
        gc2.setAlpha(0)
        glow.setColorAt(1.0, gc2)
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(cx, cy), base + 6, base + 6)

        body = QRadialGradient(QPointF(cx - r * 0.35, cy - r * 0.4), r * 1.6)
        body.setColorAt(0.0, _mix(self.c1, QColor(255, 255, 255), 0.45))
        body.setColorAt(0.45, self.c1)
        body.setColorAt(1.0, _mix(self.c2, QColor(8, 10, 18), 0.35))
        p.setBrush(body)
        path = QPainterPath()
        n = 64
        wob = 0.0 if st in ("sleep", "muted") else (0.05 + 0.10 * lvl)
        for i in range(n + 1):
            a = 2 * math.pi * i / n
            rr = r * (1 + wob * math.sin(3 * a + t * 2.2) * 0.5 + wob * math.sin(5 * a - t * 3.1) * 0.3)
            pt = QPointF(cx + rr * math.cos(a), cy + rr * math.sin(a))
            if i == 0:
                path.moveTo(pt)
            else:
                path.lineTo(pt)
        p.drawPath(path)

        hl = QRadialGradient(QPointF(cx - r * 0.3, cy - r * 0.45), r * 0.7)
        hl.setColorAt(0, QColor(255, 255, 255, 110))
        hl.setColorAt(1, QColor(255, 255, 255, 0))
        p.setBrush(hl)
        p.drawEllipse(QPointF(cx - r * 0.25, cy - r * 0.35), r * 0.55, r * 0.42)

        if st in ("thinking", "transcribing", "loading", "model"):
            con = QConicalGradient(QPointF(cx, cy), -t * 240)
            a1 = QColor(self.c1)
            a1.setAlpha(255)
            a2 = QColor(self.c2)
            a2.setAlpha(0)
            con.setColorAt(0, a1)
            con.setColorAt(0.5, a2)
            con.setColorAt(1, a1)
            pen = QPen(con, 3)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            rr = base + 1
            p.drawArc(QRectF(cx - rr, cy - rr, rr * 2, rr * 2), int(-t * 300 * 16) % (360 * 16), 250 * 16)

        if self.live:
            pen = QPen(QColor(74, 222, 128, int(150 + 80 * math.sin(t * 3))), 2)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            rr = base + 3.5
            p.drawEllipse(QPointF(cx, cy), rr, rr)
        p.end()
