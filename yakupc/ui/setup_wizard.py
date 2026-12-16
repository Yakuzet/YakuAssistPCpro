import threading

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QProgressBar, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from ..setup_flow import SetupFlow
from . import theme
from .orb import Orb

NEEDS = {
    "ollama": "Ollama (yapay zekâ çalıştırıcısı)",
    "server": "Ollama sunucusunu başlatmak",
    "llm": "dil modeli",
    "voice": "Türkçe ses",
    "whisper": "konuşma tanıma modeli",
}

ICON_COLORS = {
    "pending": QColor(theme.DIM),
    "running": QColor(theme.ACCENT),
    "done": QColor(theme.OK),
    "skipped": QColor(theme.OK),
    "error": QColor(theme.ERR),
}


class StepIcon(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(22, 22)
        self.state = "pending"
        self.angle = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    def set_state(self, state):
        self.state = state
        if state == "running":
            self.timer.start(16)
        else:
            self.timer.stop()
        self.update()

    def _tick(self):
        self.angle = (self.angle + 6) % 360
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = ICON_COLORS.get(self.state, QColor(theme.DIM))
        r = QRectF(3, 3, 16, 16)
        if self.state == "running":
            p.setPen(QPen(QColor(92, 200, 255, 50), 2.2))
            p.drawEllipse(r)
            p.setPen(QPen(c, 2.2, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r, -self.angle * 16, 100 * 16)
        elif self.state in ("done", "skipped"):
            col = QColor(c)
            if self.state == "skipped":
                col.setAlpha(150)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawEllipse(r)
            pen = QPen(QColor(theme.BG_SOLID), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            p.setPen(pen)
            p.drawPolyline([QPointF(7, 11.2), QPointF(9.8, 14), QPointF(15, 8.2)])
        elif self.state == "error":
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawEllipse(r)
            p.setPen(QPen(QColor(theme.BG_SOLID), 2.2, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(8, 8), QPointF(14, 14))
            p.drawLine(QPointF(14, 8), QPointF(8, 14))
        else:
            p.setPen(QPen(c, 1.6))
            p.drawEllipse(r)
        p.end()


class StepRow(QWidget):
    def __init__(self, step):
        super().__init__()
        self.icon = StepIcon()
        self.title = QLabel(step.title)
        self.title.setFont(theme.font(10.5, 600))
        self.detail = QLabel("")
        self.detail.setWordWrap(True)
        self.detail.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px;")
        self.detail.hide()
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        text.addWidget(self.title)
        text.addWidget(self.detail)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(12)
        lay.addWidget(self.icon, 0, Qt.AlignTop)
        lay.addLayout(text, 1)
        self.update_from(step)

    def update_from(self, step, live_text=None):
        self.icon.set_state(step.state if step.state != "pending" or not step.done else "done")
        colors = {"pending": theme.MUTED, "running": theme.TEXT, "error": theme.ERR}
        self.title.setStyleSheet(f"color: {colors.get(step.state, theme.TEXT)};")
        msg = step.error if step.state == "error" else (live_text if live_text else step.detail)
        if step.state == "skipped" and not msg:
            msg = "Zaten hazır"
        self.detail.setText(msg or "")
        self.detail.setVisible(bool(msg))
        if step.state == "error":
            self.detail.setStyleSheet(f"color: {theme.ERR}; font-size: 11px;")
        else:
            self.detail.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px;")


class SetupWizard(QWidget):
    sig_step = Signal(object)
    sig_progress = Signal(str, float, str)
    sig_done = Signal()
    sig_error = Signal(str, str)
    sig_consent = Signal(str, str)

    def __init__(self, settings, on_done=None, rerun=False):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setObjectName("wizard")
        self.setWindowTitle("YakuAssistPCpro kurulumu")
        self.settings = settings
        self.on_done = on_done
        self.rerun = rerun
        self.finished = False
        self.flow = SetupFlow(settings)
        self._consent_event = threading.Event()
        self._consent_answer = False
        self._drag = None
        self.setFixedSize(560, 640)

        self.orb = Orb(self, size=96)
        self.orb.set_state("loading")
        close = QPushButton("✕")
        close.setProperty("flat", True)
        close.setFixedSize(32, 32)
        close.setStyleSheet(f"color: {theme.MUTED};")
        close.clicked.connect(self.close)
        top = QHBoxLayout()
        top.addStretch(1)
        top.addWidget(close)

        self.title = QLabel()
        self.title.setFont(theme.font(17, 700))
        self.title.setAlignment(Qt.AlignCenter)
        self.subtitle = QLabel()
        self.subtitle.setWordWrap(True)
        self.subtitle.setAlignment(Qt.AlignCenter)
        self.subtitle.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px;")

        self.stack = QStackedWidget()
        self.stack.addWidget(self._intro_page())
        self.stack.addWidget(self._steps_page())
        self.stack.addWidget(self._consent_page())

        self.primary = QPushButton()
        self.primary.setProperty("primary", True)
        self.primary.setMinimumWidth(150)
        self.primary.clicked.connect(self._primary)
        self.secondary = QPushButton()
        self.secondary.setProperty("flat", True)
        self.secondary.setStyleSheet(f"color: {theme.MUTED};")
        self.secondary.clicked.connect(self._secondary)
        buttons = QHBoxLayout()
        buttons.addWidget(self.secondary)
        buttons.addStretch(1)
        buttons.addWidget(self.primary)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 14, 28, 24)
        lay.setSpacing(10)
        lay.addLayout(top)
        lay.addWidget(self.orb, 0, Qt.AlignHCenter)
        lay.addSpacing(4)
        lay.addWidget(self.title)
        lay.addWidget(self.subtitle)
        lay.addSpacing(8)
        lay.addWidget(self.stack, 1)
        lay.addLayout(buttons)

        self.sig_step.connect(self._on_step)
        self.sig_progress.connect(self._on_progress)
        self.sig_done.connect(self._on_done)
        self.sig_error.connect(self._on_error)
        self.sig_consent.connect(self._on_consent)
        self._mode = "intro"
        self._show_intro()
        self._center()

    def _intro_page(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        self.hw_card = QLabel()
        self.hw_card.setWordWrap(True)
        self.hw_card.setStyleSheet(f"background: {theme.CARD}; border: 1px solid {theme.BORDER}; border-radius: 14px;"
                                   f" padding: 14px 16px; font-size: 12px; color: {theme.TEXT};")
        self.need_label = QLabel()
        self.need_label.setWordWrap(True)
        self.need_label.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px;")
        lay.addWidget(self.hw_card)
        lay.addWidget(self.need_label)
        lay.addStretch(1)
        return w

    def _steps_page(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.rows = {}
        for s in self.flow.steps:
            row = StepRow(s)
            self.rows[s.key] = row
            lay.addWidget(row)
        lay.addSpacing(10)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(8)
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar_text = QLabel("")
        self.bar_text.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px;")
        lay.addWidget(self.bar)
        lay.addWidget(self.bar_text)
        lay.addStretch(1)
        return w

    def _consent_page(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        self.consent_label = QLabel()
        self.consent_label.setWordWrap(True)
        self.consent_label.setStyleSheet(f"background: {theme.CARD}; border: 1px solid {theme.WARN}; border-radius: 14px;"
                                         f" padding: 16px 18px; font-size: 12px; color: {theme.TEXT};")
        lay.addWidget(self.consent_label)
        lay.addStretch(1)
        return w

    def _missing(self):
        return [s for s in self.flow.steps if not s.done and s.key not in ("hardware", "settings")]

    def _show_intro(self):
        self._mode = "intro"
        self.stack.setCurrentIndex(0)
        missing = self._missing()
        plan = self.flow.plan
        self.hw_card.setText(plan.summary if plan else "Donanım bilgisi okunamadı.")
        if self.rerun:
            self.title.setText("Kurulumu yeniden çalıştır")
        else:
            self.title.setText("Merhaba, ben Yaku")
        if missing:
            self.subtitle.setText("Bilgisayarında tamamen yerel çalışan sesli asistanınım. "
                                  "Önce bu bilgisayara uygun parçaları hazırlamam gerekiyor.")
            names = ", ".join(NEEDS.get(s.key, s.title) for s in missing)
            self.need_label.setText(f"Hazırlanacaklar: {names}. İnternet yalnızca bu indirmeler için kullanılır; "
                                    "konuşmaların hiçbir yere gönderilmez. Model indirmesi bağlantına göre "
                                    "birkaç dakika sürebilir.")
            self.primary.setText("Kurulumu başlat")
        else:
            self.subtitle.setText("Bu bilgisayarda gereken her şey zaten hazır görünüyor.")
            self.need_label.setText("Ayarlarını kaydedip hemen başlayabilirim.")
            self.primary.setText("Başla")
        self.primary.setEnabled(True)
        self.secondary.setText("Vazgeç" if not self.rerun else "Kapat")
        self.secondary.show()

    def _start(self):
        self._mode = "running"
        self.stack.setCurrentIndex(1)
        self.orb.set_state("thinking")
        self.title.setText("Hazırlanıyorum")
        self.subtitle.setText("Bu biraz sürebilir; pencereyi kenara alıp bilgisayarını kullanmaya devam edebilirsin.")
        self.primary.setText("Kuruluyor…")
        self.primary.setEnabled(False)
        self.secondary.setText("İptal")
        self.secondary.show()
        self.bar.setValue(0)
        self.bar_text.setText("")
        for s in self.flow.steps:
            self.rows[s.key].update_from(s)
        self.flow.run_all(on_step=lambda st: self.sig_step.emit(st),
                          on_progress=lambda k, f, t: self.sig_progress.emit(k, f, t),
                          on_done=lambda: self.sig_done.emit(),
                          on_error=lambda k, m: self.sig_error.emit(k, m),
                          consent=self._consent_blocking)

    def _consent_blocking(self, key, text):
        self._consent_event.clear()
        self._consent_answer = False
        self.sig_consent.emit(key, text)
        self._consent_event.wait()
        return self._consent_answer

    def _on_consent(self, key, text):
        self._mode = "consent"
        self.stack.setCurrentIndex(2)
        self.orb.set_state("wake")
        self.title.setText("İznin gerekiyor")
        self.subtitle.setText("")
        self.consent_label.setText(text)
        self.primary.setText("İzin ver ve kur")
        self.primary.setEnabled(True)
        self.secondary.setText("İzin verme")

    def _answer_consent(self, yes):
        self._consent_answer = yes
        self._mode = "running"
        self.stack.setCurrentIndex(1)
        self.orb.set_state("thinking")
        self.title.setText("Hazırlanıyorum")
        self.subtitle.setText("")
        self.primary.setText("Kuruluyor…")
        self.primary.setEnabled(False)
        self.secondary.setText("İptal")
        self._consent_event.set()

    def _on_step(self, step):
        row = self.rows.get(step.key)
        if row:
            row.update_from(step)
        if step.state == "running":
            self.bar.setValue(0)
            self.bar_text.setText(step.title + "…")

    def _on_progress(self, key, frac, text):
        self.bar.setValue(int(frac * 1000))
        step = self.flow.step(key)
        if text:
            self.bar_text.setText(text)
            if step.state == "running":
                self.rows[key].update_from(step, live_text=text)

    def _on_done(self):
        self._mode = "done"
        self.finished = True
        self.orb.set_state("speaking")
        self.bar.setValue(1000)
        self.bar_text.setText("")
        self.title.setText("Hazırım")
        if self.rerun:
            self.subtitle.setText("Kurulum tamamlandı. Model veya ses değiştiyse uygulamayı yeniden başlatman iyi olur.")
        else:
            self.subtitle.setText(f"Beni çağırmak için “{self.settings.wake_phrase}” demen yeterli. "
                                  "Başladığında sana kısa bir tur yapacağım.")
        self.primary.setText("Başla" if not self.rerun else "Kapat")
        self.primary.setEnabled(True)
        self.secondary.hide()

    def _on_error(self, key, msg):
        self._mode = "error"
        self.orb.set_state("error")
        self.title.setText("Bir adım tamamlanamadı")
        self.subtitle.setText(msg)
        self.primary.setText("Tekrar dene")
        self.primary.setEnabled(True)
        self.secondary.setText("Kapat")
        self.secondary.show()

    def _primary(self):
        if self._mode in ("intro", "error"):
            self._start()
        elif self._mode == "consent":
            self._answer_consent(True)
        elif self._mode == "done":
            self._finish()

    def _secondary(self):
        if self._mode == "consent":
            self._answer_consent(False)
        elif self._mode == "running":
            self.flow.cancel()
            self.secondary.setEnabled(False)
            QTimer.singleShot(800, lambda: self.secondary.setEnabled(True))
        else:
            self.close()

    def _finish(self):
        cb = self.on_done
        self.on_done = None
        if cb:
            cb()
        self.hide()
        self.deleteLater()

    def closeEvent(self, e):
        if self._mode == "consent":
            self._answer_consent(False)
        if self.flow.running:
            self.flow.cancel()
        super().closeEvent(e)
        if not self.finished and not self.rerun:
            QApplication.quit()

    def _center(self):
        scr = QGuiApplication.primaryScreen().availableGeometry()
        self.move(scr.center().x() - self.width() // 2, scr.center().y() - self.height() // 2)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _):
        self._drag = None

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 22, 22)
        p.fillPath(path, QColor(13, 15, 22, 252))
        p.setPen(QPen(QColor(92, 200, 255, 70), 1.2))
        p.drawPath(path)
        p.end()
