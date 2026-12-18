from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QLinearGradient, QGuiApplication, QAction
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget

from . import desktop, theme
from .orb import Orb


class IconButton(QPushButton):
    def __init__(self, glyph, tip, parent=None):
        super().__init__(glyph, parent)
        self.setToolTip(tip)
        self.setFixedSize(28, 28)
        self.setCursor(Qt.PointingHandCursor)
        self.setFont(theme.font(11))
        self.set_bright(False)

    def set_bright(self, on):
        idle = "#d4d9e4" if on else "rgba(170,178,196,0.75)"
        self.setStyleSheet(f"QPushButton {{ background: transparent; border: none; border-radius: 14px; padding: 0px; margin: 0px; min-width: 28px; max-width: 28px; min-height: 28px; max-height: 28px; font-size: 15px; color: {idle}; font-family: 'Segoe Fluent Icons','Segoe MDL2 Assets'; }}"
                           f"QPushButton:hover {{ background: rgba(255,255,255,0.10); color: {theme.TEXT}; }}"
                           f"QPushButton:checked {{ color: {theme.ERR}; }}")


class DesktopWidget(QWidget):
    activate = Signal()
    open_panel = Signal()
    open_settings = Signal()
    toggle_mute = Signal()
    start_tour = Signal()
    quit = Signal()
    toggle_live = Signal()

    W, H = 340, 118

    def __init__(self, settings):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.NoDropShadowWindowHint)
        self.s = settings
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("YakuAssistPCpro")
        self.raised_for_talk = False
        self.hover = False
        self.state = "loading"
        self.live = False
        scale = max(0.7, min(1.5, float(settings.widget_scale)))
        self.setFixedSize(int(self.W * scale), int(self.H * scale))

        self.orb = Orb(self, size=int(86 * scale))
        self.orb.setCursor(Qt.PointingHandCursor)
        self.orb.mousePressEvent = lambda e: self.activate.emit() if e.button() == Qt.LeftButton else None
        self.orb.setToolTip("Tıkla: uyanma sözcüğü olmadan dinlemeye başla")

        self.status = QLabel()
        self.status.setFont(theme.font(9.5 * scale, 600))
        self.status.setStyleSheet(f"color: {theme.ACCENT}; letter-spacing: 0.3px;")
        self.live_badge = QLabel("CANLI")
        self.live_badge.setFont(theme.font(7.5 * scale, 700))
        self.live_badge.setStyleSheet(f"color: #0b0d12; background: {theme.OK}; border-radius: 6px; padding: 1px 6px;")
        self.live_badge.hide()
        self.user = QLabel()
        self.user.setFont(theme.font(8.5 * scale))
        self.user.setStyleSheet(f"color: {theme.MUTED};")
        self.user.setWordWrap(False)
        self.reply = QLabel()
        self.reply.setFont(theme.font(9.5 * scale))
        self.reply.setStyleSheet(f"color: {theme.TEXT};")
        self.reply.setWordWrap(True)
        self.reply.setAlignment(Qt.AlignLeft | Qt.AlignTop)

        self.btn_mute = IconButton("", "Mikrofonu kapat / aç")
        self.btn_mute.setCheckable(True)
        self.btn_mute.setChecked(bool(settings.muted))
        self.btn_chat = IconButton("", "Sohbet paneli")
        self.btn_set = IconButton("", "Ayarlar")
        self.btn_close = IconButton("", "Kapat (asistandan çık)")
        self.btn_mute.clicked.connect(self.toggle_mute.emit)
        self.btn_chat.clicked.connect(self.open_panel.emit)
        self.btn_set.clicked.connect(self.open_settings.emit)
        self.btn_close.clicked.connect(self.quit.emit)
        self.buttons = QWidget(self)
        bl = QHBoxLayout(self.buttons)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(4)
        for b in (self.btn_mute, self.btn_chat, self.btn_set, self.btn_close):
            bl.addWidget(b)
        self._fade_buttons(False)

        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(self.status)
        top.addWidget(self.live_badge)
        top.addStretch(1)
        top.addWidget(self.buttons)
        right = QVBoxLayout()
        right.setSpacing(2)
        right.addLayout(top)
        right.addWidget(self.user)
        right.addWidget(self.reply, 1)
        lay = QHBoxLayout(self)
        m = int(14 * scale)
        lay.setContentsMargins(m, int(10 * scale), m, int(10 * scale))
        lay.setSpacing(int(12 * scale))
        lay.addWidget(self.orb, 0, Qt.AlignVCenter)
        lay.addLayout(right, 1)

        self.fade_timer = QTimer(self)
        self.fade_timer.setSingleShot(True)
        self.fade_timer.timeout.connect(self._idle_text)
        self.pin = None
        self.companions = []
        self.set_state("loading")
        self.place()

    def showEvent(self, e):
        super().showEvent(e)
        hwnd = int(self.winId())
        desktop.make_tool(hwnd, no_activate=True)
        if self.pin is None:
            self.pin = desktop.DesktopPin(self.pinned_hwnds, lambda: self.raised_for_talk)
            self.extra_pinned = []
        QTimer.singleShot(50, lambda: self.pin.update())

    def pinned_hwnds(self):
        out = [int(self.winId())]
        for w in self.companions:
            if w.isVisible():
                out.append(int(w.winId()))
        return out

    def place(self):
        scr = QGuiApplication.primaryScreen().availableGeometry()
        margin = 18
        c = self.s.corner
        x = scr.right() - self.width() - margin if "right" in c else scr.left() + margin
        y = scr.top() + margin if "top" in c else scr.bottom() - self.height() - margin
        dpr = QGuiApplication.primaryScreen().devicePixelRatio() or 1.0
        icons = [tuple(v / dpr for v in r) for r in desktop.icon_rects()]
        x = int(desktop.avoid_icons(x, y, self.width(), self.height(), "right" in c, icons, scr.left(), scr.right() + 1))
        self.move(x, y)

    def anchor_rect(self):
        return self.geometry()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 22, 22)
        p.fillPath(path, theme.BG)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        c1, c2 = QColor(self.orb.c1), QColor(self.orb.c2)
        c1.setAlpha(120 if self.state not in ("sleep", "muted") else 45)
        c2.setAlpha(60 if self.state not in ("sleep", "muted") else 20)
        g.setColorAt(0, c1)
        g.setColorAt(0.5, QColor(255, 255, 255, 18))
        g.setColorAt(1, c2)
        p.setPen(QPen(g, 1.2))
        p.drawPath(path)
        p.end()

    def enterEvent(self, e):
        self._fade_buttons(True)

    def leaveEvent(self, e):
        self._fade_buttons(False)

    def _fade_buttons(self, hover):
        for b in (self.btn_mute, self.btn_chat, self.btn_set, self.btn_close):
            b.set_bright(hover)

    def contextMenuEvent(self, e):
        m = QMenu(self)
        m.addAction("Dinlemeye başla", self.activate.emit)
        m.addAction("Canlı sohbeti kapat" if self.live else "Canlı sohbet başlat", self.toggle_live.emit)
        m.addAction("Sohbet paneli", self.open_panel.emit)
        m.addAction("Ayarlar", self.open_settings.emit)
        m.addAction("Mikrofonu aç" if self.s.muted else "Mikrofonu kapat", self.toggle_mute.emit)
        m.addAction("Tanıtım turu", self.start_tour.emit)
        m.addSeparator()
        m.addAction("Çıkış", self.quit.emit)
        m.exec(e.globalPos())

    def set_state(self, state):
        if self.s.muted and state in ("sleep", "listen"):
            state = "muted"
        self.state = state
        self.orb.set_state(state)
        txt = theme.STATE_TEXT.get(state, "")
        self.status.setText(txt.format(wake=self.s.wake_phrase.title()))
        color = {"error": theme.ERR, "muted": theme.MUTED, "sleep": theme.MUTED, "thinking": theme.ACCENT2, "loading": theme.WARN, "model": theme.WARN}.get(state, theme.ACCENT)
        self.status.setStyleSheet(f"color: {color}; letter-spacing: 0.3px;")
        self.update()

    def set_live(self, on):
        self.live = on
        self.orb.live = on
        self.live_badge.setVisible(on)

    def set_level(self, v):
        self.orb.set_level(v)

    def show_user(self, text):
        self.fade_timer.stop()
        if not (text or "").strip():
            self.user.setText("")
            return
        fm = self.user.fontMetrics()
        self.user.setText(fm.elidedText("“" + text + "”", Qt.ElideRight, self.user.width() or 200))

    def show_reply(self, text):
        self.fade_timer.stop()
        fm = self.reply.fontMetrics()
        lines_w = (self.reply.width() or 200) * 2.6
        self.reply.setText(fm.elidedText(text, Qt.ElideRight, int(lines_w)))

    def idle_later(self, ms=25000):
        self.fade_timer.start(ms)

    def _idle_text(self):
        self.user.setText("")
        self.reply.setText("")

    def raise_for_talk(self, on: bool):
        hwnd = int(self.winId())
        if on:
            from ..tools import winput
            fg = winput.foreground()
            if winput.is_fullscreen(fg):
                return
            self.raised_for_talk = True
            for h in self.pinned_hwnds():
                desktop.to_top(h, topmost=True)
        else:
            if not self.raised_for_talk:
                return
            self.raised_for_talk = False
            for h in self.pinned_hwnds():
                desktop.clear_topmost(h)
            if self.pin:
                self.pin.update()
